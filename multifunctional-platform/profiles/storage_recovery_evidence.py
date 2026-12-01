"""Verify an exact archived checkpoint and its matched isolated restore receipt."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import sys

from max_postiz_agent.config import AgentError, parse_json

from storage_governance import _ID, _PROFILES, _SHA256
from storage_governance_runtime import _time
from storage_snapshot_publish import _read_bytes
from storage_volume_metrics import _absolute_path, _open_directory


_RECEIPT_SCOPE = {"schema", "instance_id", "profile", "checkpoint_id", "verified_at", "state", "components"}
_BACKUP_COMPONENT_FIELDS = {"component_id", "artifact", "byte_length", "sha256", "source_fingerprint_sha256"}
_RESTORE_COMPONENT_FIELDS = {"component_id", "restored_fingerprint_sha256"}
_ARTIFACT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}")


def _read_receipt(raw: bytes, pin: str, fields: set[str]) -> dict:
    if (not isinstance(raw, bytes) or len(raw) > 1024 * 1024
            or not isinstance(pin, str) or not _SHA256.fullmatch(pin)
            or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), pin)):
        raise ValueError("STORAGE_RECOVERY_RECEIPT_PIN_MISMATCH")
    try:
        receipt = parse_json(raw.decode("utf-8"))
    except (UnicodeError, AgentError):
        raise ValueError("STORAGE_RECOVERY_RECEIPT_INVALID") from None
    if not isinstance(receipt, dict) or set(receipt) != fields:
        raise ValueError("STORAGE_RECOVERY_RECEIPT_INVALID")
    return receipt


def _components(rows: object, required: set[str], fields: set[str]) -> dict[str, dict]:
    if not isinstance(rows, list) or len(rows) != len(required):
        raise ValueError("STORAGE_RECOVERY_COMPONENTS_INCOMPLETE")
    indexed = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != fields:
            raise ValueError("STORAGE_RECOVERY_COMPONENT_INVALID")
        name = row["component_id"]
        if not isinstance(name, str) or name in indexed or name not in required:
            raise ValueError("STORAGE_RECOVERY_COMPONENTS_INCOMPLETE")
        indexed[name] = row
    return indexed


def _verify_artifact(directory: int, component: dict) -> None:
    name = component["artifact"]
    descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=directory)
    with os.fdopen(descriptor, "rb") as stream:
        first = os.fstat(stream.fileno())
        expected = component["byte_length"]
        if not stat.S_ISREG(first.st_mode) or first.st_size != expected:
            raise ValueError("STORAGE_RECOVERY_ARTIFACT_MISMATCH")
        digest = hashlib.sha256()
        remaining = expected
        while remaining:
            chunk = stream.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise ValueError("STORAGE_RECOVERY_ARTIFACT_MISMATCH")
            digest.update(chunk)
            remaining -= len(chunk)
        if stream.read(1) or not hmac.compare_digest(digest.hexdigest(), component["sha256"]):
            raise ValueError("STORAGE_RECOVERY_ARTIFACT_MISMATCH")
        current = os.stat(name, dir_fd=directory, follow_symlinks=False)
        if (not os.path.samestat(first, current) or current.st_size != first.st_size
                or current.st_ctime_ns != first.st_ctime_ns or current.st_mtime_ns != first.st_mtime_ns):
            raise ValueError("STORAGE_RECOVERY_ARTIFACT_CHANGED")


def verify_storage_recovery(
    *, backup_bytes: bytes, backup_pin: str, restore_bytes: bytes, restore_pin: str,
    instance_id: str, profile: str, required_components: set[str], archive: Path,
    now: datetime | None = None,
) -> dict:
    """Derive support-evidence fields from independently pinned verifier receipts."""
    if (not isinstance(instance_id, str) or not _ID.fullmatch(instance_id)
            or profile not in _PROFILES or not 1 <= len(required_components) <= 64
            or any(not isinstance(value, str) or not _ID.fullmatch(value) for value in required_components)
            or not _absolute_path(str(archive))):
        raise ValueError("STORAGE_RECOVERY_SCOPE_INVALID")
    backup = _read_receipt(backup_bytes, backup_pin, _RECEIPT_SCOPE)
    restore = _read_receipt(restore_bytes, restore_pin, _RECEIPT_SCOPE | {"backup_receipt_sha256", "isolated", "paused"})
    checkpoint = backup["checkpoint_id"]
    if (backup["schema"] != "storage-backup-receipt-v1" or backup["state"] != "verified"
            or restore["schema"] != "storage-restore-receipt-v1" or restore["state"] != "passed"
            or restore["isolated"] is not True or restore["paused"] is not True
            or restore["backup_receipt_sha256"] != backup_pin or not isinstance(checkpoint, str)
            or not _ID.fullmatch(checkpoint)
            or any((row["instance_id"], row["profile"], row["checkpoint_id"]) != (instance_id, profile, checkpoint)
                   for row in (backup, restore))):
        raise ValueError("STORAGE_RECOVERY_RECEIPT_SCOPE_MISMATCH")

    backup_at = _time(backup["verified_at"], "STORAGE_RECOVERY_TIME_INVALID")
    restore_at = _time(restore["verified_at"], "STORAGE_RECOVERY_TIME_INVALID")
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None or not backup_at <= restore_at <= now:
        raise ValueError("STORAGE_RECOVERY_TIME_INVALID")

    source = _components(backup["components"], required_components, _BACKUP_COMPONENT_FIELDS)
    results = _components(restore["components"], required_components, _RESTORE_COMPONENT_FIELDS)
    artifacts = set()
    for name, row in source.items():
        if (not isinstance(row["artifact"], str) or not _ARTIFACT.fullmatch(row["artifact"])
                or row["artifact"] in artifacts or type(row["byte_length"]) is not int or row["byte_length"] < 1
                or any(not isinstance(row[key], str) or not _SHA256.fullmatch(row[key])
                       for key in ("sha256", "source_fingerprint_sha256"))):
            raise ValueError("STORAGE_RECOVERY_COMPONENT_INVALID")
        if row["source_fingerprint_sha256"] != results[name]["restored_fingerprint_sha256"]:
            raise ValueError("STORAGE_RECOVERY_RESTORED_CONTENT_MISMATCH")
        artifacts.add(row["artifact"])
    try:
        with _open_directory(str(archive)) as directory:
            for row in source.values():
                _verify_artifact(directory, row)
    except OSError:
        raise ValueError("STORAGE_RECOVERY_ARCHIVE_UNAVAILABLE") from None
    return {
        "backup_receipt_sha256": backup_pin, "restore_receipt_sha256": restore_pin,
        "backup_restore": {"last_verified_backup_at": backup["verified_at"],
                           "last_restore_test_at": restore["verified_at"], "last_restore_test_state": "passed"},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--backup", required=True, type=Path)
    parser.add_argument("--backup-sha256", required=True)
    parser.add_argument("--restore", required=True, type=Path)
    parser.add_argument("--restore-sha256", required=True)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--component", action="append", required=True)
    args = parser.parse_args(argv)
    if not sys.platform.startswith("linux") or len(set(args.component)) != len(args.component):
        print("STORAGE_RECOVERY_SCOPE_INVALID", file=sys.stderr)
        return 2
    try:
        result = verify_storage_recovery(
            backup_bytes=_read_bytes(args.backup, 1_048_576), backup_pin=args.backup_sha256,
            restore_bytes=_read_bytes(args.restore, 1_048_576), restore_pin=args.restore_sha256,
            instance_id=args.instance, profile=args.profile, required_components=set(args.component),
            archive=args.archive,
        )
    except OSError:
        print("STORAGE_RECOVERY_RECEIPT_UNAVAILABLE", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
