"""Capture NEWS file volumes and Redis RDB bytes as coordinator callbacks.

This adapter is deliberately separate from the fence/coordinator. It never
starts or stops containers; callers provide exact runtime identities after the
coordinator has established its approved writer window.
"""

from __future__ import annotations

from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time

from checkpoint_docker_binding import build_local_docker_cli
from volume_checkpoint import inventory, make_archive


_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
_CONTAINER_ID = re.compile(r"^[0-9a-f]{64}$")
_IMAGE_ID = re.compile(r"^sha256:[0-9a-f]{64}$")
_EXECUTABLE = re.compile(r"^(?:[A-Za-z0-9_.-]+|/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+)$")
_RDB_MAGIC = re.compile(rb"^REDIS[0-9]{4}$")


@dataclass(frozen=True)
class FileVolumeTarget:
    component_id: str
    source: Path
    archive_directory: Path


@dataclass(frozen=True)
class RedisRdbTarget:
    component_id: str
    container_id: str
    image_id: str
    compose_project: str
    compose_service: str
    network_mode: str
    volume_name: str
    source_path: Path
    archive_directory: Path
    redis_cli: str = "redis-cli"
    timeout_seconds: int = 120
    max_archive_bytes: int = 256 * 1024 * 1024


def _validate_component_id(value: object) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("NEWS_CHECKPOINT_COMPONENT_ID_INVALID")
    return value


