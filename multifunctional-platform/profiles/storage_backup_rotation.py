"""Verify an isolated archive catalog and report backup rotation candidates."""

from __future__ import annotations

import argparse
from collections import Counter, deque
from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from cryptography.hazmat.primitives import serialization

from storage_coordinated_recovery import _FIELDS as _BOUNDARY_FIELDS
from storage_governance import _PROFILES
from storage_governance_runtime import _identity, _sha, _time
from storage_recovery_evidence import _RECEIPT_SCOPE, _read_receipt, _verify_artifact
from storage_snapshot_producer import _unique_pairs, _verify, canonical_json
from storage_snapshot_publish import _read_bytes
from storage_volume_metrics import _open_directory


_CATALOG_LIMIT = 4 * 1024 * 1024
_CATALOG_FIELDS = {
    "schema", "instance_id", "profile", "store_id", "revision", "issued_at", "expires_at",
    "synthetic_only", "retention_seconds", "objects", "signature",
}
_OBJECT_FIELDS = {
    "sha256", "byte_length", "created_at", "hold", "depends_on", "checkpoint_id", "restore",
}
_RESTORE_PINS = {"backup_receipt_sha256", "restore_receipt_sha256", "boundary_sha256"}
_INVALID = "STORAGE_BACKUP_CATALOG_INVALID"


def _check_restore_receipts(directory: int, row: dict, instance_id: str, profile: str) -> None:
    proof = row["restore"]
    backup_pin = proof["backup_receipt_sha256"]
    restore_pin = proof["restore_receipt_sha256"]
    boundary_pin = proof["boundary_sha256"]
    paths = Path(f"/proc/self/fd/{directory}")
    backup = _read_receipt(_read_bytes(paths / backup_pin, 1024 * 1024), backup_pin, _RECEIPT_SCOPE)
    restore = _read_receipt(
        _read_bytes(paths / restore_pin, 1024 * 1024), restore_pin,
        _RECEIPT_SCOPE | {"backup_receipt_sha256", "isolated", "paused"},
    )
    boundary = _read_receipt(_read_bytes(paths / boundary_pin, 1024 * 1024), boundary_pin, _BOUNDARY_FIELDS)
    if (backup["schema"] != "storage-backup-receipt-v1" or backup["state"] != "verified"
            or restore["schema"] != "storage-restore-receipt-v1" or restore["state"] != "passed"
            or restore["isolated"] is not True or restore["paused"] is not True
            or restore["backup_receipt_sha256"] != backup_pin or restore["verified_at"] != proof["verified_at"]
            or _time(backup["verified_at"], _INVALID) > _time(restore["verified_at"], _INVALID)
            or boundary["schema"] != "storage-checkpoint-boundary-v1"
            or (boundary["backup_sha256"], boundary["restore_sha256"]) != (backup_pin, restore_pin)
            or any((receipt["instance_id"], receipt["profile"], receipt["checkpoint_id"])
                   != (instance_id, profile, row["checkpoint_id"]) for receipt in (backup, restore, boundary))):
        raise ValueError("STORAGE_BACKUP_RESTORE_RECEIPT_MISMATCH")


