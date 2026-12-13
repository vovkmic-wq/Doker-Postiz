"""Measure allocated blocks and unique inodes within scoped Linux component paths."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import stat
import sys
import time

from storage_governance import _REQUIRED_COMPONENTS
from storage_governance_cli import _read_input
from storage_volume_metrics import _absolute_path, _mount_id, _open_directory, _validated_targets, _verified_mount


def _measure_component(
    path: str, target: dict, max_entries: int, deadline: float,
    *, visited_inodes: set[tuple[int, int]] | None = None,
) -> tuple[int, int]:
    class DirectoryChanged(ValueError):
        pass

    visited = set()
    bytes_used = entries = 0
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
    entry_flags = os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW

    def account(descriptor: int, mount_id: bytes):
        nonlocal entries, bytes_used
        entries += 1
        if entries > max_entries or time.monotonic() >= deadline:
            raise ValueError("STORAGE_COMPONENT_SCAN_LIMIT")
        if _mount_id(descriptor) != mount_id:
            raise ValueError("STORAGE_COMPONENT_MOUNT_BOUNDARY")
        metadata = os.fstat(descriptor)
        identity = (metadata.st_dev, metadata.st_ino)
        if identity not in visited and (visited_inodes is None or identity not in visited_inodes):
            visited.add(identity)
            bytes_used += metadata.st_blocks * 512
        return metadata

    def walk(directory: int, mount_id: bytes, metadata, depth: int) -> None:
        if depth > 64:
            raise ValueError("STORAGE_COMPONENT_SCAN_LIMIT")
        with os.scandir(directory) as scan:
            for entry in scan:
                descriptor = os.open(entry.name, entry_flags, dir_fd=directory)
                try:
                    child = account(descriptor, mount_id)
                    if stat.S_ISDIR(child.st_mode):
                        subdirectory = os.open(".", directory_flags, dir_fd=descriptor)
                        try:
                            walk(subdirectory, mount_id, child, depth + 1)
                        finally:
                            os.close(subdirectory)
                finally:
                    os.close(descriptor)
        current = os.fstat(directory)
        if (metadata.st_mtime_ns, metadata.st_ctime_ns) != (current.st_mtime_ns, current.st_ctime_ns):
            raise DirectoryChanged("STORAGE_COMPONENT_CHANGED")

    with _verified_mount(target) as (_, mount_id), _open_directory(path) as directory:
        # A fresh open file description resets the directory cursor. Both
        # attempts share the entry limit, deadline and pinned root descriptor.
        if _mount_id(directory) != mount_id:
            raise ValueError("STORAGE_COMPONENT_MOUNT_BOUNDARY")
        original = os.fstat(directory)
        for attempt in range(2):
            with _open_directory(path) as scan_root:
                metadata = account(scan_root, mount_id)
                if not os.path.samestat(original, metadata):
                    raise ValueError("STORAGE_COMPONENT_CHANGED")
                try:
                    walk(scan_root, mount_id, metadata, 0)
                except DirectoryChanged:
                    if attempt:
                        raise
                    visited.clear()
                    bytes_used = 0
                    continue
            with _open_directory(path) as reopened:
                if _mount_id(reopened) != mount_id or not os.path.samestat(original, os.fstat(reopened)):
                    raise ValueError("STORAGE_COMPONENT_CHANGED")
            break
    if time.monotonic() >= deadline:
        raise ValueError("STORAGE_COMPONENT_SCAN_LIMIT")
    if visited_inodes is not None:
        visited_inodes.update(visited)
    return bytes_used, len(visited)


def collect_component_metrics(layout: object, *, max_entries: int, budget_seconds: int,
                              policy_mount_paths: dict[str, str] | None = None) -> list[dict]:
    """Return one row per declared component, with no partial counters on scan failure."""
    if (not isinstance(layout, dict) or set(layout) != {"schema", "volumes", "components"}
            or not isinstance(layout["schema"], str)
            or layout["schema"] not in {"storage-component-layout-v1", "storage-component-layout-v2"}
            or not isinstance(layout["components"], list) or not 1 <= len(layout["components"]) <= 9
            or type(max_entries) is not int or not 1 <= max_entries <= 1_000_000
            or type(budget_seconds) is not int or not 1 <= budget_seconds <= 300):
        raise ValueError("STORAGE_COMPONENT_LAYOUT_INVALID")
    schema = layout["schema"]
    targets = _validated_targets({"schema": "storage-volume-layout-v1", "volumes": layout["volumes"]})
    if policy_mount_paths is not None and (
            schema != "storage-component-layout-v2" or set(policy_mount_paths) != set(targets)
            or any(not _absolute_path(path) for path in policy_mount_paths.values())):
        raise ValueError("STORAGE_COMPONENT_POLICY_MOUNTS_INVALID")
    seen = set()
    deadline = time.monotonic() + budget_seconds
    rows = []
    for component in layout["components"]:
        base_fields = {"component_id", "volume_id", "path"}
        valid_shape = isinstance(component, dict) and (
            set(component) == base_fields
            or schema == "storage-component-layout-v2" and set(component) == base_fields | {"scan_mount"}
        )
        if (not valid_shape
                or not isinstance(component["component_id"], str)
                or component["component_id"] not in _REQUIRED_COMPONENTS or component["component_id"] in seen
                or not isinstance(component["volume_id"], str) or component["volume_id"] not in targets
                or not _absolute_path(component["path"])):
            raise ValueError("STORAGE_COMPONENT_LAYOUT_INVALID")
        volume_target = targets[component["volume_id"]]
        target = volume_target
        mount = volume_target["mount_path"]
        path = component["path"]
        if "scan_mount" in component:
            scan_mount = component["scan_mount"]
            base_scan_fields = {"mount_path", "mount_root", "device"}
            valid_scan_fields = isinstance(scan_mount, dict) and (
                set(scan_mount) == base_scan_fields
                or frozenset(scan_mount) in {frozenset(base_scan_fields | {"policy_root"}),
                                             frozenset(base_scan_fields | {"read_only"}),
                                             frozenset(base_scan_fields | {"policy_root", "read_only"})}
            )
            if (not valid_scan_fields
                    or not _absolute_path(scan_mount["mount_path"])
                    or not _absolute_path(scan_mount["mount_root"])
                    or "policy_root" in scan_mount and not _absolute_path(scan_mount["policy_root"])
                    or "read_only" in scan_mount and scan_mount["read_only"] is not True):
                raise ValueError("STORAGE_COMPONENT_SCAN_MOUNT_INVALID")
            if scan_mount["device"] != volume_target["device"]:
                raise ValueError("STORAGE_COMPONENT_SCAN_DEVICE_MISMATCH")
            target = {
                **volume_target,
                "mount_path": scan_mount["mount_path"],
                "mount_root": scan_mount["mount_root"],
                "device": scan_mount["device"],
            }
            if scan_mount.get("read_only") is True:
                target["read_only"] = True
            mount = scan_mount["mount_path"]
        if path != mount and not path.startswith(mount.rstrip("/") + "/"):
            raise ValueError("STORAGE_COMPONENT_OUTSIDE_MOUNT")
        report_row = {key: value for key, value in component.items() if key != "scan_mount"}
        if "scan_mount" in component and "policy_root" in scan_mount and scan_mount.get("read_only") is True:
            owner_path = (volume_target["mount_path"] if policy_mount_paths is None
                          else policy_mount_paths[component["volume_id"]])
            owner_mount = owner_path.rstrip("/")
            policy_path = scan_mount["policy_root"]
            if policy_path != owner_path and not policy_path.startswith(owner_mount + "/"):
                raise ValueError("STORAGE_COMPONENT_POLICY_PATH_OUTSIDE_MOUNT")
            if policy_mount_paths is not None:
                scoped_root = owner_mount + scan_mount["mount_root"].rstrip("/")
                if policy_path != (scoped_root or "/") or path != scan_mount["mount_path"]:
                    raise ValueError("STORAGE_COMPONENT_POLICY_PATH_BINDING_MISMATCH")
            report_row["path"] = policy_path
        seen.add(component["component_id"])
        try:
            if "scan_mount" in component:
                # Bind and owner are separately verified; they must resolve to
                # the same pinned device even when the owner root is not traversable.
                with _verified_mount(volume_target):
                    allocated_bytes, inodes = _measure_component(path, target, max_entries, deadline)
            else:
                allocated_bytes, inodes = _measure_component(path, target, max_entries, deadline)
        except (OSError, ValueError):
            rows.append({**report_row, "state": "unavailable", "bytes": None, "inodes": None})
        else:
            rows.append({**report_row, "state": "measured", "bytes": allocated_bytes, "inodes": inodes})
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layout", type=Path, required=True)
    parser.add_argument("--max-entries", type=int, default=100_000)
    parser.add_argument("--budget-seconds", type=int, default=30)
    args = parser.parse_args(argv)
    try:
        layout = _read_input(args.layout.parent, args.layout.name)
        rows = collect_component_metrics(layout, max_entries=args.max_entries, budget_seconds=args.budget_seconds)
    except (OSError, UnicodeError, json.JSONDecodeError):
        print("STORAGE_COMPONENT_INPUT_UNAVAILABLE", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps({"components": rows}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
