"""Verify capacity on the exact Linux mount used for D10 staging."""

from contextlib import contextmanager
import hashlib
import os
from pathlib import Path

from source_bundle import _json_without_duplicate_keys, _read_regular_bounded
from storage_volume_metrics import _mount_id, _open_directory, _validated_targets, _verified_mount


_FIELDS = {"schema", "volume", "reserve_free_bytes", "reserve_free_inodes"}
FIXTURE_ARCHIVE_CAP = 32 * 1024 * 1024


def load_destination_budget(path: Path, expected_sha256: str) -> dict:
    raw = _read_regular_bounded(path, 64 * 1024, too_large_code="STORAGE_ARCHIVE_DESTINATION_BUDGET_INVALID")
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("STORAGE_ARCHIVE_DESTINATION_BUDGET_PIN_MISMATCH")
    document = _json_without_duplicate_keys(raw)
    if (not isinstance(document, dict) or set(document) != _FIELDS
            or document["schema"] != "storage-checkpoint-destination-budget-v1"
            or any(type(document[field]) is not int or document[field] < 0
                   for field in ("reserve_free_bytes", "reserve_free_inodes"))):
        raise ValueError("STORAGE_ARCHIVE_DESTINATION_BUDGET_INVALID")
    _validated_targets({"schema": "storage-volume-layout-v1", "volumes": [document["volume"]]})
    return document


def _check_reserves(fs, budget: dict, sizes, directories: int) -> None:
    if (fs.f_frsize <= 0 or fs.f_blocks <= 0 or fs.f_files <= 0
            or not 0 <= fs.f_bavail <= fs.f_blocks or not 0 <= fs.f_favail <= fs.f_files):
        raise ValueError("STORAGE_ARCHIVE_DESTINATION_COUNTERS_UNAVAILABLE")
    blocks = directories + sum((size + fs.f_frsize - 1) // fs.f_frsize for size in sizes)
    if fs.f_bavail * fs.f_frsize < blocks * fs.f_frsize + budget["reserve_free_bytes"]:
        raise ValueError("STORAGE_ARCHIVE_DESTINATION_BYTES_INSUFFICIENT")
    if fs.f_favail < len(sizes) + directories + budget["reserve_free_inodes"]:
        raise ValueError("STORAGE_ARCHIVE_DESTINATION_INODES_INSUFFICIENT")


@contextmanager
def checkpoint_destination(destination: Path, budget: dict | None):
    """Keep staged writes anchored to a verified directory even after a mount change."""
    if budget is None:
        yield destination, lambda *_: None
        return
    target = budget["volume"]
    parent = destination.parent.absolute()
    if (not parent.is_relative_to(Path(target["mount_path"]))
            or parent.resolve(strict=True) != parent or destination.name in {"", ".", ".."}):
        raise ValueError("STORAGE_ARCHIVE_DESTINATION_SCOPE_INVALID")
    with _verified_mount(target) as (_, mount_id), _open_directory(str(parent)) as descriptor:
        original = os.fstat(descriptor)
        if _mount_id(descriptor) != mount_id:
            raise ValueError("STORAGE_ARCHIVE_DESTINATION_MOUNT_CHANGED")

        def check(sizes=(), directories=0):
            with _open_directory(str(parent)) as visible:
                if (_mount_id(visible) != mount_id or not os.path.samestat(original, os.fstat(visible))):
                    raise ValueError("STORAGE_ARCHIVE_DESTINATION_MOUNT_CHANGED")
            _check_reserves(os.fstatvfs(descriptor), budget, sizes, directories)

        yield Path(f"/proc/self/fd/{descriptor}") / destination.name, check
