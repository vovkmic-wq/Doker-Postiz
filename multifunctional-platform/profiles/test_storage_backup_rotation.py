from datetime import datetime, timedelta, timezone
import hashlib
import sys

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from storage_backup_rotation import build_rotation_report
from storage_snapshot_producer import canonical_json
from test_storage_governance_runtime import signed


NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
SCOPE = {"instance_id": "test-news", "profile": "news", "store_id": "test-offsite"}
KEY_ID = "test-rotation-authority"
LINUX = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="archive reader uses Linux directory fds")


def create_fixture(directory, now=NOW):
    def timestamp(age):
        return (now - timedelta(seconds=age)).isoformat().replace("+00:00", "Z")

    objects = {}

    def put(label, age=1000, dependencies=(), checkpoint=None, hold=False, restore=None, raw=None):
        raw = label.encode() if raw is None else raw
        digest = hashlib.sha256(raw).hexdigest()
        (directory / digest).write_bytes(raw)
        objects[label] = {
            "sha256": digest, "byte_length": len(raw), "created_at": timestamp(age),
            "hold": hold, "depends_on": [objects[name]["sha256"] for name in dependencies],
            "checkpoint_id": checkpoint, "restore": restore,
        }

    put("base-object")
    put("shared-object", dependencies=("base-object",))
    put("held-object", hold=True)
    def put_checkpoint(label, age, checkpoint, dependencies):
        backup, restore, boundary = (f"{label}-{suffix}" for suffix in ("backup", "restore", "boundary"))
        common = {
            "instance_id": SCOPE["instance_id"], "profile": SCOPE["profile"],
            "checkpoint_id": checkpoint,
        }
        put(backup, age, raw=canonical_json({
            **common, "schema": "storage-backup-receipt-v1", "verified_at": timestamp(age), "state": "verified",
            "components": [],
        }))
        backup_pin = objects[backup]["sha256"]
        put(restore, age - 1, raw=canonical_json({
            **common, "schema": "storage-restore-receipt-v1", "verified_at": timestamp(age - 1), "state": "passed",
            "backup_receipt_sha256": backup_pin, "paused": True, "isolated": True, "components": [],
        }))
        restore_pin = objects[restore]["sha256"]
        put(boundary, age - 1, raw=canonical_json({
            **common, "schema": "storage-checkpoint-boundary-v1", "backup_sha256": backup_pin,
            "restore_sha256": restore_pin, "fence_id": "test", "source_owner_generation": "before",
            "restored_owner_generation": "after", "opened_at": timestamp(age + 1), "closed_at": timestamp(age),
            "writers": [], "captures": [], "signature": {},
        }))
        pins = {
            "backup_receipt_sha256": backup_pin, "restore_receipt_sha256": restore_pin,
            "boundary_sha256": objects[boundary]["sha256"], "verified_at": timestamp(age - 1),
        }
        put(label, age, (*dependencies, backup, restore, boundary), checkpoint=checkpoint, restore=pins)

    put_checkpoint("latest-proven", 900, "recovery-1", ("shared-object",))
    put("new-unproven", 100, ("shared-object",), checkpoint="new-2")
    put_checkpoint("older-proven", 1100, "older-0", ())
    put("old-unreferenced")
    return {
        **SCOPE, "schema": "storage-backup-catalog-v1", "synthetic_only": True, "revision": 7,
        "issued_at": timestamp(1), "expires_at": timestamp(-300), "retention_seconds": 200,
        "objects": list(objects.values()),
    }, objects


@pytest.fixture
def inventory(tmp_path):
    return *create_fixture(tmp_path), tmp_path, Ed25519PrivateKey.generate()


def run_report(inventory, *, raw=None, **changes):
    catalog, _, directory, key = inventory
    raw = raw if raw is not None else canonical_json(signed(dict(catalog), key_id=KEY_ID, private_key=key))
    kwargs = {
        **SCOPE, "catalog_pin": hashlib.sha256(raw).hexdigest(), "key": key.public_key(),
        "key_id": KEY_ID, "now": NOW, "objects_path": directory,
    }
    return build_rotation_report(raw, **{**kwargs, **changes})


