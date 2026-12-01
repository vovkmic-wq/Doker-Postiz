from datetime import datetime, timezone
import hashlib
import sys

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from coordinated_archive_bundle import pack_checkpoint
from issue_backup_rotation_catalog import issue_initial_catalog
from storage_backup_rotation import build_rotation_report
from storage_snapshot_producer import canonical_json
from test_storage_governance_runtime import signed


pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="archive verifier uses Linux directory fds")
NOW = datetime(2026, 12, 1, 10, 5, tzinfo=timezone.utc)
STAMP = "2026-12-01T10:00:00Z"
SCOPE = {"instance_id": "test-news", "profile": "news", "store_id": "test-offsite"}


def digest(value):
    return hashlib.sha256(value).hexdigest()


@pytest.fixture
def issue_args(tmp_path):
    source, objects, scratch = (tmp_path / name for name in ("source", "objects", "scratch"))
    for path in (source, objects, scratch):
        path.mkdir()
    artifact = b"synthetic durable payload"
    (source / "hub.dump").write_bytes(artifact)
    checkpoint = {"instance_id": "test-news", "profile": "news", "checkpoint_id": "fixture"}
    backup = canonical_json({
        **checkpoint, "schema": "storage-backup-receipt-v1", "verified_at": STAMP, "state": "verified",
        "components": [{"component_id": "hub", "artifact": "hub.dump", "byte_length": len(artifact),
                        "sha256": digest(artifact), "source_fingerprint_sha256": digest(artifact)}],
    })
    restore = canonical_json({
        **checkpoint, "schema": "storage-restore-receipt-v1", "verified_at": STAMP, "state": "passed",
        "backup_receipt_sha256": digest(backup), "isolated": True, "paused": True,
        "components": [{"component_id": "hub", "restored_fingerprint_sha256": digest(artifact)}],
    })
    witness = Ed25519PrivateKey.generate()
    boundary = canonical_json(signed({
        **checkpoint, "schema": "storage-checkpoint-boundary-v1", "backup_sha256": digest(backup),
        "restore_sha256": digest(restore), "fence_id": "fixture", "source_owner_generation": "before",
        "restored_owner_generation": "after", "opened_at": STAMP, "closed_at": STAMP, "writers": ["editorial"],
        "captures": [{"component_id": "hub", "started_at": STAMP, "finished_at": STAMP}],
    }, key_id="witness", private_key=witness))
    for name, value in (("backup", backup), ("restore", restore), ("boundary", boundary)):
        (source / f"{name}.json").write_bytes(value)
        (objects / digest(value)).write_bytes(value)
    packed = tmp_path / "checkpoint.tar"
    archive = pack_checkpoint(source, packed, lambda _: {
        "backup_receipt_sha256": digest(backup), "restore_receipt_sha256": digest(restore),
        "boundary_sha256": digest(boundary),
    })
    pin = archive["archive_sha256"]
    packed.rename(objects / pin)
    return {
        **SCOPE, "objects": objects, "scratch": scratch, "archive_pin": pin, "boundary_pin": digest(boundary),
        "witness": witness.public_key(), "witness_id": "witness", "writer_ids": {"editorial"},
        "component_ids": {"hub"}, "signer": Ed25519PrivateKey.generate(), "signer_id": "catalog",
        "retention_seconds": 60, "expires_at": "2026-12-01T10:10:00Z", "clock": lambda: NOW,
    }


def test_issues_catalog_with_archive_and_all_receipt_dependencies(issue_args):
    issued = issue_initial_catalog(**issue_args)
    report = build_rotation_report(
        issued, catalog_pin=digest(issued), key=issue_args["signer"].public_key(), key_id="catalog",
        **SCOPE, objects_path=issue_args["objects"], now=NOW,
    )
    assert report["latest_proven_copies"] == [issue_args["archive_pin"]]
    assert set(report["protected_objects"]) == {item.name for item in issue_args["objects"].iterdir()}
    assert not list(issue_args["scratch"].iterdir())


@pytest.mark.parametrize("condition, reason", [
    ("boundary-pin", "BOUNDARY_PIN_MISMATCH"), ("wrong-witness", "CHECKPOINT_SIGNATURE_INVALID"),
    ("wrong-writer", "WRITER_SET_MISMATCH"), ("receipt-object", "RECOVERY_ARTIFACT_MISMATCH"),
])
def test_refuses_untrusted_material_and_cleans_scratch(issue_args, condition, reason):
    if condition == "boundary-pin":
        issue_args["boundary_pin"] = "0" * 64
    elif condition == "wrong-witness":
        issue_args["witness"] = Ed25519PrivateKey.generate().public_key()
    elif condition == "wrong-writer":
        issue_args["writer_ids"] = {"unapproved"}
    else:
        (issue_args["objects"] / issue_args["boundary_pin"]).write_bytes(b"tampered")
    with pytest.raises(ValueError, match=reason):
        issue_initial_catalog(**issue_args)
    assert not list(issue_args["scratch"].iterdir())
