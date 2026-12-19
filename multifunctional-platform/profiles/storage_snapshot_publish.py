"""Collect and atomically publish one verified Linux D11 storage observation."""

from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile
import time

import psycopg
from cryptography.hazmat.primitives import serialization

from storage_admission import (
    _OpenedAdmissionDirectory,
    SNAPSHOT_READY_FILE,
    SNAPSHOT_READY_SCHEMA,
    _input_directory,
    _open_private_input_directory,
    _private_input_directory_identity,
    _parse_read_only_json_bytes,
    _validate_admission_child_mount,
    _read_only_json,
)
from storage_component_metrics import collect_component_metrics
from storage_governance import _volume_hard_floors
from storage_governance_runtime import _time, validate_runtime_policy
from storage_postgres_metrics import _require_observer_session, collect_postgres_metrics, connect_postgres_observer
from storage_snapshot_producer import _verify, canonical_json, produce_storage_snapshot
from storage_volume_metrics import collect_volume_metrics, resolve_pinned_ext4_layout


_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")
_CONFIG_FIELDS = {"schema", "observer_id", "observer_version", "postgres", "components",
                  "max_entries", "budget_seconds", "policy_key_id", "support_key_id", "observer_key_id"}
_CONFIG_FIELDS_V2 = _CONFIG_FIELDS | {"host_docker_receipt", "volume_aliases"}
_HOST_DOCKER_BLOCK_FIELDS = {"schema", "helper_config", "helper_config_sha256"}
_HOST_DOCKER_COMPONENTS_V2 = {
    "postgres_database", "postgres_wal", "temporal", "temporary",
}
_VOLUME_ALIAS_FIELDS = {"volume_id", "filesystem_uuid", "policy_mount_path", "observer"}
_VOLUME_ALIAS_OBSERVER_FIELDS = {"mount_path", "mount_root", "device", "consumers"}
_VOLUME_COUNTERS = ("total_bytes", "free_bytes", "total_inodes", "free_inodes")
_VOLUME_SAMPLE_FIELDS = {"volume_id", "mount_path", "mounted", "consumers", *_VOLUME_COUNTERS}
_EXT4_UUID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")
_PG_FIELDS = {"cluster_id", "system_identifier", "role", "databases", "host", "port", "passfile"}
_PUBLISH_ERRORS = (OSError, ValueError, TypeError, KeyError, RuntimeError, psycopg.Error)
_TEMPORARY_PUBLISH_ERRORS = {
    "STORAGE_COMPONENT_SCAN_LIMIT", "STORAGE_PUBLISH_BUSY", "STORAGE_PUBLISH_GENERATION_CHANGED",
}


def _read_bytes(path: Path, maximum: int, *, private: bool = False) -> bytes:
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(descriptor, "rb") as stream:
        metadata = os.fstat(stream.fileno())
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_size > maximum
                or private and (stat.S_IMODE(metadata.st_mode) & 0o077
                                or metadata.st_uid not in {0, os.geteuid()})):
            raise ValueError("STORAGE_PUBLISH_INPUT_INVALID")
        payload = stream.read(maximum + 1)
    if len(payload) > maximum:
        raise ValueError("STORAGE_PUBLISH_INPUT_INVALID")
    return payload


def _read_bytes_at(directory: _OpenedAdmissionDirectory, filename: str, maximum: int,
                   *, private: bool = False) -> bytes:
    if Path(filename).name != filename or filename in {"", ".", ".."}:
        raise ValueError("STORAGE_PUBLISH_INPUT_INVALID")
    try:
        before = os.stat(filename, dir_fd=directory.descriptor, follow_symlinks=False)
    except OSError:
        raise ValueError("STORAGE_PUBLISH_INPUT_INVALID") from None
    if not stat.S_ISREG(before.st_mode) or before.st_size > maximum:
        raise ValueError("STORAGE_PUBLISH_INPUT_INVALID")
    flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        descriptor = os.open(filename, flags, dir_fd=directory.descriptor)
    except OSError:
        raise ValueError("STORAGE_PUBLISH_INPUT_INVALID") from None
    try:
        metadata = os.fstat(descriptor)
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_size > maximum
                or (metadata.st_dev, metadata.st_ino) != (before.st_dev, before.st_ino)
                or private and (stat.S_IMODE(metadata.st_mode) & 0o077
                                or metadata.st_uid not in {0, os.geteuid()})):
            raise ValueError("STORAGE_PUBLISH_INPUT_INVALID")
        _validate_admission_child_mount(descriptor, directory)
        payload = bytearray()
        while len(payload) <= maximum:
            part = os.read(descriptor, min(65536, maximum + 1 - len(payload)))
            if not part:
                break
            payload.extend(part)
        if len(payload) > maximum:
            raise ValueError("STORAGE_PUBLISH_INPUT_INVALID")
    finally:
        os.close(descriptor)
    try:
        after = os.stat(filename, dir_fd=directory.descriptor, follow_symlinks=False)
    except OSError:
        raise ValueError("STORAGE_PUBLISH_INPUT_INVALID") from None
    if (after.st_dev, after.st_ino) != (metadata.st_dev, metadata.st_ino):
        raise ValueError("STORAGE_PUBLISH_INPUT_INVALID")
    return bytes(payload)