@LINUX
def test_rotation_preserves_restore_and_transitive_shared_dependencies(inventory):
    _, objects, directory, _ = inventory
    snapshot = {entry.name: entry.read_bytes() for entry in directory.iterdir()}
    report = run_report(inventory)
    assert report == run_report(inventory)
    assert report["latest_proven_copies"] == [objects["latest-proven"]["sha256"]]
    assert set(report["protected_objects"]) == {
        row["sha256"] for name, row in objects.items() if not name.startswith("older-proven")
        and name != "old-unreferenced"
    }
    assert {row["sha256"] for row in report["candidates"]} == {
        objects["old-unreferenced"]["sha256"], objects["older-proven"]["sha256"],
    }
    assert report["apply_allowed"] is False
    assert {entry.name: entry.read_bytes() for entry in directory.iterdir()} == snapshot


@LINUX
def test_successor_catalog_releases_only_dependencies_of_removed_root(inventory):
    catalog, objects, directory, _ = inventory
    before = run_report(inventory)
    removed = objects["older-proven"]
    catalog["objects"].remove(removed)
    (directory / removed["sha256"]).unlink()
    catalog["revision"] += 1
    with pytest.raises(ValueError, match="CATALOG_PIN_MISMATCH"):
        run_report(inventory, catalog_pin=before["catalog_sha256"])
    after = run_report(inventory)
    assert after["latest_proven_copies"] == before["latest_proven_copies"]
    assert after["protected_objects"] == before["protected_objects"]
    assert {row["sha256"] for row in after["candidates"]} == {
        objects[name]["sha256"]
        for name in ("old-unreferenced", "older-proven-backup", "older-proven-restore", "older-proven-boundary")
    }


@pytest.mark.parametrize("changes, error", [
    ({"catalog_pin": "0" * 64}, "CATALOG_PIN_MISMATCH"),
    ({"key": None}, "CATALOG_SIGNATURE_INVALID"),
    ({"profile": "recipes"}, "CATALOG_SCOPE_MISMATCH"),
    ({"store_id": "another-store"}, "CATALOG_SCOPE_MISMATCH"),
    ({"now": NOW + timedelta(minutes=5)}, "CATALOG_STALE"),
])
def test_catalog_requires_current_exact_authority_and_scope(inventory, changes, error):
    with pytest.raises(ValueError, match=error):
        run_report(inventory, **changes)


@pytest.mark.parametrize("condition, error", [
    ("missing", "DEPENDENCY_MISSING"), ("cyclic", "DEPENDENCY_CYCLE"), ("unproven", "PROVEN_COPY_REQUIRED"),
    ("missing-proof", "RESTORE_EVIDENCE_INVALID"), ("production", "CATALOG_SCOPE_MISMATCH"),
])
def test_incomplete_or_unsafe_catalog_blocks_rotation(inventory, condition, error):
    catalog, objects, _, _ = inventory
    if condition == "missing":
        objects["shared-object"]["depends_on"] = ["0" * 64]
    elif condition == "cyclic":
        objects["base-object"]["depends_on"] = [objects["shared-object"]["sha256"]]
    elif condition == "unproven":
        for row in catalog["objects"]:
            row["restore"] = None
    elif condition == "missing-proof":
        objects["latest-proven"]["depends_on"].remove(objects["latest-proven-boundary"]["sha256"])
    else:
        catalog["synthetic_only"] = False
    with pytest.raises(ValueError, match=error):
        run_report(inventory)


@LINUX
@pytest.mark.parametrize("condition, error", [
    ("missing", "OBJECT_INVENTORY_MISMATCH"), ("unindexed", "OBJECT_INVENTORY_MISMATCH"),
    ("bad-bytes", "RECOVERY_ARTIFACT_MISMATCH"), ("foreign-checkpoint", "RESTORE_RECEIPT_MISMATCH"),
])
def test_archive_is_read_back_before_reporting_candidates(inventory, condition, error):
    _, objects, directory, _ = inventory
    path = directory / objects["latest-proven-boundary"]["sha256"]
    if condition == "missing":
        path.unlink()
    elif condition == "unindexed":
        (directory / ".unregistered").write_bytes(b"unknown archive")
    elif condition == "bad-bytes":
        path.write_bytes(b"X" * path.stat().st_size)
    else:
        objects["latest-proven"]["checkpoint_id"] = "different-checkpoint"
    with pytest.raises(ValueError, match=error):
        run_report(inventory)
