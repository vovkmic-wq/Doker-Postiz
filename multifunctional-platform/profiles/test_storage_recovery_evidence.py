from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
from pathlib import PurePosixPath

import pytest

import storage_recovery_evidence as recovery
from storage_snapshot_producer import canonical_json


@pytest.fixture
def receipts():
    scope = {"instance_id": "news-a", "profile": "news", "checkpoint_id": "news-checkpoint-1"}
    backup = {
        **scope, "schema": "storage-backup-receipt-v1", "state": "verified",
        "verified_at": "2026-12-01T10:00:00Z",
        "components": [{"component_id": "hub", "artifact": "hub.dump", "byte_length": 100,
                        "sha256": "a" * 64, "source_fingerprint_sha256": "b" * 64}],
    }
    restore = {
        **scope, "schema": "storage-restore-receipt-v1", "state": "passed",
        "verified_at": "2026-12-01T10:01:00Z", "isolated": True, "paused": True,
        "backup_receipt_sha256": hashlib.sha256(canonical_json(backup)).hexdigest(),
        "components": [{"component_id": "hub", "restored_fingerprint_sha256": "b" * 64}],
    }
    return backup, restore


def verify(backup, restore, *, pin=None, required=None):
    source, result = canonical_json(backup), canonical_json(restore)
    return recovery.verify_storage_recovery(
        backup_bytes=source, backup_pin=pin or hashlib.sha256(source).hexdigest(),
        restore_bytes=result, restore_pin=hashlib.sha256(result).hexdigest(),
        instance_id="news-a", profile="news", required_components=required or {"hub"},
        archive=PurePosixPath("/fixture-archive"), now=datetime(2026, 12, 1, 10, 2, tzinfo=timezone.utc),
    )


def test_pairs_receipts_before_reading_exact_archive_records(monkeypatch, receipts):
    backup, restore = receipts
    reads = []
    monkeypatch.setattr(recovery, "_open_directory", lambda path: nullcontext(path))
    monkeypatch.setattr(recovery, "_verify_artifact", lambda path, row: reads.append((path, row)))
    result = verify(backup, restore)
    assert reads == [("/fixture-archive", backup["components"][0])]
    assert result["backup_receipt_sha256"] == restore["backup_receipt_sha256"]
    assert result["backup_restore"] == {
        "last_verified_backup_at": backup["verified_at"], "last_restore_test_at": restore["verified_at"],
        "last_restore_test_state": "passed",
    }


@pytest.mark.parametrize("changes,reason", [
    ({"checkpoint_id": "wrong"}, "STORAGE_RECOVERY_RECEIPT_SCOPE_MISMATCH"),
    ({"backup_receipt_sha256": "c" * 64}, "STORAGE_RECOVERY_RECEIPT_SCOPE_MISMATCH"),
    ({"paused": False}, "STORAGE_RECOVERY_RECEIPT_SCOPE_MISMATCH"),
    ({"verified_at": "2026-12-01T09:00:00Z"}, "STORAGE_RECOVERY_TIME_INVALID"),
    ({"components": []}, "STORAGE_RECOVERY_COMPONENTS_INCOMPLETE"),
    ({"components": [{"component_id": "hub", "restored_fingerprint_sha256": "c" * 64}]},
     "STORAGE_RECOVERY_RESTORED_CONTENT_MISMATCH"),
])
def test_recovery_refuses_foreign_incomplete_or_unproven_restore(receipts, changes, reason):
    backup, restore = receipts
    with pytest.raises(ValueError, match=reason):
        verify(backup, {**restore, **changes})


def test_recovery_requires_independent_pin_and_all_required_components(receipts):
    backup, restore = receipts
    with pytest.raises(ValueError, match="STORAGE_RECOVERY_RECEIPT_PIN_MISMATCH"):
        verify(backup, restore, pin="1" * 64)
    with pytest.raises(ValueError, match="STORAGE_RECOVERY_COMPONENTS_INCOMPLETE"):
        verify(backup, restore, required={"hub", "control"})
