"""Read a bounded VM113 capacity sample from guest-local read-only sources.

This module returns an observation only. It does not validate the provenance of
the supplied filesystem inventory, sign receipts, consume replay state, or
authorize any Docker operation.
"""

from __future__ import annotations

import os
from pathlib import Path, PurePosixPath
import re
import time
from typing import Any, Callable, Mapping, Sequence
import unicodedata

from a22n_compose_fd_probe import (
    ComposeFDProbeError,
    _daemon_identity,
    _read_docker_json,
    held_docker_socket,
    read_docker_network,
)
from a22n_capacity_receipt_signer import _validate_sample
from guest_capacity import _docker_mount_identity, read_sample


MAX_NETWORKS = 4
MAX_FILESYSTEMS = 4
MAX_PATHS_PER_FILESYSTEM = 4
MAX_TOTAL_PATHS = 8
MAX_TOTAL_PATH_BYTES = 8192
SAMPLE_DEADLINE_SECONDS = 12.0
_NETWORK_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,62}$")
_UUID_RE = re.compile(r"^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$")
_DEVICE_RE = re.compile(r"^[0-9]+:[0-9]+$")
_ABSOLUTE_PATH_RE = re.compile(r"^/(?:[^/]+(?:/[^/]+)*)?$")


class GuestReceiptSampleError(ValueError):
    """Stable fail-closed error while collecting a guest receipt sample."""


def _fail(code: str) -> None:
    raise GuestReceiptSampleError(code)


def _canonical_absolute_path(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= 4096
        and _ABSOLUTE_PATH_RE.fullmatch(value) is not None
        and str(PurePosixPath(value)) == value
        and not any(unicodedata.category(char) in {"Cc", "Cs"} for char in value)
        and not any(part in {".", ".."} for part in value.split("/")[1:])
    )


def _canonical_network_names(value: Any) -> tuple[str, ...]:
    if (type(value) is not list or not 1 <= len(value) <= MAX_NETWORKS
            or any(not isinstance(item, str) or not _NETWORK_NAME_RE.fullmatch(item) for item in value)
            or value != sorted(set(value))):
        _fail("A22N_GUEST_SAMPLE_NETWORK_NAMES_INVALID")
    return tuple(value)


def _canonical_filesystem_policy(value: Any) -> tuple[dict[str, Any], ...]:
    if type(value) is not list or not 1 <= len(value) <= MAX_FILESYSTEMS:
        _fail("A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_INVALID")
    rows = []
    seen_paths: set[str] = set()
    seen_mountpoints: set[str] = set()
    total_paths = 0
    total_path_bytes = 0
    for row in value:
        if type(row) is not dict or set(row) != {
            "paths", "mountpoint", "mount_uuid", "device",
            "minimum_available_bytes", "minimum_available_inodes",
        }:
            _fail("A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_INVALID")
        paths = row["paths"]
        if (type(paths) is not list or not 1 <= len(paths) <= MAX_PATHS_PER_FILESYSTEM
                or any(not _canonical_absolute_path(path) for path in paths)
                or paths != sorted(set(paths))):
            _fail("A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_INVALID")
        total_paths += len(paths)
        total_path_bytes += sum(len(path.encode("utf-8")) for path in paths)
        if (total_paths > MAX_TOTAL_PATHS or total_path_bytes > MAX_TOTAL_PATH_BYTES
                or seen_paths.intersection(paths)):
            _fail("A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_INVALID")
        seen_paths.update(paths)
        mountpoint = row["mountpoint"]
        if not _canonical_absolute_path(mountpoint):
            _fail("A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_INVALID")
        total_path_bytes += len(mountpoint.encode("utf-8"))
        if total_path_bytes > MAX_TOTAL_PATH_BYTES:
            _fail("A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_INVALID")
        if (not isinstance(row["mount_uuid"], str) or not _UUID_RE.fullmatch(row["mount_uuid"])
                or not isinstance(row["device"], str) or not _DEVICE_RE.fullmatch(row["device"])
                or type(row["minimum_available_bytes"]) is not int
                or row["minimum_available_bytes"] < 0
                or type(row["minimum_available_inodes"]) is not int
                or row["minimum_available_inodes"] < 0):
            _fail("A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_INVALID")
        if any(path != mountpoint and not path.startswith(mountpoint.rstrip("/") + "/")
               for path in paths):
            _fail("A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_INVALID")
        if mountpoint in seen_mountpoints:
            _fail("A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_INVALID")
        seen_mountpoints.add(mountpoint)
        rows.append({key: list(val) if key == "paths" else val for key, val in row.items()})
    if rows != sorted(rows, key=lambda row: row["paths"]):
        _fail("A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_INVALID")
    return tuple(rows)