def _read_only_json_at(directory: _OpenedAdmissionDirectory, filename: str) -> tuple[object, str]:
    return _parse_read_only_json_bytes(_read_bytes_at(directory, filename, 2 * 1024 * 1024))


def _directory_file_exists(directory_fd: int, filename: str) -> bool:
    try:
        os.stat(filename, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


def _postgres_connector(target: dict, key_root: Path):
    if (not isinstance(target, dict) or set(target) != _PG_FIELDS
            or not isinstance(target["cluster_id"], str)
            or not isinstance(target["passfile"], str) or not _NAME.fullmatch(target["passfile"])):
        raise ValueError("STORAGE_PUBLISH_CONFIG_INVALID")
    passfile = key_root / target["passfile"]
    _read_bytes(passfile, 8192, private=True)
    return partial(connect_postgres_observer, host=target["host"], port=target["port"],
                   role=target["role"], passfile=str(passfile))


def _verify_temporal_database_oid(target: dict, connect) -> None:
    if (target.get("cluster_id") != "postiz"
            or target.get("host") != "news-ru-vm113-postiz-postiz-db-1"
            or target.get("port") != 5432
            or target.get("role") != "storage_observer_postiz"
            or target.get("passfile") != "storage-postiz.pgpass"
            or "temporal" not in target.get("databases", [])):
        raise ValueError("STORAGE_PUBLISH_TEMPORAL_DATABASE_TARGET_MISSING")
    with connect("temporal") as connection, connection.cursor() as cursor:
        _require_observer_session(
            cursor, role=target["role"], database="temporal",
            system_identifier=target["system_identifier"],
        )
        cursor.execute(
            "SELECT oid FROM pg_catalog.pg_database "
            "WHERE datname = pg_catalog.current_database()"
        )
        if cursor.fetchone() != (17775,):
            raise ValueError("STORAGE_PUBLISH_TEMPORAL_DATABASE_OID_MISMATCH")


def _collect_policy_bound_volumes(config: dict, *, host_docker_enabled: bool) -> list[dict]:
    layout = config["components"]
    if not host_docker_enabled:
        return collect_volume_metrics({"schema": "storage-volume-layout-v1", "volumes": layout["volumes"]})
    aliases = config["volume_aliases"]
    if (not isinstance(aliases, list) or not isinstance(layout["volumes"], list)
            or len(aliases) != len(layout["volumes"])):
        raise ValueError("STORAGE_PUBLISH_VOLUME_ALIASES_INVALID")
    by_id = {}
    policy_paths = {}
    for alias in aliases:
        if (not isinstance(alias, dict) or set(alias) != _VOLUME_ALIAS_FIELDS
                or not isinstance(alias["volume_id"], str) or not _NAME.fullmatch(alias["volume_id"])
                or not isinstance(alias["filesystem_uuid"], str) or not _EXT4_UUID.fullmatch(alias["filesystem_uuid"])
                or not isinstance(alias["policy_mount_path"], str)
                or not alias["policy_mount_path"].startswith("/")
                or ".." in alias["policy_mount_path"].split("/")
                or not isinstance(alias["observer"], dict)
                or set(alias["observer"]) != _VOLUME_ALIAS_OBSERVER_FIELDS
                or alias["volume_id"] in by_id or alias["policy_mount_path"] in policy_paths.values()):
            raise ValueError("STORAGE_PUBLISH_VOLUME_ALIASES_INVALID")
        by_id[alias["volume_id"]] = alias
        policy_paths[alias["volume_id"]] = alias["policy_mount_path"]
    target_by_id = {row.get("volume_id"): row for row in layout["volumes"] if isinstance(row, dict)}
    if len(target_by_id) != len(layout["volumes"]) or set(target_by_id) != set(by_id):
        raise ValueError("STORAGE_PUBLISH_VOLUME_ALIASES_INVALID")
    pinned = {"schema": "storage-volume-ext4-uuid-layout-v1", "volumes": []}
    for volume_id, alias in by_id.items():
        observer = alias["observer"]
        target = target_by_id[volume_id]
        if (set(target) != _VOLUME_ALIAS_OBSERVER_FIELDS | {"volume_id"}
                or target != {"volume_id": volume_id, **observer}):
            raise ValueError("STORAGE_PUBLISH_VOLUME_ALIAS_MISMATCH")
        pinned["volumes"].append({
            "volume_id": volume_id, "mount_path": observer["mount_path"],
            "mount_root": observer["mount_root"], "uuid": alias["filesystem_uuid"],
            "consumers": observer["consumers"],
        })
    resolved = resolve_pinned_ext4_layout(pinned)
    resolved_by_id = {row["volume_id"]: row for row in resolved["volumes"]}
    if set(resolved_by_id) != set(by_id) or any(
            resolved_by_id[volume_id] != {"volume_id": volume_id, **alias["observer"]}
            for volume_id, alias in by_id.items()):
        raise ValueError("STORAGE_PUBLISH_VOLUME_ALIAS_MISMATCH")
    rows = collect_volume_metrics(resolved)
    if {row["volume_id"] for row in rows} != set(by_id):
        raise ValueError("STORAGE_PUBLISH_VOLUME_ALIAS_INCOMPLETE")
    mapped = []
    for row in rows:
        alias = by_id[row["volume_id"]]
        observer = alias["observer"]
        if row["mount_path"] != observer["mount_path"] or row["consumers"] != observer["consumers"]:
            raise ValueError("STORAGE_PUBLISH_VOLUME_ALIAS_MISMATCH")
        mapped.append({**row, "mount_path": alias["policy_mount_path"]})
    return mapped


def _collect(config: dict, key_root: Path, *, host_docker_enabled: bool = False,
             checked_volumes: list[dict] | None = None) -> dict:
    layout = config["components"]
    if not isinstance(layout, dict) or "volumes" not in layout:
        raise ValueError("STORAGE_PUBLISH_CONFIG_INVALID")
    volumes = (checked_volumes if checked_volumes is not None
               else _collect_policy_bound_volumes(config, host_docker_enabled=host_docker_enabled))
    component_args = {"max_entries": config["max_entries"], "budget_seconds": config["budget_seconds"]}
    if host_docker_enabled:
        component_args["policy_mount_paths"] = {row["volume_id"]: row["mount_path"] for row in volumes}
    components = collect_component_metrics(layout, **component_args)
    if host_docker_enabled:
        host_config = config["host_docker_receipt"]["helper_config"]
        if host_config.get("schema") in {"storage-host-docker-config-v2", "storage-host-docker-config-v3"}:
            replaced = {"docker"} | _HOST_DOCKER_COMPONENTS_V2
            if any(row["component_id"] in replaced for row in components):
                raise ValueError("STORAGE_PUBLISH_HOST_COMPONENT_LOCAL_SOURCE_PRESENT")
        else:
            docker_rows = [row for row in components if row["component_id"] == "docker"]
            if len(docker_rows) != 1 or docker_rows[0]["state"] != "unavailable":
                raise ValueError("STORAGE_PUBLISH_DOCKER_LOCAL_SOURCE_PRESENT")
            replaced = {"docker"}
            components = [row for row in components if row["component_id"] not in replaced]
    postgres = []
    seen = set()
    targets = config["postgres"]
    if not isinstance(targets, list) or not 1 <= len(targets) <= 64:
        raise ValueError("STORAGE_PUBLISH_CONFIG_INVALID")
    temporal_oid_verified = False
    for target in targets:
        connect = _postgres_connector(target, key_root)
        if target["cluster_id"] in seen:
            raise ValueError("STORAGE_PUBLISH_CONFIG_INVALID")
        seen.add(target["cluster_id"])
        postgres.extend(collect_postgres_metrics(
            cluster_id=target["cluster_id"], system_identifier=target["system_identifier"],
            role=target["role"], databases=target["databases"], connect=connect,
        ))
        host_config = (config.get("host_docker_receipt", {}).get("helper_config", {})
                       if host_docker_enabled else {})
        if host_config.get("schema") in {"storage-host-docker-config-v2", "storage-host-docker-config-v3"} and target["cluster_id"] == "postiz":
            _verify_temporal_database_oid(target, connect)
            temporal_oid_verified = True
    if (host_docker_enabled
            and config["host_docker_receipt"]["helper_config"].get("schema") in {"storage-host-docker-config-v2", "storage-host-docker-config-v3"}
            and not temporal_oid_verified):
        raise ValueError("STORAGE_PUBLISH_TEMPORAL_DATABASE_TARGET_MISSING")
    return {"volumes": volumes, "components": components, "postgres": postgres}


def _sync_directory(directory: Path) -> None:
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _sync_directory_fd(descriptor: int) -> None:
    os.fsync(descriptor)


def _validate_publication_lock(metadata: os.stat_result, *, owner_uid: int,
                               expected_identity: tuple[int, int] | None = None) -> None:
    """Require the publisher lock inode to match the consumer's private-lock contract."""
    if (not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != owner_uid
            or stat.S_IMODE(metadata.st_mode) != (stat.S_IRUSR | stat.S_IWUSR)
            or (expected_identity is not None
                and (metadata.st_dev, metadata.st_ino) != expected_identity)):
        raise ValueError("STORAGE_PUBLISH_LOCK_INVALID")


def _replace_document(directory: Path, filename: str, payload: bytes, *,
                      directory_fd: int | None = None,
                      mount_directory: _OpenedAdmissionDirectory | None = None) -> None:
    if directory_fd is not None and mount_directory is not None:
        import secrets

        if Path(filename).name != filename or filename in {"", ".", ".."}:
            raise ValueError("STORAGE_PUBLISH_OUTPUT_INVALID")
        temporary_name = f".snapshot-{secrets.token_hex(12)}"
        descriptor = os.open(temporary_name,
                             os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW,
                             0o600, dir_fd=directory_fd)
        try:
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode):
                raise ValueError("STORAGE_PUBLISH_OUTPUT_INVALID")
            _validate_admission_child_mount(descriptor, mount_directory)
            remaining = memoryview(payload)
            while remaining:
                written = os.write(descriptor, remaining)
                if written <= 0:
                    raise OSError("STORAGE_PUBLISH_OUTPUT_WRITE_FAILED")
                remaining = remaining[written:]
            os.fsync(descriptor)
            os.close(descriptor)
            descriptor = -1
            os.replace(temporary_name, filename, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
            _sync_directory_fd(directory_fd)
        finally:
            if descriptor >= 0:
                os.close(descriptor)
            try:
                os.unlink(temporary_name, dir_fd=directory_fd)
            except FileNotFoundError:
                pass
        return
    path = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".snapshot-", delete=False) as stream:
            path = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(path, directory / filename)
        _sync_directory(directory)
    finally:
        if path is not None:
            path.unlink(missing_ok=True)


