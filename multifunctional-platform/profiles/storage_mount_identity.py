"""Lightweight Linux mount identity checks shared by storage adapters.

These helpers use descriptor-bound `/proc` metadata and have no dependency on
the storage CLI or the external `findmnt` utility.
"""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import re


_ESCAPE = re.compile(rb"\\(040|011|012|134)")


@contextmanager
def _open_directory(path: str):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
    descriptor = os.open("/", flags)
    try:
        for component in path[1:].split("/") if path != "/" else ():
            child = os.open(component, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        yield descriptor
    finally:
        os.close(descriptor)


def _mount_id(descriptor: int) -> bytes:
    fields = Path(f"/proc/self/fdinfo/{descriptor}").read_bytes().splitlines()
    ids = [line.partition(b":")[2].strip() for line in fields if line.startswith(b"mnt_id:")]
    if len(ids) != 1 or not ids[0].isdigit():
        raise ValueError("STORAGE_MOUNT_ID_UNAVAILABLE")
    return ids[0]


def _mount_path(value: bytes) -> str:
    return os.fsdecode(_ESCAPE.sub(lambda match: bytes([int(match[1], 8)]), value))


def _require_readonly_mount(row: list[bytes], target: dict) -> None:
    if "read_only" not in target:
        return
    if target["read_only"] is not True:
        raise ValueError("STORAGE_MOUNT_READ_ONLY_PIN_INVALID")
    if len(row) < 6 or b"ro" not in row[5].split(b","):
        raise ValueError("STORAGE_MOUNT_READ_ONLY_REQUIRED")


@contextmanager
def _verified_mount(target: dict):
    path = target["mount_path"]
    with _open_directory(path) as descriptor:
        mount_id = _mount_id(descriptor)
        mountinfo = Path("/proc/self/mountinfo").read_bytes().splitlines()
        rows = [line.split(b" ") for line in mountinfo if line.startswith(mount_id + b" ")]
        if len(rows) != 1 or len(rows[0]) < 10:
            raise ValueError("STORAGE_MOUNT_ID_UNAVAILABLE")
        _, _, device, root, mountpoint, *_ = rows[0]
        _require_readonly_mount(rows[0], target)
        if _mount_path(mountpoint) != path:
            raise ValueError("STORAGE_MOUNT_REQUIRED")
        if device != target["device"].encode() or _mount_path(root) != target["mount_root"]:
            raise ValueError("STORAGE_MOUNT_IDENTITY_MISMATCH")
        opened_stat = os.fstat(descriptor)
        if f"{os.major(opened_stat.st_dev)}:{os.minor(opened_stat.st_dev)}".encode() != device:
            raise ValueError("STORAGE_MOUNT_IDENTITY_MISMATCH")
        yield descriptor, mount_id
        with _open_directory(path) as reopened:
            current = os.fstat(reopened)
            if _mount_id(reopened) != mount_id or not os.path.samestat(opened_stat, current):
                raise ValueError("STORAGE_MOUNT_CHANGED")
