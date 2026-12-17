#!/usr/bin/python3 -Es
"""Bounded host-side allocated-space scan for VM113's Docker data root."""

from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timedelta, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

import storage_mount_identity as _mount


_CONFIG_FIELDS = {
    "schema",
    "instance_id",
    "profile",
    "component_id",
    "volume_id",
    "policy_path",
    "expected_device",
    "max_age_seconds",
    "max_entries",
    "deadline_seconds",
    "allowed_excluded_mounts",
    "helper_id",
    "helper_version",
    "helper_sha256",
}
_EXPECTED_CONFIG = {
    "schema": "storage-host-docker-config-v1",
    "instance_id": "news-ru-production-vm113",
    "profile": "news",
    "component_id": "docker",
    "expected_device": {"major": 8, "minor": 16},
    "allowed_excluded_mounts": {
        "mode": "exclude-nested",
        "allowed_fstypes": ["overlay"],
        "require_different_device": True,
        "descend": False,
    },
}
_PATH = "/srv/editorial-containers/docker"
_OWNER_MOUNT_PATH = "/srv/editorial-containers"
_CONFIG_PATH = "/etc/max-postiz/storage-observer/docker-host.json"
_HELPER_EXECUTABLE = "/usr/local/libexec/max-postiz-storage-docker-stat"
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_IMAGE_DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
_DEVICE = re.compile(r"(?:0|[1-9][0-9]{0,9}):(?:0|[1-9][0-9]{0,9})\Z")
_OVERLAY_POLICY = {
    "mode": "exclude-nested",
    "allowed_fstypes": ["overlay"],
    "require_different_device": True,
    "descend": False,
}
_POSIX_ROOT = chr(47)
_TEMPORARY_PRIMARY_PATH = _POSIX_ROOT + "tmp"
# OID 17775 was confirmed in the current read-only inventory; refresh this pin after any restore.
_COMPONENT_SCANS = (
    {
        "component_id": "postgres_database",
        "volume_id": "news-project",
        "path": "/srv/max-postiz-e1/news-ru-production-vm113/instance-data/news-ru-production-vm113/postgres/base",
        "owner_mount_path": "/srv/max-postiz-e1",
        "expected_device": "8:32",
    },
    {
        "component_id": "postgres_wal",
        "volume_id": "news-project",
        "path": "/srv/max-postiz-e1/news-ru-production-vm113/instance-data/news-ru-production-vm113/postgres/pg_wal",
        "owner_mount_path": "/srv/max-postiz-e1",
        "expected_device": "8:32",
    },
    {
        "component_id": "temporal",
        "volume_id": "docker-data",
        "path": "/srv/editorial-containers/docker/volumes/news-ru-vm113-postiz_postiz-db-data/_data/base/17775",
        "owner_mount_path": "/srv/editorial-containers",
        "expected_device": "8:16",
    },
)
_TEMPORARY_SCANS = (
    {"path": _TEMPORARY_PRIMARY_PATH, "owner_mount_path": _POSIX_ROOT, "expected_device": "8:1"},
    {
        "path": _POSIX_ROOT + "var" + _POSIX_ROOT + "tmp",
        "owner_mount_path": _POSIX_ROOT,
        "expected_device": "8:1",
    },
)
_V2_POLICY_VOLUMES = {
    "news-project": "/srv/max-postiz-e1",
    "docker-data": "/srv/editorial-containers",
    "vm-root": "/",
}
_COMPONENT_ROW_IDS = ("postgres_database", "postgres_wal", "temporal", "temporary")


def _canonical(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_root_file(path: str) -> bytes:
    if not isinstance(path, str) or not path.startswith("/") or "\x00" in path:
        raise ValueError("STORAGE_HOST_INPUT_PATH_INVALID")
    flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != 0
            or info.st_mode & 0o022
            or info.st_size > 1_048_576
        ):
            raise ValueError("STORAGE_HOST_INPUT_OWNERSHIP_INVALID")
        chunks = []
        remaining = info.st_size + 1
        while remaining:
            block = os.read(fd, min(65536, remaining))
            if not block:
                break
            chunks.append(block)
            remaining -= len(block)
        data = b"".join(chunks)
        after = os.fstat(fd)
        if len(data) != info.st_size or (
            info.st_dev,
            info.st_ino,
            info.st_size,
            info.st_mtime_ns,
            info.st_ctime_ns,
        ) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise ValueError("STORAGE_HOST_INPUT_CHANGED")
        return data
    finally:
        os.close(fd)