@contextmanager
def _publication_lock(inputs: Path, env=None):
    import fcntl

    env = os.environ if env is None else env
    try:
        opened_directory = _open_private_input_directory(inputs, env)
    except (OSError, RuntimeError, TypeError, ValueError):
        raise ValueError("STORAGE_PUBLISH_INPUT_DIR_INVALID") from None
    flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    lock_name = ".snapshot.lock"
    descriptor = None
    locked = False
    try:
        try:
            descriptor = os.open(lock_name, flags | os.O_EXCL, 0o600, dir_fd=opened_directory.descriptor)
        except FileExistsError:
            try:
                named_before = os.stat(lock_name, dir_fd=opened_directory.descriptor, follow_symlinks=False)
            except OSError:
                raise ValueError("STORAGE_PUBLISH_LOCK_INVALID") from None
            owner_uid = os.geteuid()
            _validate_publication_lock(named_before, owner_uid=owner_uid)
            try:
                descriptor = os.open(lock_name, flags, dir_fd=opened_directory.descriptor)
            except OSError:
                raise ValueError("STORAGE_PUBLISH_LOCK_INVALID") from None
        except OSError:
            raise ValueError("STORAGE_PUBLISH_LOCK_INVALID") from None
        else:
            named_before = os.fstat(descriptor)
        owner_uid = os.geteuid()
        _validate_publication_lock(named_before, owner_uid=owner_uid)
        opened = os.fstat(descriptor)
        _validate_publication_lock(
            opened, owner_uid=owner_uid, expected_identity=(named_before.st_dev, named_before.st_ino),
        )
        _validate_admission_child_mount(descriptor, opened_directory)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("STORAGE_PUBLISH_BUSY") from None
        locked = True
        try:
            current_directory_identity = _private_input_directory_identity(inputs, env)
        except (OSError, RuntimeError, TypeError, ValueError):
            raise ValueError("STORAGE_PUBLISH_INPUT_DIR_INVALID") from None
        if current_directory_identity != opened_directory.identity:
            raise ValueError("STORAGE_PUBLISH_INPUT_DIR_CHANGED")
        try:
            named_after = os.stat(lock_name, dir_fd=opened_directory.descriptor, follow_symlinks=False)
        except OSError:
            raise ValueError("STORAGE_PUBLISH_LOCK_INVALID") from None
        _validate_publication_lock(
            named_after, owner_uid=owner_uid, expected_identity=(opened.st_dev, opened.st_ino),
        )
        _validate_admission_child_mount(descriptor, opened_directory)
        yield opened_directory
    finally:
        try:
            if descriptor is not None:
                try:
                    if locked:
                        fcntl.flock(descriptor, fcntl.LOCK_UN)
                finally:
                    os.close(descriptor)
        finally:
            os.close(opened_directory.descriptor)


