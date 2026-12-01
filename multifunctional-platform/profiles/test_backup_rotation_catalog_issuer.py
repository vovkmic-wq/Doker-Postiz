from datetime import datetime, timezone
import hashlib
import json
import sys

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from coordinated_archive_bundle import pack_checkpoint
from issue_backup_rotation_catalog import issue_catalog, issue_initial_catalog
from storage_backup_rotation import build_rotation_report
from storage_backup_rotation_publish import publish_catalog_append
from storage_snapshot_producer import canonical_json
from test_storage_governance_runtime import signed


pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="archive verifier uses Linux directory fds")
NOW = datetime(2026, 12, 1, 10, 5, tzinfo=timezone.utc)
STAMP = "2026-12-01T10:00:00Z"
SCOPE = {"instance_id": "test-news", "profile": "news", "store_id": "test-offsite"}


def digest(value):
    return hashlib.sha256(value).hexdigest()


def prepare_checkpoint(tmp_path, checkpoint_id="fixture", stamp=STAMP):
    source, objects, scratch = (tmp_path / name for name in ("source", "objects", "scratch"))
    for path in (source, objects, scratch):
        path.mkdir()
    artifact = b"synthetic durable payload"
    (source / "hub.dump").write_bytes(artifact)
    checkpoint = {"instance_id": "test-news", "profile": "news", "checkpoint_id": checkpoint_id}
    backup = canonical_json({
        **checkpoint, "schema": "storage-backup-receipt-v1", "verified_at": stamp, "state": "verified",
        "components": [{"component_id": "hub", "artifact": "hub.dump", "byte_length": len(artifact),
                        "sha256": digest(artifact), "source_fingerprint_sha256": digest(artifact)}],
    })
    restore = canonical_json({
        **checkpoint, "schema": "storage-restore-receipt-v1", "verified_at": stamp, "state": "passed",
        "backup_receipt_sha256": digest(backup), "isolated": True, "paused": True,
        "components": [{"component_id": "hub", "restored_fingerprint_sha256": digest(artifact)}],
    })
    witness = Ed25519PrivateKey.generate()
    boundary = canonical_json(signed({
        **checkpoint, "schema": "storage-checkpoint-boundary-v1", "backup_sha256": digest(backup),
        "restore_sha256": digest(restore), "fence_id": "fixture", "source_owner_generation": "before",
        "restored_owner_generation": "after", "opened_at": stamp, "closed_at": stamp, "writers": ["editorial"],
        "captures": [{"component_id": "hub", "started_at": stamp, "finished_at": stamp}],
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


@pytest.fixture
def issue_args(tmp_path):
    return prepare_checkpoint(tmp_path)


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


@pytest.fixture
def staged_append(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    base = prepare_checkpoint(first)
    previous = issue_catalog(**base)
    (first / "catalog.json").write_bytes(previous)
    (first / "rotation-store.json").write_bytes(canonical_json({
        **SCOPE, "schema": "storage-backup-rotation-store-v1", "synthetic_only": True,
    }))
    second_args = prepare_checkpoint(second, "second", "2026-12-01T10:15:00Z")
    next_time = datetime(2026, 12, 1, 10, 20, tzinfo=timezone.utc)
    for path in second_args["objects"].iterdir():
        path.rename(base["objects"] / path.name)
    append = {**second_args, "signer": base["signer"], "objects": base["objects"],
              "previous_bytes": previous, "previous_pin": digest(previous),
              "expires_at": "2026-12-01T10:30:00Z", "clock": lambda: next_time}
    return first, base, append


def publish_args(case, output):
    root, base, append = case
    return {
        **SCOPE, "directory": root, "previous_bytes": append["previous_bytes"], "previous_pin": append["previous_pin"],
        "successor_bytes": output, "successor_pin": digest(output), "key": base["signer"].public_key(),
        "key_id": "catalog", "clock": append["clock"],
    }


def test_appends_over_expired_predecessor_and_publishes_exactly_once(staged_append):
    root, base, append = staged_append
    updated = issue_catalog(**append)
    old = json.loads(append["previous_bytes"])
    new = json.loads(updated)
    assert new["revision"] == old["revision"] + 1 and new["objects"][:len(old["objects"])] == old["objects"]
    old_objects = {path.name: path.read_bytes() for path in base["objects"].iterdir()}
    receipt = publish_catalog_append(**publish_args(staged_append, updated))
    assert receipt == publish_catalog_append(**publish_args(staged_append, updated))
    assert (root / "catalog.json").read_bytes() == updated
    assert receipt["archive_sha256"] == append["archive_pin"]
    assert {path.name: path.read_bytes() for path in base["objects"].iterdir()} == old_objects


def test_new_catalog_cannot_hide_a_concurrent_store_change(staged_append):
    root, _, append = staged_append
    output = issue_catalog(**append)
    (root / "catalog.json").write_bytes(b"concurrent revision")
    with pytest.raises(ValueError, match="CATALOG_CHANGED"):
        publish_catalog_append(**publish_args(staged_append, output))
    assert (root / "catalog.json").read_bytes() == b"concurrent revision"


def test_new_catalog_cannot_rewrite_prior_holds(staged_append):
    _, base, append = staged_append
    output = json.loads(issue_catalog(**append))
    del output["signature"]
    output["objects"][0]["hold"] = True
    forged = canonical_json(signed(output, key_id="catalog", private_key=base["signer"]))
    with pytest.raises(ValueError, match="APPEND_MISMATCH"):
        publish_catalog_append(**publish_args(staged_append, forged))


@pytest.fixture
def ciphertext_case(issue_args):
    baseline = json.loads(issue_catalog(**issue_args))
    archive = baseline["objects"][-1]
    ciphertext = b"ciphertext placeholder for the catalog consumer test"
    pin = digest(ciphertext)
    objects = issue_args["objects"]
    (objects / archive["sha256"]).unlink()
    (objects / pin).write_bytes(ciphertext)
    verifier = Ed25519PrivateKey.generate()
    recipient = "B" * 40
    names = ("backup.json", "restore.json", "boundary.json")
    raw = canonical_json(signed({
        **SCOPE, "schema": "storage-backup-encrypted-evidence-v1", "archive_sha256": pin,
        "plaintext_sha256": archive["sha256"], "recipient": recipient, "witness_id": "witness",
        "witness_sha256": digest(issue_args["witness"].public_bytes_raw()), "writers": ["editorial"],
        "components": ["hub"], "checkpoint_id": archive["checkpoint_id"], "created_at": archive["created_at"],
        "restore_verified_at": archive["restore"]["verified_at"], "verified_at": STAMP,
        "receipt_pins": {name: value for name, value in archive["restore"].items() if name != "verified_at"},
        "receipt_sizes": dict(zip(names, (row["byte_length"] for row in baseline["objects"][:-1]), strict=True)),
    }, key_id="offhost", private_key=verifier))
    (objects / digest(raw)).write_bytes(raw)
    return {**issue_args, "archive_pin": pin, "encrypted_pin": digest(raw), "verifier_key": verifier.public_key(),
            "verifier_id": "offhost", "recipient": recipient}


def test_ciphertext_and_attestation_are_protected_by_the_catalog(ciphertext_case):
    result = json.loads(issue_catalog(**ciphertext_case))
    anchor = result["objects"][-1]
    assert anchor["sha256"] == ciphertext_case["archive_pin"]
    assert ciphertext_case["encrypted_pin"] in anchor["depends_on"]
    assert len(result["objects"]) == 5


@pytest.mark.parametrize("changes, reason", [
    ({"recipient": "A" * 40}, "ENCRYPTED_EVIDENCE_INVALID"),
    ({"verifier_id": "other"}, "ENCRYPTED_EVIDENCE_SIGNATURE_INVALID"),
])
def test_ciphertext_requires_expected_attestation_scope(ciphertext_case, changes, reason):
    with pytest.raises(ValueError, match=reason):
        issue_catalog(**{**ciphertext_case, **changes})