def _validate_config(config: object) -> dict:
    if not isinstance(config, dict) or set(config) != _CONFIG_FIELDS:
        raise ValueError("STORAGE_HOST_CONFIG_INVALID")
    schema = config.get("schema")
    if schema not in {"storage-host-docker-config-v1", "storage-host-docker-config-v2", "storage-host-docker-config-v3"}:
        raise ValueError("STORAGE_HOST_CONFIG_PIN_MISMATCH")
    for key, value in _EXPECTED_CONFIG.items():
        if key == "schema":
            continue
        if config.get(key) != value:
            raise ValueError("STORAGE_HOST_CONFIG_PIN_MISMATCH")
    if schema in {"storage-host-docker-config-v2", "storage-host-docker-config-v3"} and config["volume_id"] != "docker-data":
        raise ValueError("STORAGE_HOST_CONFIG_PIN_MISMATCH")
    if (
        not isinstance(config["policy_path"], str)
        or not config["policy_path"].startswith("/")
        or not isinstance(config["volume_id"], str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}", config["volume_id"])
        or any(
            type(config[key]) is not int
            for key in ("max_age_seconds", "max_entries", "deadline_seconds")
        )
        or not 1 <= config["max_age_seconds"] <= 604800
        or not 1_000_000 < config["max_entries"] <= 5_000_000
        or not 1 <= config["deadline_seconds"] <= 300
        or not isinstance(config["helper_id"], str)
        or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", config["helper_id"])
        or not isinstance(config["helper_version"], str)
        or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", config["helper_version"])
        or not isinstance(config["helper_sha256"], str)
        or not _HEX.fullmatch(config["helper_sha256"])
    ):
        raise ValueError("STORAGE_HOST_CONFIG_INVALID")
    if config["allowed_excluded_mounts"] != _OVERLAY_POLICY:
        raise ValueError("STORAGE_HOST_NESTED_MOUNT_POLICY_INVALID")
    return config


def _mount_rows() -> dict[bytes, dict]:
    rows = {}
    for raw in Path("/proc/self/mountinfo").read_bytes().splitlines():
        fields = raw.split(b" ")
        try:
            separator = fields.index(b"-")
            mount_id, device, root, target = fields[0], fields[2], fields[3], fields[4]
            fstype = fields[separator + 1]
        except (ValueError, IndexError) as exc:
            raise ValueError("STORAGE_HOST_MOUNTINFO_INVALID") from exc
        if (
            mount_id in rows
            or not mount_id.isdigit()
            or not _DEVICE.fullmatch(device.decode("ascii", errors="strict"))
        ):
            raise ValueError("STORAGE_HOST_MOUNTINFO_INVALID")
        rows[mount_id] = {
            "mount_id": mount_id.decode("ascii"),
            "device": device.decode("ascii"),
            "mount_root": _mount._mount_path(root),
            "target": _mount._mount_path(target),
            "fstype": fstype.decode("ascii"),
        }
    return rows


def _require_excludable_nested_mount(
    mount: dict | None, expected_device: str, policy: dict
) -> dict:
    if (
        mount is None
        or mount["fstype"] not in policy["allowed_fstypes"]
        or mount["device"] == expected_device
        or not policy["require_different_device"]
        or policy["descend"]
    ):
        raise ValueError("STORAGE_HOST_NESTED_MOUNT_REJECTED")
    return mount


class _StatxMount(ctypes.Structure):
    # Linux statx UAPI is 256 bytes. Only the mask and mount ID are read.
    _fields_ = [
        ("mask", ctypes.c_uint32),
        ("reserved_before_mount_id", ctypes.c_ubyte * 140),
        ("mount_id", ctypes.c_uint64),
        ("reserved_after_mount_id", ctypes.c_ubyte * 104),
    ]