@contextmanager
def _wait_for_publication_lock(inputs: Path):
    # Admissions hold a shared lock while committing their durable receipt.
    # Retry only explicit lock contention before any protected work starts.
    with ExitStack() as stack:
        for attempt in range(5):
            try:
                directory = stack.enter_context(_publication_lock(inputs))
                break
            except ValueError as exc:
                if str(exc) != "STORAGE_PUBLISH_BUSY" or attempt == 4:
                    raise
                time.sleep(0.25)
        yield directory


def _generation_token(ready: bytes | None) -> str:
    return "absent" if ready is None else hashlib.sha256(ready).hexdigest()


def _validate_generation_token(expected_ready: str | None) -> None:
    if expected_ready is not None and (
        not isinstance(expected_ready, str) or not re.fullmatch(r"absent|[0-9a-f]{64}", expected_ready)
    ):
        raise ValueError("STORAGE_PUBLISH_GENERATION_INVALID")


def _suspend_publication(inputs: Path, *, expected_ready: str | None = None) -> None:
    _validate_generation_token(expected_ready)
    with _wait_for_publication_lock(inputs) as opened_directory:
        if expected_ready is not None and _generation_token(
            _ready_generation(inputs, opened_directory)
        ) != expected_ready:
            raise ValueError("STORAGE_PUBLISH_GENERATION_CHANGED")
        # Keep a non-ready generation marker instead of unlinking. A publisher
        # collecting outside the lock must detect even a suspend that happened
        # while readiness was already absent (the absent -> absent ABA case).
        payload = canonical_json({
            "schema": "storage-snapshot-suspended-v1",
            "generation": secrets.token_hex(16),
        })
        _replace_document(
            inputs, SNAPSHOT_READY_FILE, payload,
            directory_fd=None if opened_directory is None else opened_directory.descriptor,
            mount_directory=opened_directory,
        )