def _private_directory(path: Path) -> tuple[os.stat_result, int]:
    if not isinstance(path, Path) or not path.is_absolute() or path.is_symlink():
        raise ValueError("NEWS_CHECKPOINT_ARCHIVE_DIRECTORY_INVALID")
    try:
        if path.resolve(strict=True) != path:
            raise ValueError("NEWS_CHECKPOINT_ARCHIVE_DIRECTORY_INVALID")
        info = path.stat(follow_symlinks=False)
    except OSError:
        raise ValueError("NEWS_CHECKPOINT_ARCHIVE_DIRECTORY_INVALID") from None
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError("NEWS_CHECKPOINT_ARCHIVE_DIRECTORY_INVALID")
    if os.name == "posix" and (
            not hasattr(os, "geteuid") or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError("NEWS_CHECKPOINT_ARCHIVE_DIRECTORY_INVALID")
    return info, _device_id(path)


def _device_id(path: Path) -> int:
    return path.stat(follow_symlinks=False).st_dev


def _archive_path(directory: Path, checkpoint_id: str, component_id: str, suffix: str) -> Path:
    if not isinstance(checkpoint_id, str) or not _ID.fullmatch(checkpoint_id):
        raise ValueError("NEWS_CHECKPOINT_ID_INVALID")
    return directory / f"{checkpoint_id}.{component_id}.{suffix}"


def _publish_temp(temp_path: Path, final_path: Path) -> None:
    # Hard-link publication is atomic and refuses to replace an earlier capture.
    os.link(temp_path, final_path, follow_symlinks=False)
    temp_path.unlink()
    if os.name == "posix":
        descriptor = os.open(final_path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
                             | getattr(os, "O_CLOEXEC", 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _new_temp(directory: Path, component_id: str, suffix: str) -> tuple[int, Path]:
    descriptor, name = tempfile.mkstemp(prefix=f".{component_id}.", suffix=f".{suffix}.tmp", dir=directory)
    if hasattr(os, "fchmod"):
        os.fchmod(descriptor, 0o600)
    else:
        os.chmod(name, 0o600)
    return descriptor, Path(name)


def _artifact_facts(component_id: str, artifact: Path, *, kind: str, extra: dict | None = None) -> dict:
    size = artifact.stat(follow_symlinks=False).st_size
    digest = hashlib.sha256()
    with artifact.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    facts = {"component_id": component_id, "artifact": artifact.name, "artifact_kind": kind,
             "byte_length": size, "artifact_sha256": digest.hexdigest()}
    if extra:
        facts.update(extra)
    return facts


def _capture_file(target: FileVolumeTarget, checkpoint_id: str) -> dict:
    component_id = _validate_component_id(target.component_id)
    archive_info, archive_device = _private_directory(target.archive_directory)
    source = target.source
    if not isinstance(source, Path) or not source.is_absolute() or source.is_symlink():
        raise ValueError("NEWS_CHECKPOINT_SOURCE_INVALID")
    try:
        if source.resolve(strict=True) != source:
            raise ValueError("NEWS_CHECKPOINT_SOURCE_INVALID")
        source_info = source.stat(follow_symlinks=False)
    except OSError:
        raise ValueError("NEWS_CHECKPOINT_SOURCE_INVALID") from None
    if not stat.S_ISDIR(source_info.st_mode):
        raise ValueError("NEWS_CHECKPOINT_SOURCE_INVALID")
    if _device_id(source) == archive_device:
        raise ValueError("NEWS_CHECKPOINT_ARCHIVE_NOT_SEPARATE")

    final_path = _archive_path(target.archive_directory, checkpoint_id, component_id, "tar")
    if final_path.exists() or final_path.is_symlink():
        raise ValueError("NEWS_CHECKPOINT_ARCHIVE_ALREADY_EXISTS")
    before = inventory(source)
    inventory_sha = hashlib.sha256(json.dumps(
        before, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()
    descriptor, temp_path = _new_temp(target.archive_directory, component_id, "tar")
    os.close(descriptor)
    try:
        with redirect_stdout(io.StringIO()):
            compress = component_id == "media" and bool(re.fullmatch(r"news-vm113-[a-f0-9]{12}", checkpoint_id))
            make_archive(source, temp_path, compress=compress)
        after = inventory(source)
        current_source = source.stat(follow_symlinks=False)
        if ((source_info.st_dev, source_info.st_ino) != (current_source.st_dev, current_source.st_ino)
                or before != after or (archive_info.st_dev, archive_info.st_ino) != (
                    target.archive_directory.stat(follow_symlinks=False).st_dev,
                    target.archive_directory.stat(follow_symlinks=False).st_ino,
                )):
            raise ValueError("NEWS_CHECKPOINT_SOURCE_CHANGED")
        sync_fd = os.open(temp_path, os.O_RDWR | getattr(os, "O_CLOEXEC", 0)
                          | getattr(os, "O_NOFOLLOW", 0))
        try:
            os.fsync(sync_fd)
        finally:
            os.close(sync_fd)
        _publish_temp(temp_path, final_path)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    return _artifact_facts(component_id, final_path, kind="file-volume-tar", extra={
        "source_inventory_sha256": inventory_sha, "source_entry_count": len(before),
    })


def _docker_json(*args: str, timeout: int, docker_cli=None) -> object:
    docker_cli = docker_cli or build_local_docker_cli()
    try:
        result = docker_cli(["docker", *args], check=True, capture_output=True, timeout=timeout)
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, UnicodeError, json.JSONDecodeError):
        raise ValueError("NEWS_CHECKPOINT_DOCKER_READBACK_FAILED") from None


def _redis_container(target: RedisRdbTarget, docker_cli=None) -> dict:
    rows = _docker_json("inspect", "--type", "container", target.container_id,
                        timeout=15, docker_cli=docker_cli)
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise ValueError("NEWS_CHECKPOINT_REDIS_IDENTITY_INVALID")
    row = rows[0]
    config = row.get("Config")
    host_config = row.get("HostConfig")
    state = row.get("State")
    if not isinstance(config, dict) or not isinstance(host_config, dict) or not isinstance(state, dict):
        raise ValueError("NEWS_CHECKPOINT_REDIS_IDENTITY_INVALID")
    labels = config.get("Labels")
    mounts = row.get("Mounts")
    source = str(target.source_path)
    matching = [mount for mount in mounts if isinstance(mount, dict)
                and mount.get("Type") == "volume" and mount.get("Name") == target.volume_name
                and mount.get("Destination") == "/data" and mount.get("Source") == source
                and mount.get("RW") is True] if isinstance(mounts, list) else []
    if (row.get("Id") != target.container_id or row.get("Image") != target.image_id
            or not isinstance(labels, dict)
            or labels.get("com.docker.compose.project") != target.compose_project
            or labels.get("com.docker.compose.service") != target.compose_service
            or host_config.get("NetworkMode") != target.network_mode
            or state.get("Running") is not True or len(matching) != 1):
        raise ValueError("NEWS_CHECKPOINT_REDIS_IDENTITY_INVALID")
    return row


def _redis_clients(target: RedisRdbTarget, docker_cli=None) -> int:
    docker_cli = docker_cli or build_local_docker_cli()
    try:
        result = docker_cli(
            ["docker", "exec", target.container_id, target.redis_cli, "--raw", "INFO", "clients"],
            check=True, capture_output=True, timeout=min(15, target.timeout_seconds),
        )
        text = result.stdout.decode("utf-8", errors="strict")
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise ValueError("NEWS_CHECKPOINT_REDIS_CLIENT_READBACK_FAILED") from None
    matches = re.findall(r"(?m)^connected_clients:([0-9]+)\r?$", text)
    if len(matches) != 1:
        raise ValueError("NEWS_CHECKPOINT_REDIS_CLIENT_READBACK_INVALID")
    return int(matches[0])


def _container_generation(row: dict) -> tuple[object, object, object]:
    state = row.get("State", {})
    started_at = state.get("StartedAt")
    pid = state.get("Pid")
    restart_count = row.get("RestartCount")
    if (not isinstance(started_at, str) or not started_at or type(pid) is not int or pid <= 0
            or type(restart_count) is not int or restart_count < 0):
        raise ValueError("NEWS_CHECKPOINT_REDIS_GENERATION_INVALID")
    return started_at, pid, restart_count


def _capture_redis(target: RedisRdbTarget, checkpoint_id: str, docker_cli=None) -> dict:
    docker_cli = docker_cli or build_local_docker_cli()
    component_id = _validate_component_id(target.component_id)
    if (not _CONTAINER_ID.fullmatch(target.container_id) or not _IMAGE_ID.fullmatch(target.image_id)
            or not _ID.fullmatch(target.compose_project) or not _ID.fullmatch(target.compose_service)
            or not (_ID.fullmatch(target.volume_name) or _CONTAINER_ID.fullmatch(target.volume_name))
            or not _ID.fullmatch(target.network_mode)
            or not isinstance(target.redis_cli, str) or not _EXECUTABLE.fullmatch(target.redis_cli)
            or type(target.timeout_seconds) is not int or not 1 <= target.timeout_seconds <= 600
            or type(target.max_archive_bytes) is not int or not 9 <= target.max_archive_bytes <= 2**40
            or not isinstance(target.source_path, Path) or not target.source_path.is_absolute()):
        raise ValueError("NEWS_CHECKPOINT_REDIS_TARGET_INVALID")
    _, archive_device = _private_directory(target.archive_directory)
    if (not isinstance(target.source_path, Path) or target.source_path.is_symlink()
            or target.source_path.resolve(strict=True) != target.source_path):
        raise ValueError("NEWS_CHECKPOINT_REDIS_VOLUME_INVALID")
    source_info = target.source_path.stat(follow_symlinks=False)
    if not stat.S_ISDIR(source_info.st_mode):
        raise ValueError("NEWS_CHECKPOINT_REDIS_VOLUME_INVALID")
    if _device_id(target.source_path) == archive_device:
        raise ValueError("NEWS_CHECKPOINT_ARCHIVE_NOT_SEPARATE")

    generation_before = _container_generation(_redis_container(target, docker_cli))
    if _redis_clients(target, docker_cli) != 1:  # exactly the read-only INFO probe is expected
        raise ValueError("NEWS_CHECKPOINT_REDIS_CLIENTS_PRESENT")
    final_path = _archive_path(target.archive_directory, checkpoint_id, component_id, "rdb")
    if final_path.exists() or final_path.is_symlink():
        raise ValueError("NEWS_CHECKPOINT_ARCHIVE_ALREADY_EXISTS")
    descriptor, temp_path = _new_temp(target.archive_directory, component_id, "rdb")
    try:
        with os.fdopen(descriptor, "wb") as stream:
            try:
                docker_cli(
                    ["docker", "exec", target.container_id, target.redis_cli, "--rdb", "-"],
                    check=True, stdout=stream, stderr=subprocess.DEVNULL, timeout=target.timeout_seconds,
                )
            except (OSError, subprocess.SubprocessError):
                raise ValueError("NEWS_CHECKPOINT_REDIS_RDB_CAPTURE_FAILED") from None
            stream.flush()
            os.fsync(stream.fileno())
        size = temp_path.stat(follow_symlinks=False).st_size
        if size > target.max_archive_bytes:
            raise ValueError("NEWS_CHECKPOINT_REDIS_RDB_TOO_LARGE")
        with temp_path.open("rb") as stream:
            if not _RDB_MAGIC.fullmatch(stream.read(9)):
                raise ValueError("NEWS_CHECKPOINT_REDIS_RDB_INVALID")
        generation_after = _container_generation(_redis_container(target, docker_cli))
        if generation_after != generation_before:
            raise ValueError("NEWS_CHECKPOINT_REDIS_GENERATION_CHANGED")
        if _redis_clients(target, docker_cli) != 1:
            raise ValueError("NEWS_CHECKPOINT_REDIS_CLIENTS_PRESENT")
        _publish_temp(temp_path, final_path)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    return _artifact_facts(component_id, final_path, kind="redis-rdb")


def build_capture_callbacks(*, checkpoint_id: str, file_targets: tuple[FileVolumeTarget, ...],
                            redis_target: RedisRdbTarget, run=None,
                            environment: dict[str, str] | None = None) -> dict[str, object]:
    """Build callbacks for `capture_checkpoint_components`; no live action occurs here."""
    if not isinstance(file_targets, tuple) or not isinstance(redis_target, RedisRdbTarget):
        raise ValueError("NEWS_CHECKPOINT_CAPTURE_PLAN_INVALID")
    _archive_path(Path("/"), checkpoint_id, "validation", "rdb")
    docker_cli = build_local_docker_cli(
        run=subprocess.run if run is None else run, environment=environment,
    )
    callbacks = {}
    for target in file_targets:
        if not isinstance(target, FileVolumeTarget):
            raise ValueError("NEWS_CHECKPOINT_CAPTURE_PLAN_INVALID")
        component_id = _validate_component_id(target.component_id)
        if component_id in callbacks:
            raise ValueError("NEWS_CHECKPOINT_COMPONENT_DUPLICATE")
        callbacks[component_id] = file_volume_capture_callback(target, checkpoint_id)
    component_id = _validate_component_id(redis_target.component_id)
    if component_id in callbacks:
        raise ValueError("NEWS_CHECKPOINT_COMPONENT_DUPLICATE")
    callbacks[component_id] = lambda: _capture_redis(redis_target, checkpoint_id, docker_cli)
    return callbacks


def file_volume_capture_callback(target: FileVolumeTarget, checkpoint_id: str):
    """Return the existing guarded file-volume capture as a reusable callback."""
    if not isinstance(target, FileVolumeTarget):
        raise ValueError("NEWS_CHECKPOINT_CAPTURE_PLAN_INVALID")
    _validate_component_id(target.component_id)
    _archive_path(target.archive_directory, checkpoint_id, target.component_id, "tar")
    return lambda: _capture_file(target, checkpoint_id)


@dataclass(frozen=True)
class ObserverLockPin:
    directory: Path
    directory_identity: tuple[int, int]
    lock_identity: tuple[int, int]
    owner_uid: int


@dataclass(frozen=True)
class ScheduledCapture:
    archive: Path
    capture_sha256: str
    checkpoint_id: str


@contextmanager
def _hold_observer_lock(pin: ObserverLockPin, *, check_stop):
    """Keep the live D11 lock inode pinned through writer compensation."""
    import fcntl

    directory = pin.directory
    if not directory.is_absolute() or directory.resolve(strict=True) != directory:
        raise ValueError("NEWS_CAPTURE_OBSERVER_DIRECTORY_INVALID")
    flags = os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | flags)
    lock_fd = None

    def verify():
        opened = os.fstat(directory_fd)
        current = directory.stat(follow_symlinks=False)
        lock = os.fstat(lock_fd)
        visible = os.stat(".observation-cycle.lock", dir_fd=directory_fd, follow_symlinks=False)
        if (not os.path.samestat(opened, current) or (opened.st_dev, opened.st_ino) != pin.directory_identity
                or opened.st_uid != pin.owner_uid or stat.S_IMODE(opened.st_mode) != 0o700
                or not stat.S_ISREG(lock.st_mode) or not os.path.samestat(lock, visible)
                or (lock.st_dev, lock.st_ino) != pin.lock_identity or lock.st_nlink != 1
                or lock.st_uid != pin.owner_uid or stat.S_IMODE(lock.st_mode) != 0o600):
            raise ValueError("NEWS_CAPTURE_OBSERVER_LOCK_BINDING_CHANGED")

    try:
        lock_fd = os.open(".observation-cycle.lock", os.O_RDWR | flags, dir_fd=directory_fd)
        deadline = time.monotonic() + 25
        while True:
            check_stop()
            verify()
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ValueError("NEWS_CAPTURE_OBSERVER_LOCK_BUSY") from None
                time.sleep(min(1, remaining))
        verify()
        yield
        verify()
    finally:
        if lock_fd is not None:
            os.close(lock_fd)
        os.close(directory_fd)


def build_scheduled_capture(
    *, template: dict, template_sha256: str, approved_projects: list[dict], postgres_targets: tuple,
    writer_backend, archive_uuid: str, observer_lock: ObserverLockPin, check_hold, check_stop,
    minimum_free_bytes: int, minimum_free_inodes: int, capture_budget_seconds: int = 54,
):
    """Build the VM-local `capture_once(identity, *, release_fence)` callback.

    The caller supplies owner-approved template and independent writer/database
    identities. `check_hold` confirms the current exact RSS pause, dispatch and
    preparation state. The first coordinator quiescence check releases the
    caller's admission session only after the writer fence has stopped writers.
    """
    from checkpoint_capture_coordinator import _capture_roster
    from checkpoint_capture_supervisor import PinnedCaptureSupervisor, read_linux_boot_id
    from news_checkpoint_driver import (
        REQUIRED_COMPONENTS,
        _json_bytes,
        _unique_pairs,
        capture_from_plan,
        validate_plan,
        write_unsigned_evidence,
    )
    from postgres_quiescence_probe import build_docker_exec_psql_quiescence_probe

    template = deepcopy(template)
    validate_plan(template)
    if (hashlib.sha256(_json_bytes(template)).hexdigest() != template_sha256
            or template["profile"] != "news"
            or template["instance_id"] != "news-ru-production-vm113"):
        raise ValueError("NEWS_CAPTURE_TEMPLATE_PIN_MISMATCH")
    if (not isinstance(archive_uuid, str) or not re.fullmatch(r"[a-f0-9-]{36}", archive_uuid)
            or type(minimum_free_bytes) is not int or minimum_free_bytes < 1
            or type(minimum_free_inodes) is not int or minimum_free_inodes < 1
            or type(capture_budget_seconds) is not int or not 1 <= capture_budget_seconds <= 300
            or not callable(check_hold) or not callable(check_stop)):
        raise ValueError("NEWS_CAPTURE_SCHEDULE_SCOPE_INVALID")
    known_writers = deepcopy(approved_projects)
    supervisor = PinnedCaptureSupervisor(approved_projects=known_writers, backend=writer_backend)
    supervisor.assert_projects(template["projects"])
    expected_roster = _capture_roster(known_writers)
    components = {row["component_id"]: row for row in template["components"]}
    databases = {(components[key]["container_id"], components[key]["database"])
                 for key in ("news-0", "control-0", "postiz-0")}
    if (len(databases) != 3 or len(postgres_targets) != 3
            or {(pin.container_id, pin.database) for pin in postgres_targets} != databases
            or any(components[f"{group}-roles"]["container_id"] != components[f"{group}-0"]["container_id"]
                   for group in ("news", "control", "postiz"))
            or components["postiz-0"]["container_id"] != components["postiz-1"]["container_id"]):
        raise ValueError("NEWS_CAPTURE_DATABASE_PIN_MISMATCH")
    archive_root = Path(template["archive_directory"]).parent
    build_local_docker_cli()

    def capture_once(identity, *, release_fence):
        if not isinstance(identity, str) or not re.fullmatch(r"[0-9a-f]{64}", identity) or not callable(release_fence):
            raise ValueError("NEWS_CAPTURE_CYCLE_IDENTITY_INVALID")
        checkpoint = "news-vm113-" + identity[:12]
        archive = archive_root / checkpoint
        if (archive_root.resolve(strict=True) != archive_root or not archive_root.is_mount()
                or archive.resolve() != archive):
            raise ValueError("NEWS_CAPTURE_ARCHIVE_MOUNT_INVALID")
        mount = subprocess.run(
            ["findmnt", "--json", "--mountpoint", str(archive_root), "--output", "TARGET,UUID,FSTYPE"],
            capture_output=True, check=True, timeout=8,
        )
        entries = json.loads(mount.stdout)["filesystems"]
        if entries != [{"target": str(archive_root), "uuid": archive_uuid, "fstype": "ext4"}]:
            raise ValueError("NEWS_CAPTURE_ARCHIVE_MOUNT_INVALID")
        boot = read_linux_boot_id()
        plan = deepcopy(template)
        plan.update(checkpoint_id=checkpoint, archive_directory=str(archive), fence_id="news-renewal-" + identity)
        next(row for row in plan["components"] if row["component_id"] == "elastic-repo")["snapshot"] = checkpoint
        validate_plan(plan)
        plan_bytes = _json_bytes(plan)
        plan_path, evidence_path = archive / "plan.json", archive / "capture.json"

        def verify_hold():
            check_stop()
            if read_linux_boot_id() != boot or check_hold() is not True:
                raise ValueError("NEWS_CAPTURE_PAUSE_OR_WORK_CHANGED")

        with _hold_observer_lock(observer_lock, check_stop=check_stop):
            verify_hold()
            if archive.exists():
                _private_directory(archive)
                if (plan_path.is_symlink() or evidence_path.is_symlink() or not plan_path.is_file()
                        or not evidence_path.is_file() or plan_path.stat().st_size != len(plan_bytes)
                        or evidence_path.stat().st_size > 4 * 1024 * 1024 or plan_path.read_bytes() != plan_bytes):
                    raise ValueError("NEWS_CAPTURE_RECOVERY_REQUIRED")
                raw = evidence_path.read_bytes()
                existing = json.loads(raw, object_pairs_hook=_unique_pairs)
                if (existing.get("schema") != "storage-checkpoint-capture-evidence-v2"
                        or existing.get("checkpoint_id") != checkpoint or existing.get("fence_id") != plan["fence_id"]
                        or existing.get("instance_id") != plan["instance_id"] or existing.get("profile") != "news"
                        or existing.get("state") != "captured_unsigned" or existing.get("writer_roster") != expected_roster
                        or len(existing.get("captures", ())) != len(REQUIRED_COMPONENTS)
                        or len(existing.get("quiescence_checks", ())) != 2 * len(REQUIRED_COMPONENTS)
                        or {row["component_id"] for row in existing["captures"]} != REQUIRED_COMPONENTS):
                    raise ValueError("NEWS_CAPTURE_RECOVERY_REQUIRED")
                return ScheduledCapture(archive, hashlib.sha256(raw).hexdigest(), checkpoint)

            capacity = os.statvfs(archive_root)
            if (capacity.f_bavail * capacity.f_frsize < minimum_free_bytes
                    or capacity.f_favail < minimum_free_inodes):
                raise ValueError("NEWS_CAPTURE_ARCHIVE_RESERVE_LOW")
            for writer in expected_roster:
                [row] = json.loads(supervisor.docker("inspect", writer["container_id"]))
                if row["Id"] != writer["container_id"] or row["State"]["Running"] is not True:
                    raise ValueError("NEWS_CAPTURE_WRITER_NOT_RUNNING")
            probe = build_docker_exec_psql_quiescence_probe(targets=postgres_targets)
            archive.mkdir(mode=0o700)
            write_unsigned_evidence(plan_path, plan)
            deadline = time.monotonic() + capture_budget_seconds
            fence_released = False

            def quiescent():
                nonlocal fence_released
                check_stop()
                if time.monotonic() >= deadline:
                    raise ValueError("NEWS_CAPTURE_WRITER_WINDOW_DEADLINE")
                if not fence_released:
                    release_fence()
                    fence_released = True
                    verify_hold()
                return probe() is True and time.monotonic() < deadline

            captured = capture_from_plan(
                plan=plan, approved_plan_sha256=hashlib.sha256(plan_bytes).hexdigest(),
                supervisor=supervisor, read_boot_id=read_linux_boot_id, check_quiescence=quiescent,
            )
            verify_hold()
            for writer in expected_roster:
                [row] = json.loads(supervisor.docker("inspect", writer["container_id"]))
                if row["Id"] != writer["container_id"] or row["State"]["Running"] is not True:
                    raise ValueError("NEWS_CAPTURE_WRITER_RECOVERY_FAILED")
            if not fence_released:
                raise ValueError("NEWS_CAPTURE_FENCE_NOT_EXERCISED")
            digest = write_unsigned_evidence(evidence_path, captured)
            return ScheduledCapture(archive, digest, checkpoint)

    return capture_once