def _scan_mount_id(root_fd: int):
    """Use statx only after it agrees with fdinfo on the exact scan root."""
    fdinfo = _mount._mount_id
    if (sys.platform != "linux" or ctypes.sizeof(_StatxMount) != 256
            or _StatxMount.mount_id.offset != 144):
        return fdinfo
    try:
        statx = ctypes.CDLL(None, use_errno=True).statx
    except (AttributeError, OSError):
        return fdinfo
    statx.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_uint,
                      ctypes.POINTER(_StatxMount)]
    statx.restype = ctypes.c_int
    result = _StatxMount()
    pointer = ctypes.byref(result)
    at_empty_path = 0x1000
    statx_mnt_id = 0x1000  # Regular mountinfo ID, not STATX_MNT_ID_UNIQUE.

    def read(descriptor: int) -> bytes | None:
        if statx(descriptor, b"", at_empty_path, statx_mnt_id, pointer) != 0:
            if ctypes.get_errno() in {errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP}:
                return None
            raise ValueError("STORAGE_HOST_MOUNT_ID_UNAVAILABLE")
        if not result.mask & statx_mnt_id:
            return None
        if result.mount_id <= 0:
            raise ValueError("STORAGE_HOST_MOUNT_ID_UNAVAILABLE")
        return str(result.mount_id).encode("ascii")

    root_id = read(root_fd)
    if root_id is None:
        return fdinfo
    if root_id != fdinfo(root_fd):
        raise ValueError("STORAGE_HOST_MOUNT_IDENTITY_MISMATCH")

    def mount_id(descriptor: int) -> bytes:
        value = read(descriptor)
        return fdinfo(descriptor) if value is None else value

    return mount_id


def _volume_usage(config: dict):
    """Measure the dedicated Docker filesystem, never the sum of its directories."""
    started = time.monotonic()
    device = config["expected_device"]
    expected = f"{device['major']}:{device['minor']}"
    rows = _mount_rows()
    with _mount._open_directory(_PATH) as fd:
        identity = _scan_mount_id(fd)(fd)
        row = rows.get(identity)
        dev = os.fstat(fd).st_dev
        if (not row or row["target"] != _OWNER_MOUNT_PATH or row["mount_root"] != "/"
                or row["device"] != expected or f"{os.major(dev)}:{os.minor(dev)}" != expected):
            raise ValueError("STORAGE_HOST_MOUNT_IDENTITY_MISMATCH")
        nested = []
        for mount in rows.values():
            if mount["target"].startswith(_PATH + "/"):
                _require_excludable_nested_mount(mount, expected, config["allowed_excluded_mounts"])
                nested.append({"mount_id": mount["mount_id"], "major": int(mount["device"].split(":")[0]),
                               "minor": int(mount["device"].split(":")[1]), "fstype": mount["fstype"],
                               "target_path_sha256": _sha(mount["target"].encode())})
        usage = os.fstatvfs(fd)
        with _mount._open_directory(_PATH) as other:
            if _scan_mount_id(other)(other) != identity or _mount_rows().get(identity) != row:
                raise ValueError("STORAGE_HOST_SCAN_CHANGED")
    if (usage.f_frsize <= 0 or not 0 <= usage.f_bfree <= usage.f_blocks
            or not 0 <= usage.f_ffree <= usage.f_files or not usage.f_files or not usage.f_blocks):
        raise ValueError("STORAGE_HOST_VOLUME_COUNTERS_INVALID")
    nested.sort(key=lambda entry: entry["mount_id"])
    return ({
        "allocated_bytes": (usage.f_blocks - usage.f_bfree) * usage.f_frsize,
        "allocated_inodes": usage.f_files - usage.f_ffree,
        "entries_scanned": 0,
        "elapsed_ms": int((time.monotonic() - started) * 1000),
        "complete": True,
    }, nested, _sha(_canonical(nested)), row["mount_id"], row["mount_root"])