def _ready_generation(inputs: Path, opened_directory) -> bytes | None:
    if opened_directory is None:
        path = inputs / SNAPSHOT_READY_FILE
        return _read_bytes(path, 4096) if os.path.lexists(path) else None
    if not _directory_file_exists(opened_directory.descriptor, SNAPSHOT_READY_FILE):
        return None
    return _read_bytes_at(opened_directory, SNAPSHOT_READY_FILE, 4096)


@contextmanager
def _guard_publication(inputs: Path, *, expected_ready: str | None = None):
    """Revoke only the generation observed before this operation began."""
    _validate_generation_token(expected_ready)
    original_token = None
    try:
        with _wait_for_publication_lock(inputs) as opened_directory:
            generation = _ready_generation(inputs, opened_directory)
            original_token = _generation_token(generation)
            if expected_ready is not None and original_token != expected_ready:
                raise ValueError("STORAGE_PUBLISH_GENERATION_CHANGED")
            policy_bytes = (_read_bytes(inputs / "policy.json", 2 * 1024 * 1024) if opened_directory is None
                            else _read_bytes_at(opened_directory, "policy.json", 2 * 1024 * 1024))
        yield generation, policy_bytes
    except _PUBLISH_ERRORS as failure:
        temporary = isinstance(failure, ValueError) and str(failure) in _TEMPORARY_PUBLISH_ERRORS
        if original_token is not None and not temporary:
            try:
                _suspend_publication(inputs, expected_ready=original_token)
            except _PUBLISH_ERRORS as suspend_error:
                if (not isinstance(suspend_error, ValueError)
                        or str(suspend_error) != "STORAGE_PUBLISH_GENERATION_CHANGED"):
                    raise ValueError("STORAGE_PUBLISH_INVALIDATION_FAILED") from suspend_error
        raise