def build_rotation_report(
    catalog_bytes: bytes, *, catalog_pin: str, key, key_id: str, instance_id: str,
    profile: str, store_id: str, objects_path: Path | None, now: datetime | None = None,
    _objects_descriptor: int | None = None, _staged_objects: dict[str, int] | None = None,
) -> dict:
    """Dry-run an exclusive synthetic store using an independently pinned signed catalog."""
    if not isinstance(catalog_bytes, bytes) or len(catalog_bytes) > _CATALOG_LIMIT:
        raise ValueError(_INVALID)
    digest = hashlib.sha256(catalog_bytes).hexdigest()
    if digest != _sha(catalog_pin, "STORAGE_BACKUP_CATALOG_PIN_MISMATCH"):
        raise ValueError("STORAGE_BACKUP_CATALOG_PIN_MISMATCH")
    catalog = json.loads(catalog_bytes, object_pairs_hook=_unique_pairs)
    _verify(catalog, key, key_id, "STORAGE_BACKUP_CATALOG_SIGNATURE_INVALID")
    if (set(catalog) != _CATALOG_FIELDS or catalog["schema"] != "storage-backup-catalog-v1"
            or catalog["synthetic_only"] is not True or profile not in _PROFILES
            or (catalog["instance_id"], catalog["profile"], catalog["store_id"]) !=
            (_identity(instance_id, _INVALID), profile, _identity(store_id, _INVALID))):
        raise ValueError("STORAGE_BACKUP_CATALOG_SCOPE_MISMATCH")
    if (type(catalog["revision"]) is not int or catalog["revision"] < 1
            or type(catalog["retention_seconds"]) is not int or catalog["retention_seconds"] < 1
            or not isinstance(catalog["objects"], list) or not 1 <= len(catalog["objects"]) <= 4096):
        raise ValueError(_INVALID)
    now = now or datetime.now(timezone.utc)
    issued = _time(catalog["issued_at"], _INVALID)
    expires = _time(catalog["expires_at"], _INVALID)
    if now.utcoffset() is None or not issued <= now < expires:
        raise ValueError("STORAGE_BACKUP_CATALOG_STALE")

    objects = {}
    created = {}
    references = Counter()
    checkpoints = set()
    proven = []
    for row in catalog["objects"]:
        if not isinstance(row, dict) or set(row) != _OBJECT_FIELDS:
            raise ValueError(_INVALID)
        name = _sha(row["sha256"], _INVALID)
        dependencies = row["depends_on"]
        if (name in objects or type(row["byte_length"]) is not int or row["byte_length"] < 1
                or type(row["hold"]) is not bool or not isinstance(dependencies, list)
                or len(dependencies) > 256):
            raise ValueError(_INVALID)
        if len({_sha(value, _INVALID) for value in dependencies}) != len(dependencies):
            raise ValueError(_INVALID)
        date = _time(row["created_at"], _INVALID)
        if date > issued:
            raise ValueError(_INVALID)
        checkpoint = row["checkpoint_id"]
        if checkpoint is not None:
            if _identity(checkpoint, _INVALID) in checkpoints:
                raise ValueError(_INVALID)
            checkpoints.add(checkpoint)
        restore = row["restore"]
        if restore is not None:
            if checkpoint is None or not isinstance(restore, dict) or set(restore) != _RESTORE_PINS | {"verified_at"}:
                raise ValueError(_INVALID)
            pins = {_sha(restore[field], _INVALID) for field in _RESTORE_PINS}
            restored_at = _time(restore["verified_at"], _INVALID)
            if len(pins) != len(_RESTORE_PINS) or not pins.issubset(dependencies) or not date <= restored_at <= issued:
                raise ValueError("STORAGE_BACKUP_RESTORE_EVIDENCE_INVALID")
            proven.append(name)
        objects[name] = row
        created[name] = date
        references.update(dependencies)
    if references.keys() - objects.keys():
        raise ValueError("STORAGE_BACKUP_DEPENDENCY_MISSING")

    unreferenced = {name for name in objects if not references[name]}
    pending = deque(unreferenced)
    processed = 0
    counts = references.copy()
    while pending:
        name = pending.popleft()
        processed += 1
        for dependency in objects[name]["depends_on"]:
            counts[dependency] -= 1
            if not counts[dependency]:
                pending.append(dependency)
    if processed != len(objects):
        raise ValueError("STORAGE_BACKUP_DEPENDENCY_CYCLE")

    if not proven:
        raise ValueError("STORAGE_BACKUP_PROVEN_COPY_REQUIRED")
    latest = max(created[name] for name in proven)
    anchors = {name for name in proven if created[name] == latest}
    keep = anchors | {
        name for name, row in objects.items()
        if row["hold"] or (now - created[name]).total_seconds() < catalog["retention_seconds"]
    }
    pending.extend(keep)
    while pending:
        for dependency in objects[pending.popleft()]["depends_on"]:
            if dependency not in keep:
                keep.add(dependency)
                pending.append(dependency)

    directory = (_open_directory(str(objects_path)) if _objects_descriptor is None
                 else nullcontext(_objects_descriptor))
    with directory as descriptor:
        staged = _staged_objects or {}
        if staged.keys() & objects.keys():
            raise ValueError("STORAGE_BACKUP_PENDING_OBJECT_REFERENCED")
        # Check both sides. A hidden or unindexed file may be another backup.
        original_directory = os.fstat(descriptor)
        with os.scandir(descriptor) as entries:
            seen = set()
            for entry in entries:
                if entry.name in staged:
                    _verify_artifact(descriptor, {
                        "artifact": entry.name, "sha256": entry.name, "byte_length": staged[entry.name],
                    })
                    continue
                if entry.name not in objects:
                    raise ValueError("STORAGE_BACKUP_OBJECT_INVENTORY_MISMATCH")
                seen.add(entry.name)
        if seen != objects.keys():
            raise ValueError("STORAGE_BACKUP_OBJECT_INVENTORY_MISMATCH")
        for name, row in objects.items():
            _verify_artifact(descriptor, {"artifact": name, "sha256": name, "byte_length": row["byte_length"]})
        for name in proven:
            _check_restore_receipts(descriptor, objects[name], instance_id, profile)
        final_directory = os.fstat(descriptor)
        if (original_directory.st_ctime_ns, original_directory.st_mtime_ns) != (
            final_directory.st_ctime_ns, final_directory.st_mtime_ns,
        ):
            raise ValueError("STORAGE_BACKUP_OBJECT_INVENTORY_CHANGED")

    report = {
        "schema": "storage-backup-rotation-report-v1", "instance_id": instance_id, "profile": profile,
        "store_id": store_id, "catalog_revision": catalog["revision"], "catalog_sha256": digest,
        "catalog_expires_at": catalog["expires_at"], "latest_proven_copies": sorted(anchors),
        "protected_objects": sorted(keep),
        "candidates": [
            {"sha256": name, "byte_length": objects[name]["byte_length"]}
            for name in sorted(unreferenced - keep)
        ],
        "apply_allowed": False,
    }
    return {**report, "report_sha256": hashlib.sha256(canonical_json(report)).hexdigest()}