def _peer(identity: Mapping[str, Any]) -> dict[str, int]:
    keys = ("socket_peer_pid", "socket_peer_uid", "socket_peer_gid")
    try:
        result = {key: identity[key] for key in keys}
    except (KeyError, TypeError) as exc:
        raise GuestReceiptSampleError("A22N_GUEST_SAMPLE_DAEMON_PEER_INVALID") from exc
    if any(type(value) is not int or value < 0 for value in result.values()) or result["socket_peer_pid"] == 0:
        _fail("A22N_GUEST_SAMPLE_DAEMON_PEER_INVALID")
    return result


def _daemon_facts(
    socket_fd: int,
    expected_peer: dict[str, int],
    reader: Callable[..., tuple[dict, dict]],
    *,
    timeout: float,
    deadline: float,
) -> dict[str, str]:
    try:
        response = reader(
            socket_fd, "/info", expected_peer=expected_peer, timeout=timeout, deadline=deadline,
        )
        if type(response) is not tuple or len(response) != 2:
            _fail("A22N_GUEST_SAMPLE_DOCKER_IDENTITY_INVALID")
        info, peer = response
    except (KeyError, TypeError, AttributeError, OSError) as exc:
        raise GuestReceiptSampleError("A22N_GUEST_SAMPLE_DOCKER_IDENTITY_INVALID") from exc
    daemon_id = info.get("ID") if type(info) is dict else None
    data_root = info.get("DockerRootDir") if type(info) is dict else None
    if (type(peer) is not dict or peer != expected_peer
            or not isinstance(daemon_id, str) or not daemon_id or len(daemon_id) > 256
            or not _canonical_absolute_path(data_root)):
        _fail("A22N_GUEST_SAMPLE_DOCKER_IDENTITY_INVALID")
    return {"daemon_id": daemon_id, "data_root": data_root}


def _measure_filesystem(
    mountpoint: str,
    paths: Sequence[str],
    *,
    remaining_timeout: Callable[[], float] = lambda: 5.0,
) -> dict[str, Any]:
    """Measure one pinned mount through a held directory FD, without writes."""
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = None
    try:
        if Path(mountpoint).resolve(strict=True).as_posix() != mountpoint:
            _fail("A22N_GUEST_SAMPLE_FILESYSTEM_PATH_MISMATCH")
        descriptor = os.open(mountpoint, flags)
        before = os.fstat(descriptor)
        named_before = os.stat(mountpoint, follow_symlinks=False)
        actual_target, actual_uuid = _docker_mount_identity(mountpoint, timeout=remaining_timeout())
        statvfs = os.statvfs(f"/proc/self/fd/{descriptor}")
        after = os.fstat(descriptor)
        named_after = os.stat(mountpoint, follow_symlinks=False)
        target_after, uuid_after = _docker_mount_identity(mountpoint, timeout=remaining_timeout())
    except GuestReceiptSampleError:
        raise
    except (OSError, ValueError) as exc:
        raise GuestReceiptSampleError("A22N_GUEST_SAMPLE_FILESYSTEM_UNAVAILABLE") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)
    if (statvfs.f_bavail < 0 or statvfs.f_favail < 0 or statvfs.f_frsize <= 0
            or statvfs.f_bavail * statvfs.f_frsize > (1 << 63) - 1
            or (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino)
            or (before.st_dev, before.st_ino) != (named_before.st_dev, named_before.st_ino)
            or (after.st_dev, after.st_ino) != (named_after.st_dev, named_after.st_ino)
            or actual_target != mountpoint or target_after != mountpoint
            or actual_uuid != uuid_after):
        _fail("A22N_GUEST_SAMPLE_FILESYSTEM_CHANGED")
    device = f"{os.major(before.st_dev)}:{os.minor(before.st_dev)}"
    for path in paths:
        try:
            path_stat = os.stat(path, follow_symlinks=False)
            path_target, path_uuid = _docker_mount_identity(path, timeout=remaining_timeout())
            resolved_path = Path(path).resolve(strict=True)
            path_stat_after = os.stat(path, follow_symlinks=False)
            path_target_after, path_uuid_after = _docker_mount_identity(path, timeout=remaining_timeout())
            resolved_path_after = Path(path).resolve(strict=True)
        except GuestReceiptSampleError:
            raise
        except (OSError, ValueError) as exc:
            raise GuestReceiptSampleError("A22N_GUEST_SAMPLE_FILESYSTEM_PATH_UNAVAILABLE") from exc
        if (resolved_path.as_posix() != path or resolved_path_after.as_posix() != path or os.path.islink(path)
                or (path_stat.st_dev, path_stat.st_ino) != (path_stat_after.st_dev, path_stat_after.st_ino)
                or path_target != path_target_after or path_uuid != path_uuid_after
                or path_target != mountpoint or path_uuid.lower() != actual_uuid.lower()
                or f"{os.major(path_stat.st_dev)}:{os.minor(path_stat.st_dev)}" != device):
            _fail("A22N_GUEST_SAMPLE_FILESYSTEM_PATH_MISMATCH")
    return {
        "mountpoint": actual_target,
        "mount_uuid": actual_uuid.lower(),
        "device": device,
        "available_bytes": statvfs.f_bavail * statvfs.f_frsize,
        "available_inodes": statvfs.f_favail,
    }


