"""Plan-driven, unsigned NEWS checkpoint capture through existing adapters.

This module coordinates capture callbacks only. It does not sign, verify a
restore, or authorize production use. Plans are declarative and cannot supply
shell commands or Python imports.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat

from checkpoint_capture_coordinator import capture_checkpoint_components
from checkpoint_postgres_artifact import postgres_capture_callback
from checkpoint_search_artifact import search_capture_callback
from news_checkpoint_capture import (
    FileVolumeTarget,
    RedisRdbTarget,
    build_capture_callbacks,
    file_volume_capture_callback,
)


PLAN_SCHEMA = "news-coordinated-capture-plan-v1"
REQUIRED_COMPONENTS = frozenset({
    "news-roles", "news-0", "control-roles", "control-0",
    "postiz-roles", "postiz-0", "postiz-1", "hourly-articles",
    "logs", "media", "state", "uploads", "redis", "elastic-repo",
})
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_DB_ID = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_DOCKER_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
_CONTAINER = re.compile(r"^[0-9a-f]{64}$")


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("NEWS_CHECKPOINT_PLAN_DUPLICATE_KEY")
        result[key] = value
    return result


def load_plan(path: Path) -> dict:
    """Read a bounded, non-symlink plan file without accepting duplicate keys."""
    if not isinstance(path, Path) or not path.is_absolute() or path.is_symlink():
        raise ValueError("NEWS_CHECKPOINT_PLAN_PATH_INVALID")
    try:
        info = path.stat(follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 1024 * 1024:
            raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
        raw = path.read_text(encoding="utf-8")
        plan = json.loads(raw, object_pairs_hook=_unique_pairs)
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID") from None
    validate_plan(plan)
    return plan


def validate_plan(plan: object) -> dict:
    """Validate complete roster and the fixed 14-component NEWS capture scope."""
    required = {"schema", "instance_id", "profile", "checkpoint_id", "fence_id",
                "maintenance_lock", "archive_directory", "projects", "components"}
    if not isinstance(plan, dict) or set(plan) != required or plan.get("schema") != PLAN_SCHEMA:
        raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
    for field in ("instance_id", "profile", "checkpoint_id", "fence_id"):
        if not isinstance(plan[field], str) or not _ID.fullmatch(plan[field]):
            raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
    for field in ("maintenance_lock", "archive_directory"):
        value = plan[field]
        if not isinstance(value, str) or not Path(value).is_absolute():
            raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
    projects = plan["projects"]
    if not isinstance(projects, list) or not projects:
        raise ValueError("NEWS_CHECKPOINT_WRITER_ROSTER_INCOMPLETE")
    seen_projects = set()
    seen_containers = set()
    for project in projects:
        if not isinstance(project, dict) or set(project) != {"project", "writers", "expected_services"}:
            raise ValueError("NEWS_CHECKPOINT_WRITER_ROSTER_INCOMPLETE")
        name, writers, expected = project["project"], project["writers"], project["expected_services"]
        if (not isinstance(name, str) or not _DOCKER_NAME.fullmatch(name) or name in seen_projects
                or not isinstance(writers, list) or not writers or not isinstance(expected, list)
                or not expected or any(not isinstance(service, str) or not _DOCKER_NAME.fullmatch(service)
                                       for service in expected)
                or len(expected) != len(set(expected))):
            raise ValueError("NEWS_CHECKPOINT_WRITER_ROSTER_INCOMPLETE")
        seen_projects.add(name)
        services = []
        for writer in writers:
            if (not isinstance(writer, dict) or set(writer) !=
                    {"service", "container_id", "image_id", "network_mode"}
                    or not isinstance(writer["service"], str) or not _DOCKER_NAME.fullmatch(writer["service"])
                    or not isinstance(writer["container_id"], str) or not _CONTAINER.fullmatch(writer["container_id"])
                    or not isinstance(writer["image_id"], str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", writer["image_id"])
                    or not isinstance(writer["network_mode"], str) or not _ID.fullmatch(writer["network_mode"])):
                raise ValueError("NEWS_CHECKPOINT_WRITER_ROSTER_INCOMPLETE")
            if writer["container_id"] in seen_containers:
                raise ValueError("NEWS_CHECKPOINT_WRITER_ROSTER_INCOMPLETE")
            seen_containers.add(writer["container_id"])
            services.append(writer["service"])
        if len(services) != len(set(services)) or set(services) != set(expected):
            raise ValueError("NEWS_CHECKPOINT_WRITER_ROSTER_INCOMPLETE")

    components = plan["components"]
    if not isinstance(components, list) or len(components) != len(REQUIRED_COMPONENTS):
        raise ValueError("NEWS_CHECKPOINT_COMPONENT_SET_INCOMPLETE")
    ids = []
    for item in components:
        if not isinstance(item, dict) or not isinstance(item.get("component_id"), str):
            raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
        ids.append(item["component_id"])
    if len(ids) != len(set(ids)) or set(ids) != REQUIRED_COMPONENTS:
        raise ValueError("NEWS_CHECKPOINT_COMPONENT_SET_INCOMPLETE")
    by_id = {row["component_id"]: row for row in components}
    for component_id, row in by_id.items():
        if component_id in {"news-roles", "control-roles", "postiz-roles"}:
            valid = set(row) == {"component_id", "kind", "container_id"} and row.get("kind") == "postgres_roles"
        elif component_id in {"news-0", "control-0", "postiz-0", "postiz-1"}:
            valid = (set(row) == {"component_id", "kind", "container_id", "database"}
                     and row.get("kind") == "postgres_database"
                     and isinstance(row.get("database"), str) and _DB_ID.fullmatch(row["database"]))
        elif component_id in {"hourly-articles", "logs", "media", "state", "uploads"}:
            valid = set(row) == {"component_id", "kind", "source"} and row.get("kind") == "file_volume"
        elif component_id == "redis":
            valid = (set(row) == {"component_id", "kind", "container_id", "image_id", "compose_project",
                                  "compose_service", "network_mode", "volume_name", "source_path"}
                     and row.get("kind") == "redis_rdb")
        else:
            valid = (set(row) == {"component_id", "kind", "container_id", "repository", "snapshot",
                                  "repository_source"}
                     and row.get("kind") == "search_repository")
        if not valid:
            raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
        if "container_id" in row and (not isinstance(row["container_id"], str)
                                      or not _CONTAINER.fullmatch(row["container_id"])):
            raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
        if component_id == "redis":
            if (not isinstance(row["image_id"], str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", row["image_id"])
                    or any(not isinstance(row[field], str) or not _DOCKER_NAME.fullmatch(row[field])
                           for field in ("compose_project", "compose_service"))
                    or not isinstance(row["volume_name"], str)
                    or not (_DOCKER_NAME.fullmatch(row["volume_name"]) or _CONTAINER.fullmatch(row["volume_name"]))
                    or not isinstance(row["network_mode"], str) or not _ID.fullmatch(row["network_mode"])):
                raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
        if component_id == "elastic-repo":
            if any(not isinstance(row[field], str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", row[field])
                   for field in ("repository", "snapshot")):
                raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
        for field in ("source", "source_path", "repository_source"):
            if field in row and (not isinstance(row[field], str) or not Path(row[field]).is_absolute()):
                raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
    return plan


def _target_path(value: object) -> Path:
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
    return Path(value)


def build_callbacks(plan: dict, *, run=None, environment: dict[str, str] | None = None) -> dict[str, object]:
    """Build allowlisted native callbacks from a validated declarative plan."""
    import subprocess

    run = subprocess.run if run is None else run
    validate_plan(plan)
    root = _target_path(plan["archive_directory"])
    checkpoint_id = plan["checkpoint_id"]
    specs = {row["component_id"]: row for row in plan["components"]}
    file_ids = ("hourly-articles", "logs", "media", "state", "uploads")
    file_targets = []
    for component_id in file_ids:
        row = specs[component_id]
        if set(row) != {"component_id", "kind", "source"} or row["kind"] != "file_volume":
            raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
        file_targets.append(FileVolumeTarget(component_id, _target_path(row["source"]), root))

    redis = specs["redis"]
    redis_fields = {"component_id", "kind", "container_id", "image_id", "compose_project",
                    "compose_service", "network_mode", "volume_name", "source_path"}
    if set(redis) != redis_fields or redis["kind"] != "redis_rdb":
        raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
    redis_target = RedisRdbTarget(
        component_id="redis", container_id=redis["container_id"], image_id=redis["image_id"],
        compose_project=redis["compose_project"], compose_service=redis["compose_service"],
        network_mode=redis["network_mode"], volume_name=redis["volume_name"],
        source_path=_target_path(redis["source_path"]), archive_directory=root,
    )
    callbacks = build_capture_callbacks(
        checkpoint_id=checkpoint_id, file_targets=tuple(file_targets), redis_target=redis_target,
        run=run, environment=environment,
    )
    for component_id in ("news-roles", "news-0", "control-roles", "control-0",
                         "postiz-roles", "postiz-0", "postiz-1"):
        row = specs[component_id]
        expected = {"component_id", "kind", "container_id"} if component_id.endswith("roles") else {
            "component_id", "kind", "container_id", "database"}
        if set(row) != expected or row["kind"] != ("postgres_roles" if component_id.endswith("roles") else "postgres_database"):
            raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
        if not isinstance(row["container_id"], str) or not _CONTAINER.fullmatch(row["container_id"]):
            raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
        database = None if component_id.endswith("roles") else row["database"]
        callbacks[component_id] = postgres_capture_callback(
            component_id=component_id, container_id=row["container_id"], archive=root,
            database=database, run=run, environment=environment,
        )

    search = specs["elastic-repo"]
    if set(search) != {"component_id", "kind", "container_id", "repository", "snapshot", "repository_source"} or search["kind"] != "search_repository":
        raise ValueError("NEWS_CHECKPOINT_PLAN_INVALID")
    repository_path = _target_path(search["repository_source"])
    archive_repository = file_volume_capture_callback(
        FileVolumeTarget("elastic-repo", repository_path, root), checkpoint_id,
    )
    callbacks["elastic-repo"] = search_capture_callback(
        container_id=search["container_id"], repository=search["repository"],
        snapshot=search["snapshot"], repository_source=repository_path,
        archive_repository=archive_repository, run=run, environment=environment,
    )
    if set(callbacks) != REQUIRED_COMPONENTS:
        raise ValueError("NEWS_CHECKPOINT_COMPONENT_SET_INCOMPLETE")
    return callbacks


def capture_from_plan(*, plan: dict, approved_plan_sha256: str, supervisor, read_boot_id, check_quiescence) -> dict:
    """Verify the complete independently pinned plan before touching runtime."""
    if not isinstance(approved_plan_sha256, str) or not _CONTAINER.fullmatch(approved_plan_sha256):
        raise ValueError("NEWS_CHECKPOINT_APPROVED_PLAN_PIN_REQUIRED")
    raw = _json_bytes(plan)
    if hashlib.sha256(raw).hexdigest() != approved_plan_sha256:
        raise ValueError("NEWS_CHECKPOINT_APPROVED_PLAN_PIN_MISMATCH")
    plan = json.loads(raw)
    validate_plan(plan)
    if not callable(check_quiescence):
        raise ValueError("NEWS_CHECKPOINT_QUIESCENCE_REQUIRED")
    assert_projects = getattr(supervisor, "assert_projects", None)
    if not callable(assert_projects):
        raise ValueError("NEWS_CHECKPOINT_SUPERVISOR_NOT_PINNED")
    assert_projects(plan["projects"])
    callbacks = build_callbacks(plan)
    projects = [{**project, "expected_services": set(project["expected_services"])}
                for project in plan["projects"]]
    return capture_checkpoint_components(
        maintenance_lock=Path(plan["maintenance_lock"]), supervisor=supervisor,
        projects=projects, read_boot_id=read_boot_id,
        instance_id=plan["instance_id"], profile=plan["profile"],
        checkpoint_id=plan["checkpoint_id"], fence_id=plan["fence_id"],
        approved_components=set(REQUIRED_COMPONENTS), capture_callbacks=callbacks,
        check_quiescence=check_quiescence,
    )


def write_unsigned_evidence(path: Path, evidence: dict) -> str:
    """Create a no-overwrite unsigned evidence file and return its SHA-256."""
    if not isinstance(path, Path) or not path.is_absolute() or path.is_symlink():
        raise ValueError("NEWS_CHECKPOINT_EVIDENCE_PATH_INVALID")
    try:
        parent = path.parent.stat(follow_symlinks=False)
    except OSError:
        raise ValueError("NEWS_CHECKPOINT_EVIDENCE_DIRECTORY_INVALID") from None
    if (not stat.S_ISDIR(parent.st_mode) or path.parent.resolve(strict=True) != path.parent
            or (os.name == "posix" and parent.st_mode & 0o077)):
        raise ValueError("NEWS_CHECKPOINT_EVIDENCE_DIRECTORY_INVALID")
    raw = _json_bytes(evidence)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == "posix":
            parent_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(parent_fd)
            finally:
                os.close(parent_fd)
    except BaseException:
        # Preserve any created path as an incomplete marker; never overwrite/retry.
        raise
    return hashlib.sha256(raw).hexdigest()


def capture_to_path(*, plan_path: Path, evidence_path: Path, approved_plan_sha256: str, supervisor, read_boot_id,
                    check_quiescence) -> tuple[dict, str]:
    """Operator entry point: load the immutable plan, capture, persist unsigned receipt."""
    plan = load_plan(plan_path)
    if (not isinstance(evidence_path, Path) or not evidence_path.is_absolute()
            or evidence_path.is_symlink() or evidence_path.exists()):
        raise ValueError("NEWS_CHECKPOINT_EVIDENCE_PATH_INVALID")
    evidence = capture_from_plan(
        plan=plan, approved_plan_sha256=approved_plan_sha256,
        supervisor=supervisor, read_boot_id=read_boot_id,
        check_quiescence=check_quiescence,
    )
    return evidence, write_unsigned_evidence(evidence_path, evidence)
