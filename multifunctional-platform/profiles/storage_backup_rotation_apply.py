"""Apply one independently approved backup rotation to a disposable archive store."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from cryptography.hazmat.primitives import serialization

from storage_backup_rotation import _CATALOG_LIMIT, build_rotation_report
from storage_governance_runtime import _sha, _time
from storage_snapshot_producer import _unique_pairs, canonical_json
from storage_snapshot_publish import _read_bytes, _replace_document
from storage_volume_metrics import _mount_id, _open_directory


_APPROVAL_FIELDS = {
    "schema", "instance_id", "profile", "store_id", "report_sha256", "object_sha256",
    "catalog_sha256", "successor_sha256",
}
_PENDING = "rotation.pending.json"
_CATALOG = "catalog.json"
_ROOT = "rotation-store.json"
_INVALID = "STORAGE_BACKUP_ROTATION_APPROVAL_INVALID"


@contextmanager
def _lock_store(directory: Path):
    import fcntl

    with _open_directory(str(directory)) as root:
        try:
            fcntl.flock(root, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("STORAGE_BACKUP_ROTATION_BUSY") from None
        objects = os.open("objects", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=root)
        try:
            if _mount_id(objects) != _mount_id(root):
                raise ValueError("STORAGE_BACKUP_ROTATION_STORE_MISMATCH")
            yield root, objects
        finally:
            os.close(objects)


def _document(raw: bytes) -> dict:
    value = json.loads(raw, object_pairs_hook=_unique_pairs)
    if not isinstance(value, dict):
        raise ValueError(_INVALID)
    return value


def _optional_json(path: Path) -> dict | None:
    try:
        return _document(_read_bytes(path, 8192))
    except FileNotFoundError:
        return None


def _check_successor(previous: dict, successor: dict, selected: str) -> None:
    """The authority may remove one row and advance issuance, never change surviving rows."""
    changing = {"objects", "signature", "revision", "issued_at", "expires_at"}
    stable = {name: value for name, value in previous.items() if name not in changing}
    if (stable != {name: value for name, value in successor.items() if name not in changing}
            or successor["revision"] != previous["revision"] + 1
            or _time(successor["issued_at"], _INVALID) < _time(previous["issued_at"], _INVALID)
            or successor["objects"] != [row for row in previous["objects"] if row["sha256"] != selected]):
        raise ValueError("STORAGE_BACKUP_ROTATION_SUCCESSOR_MISMATCH")


def _check_expiry(payload: bytes, now: datetime | None) -> None:
    if (now or datetime.now(timezone.utc)) >= _time(_document(payload)["expires_at"], _INVALID):
        raise ValueError("STORAGE_BACKUP_CATALOG_STALE")


def apply_rotation(
    *, directory: Path, approval_bytes: bytes, approval_pin: str, successor_bytes: bytes,
    key, key_id: str, instance_id: str, profile: str, store_id: str, now: datetime | None = None,
) -> dict:
    """Revalidate the exact approved action and finish it idempotently after interruption."""
    if not sys.platform.startswith("linux"):
        raise ValueError("STORAGE_BACKUP_ROTATION_LINUX_REQUIRED")
    if (not isinstance(approval_bytes, bytes) or len(approval_bytes) > 8192
            or hashlib.sha256(approval_bytes).hexdigest() != _sha(approval_pin, _INVALID)):
        raise ValueError(_INVALID)
    approval = _document(approval_bytes)
    scope = {"instance_id": instance_id, "profile": profile, "store_id": store_id}
    if (set(approval) != _APPROVAL_FIELDS or approval["schema"] != "storage-backup-rotation-approval-v1"
            or any(approval[name] != value for name, value in scope.items())):
        raise ValueError(_INVALID)
    for field in ("report_sha256", "object_sha256", "catalog_sha256", "successor_sha256"):
        _sha(approval[field], _INVALID)
    if (not isinstance(successor_bytes, bytes) or len(successor_bytes) > _CATALOG_LIMIT
            or hashlib.sha256(successor_bytes).hexdigest() != approval["successor_sha256"]
            or approval["catalog_sha256"] == approval["successor_sha256"]):
        raise ValueError("STORAGE_BACKUP_ROTATION_SUCCESSOR_MISMATCH")

    object_name = approval["object_sha256"]
    operation = {"approval_sha256": approval_pin, **{name: approval[name] for name in sorted(
        _APPROVAL_FIELDS - {"schema"},
    )}}
    receipt_name = f"rotation-{approval_pin}.json"
    with _lock_store(directory) as (root, objects):
        anchored = Path(f"/proc/self/fd/{root}")
        if _optional_json(anchored / _ROOT) != {"schema": "storage-backup-rotation-store-v1", **scope,
                                               "synthetic_only": True}:
            raise ValueError("STORAGE_BACKUP_ROTATION_STORE_MISMATCH")
        # A conflicting intent must be resolved before another write can start.
        pending = _optional_json(anchored / _PENDING)
        if pending is not None and (
            set(pending) != {*operation, "byte_length"} or type(pending["byte_length"]) is not int
            or pending["byte_length"] < 1 or any(pending[name] != value for name, value in operation.items())
        ):
            raise ValueError("STORAGE_BACKUP_ROTATION_PENDING_MISMATCH")
        receipt = _optional_json(anchored / receipt_name)
        if receipt is not None:
            if (set(receipt) != {*operation, "byte_length", "schema"} or
                any(receipt[name] != value for name, value in operation.items()) or
                receipt["schema"] != "storage-backup-rotation-receipt-v1" or
                type(receipt["byte_length"]) is not int or receipt["byte_length"] < 1 or
                (pending is not None and receipt["byte_length"] != pending["byte_length"])):
                raise ValueError("STORAGE_BACKUP_ROTATION_RECEIPT_MISMATCH")
            if pending is not None:
                os.unlink(_PENDING, dir_fd=root)
                os.fsync(root)
            return receipt

        current_bytes = _read_bytes(anchored / _CATALOG, _CATALOG_LIMIT)
        current_pin = hashlib.sha256(current_bytes).hexdigest()
        observed_at = now or datetime.now(timezone.utc)
        context = dict(**scope, key=key, key_id=key_id, objects_path=None, now=observed_at,
                       _objects_descriptor=objects)
        if current_pin == approval["catalog_sha256"]:
            report = build_rotation_report(current_bytes, catalog_pin=current_pin, **context)
            selected = next((row for row in report["candidates"] if row["sha256"] == object_name), None)
            if report["report_sha256"] != approval["report_sha256"] or selected is None:
                raise ValueError("STORAGE_BACKUP_ROTATION_REPORT_MISMATCH")
            intent = {**operation, "byte_length": selected["byte_length"]}
            if pending is not None and pending != intent:
                raise ValueError("STORAGE_BACKUP_ROTATION_PENDING_MISMATCH")
            build_rotation_report(successor_bytes, catalog_pin=approval["successor_sha256"],
                                  _staged_objects={object_name: selected["byte_length"]}, **context)
            _check_successor(_document(current_bytes), _document(successor_bytes), object_name)
            if pending is None:
                _replace_document(anchored, _PENDING, canonical_json(intent))
            _check_expiry(current_bytes, now)
            _check_expiry(successor_bytes, now)
            _replace_document(anchored, _CATALOG, successor_bytes)
        elif current_pin == approval["successor_sha256"] and pending is not None:
            intent = pending
            build_rotation_report(successor_bytes, catalog_pin=current_pin, **context,
                                  _staged_objects={object_name: intent["byte_length"]})
        else:
            raise ValueError("STORAGE_BACKUP_ROTATION_CATALOG_CHANGED")

        # The successor is durable and every survivor has been read back. The
        # extra object may already be absent after interruption following unlink.
        os.fsync(root)
        _check_expiry(successor_bytes, now)
        try:
            os.unlink(object_name, dir_fd=objects)
        except FileNotFoundError:
            pass
        os.fsync(objects)
        receipt = {"schema": "storage-backup-rotation-receipt-v1", **intent}
        _replace_document(anchored, receipt_name, canonical_json(receipt))
        os.unlink(_PENDING, dir_fd=root)
        os.fsync(root)
        return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("directory", "approval", "successor", "key"):
        parser.add_argument("--" + name, required=True, type=Path)
    for name in ("approval-sha256", "key-id", "instance", "profile", "store"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args(argv)
    try:
        if not sys.platform.startswith("linux"):
            raise ValueError("STORAGE_BACKUP_ROTATION_LINUX_REQUIRED")
        receipt = apply_rotation(
            directory=args.directory, approval_bytes=_read_bytes(args.approval, 8192),
            approval_pin=args.approval_sha256, successor_bytes=_read_bytes(args.successor, _CATALOG_LIMIT),
            key=serialization.load_pem_public_key(_read_bytes(args.key, 4096)),
            key_id=args.key_id, instance_id=args.instance, profile=args.profile, store_id=args.store,
        )
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        reason = str(exc)
        print(reason if re.fullmatch(r"STORAGE_[A-Z0-9_]+", reason) else "STORAGE_BACKUP_ROTATION_FAILED",
              file=sys.stderr)
        return 2
    print(json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