def _collector_config(evidence: Path) -> tuple[dict, str, dict | None]:
    config, config_sha = _read_only_json(evidence, "collector.json")
    if not isinstance(config, dict):
        raise ValueError("STORAGE_PUBLISH_CONFIG_INVALID")
    host_docker_config = None
    if config.get("schema") == "storage-collector-config-v1":
        if set(config) != _CONFIG_FIELDS:
            raise ValueError("STORAGE_PUBLISH_CONFIG_INVALID")
    elif config.get("schema") == "storage-collector-config-v2":
        if set(config) != _CONFIG_FIELDS_V2:
            raise ValueError("STORAGE_PUBLISH_CONFIG_INVALID")
        host_block = config["host_docker_receipt"]
        if (not isinstance(host_block, dict) or set(host_block) != _HOST_DOCKER_BLOCK_FIELDS
                or host_block["schema"] != "storage-host-docker-observer-config-v1"
                or not isinstance(host_block["helper_config"], dict)
                or host_block["helper_config"].get("schema") not in {
                    "storage-host-docker-config-v1", "storage-host-docker-config-v2", "storage-host-docker-config-v3"}
                or not isinstance(host_block["helper_config_sha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", host_block["helper_config_sha256"])
                or hashlib.sha256(canonical_json(host_block["helper_config"])).hexdigest()
                != host_block["helper_config_sha256"]):
            raise ValueError("STORAGE_PUBLISH_DOCKER_CONFIG_INVALID")
        host_docker_config = host_block
    else:
        raise ValueError("STORAGE_PUBLISH_CONFIG_INVALID")
    return config, config_sha, host_docker_config


def _check_volume_preflight(policy: dict, config: dict, *, host_docker_enabled: bool) -> list[dict]:
    volumes = _collect_policy_bound_volumes(config, host_docker_enabled=host_docker_enabled)
    if not isinstance(volumes, list) or any(
        not isinstance(row, dict) or set(row) != _VOLUME_SAMPLE_FIELDS
        or not isinstance(row["volume_id"], str)
        or not isinstance(row["consumers"], list)
        or any(not isinstance(consumer, str) for consumer in row["consumers"])
        or any(type(row[name]) is not int or row[name] < 0 for name in _VOLUME_COUNTERS)
        or row["free_bytes"] > row["total_bytes"] or row["free_inodes"] > row["total_inodes"]
        for row in volumes
    ):
        raise ValueError("STORAGE_PUBLISH_VOLUME_SAMPLE_INVALID")
    observed = {row["volume_id"]: row for row in volumes}
    expected = {row["volume_id"]: row for row in policy["volumes"]}
    if len(observed) != len(volumes) or set(observed) != set(expected):
        raise ValueError("STORAGE_PUBLISH_VOLUME_SCOPE_MISMATCH")
    for volume_id, declared in expected.items():
        row = observed[volume_id]
        if (row["mounted"] is not True or row["mount_path"] != declared["mount_path"]
                or set(row["consumers"]) != set(declared["consumers"])):
            raise ValueError("STORAGE_PUBLISH_VOLUME_SCOPE_MISMATCH")
        byte_floor, inode_floor = _volume_hard_floors(declared)
        if row["free_bytes"] <= byte_floor or row["free_inodes"] <= inode_floor:
            raise ValueError("STORAGE_PUBLISH_HARD_CAPACITY_FLOOR")
    return volumes


def _preflight_volumes(*, inputs: Path, evidence: Path, keys: Path,
                       policy_pin: str, image_digest: str, expected_ready: str | None = None) -> None:
    with _guard_publication(inputs, expected_ready=expected_ready) as (_, policy_bytes):
        policy, actual_pin = _parse_read_only_json_bytes(policy_bytes)
        if actual_pin != policy_pin:
            raise ValueError("STORAGE_PRODUCER_POLICY_PIN_MISMATCH")
        config, config_sha, host_docker_config = _collector_config(evidence)
        policy_key = serialization.load_pem_public_key(_read_bytes(keys / "policy.pub.pem", 4096))
        _verify(policy, policy_key, config["policy_key_id"], "STORAGE_PRODUCER_POLICY_SIGNATURE_INVALID")
        policy = validate_runtime_policy(policy)
        expected = policy["measurement_evidence"]
        if (config_sha != expected["observer_config_sha256"]
                or image_digest != expected["observer_image_digest"]
                or config["observer_id"] != expected["observer_id"]
                or config["observer_version"] != expected["observer_version"]):
            raise ValueError("STORAGE_RUNTIME_COLLECTOR_MISMATCH")
        _check_volume_preflight(policy, config, host_docker_enabled=host_docker_config is not None)


def publish_snapshot(*, inputs: Path, evidence: Path, keys: Path, policy_pin: str, image_digest: str,
                     boundary_pin: str, support_pin: str, expected_ready: str | None = None) -> str:
    with _guard_publication(inputs, expected_ready=expected_ready) as (generation, policy_bytes):
        return _publish_snapshot_for_generation(
            inputs=inputs, evidence=evidence, keys=keys, policy_pin=policy_pin, image_digest=image_digest,
            boundary_pin=boundary_pin, support_pin=support_pin, generation=generation, policy_bytes=policy_bytes,
        )


def _publish_snapshot_for_generation(*, inputs: Path, evidence: Path, keys: Path, policy_pin: str, image_digest: str,
                                     boundary_pin: str, support_pin: str, generation: bytes | None,
                                     policy_bytes: bytes) -> str:
    config, config_sha, host_docker_config = _collector_config(evidence)
    support, support_sha = _read_only_json(evidence, "support.json")
    if support_sha != support_pin:
        raise ValueError("STORAGE_PUBLISH_SUPPORT_PIN_MISMATCH")
    observer_key = serialization.load_pem_private_key(_read_bytes(keys / "observer.pem", 4096, private=True), None)

    def collect_verified_metrics():
        # The producer invokes this callback only after verifying these policy
        # bytes, the support receipt and the collector identity.
        policy, _ = _parse_read_only_json_bytes(policy_bytes)
        host_enabled = host_docker_config is not None
        volumes = _check_volume_preflight(policy, config, host_docker_enabled=host_enabled)
        measured = _collect(config, keys, host_docker_enabled=host_enabled, checked_volumes=volumes)
        if not isinstance(measured, dict) or set(measured) != {"volumes", "components", "postgres"}:
            raise ValueError("STORAGE_PRODUCER_METRICS_INVALID")
        # A long component or database scan cannot carry a previous volume
        # sample into the new signature. Recheck all pinned mounts and floors.
        measured["volumes"] = _check_volume_preflight(policy, config, host_docker_enabled=host_enabled)
        return measured

    snapshot = produce_storage_snapshot(
        policy_bytes=policy_bytes, policy_pin=policy_pin, boundary_pin=boundary_pin, support=support,
        policy_key=serialization.load_pem_public_key(_read_bytes(keys / "policy.pub.pem", 4096)),
        policy_key_id=config["policy_key_id"],
        support_key=serialization.load_pem_public_key(_read_bytes(keys / "support.pub.pem", 4096)),
        support_key_id=config["support_key_id"], observer_key=observer_key, observer_key_id=config["observer_key_id"],
        collector={"observer_id": config["observer_id"], "observer_version": config["observer_version"],
                   "image_digest": image_digest, "config_sha256": config_sha},
        host_docker_config=host_docker_config,
        collect=collect_verified_metrics,
    )
    # Hold the exclusive lock only for the final trust check and two ordered renames.
    with _wait_for_publication_lock(inputs) as opened_directory:
        if _ready_generation(inputs, opened_directory) != generation:
            raise ValueError("STORAGE_PUBLISH_GENERATION_CHANGED")
        try:
            previous, _ = (_read_only_json(inputs, "snapshot.json") if opened_directory is None
                           else _read_only_json_at(opened_directory, "snapshot.json"))
        except ValueError:
            exists = (os.path.lexists(inputs / "snapshot.json") if opened_directory is None else
                      _directory_file_exists(opened_directory.descriptor, "snapshot.json"))
            if exists:
                raise ValueError("STORAGE_PUBLISH_PREVIOUS_INVALID") from None
        else:
            _verify(previous, observer_key.public_key(), config["observer_key_id"], "STORAGE_PUBLISH_PREVIOUS_INVALID")
            if any(previous.get(key) != snapshot[key] for key in ("instance_id", "profile", "policy_id")):
                raise ValueError("STORAGE_PUBLISH_PREVIOUS_SCOPE_MISMATCH")
            if (_time(previous.get("observed_at"), "STORAGE_PUBLISH_PREVIOUS_INVALID")
                    > _time(snapshot["observed_at"], "STORAGE_PUBLISH_PREVIOUS_INVALID")
                    or previous["policy_revision"] > snapshot["policy_revision"]):
                raise ValueError("STORAGE_PUBLISH_OLDER_SNAPSHOT")
        current_policy = (_read_bytes(inputs / "policy.json", 2 * 1024 * 1024) if opened_directory is None
                          else _read_bytes_at(opened_directory, "policy.json", 2 * 1024 * 1024))
        if hashlib.sha256(current_policy).hexdigest() != policy_pin:
            raise ValueError("STORAGE_PUBLISH_POLICY_CHANGED")
        payload = canonical_json(snapshot)
        _replace_document(inputs, "snapshot.json", payload,
                          directory_fd=None if opened_directory is None else opened_directory.descriptor,
                          mount_directory=opened_directory)
        _replace_document(inputs, SNAPSHOT_READY_FILE, canonical_json({
            "schema": SNAPSHOT_READY_SCHEMA, "snapshot_sha256": hashlib.sha256(payload).hexdigest(),
        }), directory_fd=None if opened_directory is None else opened_directory.descriptor,
            mount_directory=opened_directory)
        return snapshot["snapshot_id"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True)
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--suspend", action="store_true")
    operation.add_argument("--preflight-volumes", action="store_true")
    parser.add_argument("--expected-ready")
    parser.add_argument("--evidence")
    parser.add_argument("--keys")
    parser.add_argument("--policy-pin")
    parser.add_argument("--image-digest")
    parser.add_argument("--boundary-pin")
    parser.add_argument("--support-pin")
    args = parser.parse_args(argv)
    if not sys.platform.startswith("linux"):
        print("STORAGE_PUBLISH_LINUX_REQUIRED", file=sys.stderr)
        return 2
    try:
        supplied = (args.evidence, args.keys, args.policy_pin, args.image_digest)
        publication = (args.boundary_pin, args.support_pin)
        if args.suspend:
            if any(supplied + publication):
                raise ValueError("STORAGE_PUBLISH_SUSPEND_SCOPE_INVALID")
            inputs = _input_directory({"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": args.inputs})
            _suspend_publication(inputs, expected_ready=args.expected_ready)
            print('{"suspended": true}')
            return 0
        if not all(supplied) or (any(publication) if args.preflight_volumes else not all(publication)):
            raise ValueError("STORAGE_PUBLISH_ARGUMENTS_REQUIRED")
        inputs, evidence, keys = (
            _input_directory({"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": path})
            for path in (args.inputs, args.evidence, args.keys)
        )
        if any(left.is_relative_to(right) for left, right in (
                (inputs, evidence), (evidence, inputs), (keys, inputs), (inputs, keys),
                (evidence, keys), (keys, evidence))):
            raise ValueError("STORAGE_PUBLISH_INPUT_SCOPE_INVALID")
        if args.preflight_volumes:
            _preflight_volumes(inputs=inputs, evidence=evidence, keys=keys,
                               policy_pin=args.policy_pin, image_digest=args.image_digest,
                               expected_ready=args.expected_ready)
            print('{"volumes_checked": true}')
            return 0
        identifier = publish_snapshot(inputs=inputs, evidence=evidence, keys=keys, policy_pin=args.policy_pin,
                                      image_digest=args.image_digest, boundary_pin=args.boundary_pin,
                                      support_pin=args.support_pin, expected_ready=args.expected_ready)
    except _PUBLISH_ERRORS as exc:
        message = str(exc)
        code = message if re.fullmatch(r"STORAGE_[A-Z0-9_]+", message) else "STORAGE_PUBLISH_FAILED"
        print(code, file=sys.stderr)
        return 2
    print(json.dumps({"snapshot_id": identifier, "published": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