def collect_vm113_guest_receipt_sample(
    *,
    network_names: Any,
    expected_filesystems: Any,
) -> dict[str, Any]:
    """Collect using fixed guest sources; only observation policies are inputs.

    The caller must independently validate the policy provenance. This wrapper
    accepts no injectable readers or socket contexts and is never authorization.
    """
    return _collect_with_test_dependencies(
        network_names=network_names,
        expected_filesystems=expected_filesystems,
        capacity_reader=lambda: read_sample(Path("/srv/max-postiz-e1")),
        socket_context=held_docker_socket,
        daemon_identity_reader=_daemon_identity,
        docker_json_reader=_read_docker_json,
        network_reader=read_docker_network,
        filesystem_reader=_measure_filesystem,
    )


def _collect_with_test_dependencies(
    *,
    network_names: Any,
    expected_filesystems: Any,
    capacity_reader: Callable[[], Mapping[str, Any]],
    socket_context: Callable[[Path], Any],
    daemon_identity_reader: Callable[..., dict],
    docker_json_reader: Callable[..., tuple[dict, dict]],
    network_reader: Callable[..., dict],
    filesystem_reader: Callable[[str, Sequence[str]], dict[str, Any]],
) -> dict[str, Any]:
    """Private callback seam used only by synthetic unit tests."""
    names = _canonical_network_names(network_names)
    policy_rows = _canonical_filesystem_policy(expected_filesystems)
    deadline = time.monotonic() + SAMPLE_DEADLINE_SECONDS

    def remaining_timeout() -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _fail("A22N_GUEST_SAMPLE_DEADLINE_EXCEEDED")
        return remaining

    try:
        capacity = capacity_reader()
        boot_id = capacity["boot_id"]
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise GuestReceiptSampleError("A22N_GUEST_SAMPLE_CAPACITY_UNAVAILABLE") from exc
    remaining_timeout()
    if not isinstance(boot_id, str) or not _UUID_RE.fullmatch(boot_id):
        _fail("A22N_GUEST_SAMPLE_GUEST_IDENTITY_INVALID")

    try:
        with socket_context(Path("/var/run/docker.sock"), deadline=deadline) as (socket_fd, held_identity):
            expected_peer = _peer(held_identity)
            if held_identity.get("boot_id") != boot_id:
                _fail("A22N_GUEST_SAMPLE_GUEST_IDENTITY_CHANGED")
            daemon_before = daemon_identity_reader(
                socket_fd, expected_peer=expected_peer, timeout=remaining_timeout(), deadline=deadline,
            )
            if type(daemon_before) is not dict:
                _fail("A22N_GUEST_SAMPLE_DOCKER_IDENTITY_INVALID")
            facts_before = _daemon_facts(
                socket_fd, expected_peer, docker_json_reader,
                timeout=remaining_timeout(), deadline=deadline,
            )
            if (daemon_before.get("daemon_id") != facts_before["daemon_id"]
                    or not any(facts_before["data_root"] in row["paths"] for row in policy_rows)):
                _fail("A22N_GUEST_SAMPLE_DOCKER_IDENTITY_CHANGED")

            try:
                first = {}
                for name in names:
                    first[name] = network_reader(
                        socket_fd, name, name, expected_peer=expected_peer,
                        timeout=remaining_timeout(), deadline=deadline,
                    )["id"]
                    remaining_timeout()
            except (KeyError, TypeError, AttributeError) as exc:
                raise GuestReceiptSampleError("A22N_GUEST_SAMPLE_NETWORK_IDS_INVALID") from exc
            if (not first or any(not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value)
                                 for value in first.values())):
                _fail("A22N_GUEST_SAMPLE_NETWORK_IDS_INVALID")
            try:
                second = {}
                for name in names:
                    second[name] = network_reader(
                        socket_fd, name, name, expected_peer=expected_peer,
                        timeout=remaining_timeout(), deadline=deadline,
                    )["id"]
                    remaining_timeout()
            except (KeyError, TypeError, AttributeError) as exc:
                raise GuestReceiptSampleError("A22N_GUEST_SAMPLE_NETWORK_IDS_INVALID") from exc
            if first != second:
                _fail("A22N_GUEST_SAMPLE_NETWORKS_CHANGED")
            facts_after = _daemon_facts(
                socket_fd, expected_peer, docker_json_reader,
                timeout=remaining_timeout(), deadline=deadline,
            )
            daemon_after = daemon_identity_reader(
                socket_fd, expected_peer=expected_peer, timeout=remaining_timeout(), deadline=deadline,
            )
            daemon_final = daemon_identity_reader(
                socket_fd, expected_peer=expected_peer, timeout=remaining_timeout(), deadline=deadline,
            )
            if (type(daemon_after) is not dict or type(daemon_final) is not dict
                    or facts_before != facts_after or daemon_before != daemon_after
                    or daemon_final != daemon_before):
                _fail("A22N_GUEST_SAMPLE_DOCKER_IDENTITY_CHANGED")

            # Measure every required filesystem while the same held Docker socket
            # still anchors the daemon identity used for the sample.
            rows = []
            for expected in policy_rows:
                try:
                    observed = filesystem_reader(
                        expected["mountpoint"], expected["paths"], remaining_timeout=remaining_timeout,
                    )
                    remaining_timeout()
                except (KeyError, TypeError, AttributeError) as exc:
                    raise GuestReceiptSampleError("A22N_GUEST_SAMPLE_FILESYSTEM_INVALID") from exc
                if type(observed) is not dict or set(observed) != {
                    "mountpoint", "mount_uuid", "device", "available_bytes", "available_inodes",
                }:
                    _fail("A22N_GUEST_SAMPLE_FILESYSTEM_INVALID")
                if (observed["mountpoint"] != expected["mountpoint"]
                        or observed["mount_uuid"] != expected["mount_uuid"]
                        or observed["device"] != expected["device"]):
                    _fail("A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_MISMATCH")
                rows.append({
                    "paths": expected["paths"], "mountpoint": observed["mountpoint"],
                    "mount_uuid": observed["mount_uuid"], "device": observed["device"],
                    "available_bytes": observed["available_bytes"],
                    "available_inodes": observed["available_inodes"],
                })

            try:
                networks_after_filesystems = {}
                for name in names:
                    networks_after_filesystems[name] = network_reader(
                        socket_fd, name, name, expected_peer=expected_peer,
                        timeout=remaining_timeout(), deadline=deadline,
                    )["id"]
                    remaining_timeout()
            except (KeyError, TypeError, AttributeError) as exc:
                raise GuestReceiptSampleError("A22N_GUEST_SAMPLE_NETWORK_IDS_INVALID") from exc
            if networks_after_filesystems != first:
                _fail("A22N_GUEST_SAMPLE_NETWORKS_CHANGED")
            facts_after_filesystems = _daemon_facts(
                socket_fd, expected_peer, docker_json_reader,
                timeout=remaining_timeout(), deadline=deadline,
            )
            daemon_after_filesystems = daemon_identity_reader(
                socket_fd, expected_peer=expected_peer, timeout=remaining_timeout(), deadline=deadline,
            )
            remaining_timeout()
            if (type(daemon_after_filesystems) is not dict
                    or facts_before != facts_after_filesystems
                    or daemon_before != daemon_after_filesystems):
                _fail("A22N_GUEST_SAMPLE_DOCKER_IDENTITY_CHANGED")
    except ComposeFDProbeError as exc:
        raise GuestReceiptSampleError(str(exc)) from exc
    remaining_timeout()
    sample = {
        "guest": {"vmid": 113, "boot_id": boot_id},
        "docker": {"daemon_id": facts_before["daemon_id"], "data_root": facts_before["data_root"]},
        "filesystems": rows,
    }
    try:
        normalized = _validate_sample(sample)
    except ValueError as exc:
        raise GuestReceiptSampleError("A22N_GUEST_SAMPLE_RECEIPT_SAMPLE_INVALID") from exc
    return {
        "schema": "a22n-vm113-guest-receipt-sample-v1",
        "runtime_authorized": False,
        "sample": {
            "guest": dict(normalized["guest"]),
            "docker": dict(normalized["docker"]),
            "filesystems": [
                {**dict(row), "paths": list(row["paths"])} for row in normalized["filesystems"]
            ],
        },
        "network_ids": dict(sorted(first.items())),
    }