def _scan(
    config: dict,
    *,
    path: str = _PATH,
    owner_mount_path: str = _OWNER_MOUNT_PATH,
    expected_device: str | None = None,
    excluded_mount_policy: dict | None | object = Ellipsis,
    visited_inodes: set[tuple[int, int]] | None = None,
    scan_budget: dict | None = None,
    deadline_at: float | None = None,
) -> tuple[dict, list[dict], str, str, str]:
    if expected_device is None:
        expected_device = (
            f"{config['expected_device']['major']}:{config['expected_device']['minor']}"
        )
    if excluded_mount_policy is Ellipsis:
        excluded_mount_policy = config["allowed_excluded_mounts"]
    if (
        not isinstance(path, str)
        or not path.startswith("/")
        or ".." in path.split("/")
        or not isinstance(owner_mount_path, str)
        or not owner_mount_path.startswith("/")
        or ".." in owner_mount_path.split("/")
        or not isinstance(expected_device, str)
        or not _DEVICE.fullmatch(expected_device)
    ):
        raise ValueError("STORAGE_HOST_SCAN_SCOPE_INVALID")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
    entry_flags = os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW
    started = time.monotonic()
    deadline = started + config["deadline_seconds"]
    if deadline_at is not None:
        deadline = min(deadline, deadline_at)
    rows = _mount_rows()
    inodes = visited_inodes if visited_inodes is not None else set()
    initial_inodes = set(inodes)
    allocated_bytes = entries = 0
    nested: dict[tuple[str, str], dict] = {}

    def account(fd: int, root_mount_id: bytes, display_path: str) -> tuple[os.stat_result, bool]:
        nonlocal entries, allocated_bytes
        entries += 1
        if scan_budget is not None:
            scan_budget["entries"] = scan_budget.get("entries", 0) + 1
            over_entry_limit = scan_budget["entries"] > config["max_entries"]
        else:
            over_entry_limit = entries > config["max_entries"]
        if over_entry_limit:
            raise ValueError("STORAGE_HOST_SCAN_ENTRY_LIMIT")
        if time.monotonic() >= deadline:
            raise ValueError("STORAGE_HOST_SCAN_DEADLINE")
        observed_mount_id = mount_id(fd)
        metadata = os.fstat(fd)
        if observed_mount_id != root_mount_id:
            if excluded_mount_policy is None:
                raise ValueError("STORAGE_HOST_NESTED_MOUNT_REJECTED")
            if observed_mount_id not in rows:
                # Docker мог создать overlay после чтения mountinfo. Не смешиваем
                # два снимка: только подтверждённое изменение допускает повтор обхода.
                current = _mount_rows()
                added = _require_excludable_nested_mount(
                    current.get(observed_mount_id), expected_device, excluded_mount_policy
                )
                if (
                    current.get(root_mount_id) != rows[root_mount_id]
                    or added["target"] != display_path
                    or added["device"] != f"{os.major(metadata.st_dev)}:{os.minor(metadata.st_dev)}"
                ):
                    raise ValueError("STORAGE_HOST_NESTED_MOUNT_REJECTED")
                raise ValueError("STORAGE_HOST_SCAN_CHANGED")
            mount = _require_excludable_nested_mount(
                rows.get(observed_mount_id), expected_device, excluded_mount_policy
            )
            record = {
                "mount_id": mount["mount_id"],
                "major": int(mount["device"].split(":")[0]),
                "minor": int(mount["device"].split(":")[1]),
                "fstype": mount["fstype"],
                "target_path_sha256": _sha(display_path.encode("utf-8")),
            }
            nested[(record["mount_id"], record["target_path_sha256"])] = record
            return metadata, True
        identity = (metadata.st_dev, metadata.st_ino)
        if identity not in inodes:
            inodes.add(identity)
            allocated_bytes += metadata.st_blocks * 512
        return metadata, False

    with _mount._open_directory(path) as root_fd:
        mount_id = _scan_mount_id(root_fd)
        root_stat = os.fstat(root_fd)
        root_mount_id = mount_id(root_fd)
        root_mount = rows.get(root_mount_id)
        if (
            root_mount is None
            or root_mount["device"] != expected_device
            or root_mount["target"] != owner_mount_path
            or root_mount["mount_root"] != "/"
            or f"{os.major(root_stat.st_dev)}:{os.minor(root_stat.st_dev)}" != expected_device
            or not (
                root_mount["target"] == path
                or path.startswith(root_mount["target"].rstrip("/") + "/")
            )
        ):
            raise ValueError("STORAGE_HOST_MOUNT_IDENTITY_MISMATCH")
        if root_mount_id not in rows:
            raise ValueError("STORAGE_HOST_MOUNT_IDENTITY_MISMATCH")
        root_metadata, excluded = account(root_fd, root_mount_id, path)
        if excluded:
            raise ValueError("STORAGE_HOST_MOUNT_IDENTITY_MISMATCH")

        def walk(
            directory_fd: int, directory_metadata: os.stat_result, display: str, depth: int
        ) -> None:
            if depth > 64:
                raise ValueError("STORAGE_HOST_SCAN_DEPTH_LIMIT")
            with os.scandir(directory_fd) as entries_iter:
                for entry in entries_iter:
                    child_path = display.rstrip("/") + "/" + entry.name
                    try:
                        fd = os.open(entry.name, entry_flags, dir_fd=directory_fd)
                    except FileNotFoundError as exc:
                        # The directory changed after scandir. Discard this sample.
                        raise ValueError("STORAGE_HOST_SCAN_CHANGED") from exc
                    try:
                        child, is_excluded_mount = account(fd, root_mount_id, child_path)
                        if (
                            is_excluded_mount
                            or stat.S_ISLNK(child.st_mode)
                            or not stat.S_ISDIR(child.st_mode)
                        ):
                            continue
                        child_dir = os.open(".", flags, dir_fd=fd)
                        try:
                            walk(child_dir, child, child_path, depth + 1)
                        finally:
                            os.close(child_dir)
                    finally:
                        os.close(fd)
            current = os.fstat(directory_fd)
            if (directory_metadata.st_mtime_ns, directory_metadata.st_ctime_ns) != (
                current.st_mtime_ns,
                current.st_ctime_ns,
            ):
                raise ValueError("STORAGE_HOST_SCAN_CHANGED")

        walk(root_fd, root_metadata, path, 0)
        with _mount._open_directory(path) as reopened:
            if mount_id(reopened) != root_mount_id or not os.path.samestat(
                root_stat, os.fstat(reopened)
            ):
                raise ValueError("STORAGE_HOST_MOUNT_CHANGED")
    elapsed_ms = int((time.monotonic() - started) * 1000)
    if time.monotonic() >= deadline:
        raise ValueError("STORAGE_HOST_SCAN_DEADLINE")
    nested_records = sorted(
        nested.values(), key=lambda row: (row["mount_id"], row["target_path_sha256"])
    )
    return (
        {
            "allocated_bytes": allocated_bytes,
            "allocated_inodes": len(inodes) - len(initial_inodes),
            "entries_scanned": entries,
            "elapsed_ms": elapsed_ms,
            "complete": True,
        },
        nested_records,
        _sha(_canonical(nested_records)),
        root_mount["mount_id"],
        root_mount["mount_root"],
    )


