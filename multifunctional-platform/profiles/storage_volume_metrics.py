"""Export D11 byte and inode counters from explicitly pinned Linux mounts."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from storage_governance import _ID
from storage_governance_cli import _read_input
import storage_mount_identity as _mount_identity

_mount_id = _mount_identity._mount_id
_mount_path = _mount_identity._mount_path
_open_directory = _mount_identity._open_directory
_verified_mount = _mount_identity._verified_mount


_DEVICE = re.compile(r"(0|[1-9][0-9]{0,9}):(0|[1-9][0-9]{0,9})")
_EXT4_UUID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")


def _absolute_path(value: object) -> bool:
    return isinstance(value, str) and len(value) <= 4096 and (
        value == "/" or (
            value.startswith("/") and all(part not in {"", ".", ".."} for part in value[1:].split("/"))
            and all(ord(character) >= 32 for character in value)
        )
    )


def _measure(target: dict) -> dict:
    with _verified_mount(target) as (descriptor, _):
        fs = os.fstatvfs(descriptor)
    if (fs.f_frsize <= 0 or fs.f_blocks <= 0 or fs.f_files <= 0
            or not 0 <= fs.f_bavail <= fs.f_blocks or not 0 <= fs.f_favail <= fs.f_files):
        raise ValueError("STORAGE_MOUNT_COUNTERS_UNAVAILABLE")
    return {
        "volume_id": target["volume_id"], "mount_path": target["mount_path"], "consumers": target["consumers"],
        "mounted": True, "total_bytes": fs.f_blocks * fs.f_frsize, "free_bytes": fs.f_bavail * fs.f_frsize,
        "total_inodes": fs.f_files, "free_inodes": fs.f_favail,
    }


def collect_volume_metrics(layout: object) -> list[dict]:
    """Return one storage-snapshot volume row per distinct declared device."""
    return [_measure(target) for target in _validated_targets(layout).values()]


def _validated_targets(layout: object) -> dict[str, dict]:
    if not sys.platform.startswith("linux"):
        raise ValueError("STORAGE_MOUNT_LINUX_REQUIRED")
    if (not isinstance(layout, dict) or set(layout) != {"schema", "volumes"}
            or layout["schema"] != "storage-volume-layout-v1"
            or not isinstance(layout["volumes"], list) or not 1 <= len(layout["volumes"]) <= 64):
        raise ValueError("STORAGE_MOUNT_LAYOUT_INVALID")
    targets, devices, paths = {}, set(), set()
    for target in layout["volumes"]:
        if (not isinstance(target, dict) or set(target) != {
                "volume_id", "mount_path", "mount_root", "device", "consumers"}
                or not isinstance(target["volume_id"], str) or not _ID.fullmatch(target["volume_id"])
                or not _absolute_path(target["mount_path"]) or not _absolute_path(target["mount_root"])
                or not isinstance(target["device"], str) or not _DEVICE.fullmatch(target["device"])
                or not isinstance(target["consumers"], list) or not 1 <= len(target["consumers"]) <= 64
                or any(not isinstance(consumer, str) or not _ID.fullmatch(consumer) for consumer in target["consumers"])
                or len(set(target["consumers"])) != len(target["consumers"])):
            raise ValueError("STORAGE_MOUNT_LAYOUT_INVALID")
        if target["volume_id"] in targets or target["mount_path"] in paths or target["device"] in devices:
            raise ValueError("STORAGE_MOUNT_LAYOUT_DUPLICATE")
        targets[target["volume_id"]] = target
        paths.add(target["mount_path"])
        devices.add(target["device"])
    return targets


def _find_pinned_mount(path: str) -> dict:
    try:
        result = subprocess.run(
            ["findmnt", "--json", "--list", "--mountpoint", path,
             "--output", "TARGET,MAJ:MIN,FSROOT,FSTYPE,UUID"],
            check=True, capture_output=True, timeout=5,
        )
        matches = json.loads(result.stdout)["filesystems"]
        row, = matches
        if not isinstance(row, dict):
            raise ValueError
    except (OSError, subprocess.SubprocessError, ValueError, UnicodeError, KeyError, TypeError) as exc:
        raise ValueError("STORAGE_MOUNT_UUID_LOOKUP_UNAVAILABLE") from exc
    return row


def resolve_pinned_ext4_layout(layout: object) -> dict:
    """Prepare a boot-specific layout from independently pinned ext4 UUIDs."""
    if not sys.platform.startswith("linux"):
        raise ValueError("STORAGE_MOUNT_LINUX_REQUIRED")
    if (not isinstance(layout, dict) or set(layout) != {"schema", "volumes"}
            or layout["schema"] != "storage-volume-ext4-uuid-layout-v1"
            or not isinstance(layout["volumes"], list) or not 1 <= len(layout["volumes"]) <= 64):
        raise ValueError("STORAGE_MOUNT_UUID_LAYOUT_INVALID")
    resolved = {"schema": "storage-volume-layout-v1", "volumes": []}
    for pin in layout["volumes"]:
        if (not isinstance(pin, dict) or set(pin) != {
                "volume_id", "mount_path", "mount_root", "uuid", "consumers"}
                or not _absolute_path(pin["mount_path"]) or not _absolute_path(pin["mount_root"])
                or not isinstance(pin["uuid"], str) or not _EXT4_UUID.fullmatch(pin["uuid"])):
            raise ValueError("STORAGE_MOUNT_UUID_LAYOUT_INVALID")
        observed = _find_pinned_mount(pin["mount_path"])
        if (observed.get("target"), observed.get("fsroot"), observed.get("fstype"), observed.get("uuid")) != (
            pin["mount_path"], pin["mount_root"], "ext4", pin["uuid"],
        ):
            raise ValueError("STORAGE_MOUNT_IDENTITY_MISMATCH")
        resolved["volumes"].append({
            "volume_id": pin["volume_id"], "mount_path": pin["mount_path"], "mount_root": pin["mount_root"],
            "device": observed.get("maj:min"), "consumers": pin["consumers"],
        })
    for target in _validated_targets(resolved).values():
        with _verified_mount(target):
            pass
    return resolved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layout", type=Path, required=True)
    parser.add_argument("--resolve-pinned-ext4-layout", action="store_true")
    args = parser.parse_args(argv)
    try:
        layout = _read_input(args.layout.parent, args.layout.name)
        if args.resolve_pinned_ext4_layout:
            output = resolve_pinned_ext4_layout(layout)
        else:
            output = {"volumes": collect_volume_metrics(layout)}
    except (OSError, UnicodeError, json.JSONDecodeError):
        print("STORAGE_MOUNT_INPUT_OR_PATH_UNAVAILABLE", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
