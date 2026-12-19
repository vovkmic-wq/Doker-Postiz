"""Cooperative instance lock around the existing D10 Docker writer fence.

This coordinates only lifecycle controllers that acquire the same local lock.
It does not prove a signed checkpoint boundary or owner generations.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

from checkpoint_writer_fence import hold_checkpoint_writers_multi


_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_CAPTURE_EVIDENCE_SCHEMA = "storage-checkpoint-capture-evidence-v1"


def _utc_datetime(value: object) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("STORAGE_CAPTURE_CHECK_TIME_INVALID")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        raise ValueError("STORAGE_CAPTURE_CHECK_TIME_INVALID") from None
    if parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError("STORAGE_CAPTURE_CHECK_TIME_INVALID")
    return parsed


def _capture_facts(component_id: str, value: object) -> dict:
    if not isinstance(value, dict) or value.get("component_id") != component_id:
        raise ValueError("STORAGE_CAPTURE_COMPONENT_FACTS_INVALID")
    try:
        raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        raise ValueError("STORAGE_CAPTURE_COMPONENT_FACTS_INVALID") from None
    if len(raw.encode("utf-8")) > 1024 * 1024:
        raise ValueError("STORAGE_CAPTURE_COMPONENT_FACTS_INVALID")
    return {"facts": json.loads(raw), "facts_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest()}


def _capture_roster(projects: list[dict]) -> list[dict]:
    if not isinstance(projects, list):
        raise ValueError("STORAGE_CAPTURE_PLAN_INVALID")
    roster = []
    for project in projects:
        if not isinstance(project, dict) or set(project) != {"project", "writers", "expected_services"}:
            raise ValueError("STORAGE_CAPTURE_PLAN_INVALID")
        if not isinstance(project["project"], str) or not isinstance(project["writers"], list):
            raise ValueError("STORAGE_CAPTURE_PLAN_INVALID")
        for writer in project["writers"]:
            if not isinstance(writer, dict) or set(writer) != {
                "service", "container_id", "image_id", "network_mode",
            }:
                raise ValueError("STORAGE_CAPTURE_PLAN_INVALID")
            roster.append({
                "project": project["project"], "service": writer["service"],
                "container_id": writer["container_id"], "image_id": writer["image_id"],
                "network_mode": writer["network_mode"],
            })
    return sorted(roster, key=lambda row: (row["project"], row["service"]))


def _directory_identity(path: Path) -> tuple[int, int]:
    info = os.stat(path, follow_symlinks=False)
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & 0o022):
        raise ValueError("STORAGE_CAPTURE_LOCK_DIRECTORY_INVALID")
    return info.st_dev, info.st_ino


def _validate_lock_file(info: os.stat_result, owner_uid: int) -> None:
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != owner_uid or info.st_nlink != 1
            or info.st_mode & 0o077):
        raise ValueError("STORAGE_CAPTURE_LOCK_FILE_INVALID")


@contextmanager
def exclusive_instance_maintenance_lock(path: Path):
    """Hold a crash-released Linux flock on one verified, persistent lock inode.

    The parent directory must already exist, be owned by this process user, and
    not be group/world writable. The lock file is never unlinked.
    """
    if not sys.platform.startswith("linux"):
        raise ValueError("STORAGE_CAPTURE_LOCK_LINUX_REQUIRED")
    import fcntl
    if not isinstance(path, Path) or not path.is_absolute() or path.name in {"", ".", ".."}:
        raise ValueError("STORAGE_CAPTURE_LOCK_PATH_INVALID")
    parent = path.parent
    try:
        if parent.resolve(strict=True) != parent:
            raise ValueError("STORAGE_CAPTURE_LOCK_PATH_INVALID")
        parent_identity = _directory_identity(parent)
        directory_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
    except (OSError, RuntimeError):
        raise ValueError("STORAGE_CAPTURE_LOCK_DIRECTORY_INVALID") from None

    lock_fd = None
    try:
        if os.fstat(directory_fd).st_ino != parent_identity[1] or os.fstat(directory_fd).st_dev != parent_identity[0]:
            raise ValueError("STORAGE_CAPTURE_LOCK_DIRECTORY_CHANGED")
        flags = os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
        try:
            lock_fd = os.open(path.name, flags, 0o600, dir_fd=directory_fd)
        except OSError:
            raise ValueError("STORAGE_CAPTURE_LOCK_FILE_INVALID") from None
        opened = os.fstat(lock_fd)
        _validate_lock_file(opened, os.geteuid())
        try:
            named = os.stat(path.name, dir_fd=directory_fd, follow_symlinks=False)
        except OSError:
            raise ValueError("STORAGE_CAPTURE_LOCK_FILE_INVALID") from None
        _validate_lock_file(named, os.geteuid())
        if (opened.st_dev, opened.st_ino) != (named.st_dev, named.st_ino):
            raise ValueError("STORAGE_CAPTURE_LOCK_FILE_CHANGED")
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("STORAGE_CAPTURE_LOCK_BUSY") from None

        def check_lock() -> None:
            try:
                current_parent = _directory_identity(parent)
                opened_parent = os.fstat(directory_fd)
                current_lock = os.stat(path.name, dir_fd=directory_fd, follow_symlinks=False)
            except OSError:
                raise ValueError("STORAGE_CAPTURE_LOCK_IDENTITY_UNKNOWN") from None
            _validate_lock_file(current_lock, os.geteuid())
            if (current_parent != parent_identity
                    or (opened_parent.st_dev, opened_parent.st_ino) != parent_identity
                    or (current_lock.st_dev, current_lock.st_ino) != (opened.st_dev, opened.st_ino)
                    or (os.fstat(lock_fd).st_dev, os.fstat(lock_fd).st_ino) != (opened.st_dev, opened.st_ino)):
                raise ValueError("STORAGE_CAPTURE_LOCK_IDENTITY_CHANGED")

        check_lock()
        yield check_lock
        check_lock()
    finally:
        if lock_fd is not None:
            os.close(lock_fd)
        os.close(directory_fd)


@contextmanager
def hold_cooperative_checkpoint_capture(*, maintenance_lock: Path, supervisor, projects: list[dict],
                                        read_boot_id):
    """Hold a local cooperative lock and the exact-ID multi-project writer fence.

    Callers must acquire this same per-instance lock before lifecycle changes.
    This guard does not issue a fence ID, owner generations, or a signed boundary.
    """
    with exclusive_instance_maintenance_lock(maintenance_lock) as check_lock:
        def guarded_boot_id():
            check_lock()
            return read_boot_id()

        with hold_checkpoint_writers_multi(
            supervisor=supervisor, projects=projects, read_boot_id=guarded_boot_id,
        ) as check_fence:
            def check_capture():
                check_lock()
                return check_fence()

            check_capture()
            yield check_capture
            check_capture()


def capture_checkpoint_components(
    *, maintenance_lock: Path, supervisor, projects: list[dict], read_boot_id,
    instance_id: str, profile: str, checkpoint_id: str,
    approved_components: set[str], capture_callbacks: dict[str, object],
    fence_id: str | None = None, check_quiescence=None,
) -> dict:
    """Capture the exact approved component set under the cooperative writer fence.

    Each callback must perform local capture work only and return its native
    JSON facts with a matching ``component_id``. This function returns an
    unsigned receipt only after every callback, fence recheck, and normal
    recovery of originally running writer containers succeeds.

    V2 records an externally allocated fence ID and requires the caller's
    quiescence check immediately before and after every capture. The receipt
    retains the cooperative fence's limited authority.
    """
    identifiers = (instance_id, profile, checkpoint_id)
    if (any(not isinstance(value, str) or not _IDENTIFIER.fullmatch(value) for value in identifiers)
            or not isinstance(approved_components, set) or not 1 <= len(approved_components) <= 64
            or any(not isinstance(value, str) or not _IDENTIFIER.fullmatch(value) for value in approved_components)
            or not isinstance(capture_callbacks, dict) or set(capture_callbacks) != approved_components
            or any(not callable(callback) for callback in capture_callbacks.values())):
        raise ValueError("STORAGE_CAPTURE_PLAN_INVALID")
    if (fence_id is None and check_quiescence is not None
            or fence_id is not None and (
                not isinstance(fence_id, str) or not _IDENTIFIER.fullmatch(fence_id)
                or not callable(check_quiescence)
            )):
        raise ValueError("STORAGE_CAPTURE_FENCE_PLAN_INVALID")
    roster = _capture_roster(projects)
    if not roster:
        raise ValueError("STORAGE_CAPTURE_PLAN_INVALID")

    captures = []
    quiescence_checks = []
    opened_at = None
    closed_at = None
    previous_finished = None
    with hold_cooperative_checkpoint_capture(
        maintenance_lock=maintenance_lock, supervisor=supervisor, projects=projects,
        read_boot_id=read_boot_id,
    ) as check_capture:
        for component_id in sorted(approved_components):
            if fence_id is not None and check_quiescence() is not True:
                raise ValueError("STORAGE_CAPTURE_WRITERS_NOT_QUIESCENT")
            started_at = check_capture()
            started = _utc_datetime(started_at)
            if previous_finished is not None and started < previous_finished:
                raise ValueError("STORAGE_CAPTURE_CHECK_TIME_INVALID")
            if opened_at is None:
                opened_at = started_at
            facts = _capture_facts(component_id, capture_callbacks[component_id]())
            if fence_id is not None and check_quiescence() is not True:
                raise ValueError("STORAGE_CAPTURE_WRITERS_NOT_QUIESCENT")
            finished_at = check_capture()
            finished = _utc_datetime(finished_at)
            if finished < started:
                raise ValueError("STORAGE_CAPTURE_CHECK_TIME_INVALID")
            previous_finished = finished
            closed_at = finished_at
            captures.append({
                "component_id": component_id, "started_at": started_at,
                "finished_at": finished_at, "facts": facts,
            })
            if fence_id is not None:
                quiescence_checks.extend((
                    {"component_id": component_id, "phase": "before", "checked_at": started_at},
                    {"component_id": component_id, "phase": "after", "checked_at": finished_at},
                ))

    if opened_at is None or closed_at is None or {row["component_id"] for row in captures} != approved_components:
        raise ValueError("STORAGE_CAPTURE_COMPONENTS_INCOMPLETE")
    approved = sorted(approved_components)
    approved_sha256 = hashlib.sha256(
        json.dumps(approved, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    # This is explicitly unsigned capture evidence, not a checkpoint boundary.
    evidence = {
        "schema": _CAPTURE_EVIDENCE_SCHEMA,
        "state": "captured_unsigned",
        "capture_authorization": "caller_supplied_unverified",
        "instance_id": instance_id,
        "profile": profile,
        "checkpoint_id": checkpoint_id,
        "approved_component_ids": approved,
        "approved_component_set_sha256": approved_sha256,
        "writer_roster": roster,
        "capture_interval": {"opened_at": opened_at, "closed_at": closed_at},
        "captures": captures,
        "boundary_signature": "absent",
        "owner_generation_evidence": "absent",
    }
    if fence_id is not None:
        evidence.update(schema="storage-checkpoint-capture-evidence-v2",
                        fence_id=fence_id, quiescence_checks=quiescence_checks)
    try:
        encoded = json.dumps(evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        raise ValueError("STORAGE_CAPTURE_EVIDENCE_INVALID") from None
    if len(encoded.encode("utf-8")) > 4 * 1024 * 1024:
        raise ValueError("STORAGE_CAPTURE_EVIDENCE_TOO_LARGE")
    return json.loads(encoded)