def _validate_v2_component_rows(components: object) -> list[dict]:
    if not isinstance(components, list) or len(components) != 4:
        raise ValueError("STORAGE_HOST_COMPONENTS_INVALID")
    expected = [
        (row["component_id"], row["volume_id"], row["path"]) for row in _COMPONENT_SCANS
    ] + [("temporary", "vm-root", _TEMPORARY_PRIMARY_PATH)]
    for row, (component_id, volume_id, path) in zip(components, expected, strict=True):
        if (
            not isinstance(row, dict)
            or set(row) != {"component_id", "volume_id", "path", "state", "bytes", "inodes"}
            or row["component_id"] != component_id
            or row["volume_id"] != volume_id
            or row["path"] != path
            or row["state"] != "measured"
            or type(row["bytes"]) is not int
            or row["bytes"] < 0
            or type(row["inodes"]) is not int
            or row["inodes"] < 0
        ):
            raise ValueError("STORAGE_HOST_COMPONENTS_INVALID")
    if tuple(row["component_id"] for row in components) != _COMPONENT_ROW_IDS:
        raise ValueError("STORAGE_HOST_COMPONENTS_INVALID")
    return components


def _collect_v2_component_rows(
    config: dict,
    *,
    deadline_at: float,
    scan_budget: dict,
    scan_fn=None,
) -> list[dict]:
    scan = _scan if scan_fn is None else scan_fn
    rows = []
    for item in _COMPONENT_SCANS:
        result, _, _, _, _ = scan(
            config,
            path=item["path"],
            owner_mount_path=item["owner_mount_path"],
            expected_device=item["expected_device"],
            excluded_mount_policy=None,
            scan_budget=scan_budget,
            deadline_at=deadline_at,
        )
        rows.append(
            {
                "component_id": item["component_id"],
                "volume_id": item["volume_id"],
                "path": item["path"],
                "state": "measured",
                "bytes": result["allocated_bytes"],
                "inodes": result["allocated_inodes"],
            }
        )

    temp_inodes: set[tuple[int, int]] = set()
    temp_bytes = temp_inodes_count = 0
    for item in _TEMPORARY_SCANS:
        result, _, _, _, _ = scan(
            config,
            path=item["path"],
            owner_mount_path=item["owner_mount_path"],
            expected_device=item["expected_device"],
            excluded_mount_policy=None,
            visited_inodes=temp_inodes,
            scan_budget=scan_budget,
            deadline_at=deadline_at,
        )
        temp_bytes += result["allocated_bytes"]
        temp_inodes_count += result["allocated_inodes"]
    # The v2 temporary row uses /tmp as its path; /var/tmp is also scanned in this same scope.
    rows.append(
        {
            "component_id": "temporary",
            "volume_id": "vm-root",
            "path": _TEMPORARY_PRIMARY_PATH,
            "state": "measured",
            "bytes": temp_bytes,
            "inodes": temp_inodes_count,
        }
    )
    return _validate_v2_component_rows(rows)


