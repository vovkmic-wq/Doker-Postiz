"""Publish one signed catalog extension to a disposable archive store."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from cryptography.hazmat.primitives import serialization

from storage_backup_rotation import _CATALOG_LIMIT, build_rotation_report, verify_catalog_predecessor
from storage_backup_rotation_apply import _CATALOG, _PENDING, _ROOT, _document, _lock_store, _optional_json
from storage_governance_runtime import _sha, _time
from storage_snapshot_publish import _read_bytes, _replace_document


_STALE = "STORAGE_BACKUP_CATALOG_STALE"


def publish_catalog_append(
    *, directory: Path, previous_bytes: bytes, previous_pin: str, successor_bytes: bytes, successor_pin: str,
    key, key_id: str, instance_id: str, profile: str, store_id: str,
    clock=lambda: datetime.now(timezone.utc),
) -> dict:
    """Compare and replace the catalog only after verifying all existing and staged objects."""
    for payload, pin in ((previous_bytes, previous_pin), (successor_bytes, successor_pin)):
        if (not isinstance(payload, bytes) or len(payload) > _CATALOG_LIMIT
                or hashlib.sha256(payload).hexdigest() != _sha(pin, "STORAGE_BACKUP_CATALOG_PIN_MISMATCH")):
            raise ValueError("STORAGE_BACKUP_CATALOG_PIN_MISMATCH")
    scope = {"instance_id": instance_id, "profile": profile, "store_id": store_id}
    with _lock_store(directory) as (root, objects):
        anchored = Path(f"/proc/self/fd/{root}")
        if _optional_json(anchored / _ROOT) != {"schema": "storage-backup-rotation-store-v1", **scope,
                                               "synthetic_only": True}:
            raise ValueError("STORAGE_BACKUP_ROTATION_STORE_MISMATCH")
        if _optional_json(anchored / _PENDING) is not None:
            raise ValueError("STORAGE_BACKUP_ROTATION_PENDING_MISMATCH")
        current_pin = hashlib.sha256(_read_bytes(anchored / _CATALOG, _CATALOG_LIMIT)).hexdigest()
        if current_pin not in {previous_pin, successor_pin}:
            raise ValueError("STORAGE_BACKUP_ROTATION_CATALOG_CHANGED")

        now = clock()
        context = dict(**scope, key=key, key_id=key_id, objects_path=None, _objects_descriptor=objects)
        build_rotation_report(successor_bytes, catalog_pin=successor_pin, now=now, **context)
        successor = _document(successor_bytes)
        previous = _document(previous_bytes)
        if not isinstance(previous.get("objects"), list):
            raise ValueError("STORAGE_BACKUP_CATALOG_INVALID")
        old_count = len(previous["objects"])
        if successor["objects"][:old_count] != previous["objects"]:
            raise ValueError("STORAGE_BACKUP_CATALOG_APPEND_MISMATCH")
        staged = successor["objects"][old_count:]
        previous = verify_catalog_predecessor(
            previous_bytes, catalog_pin=previous_pin, now=now,
            staged_objects={row["sha256"]: row["byte_length"] for row in staged}, **context,
        )
        stable_fields = set(successor) - {"objects", "signature", "revision", "issued_at", "expires_at"}
        new_anchors = [row for row in staged if row["restore"] is not None]
        if (len(new_anchors) != 1 or successor["revision"] != previous["revision"] + 1
                or any(previous[name] != successor[name] for name in stable_fields)
                or _time(successor["issued_at"], _STALE) < _time(previous["issued_at"], _STALE)):
            raise ValueError("STORAGE_BACKUP_CATALOG_APPEND_MISMATCH")
        anchor, = new_anchors
        if any(row["sha256"] != anchor["sha256"] and row["sha256"] not in anchor["depends_on"] for row in staged):
            raise ValueError("STORAGE_BACKUP_CATALOG_APPEND_MISMATCH")

        if current_pin == previous_pin:
            if clock() >= _time(successor["expires_at"], _STALE):
                raise ValueError(_STALE)
            _replace_document(anchored, _CATALOG, successor_bytes)
        else:
            os.fsync(root)
        return {
            "schema": "storage-backup-catalog-publish-receipt-v1", **scope, "catalog_revision": successor["revision"],
            "previous_sha256": previous_pin, "catalog_sha256": successor_pin, "archive_sha256": anchor["sha256"],
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("directory", "previous", "successor", "key"):
        parser.add_argument("--" + name, required=True, type=Path)
    for name in ("previous-sha256", "successor-sha256", "key-id", "instance", "profile", "store"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args(argv)
    try:
        if not sys.platform.startswith("linux"):
            raise ValueError("STORAGE_BACKUP_ROTATION_LINUX_REQUIRED")
        receipt = publish_catalog_append(
            directory=args.directory, previous_bytes=_read_bytes(args.previous, _CATALOG_LIMIT),
            previous_pin=args.previous_sha256, successor_bytes=_read_bytes(args.successor, _CATALOG_LIMIT),
            successor_pin=args.successor_sha256, key_id=args.key_id, instance_id=args.instance,
            profile=args.profile, store_id=args.store,
            key=serialization.load_pem_public_key(_read_bytes(args.key, 4096)),
        )
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        reason = str(exc)
        print(reason if re.fullmatch(r"STORAGE_[A-Z0-9_]+", reason) else "STORAGE_BACKUP_CATALOG_PUBLISH_FAILED",
              file=sys.stderr)
        return 2
    print(json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