def verify_catalog_predecessor(catalog_bytes: bytes, *, catalog_pin: str, now: datetime,
                               staged_objects: dict[str, int], **scope) -> dict:
    """Verify historical signed state for an append, never for a removal decision."""
    catalog = json.loads(catalog_bytes, object_pairs_hook=_unique_pairs)
    if not isinstance(catalog, dict):
        raise ValueError(_INVALID)
    issued = _time(catalog.get("issued_at"), _INVALID)
    if now.utcoffset() is None or issued > now:
        raise ValueError("STORAGE_BACKUP_CATALOG_STALE")
    build_rotation_report(catalog_bytes, catalog_pin=catalog_pin, now=issued, _staged_objects=staged_objects, **scope)
    return catalog


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("catalog", "key", "objects"):
        parser.add_argument("--" + name, required=True, type=Path)
    for name in ("catalog-sha256", "key-id", "instance", "profile", "store"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args(argv)
    try:
        if not sys.platform.startswith("linux"):
            raise ValueError("STORAGE_BACKUP_ROTATION_LINUX_REQUIRED")
        result = build_rotation_report(
            _read_bytes(args.catalog, _CATALOG_LIMIT), catalog_pin=args.catalog_sha256,
            key=serialization.load_pem_public_key(_read_bytes(args.key, 4096)),
            key_id=args.key_id, instance_id=args.instance, profile=args.profile, store_id=args.store,
            objects_path=args.objects,
        )
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        message = str(exc)
        print(message if re.fullmatch(r"STORAGE_[A-Z0-9_]+", message) else "STORAGE_BACKUP_ROTATION_FAILED",
              file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