def _validate_v2_policy_volumes(policy: dict) -> None:
    configured = policy.get("volumes")
    if not isinstance(configured, list):
        raise ValueError("STORAGE_HOST_POLICY_SCOPE_MISMATCH")
    by_id = {}
    seen_mounts = set()
    for row in configured:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("volume_id"), str)
            or not isinstance(row.get("mount_path"), str)
            or not row["mount_path"].startswith("/")
            or row["volume_id"] in by_id
            or row["mount_path"] in seen_mounts
        ):
            raise ValueError("STORAGE_HOST_POLICY_SCOPE_MISMATCH")
        by_id[row["volume_id"]] = row["mount_path"]
        seen_mounts.add(row["mount_path"])
    if any(
        by_id.get(volume_id) != mount_path for volume_id, mount_path in _V2_POLICY_VOLUMES.items()
    ):
        raise ValueError("STORAGE_HOST_POLICY_SCOPE_MISMATCH")


def validate_host_docker_receipt(
    receipt: object,
    *,
    expected_config: dict,
    instance_id: str,
    profile: str,
    helper_config_sha256: str,
    policy_sha256: str,
    collector_config_sha256: str,
    image_digest: str,
    nonce: str,
    now: datetime,
    max_age_seconds: int,
) -> dict:
    """Validate the exact receipt wire shape against caller-pinned inputs."""
    fields = {
        "schema",
        "instance_id",
        "profile",
        "helper_config_sha256",
        "policy_sha256",
        "collector_config_sha256",
        "image_digest",
        "nonce",
        "observed_at",
        "expires_at",
        "component_id",
        "volume_id",
        "path",
        "device",
        "metrics",
        "nested_mounts",
    }
    config = _validate_config(expected_config)
    config_v2 = config["schema"] in {"storage-host-docker-config-v2", "storage-host-docker-config-v3"}
    expected_fields = fields | ({"components"} if config_v2 else set())
    if not isinstance(receipt, dict) or set(receipt) != expected_fields:
        raise ValueError("STORAGE_HOST_RECEIPT_INVALID")
    if (
        receipt["schema"]
        != config["schema"].replace("-config-", "-receipt-")
        or receipt["instance_id"] != instance_id
        or instance_id != config["instance_id"]
        or receipt["profile"] != profile
        or profile != config["profile"]
        or receipt["component_id"] != config["component_id"]
        or receipt["volume_id"] != config["volume_id"]
        or receipt["path"] != (_OWNER_MOUNT_PATH if config["schema"].endswith("-v3") else _PATH)
        or receipt["policy_sha256"] != policy_sha256
        or receipt["helper_config_sha256"] != helper_config_sha256
        or receipt["collector_config_sha256"] != collector_config_sha256
        or receipt["image_digest"] != image_digest
        or receipt["nonce"] != nonce
        or not _HEX.fullmatch(helper_config_sha256)
        or not _HEX.fullmatch(policy_sha256)
        or not _HEX.fullmatch(collector_config_sha256)
        or not _IMAGE_DIGEST.fullmatch(image_digest)
        or not _HEX.fullmatch(nonce)
    ):
        raise ValueError("STORAGE_HOST_RECEIPT_SCOPE_MISMATCH")
    try:
        if (
            not isinstance(receipt["observed_at"], str)
            or not receipt["observed_at"].endswith("Z")
            or not isinstance(receipt["expires_at"], str)
            or not receipt["expires_at"].endswith("Z")
        ):
            raise ValueError
        observed = datetime.fromisoformat(receipt["observed_at"].replace("Z", "+00:00"))
        expires = datetime.fromisoformat(receipt["expires_at"].replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("STORAGE_HOST_RECEIPT_TIME_INVALID") from exc
    if (
        observed.tzinfo is None
        or not isinstance(now, datetime)
        or now.tzinfo is None
        or type(max_age_seconds) is not int
        or not 1 <= max_age_seconds <= 604800
    ):
        raise ValueError("STORAGE_HOST_RECEIPT_TIME_INVALID")
    age = (now.astimezone(timezone.utc) - observed.astimezone(timezone.utc)).total_seconds()
    expected_expiry = observed.astimezone(timezone.utc) + timedelta(seconds=max_age_seconds)
    if (
        age < 0
        or age > max_age_seconds
        or expires.astimezone(timezone.utc) != expected_expiry
        or now.astimezone(timezone.utc) >= expires.astimezone(timezone.utc)
    ):
        raise ValueError("STORAGE_HOST_RECEIPT_STALE")
    device = receipt["device"]
    if (
        not isinstance(device, dict)
        or set(device) != {"major", "minor", "mount_id", "mount_root"}
        or device["major"] != 8
        or device["minor"] != 16
        or not isinstance(device["mount_id"], str)
        or not device["mount_id"].isdigit()
        or device["mount_root"] != "/"
    ):
        raise ValueError("STORAGE_HOST_RECEIPT_DEVICE_INVALID")
    metrics = receipt["metrics"]
    if (
        not isinstance(metrics, dict)
        or set(metrics)
        != {"allocated_bytes", "allocated_inodes", "entries_scanned", "elapsed_ms", "complete"}
        or any(
            type(metrics[key]) is not int or metrics[key] < 0
            for key in ("allocated_bytes", "allocated_inodes", "entries_scanned", "elapsed_ms")
        )
        or metrics["entries_scanned"] > config["max_entries"]
        or metrics["elapsed_ms"] > config["deadline_seconds"] * 1000
        or metrics["complete"] is not True
        or (metrics["entries_scanned"] != 0 if config["schema"].endswith("-v3")
            else metrics["allocated_inodes"] > metrics["entries_scanned"])
    ):
        raise ValueError("STORAGE_HOST_RECEIPT_METRICS_INVALID")
    nested = receipt["nested_mounts"]
    if (
        not isinstance(nested, dict)
        or set(nested) != {"policy_sha256", "excluded_count", "excluded_digest"}
        or nested["policy_sha256"] != _sha(_canonical(_OVERLAY_POLICY))
        or type(nested["excluded_count"]) is not int
        or nested["excluded_count"] < 0
        or not isinstance(nested["excluded_digest"], str)
        or not _HEX.fullmatch(nested["excluded_digest"])
    ):
        raise ValueError("STORAGE_HOST_RECEIPT_NESTED_MOUNTS_INVALID")
    if config_v2:
        _validate_v2_component_rows(receipt["components"])
    return receipt


def collect_host_docker_metrics(
    config: object,
    *,
    helper_config_sha256: str,
    policy_sha256: str,
    collector_config_sha256: str,
    image_digest: str,
    nonce: str,
    now: datetime | None = None,
) -> dict:
    """Return a canonicalizable exact-scope host receipt or fail without counters."""
    if not sys.platform.startswith("linux") or os.geteuid() != 0:
        raise ValueError("STORAGE_HOST_LINUX_ROOT_REQUIRED")
    config = _validate_config(config)
    if (
        not _HEX.fullmatch(helper_config_sha256)
        or not _HEX.fullmatch(policy_sha256)
        or not _HEX.fullmatch(collector_config_sha256)
        or not _IMAGE_DIGEST.fullmatch(image_digest)
        or not _HEX.fullmatch(nonce)
    ):
        raise ValueError("STORAGE_HOST_INPUT_DIGEST_INVALID")
    policy_bytes = _safe_root_file(config["policy_path"])
    if _sha(policy_bytes) != policy_sha256:
        raise ValueError("STORAGE_HOST_POLICY_HASH_MISMATCH")
    try:
        policy = json.loads(policy_bytes)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("STORAGE_HOST_POLICY_INVALID") from exc
    if (
        not isinstance(policy, dict)
        or policy.get("schema") not in {"storage-policy-v2", "storage-policy-v3", "storage-policy-v4"}
        or policy.get("instance_id") != config["instance_id"]
        or policy.get("profile") != config["profile"]
        or not isinstance(policy.get("volumes"), list)
        or sum(
            1
            for volume in policy["volumes"]
            if isinstance(volume, dict)
            and volume.get("volume_id") == config["volume_id"]
            and volume.get("mount_path") == _OWNER_MOUNT_PATH
        )
        != 1
    ):
        raise ValueError("STORAGE_HOST_POLICY_SCOPE_MISMATCH")
    is_v2 = config["schema"] in {"storage-host-docker-config-v2", "storage-host-docker-config-v3"}
    if is_v2:
        _validate_v2_policy_volumes(policy)
    helper_bytes = _safe_root_file(_HELPER_EXECUTABLE)
    if _sha(helper_bytes) != config["helper_sha256"]:
        raise ValueError("STORAGE_HOST_HELPER_HASH_MISMATCH")
    if is_v2:
        deadline_at = time.monotonic() + config["deadline_seconds"]
        scan_budget = {"entries": 0}
        metrics, nested_records, nested_sha, root_mount_id, mount_root = (
            _volume_usage(config) if config["schema"].endswith("-v3")
            else _scan(config, scan_budget=scan_budget, deadline_at=deadline_at)
        )
        component_rows = _collect_v2_component_rows(
            config, deadline_at=deadline_at, scan_budget=scan_budget
        )
    else:
        metrics, nested_records, nested_sha, root_mount_id, mount_root = _scan(config)
        component_rows = None
    observed = now or datetime.now(timezone.utc)
    if observed.tzinfo is None or observed.utcoffset() is None:
        raise ValueError("STORAGE_HOST_CLOCK_INVALID")
    observed = observed.astimezone(timezone.utc).replace(microsecond=0)
    expires = observed + timedelta(seconds=config["max_age_seconds"])
    receipt = {
        "schema": config["schema"].replace("-config-", "-receipt-"),
        "instance_id": config["instance_id"],
        "profile": config["profile"],
        "helper_config_sha256": helper_config_sha256,
        "policy_sha256": policy_sha256,
        "collector_config_sha256": collector_config_sha256,
        "image_digest": image_digest,
        "nonce": nonce,
        "observed_at": observed.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "expires_at": expires.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "component_id": config["component_id"],
        "volume_id": config["volume_id"],
        "path": _OWNER_MOUNT_PATH if config["schema"].endswith("-v3") else _PATH,
        "device": {
            "major": config["expected_device"]["major"],
            "minor": config["expected_device"]["minor"],
            "mount_id": root_mount_id,
            "mount_root": mount_root,
        },
        "metrics": metrics,
        "nested_mounts": {
            "policy_sha256": _sha(_canonical(_OVERLAY_POLICY)),
            "excluded_count": len(nested_records),
            "excluded_digest": nested_sha,
        },
    }
    if component_rows is not None:
        receipt["components"] = component_rows
    return validate_host_docker_receipt(
        receipt,
        expected_config=config,
        instance_id=config["instance_id"],
        profile=config["profile"],
        helper_config_sha256=helper_config_sha256,
        policy_sha256=policy_sha256,
        collector_config_sha256=collector_config_sha256,
        image_digest=image_digest,
        nonce=nonce,
        now=observed,
        max_age_seconds=config["max_age_seconds"],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--policy-sha256", required=True)
    parser.add_argument("--collector-config-sha256", required=True)
    parser.add_argument("--image-digest", required=True)
    parser.add_argument("--nonce", required=True)
    args = parser.parse_args(argv)
    try:
        if args.config != _CONFIG_PATH:
            raise ValueError("STORAGE_HOST_CONFIG_PATH_MISMATCH")
        config_bytes = _safe_root_file(args.config)
        config = _validate_config(json.loads(config_bytes))
        receipt = collect_host_docker_metrics(
            config,
            helper_config_sha256=_sha(config_bytes),
            policy_sha256=args.policy_sha256,
            collector_config_sha256=args.collector_config_sha256,
            image_digest=args.image_digest,
            nonce=args.nonce,
        )
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        code = str(exc) if str(exc).startswith("STORAGE_HOST_") else "STORAGE_HOST_INPUT_INVALID"
        print(code, file=sys.stderr)
        return 2
    sys.stdout.buffer.write(_canonical(receipt))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
