from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import sys

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

import storage_backup_rotation_apply as runtime
from storage_backup_rotation import build_rotation_report
from storage_snapshot_producer import canonical_json
from test_storage_backup_rotation import KEY_ID, NOW, SCOPE, create_fixture, signed


pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="requires Linux filesystem locks")


def create_case(root, now=NOW):
    objects_path = root / "objects"
    objects_path.mkdir()
    catalog, objects = create_fixture(objects_path, now)
    key = Ed25519PrivateKey.generate()
    previous = canonical_json(signed(dict(catalog), key_id=KEY_ID, private_key=key))
    digest = hashlib.sha256(previous).hexdigest()
    (root / "catalog.json").write_bytes(previous)
    (root / "rotation-store.json").write_bytes(canonical_json({
        **SCOPE, "schema": "storage-backup-rotation-store-v1", "synthetic_only": True,
    }))
    report = build_rotation_report(previous, catalog_pin=digest, key=key.public_key(), key_id=KEY_ID,
                                   **SCOPE, objects_path=objects_path, now=now)
    selected = objects["older-proven"]["sha256"]
    successor = deepcopy(catalog)
    successor["revision"] += 1
    successor["objects"] = [row for row in successor["objects"] if row["sha256"] != selected]
    request = {
        **SCOPE, "schema": "storage-backup-rotation-approval-v1", "object_sha256": selected,
        "catalog_sha256": digest, "report_sha256": report["report_sha256"],
    }
    return key, successor, request


def issue_package(key, successor, request):
    payload = canonical_json(signed(dict(successor), key_id=KEY_ID, private_key=key))
    approval = canonical_json({**request, "successor_sha256": hashlib.sha256(payload).hexdigest()})
    return {
        "approval_bytes": approval, "approval_pin": hashlib.sha256(approval).hexdigest(),
        "successor_bytes": payload,
    }


@pytest.fixture
def case(tmp_path):
    key, successor, request = create_case(tmp_path)
    return tmp_path, key, successor, request


def run(case, **overrides):
    root, key, successor, request = case
    kwargs = {**SCOPE, "directory": root, "key": key.public_key(), "key_id": KEY_ID, "now": NOW,
              **issue_package(key, successor, request)}
    return runtime.apply_rotation(**{**kwargs, **overrides})


@pytest.mark.parametrize("cut", ["intent", "catalog", "receipt", "unlink"])
def test_apply_recovers_at_durable_boundaries(case, monkeypatch, cut):
    root, _, _, request = case
    selected = root / "objects" / request["object_sha256"]
    original = {entry.name: entry.read_bytes() for entry in selected.parent.iterdir()}
    replace = runtime._replace_document
    unlink = runtime.os.unlink

    def interrupt_replace(directory, filename, payload):
        replace(directory, filename, payload)
        if (cut == "intent" and filename == "rotation.pending.json"
                or cut == "catalog" and filename == "catalog.json"
                or cut == "receipt" and filename.startswith("rotation-")):
            raise RuntimeError("interrupted")

    def interrupt_unlink(path, **kwargs):
        unlink(path, **kwargs)
        if cut == "unlink" and path == selected.name:
            raise RuntimeError("interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(runtime, "_replace_document", interrupt_replace)
        patch.setattr(runtime.os, "unlink", interrupt_unlink)
        with pytest.raises(RuntimeError, match="interrupted"):
            run(case)
    assert selected.exists() is (cut in {"intent", "catalog"})
    assert (root / "rotation.pending.json").is_file()
    receipt = run(case)
    assert receipt == run(case)
    assert receipt["object_sha256"] == selected.name
    assert receipt["byte_length"] == len(original.pop(selected.name))
    assert not (root / "rotation.pending.json").exists()
    assert {entry.name: entry.read_bytes() for entry in selected.parent.iterdir()} == original


def test_new_hold_or_changed_successor_cannot_apply_original_plan(case):
    root, key, successor, request = case
    target = root / "objects" / request["object_sha256"]
    successor["objects"][0]["hold"] = True
    with pytest.raises(ValueError, match="ROTATION_SUCCESSOR_MISMATCH"):
        run(case)
    successor["objects"][0]["hold"] = False
    catalog_file = root / "catalog.json"
    current = runtime._document(catalog_file.read_bytes())
    del current["signature"]
    row = next(item for item in current["objects"] if item["sha256"] == target.name)
    row["hold"] = True
    current["revision"] += 1
    catalog_file.write_bytes(canonical_json(signed(current, key_id=KEY_ID, private_key=key)))
    with pytest.raises(ValueError, match="ROTATION_CATALOG_CHANGED"):
        run(case)
    assert target.exists() and not (root / "rotation.pending.json").exists()


def test_locked_store_rejects_competing_apply(case):
    root, _, _, _ = case
    with runtime._lock_store(root), pytest.raises(ValueError, match="ROTATION_BUSY"):
        run(case)


def test_expired_catalog_keeps_pending_object_after_commit(case, monkeypatch):
    root, _, _, request = case
    replace = runtime._replace_document

    def interrupt(directory, filename, payload):
        replace(directory, filename, payload)
        if filename == "catalog.json":
            raise RuntimeError("interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(runtime, "_replace_document", interrupt)
        with pytest.raises(RuntimeError, match="interrupted"):
            run(case)
    with pytest.raises(ValueError, match="CATALOG_STALE"):
        run(case, now=NOW + timedelta(minutes=5))
    assert (root / "objects" / request["object_sha256"]).exists()
    assert (root / "rotation.pending.json").is_file()


def test_real_cli_package_is_bound_to_synthetic_store(case):
    root, _, _, request = case
    with pytest.raises(ValueError, match="APPROVAL_INVALID"):
        run(case, approval_pin="0" * 64)
    with pytest.raises(ValueError, match="APPROVAL_INVALID"):
        run(case, profile="recipes")
    (root / "rotation-store.json").unlink()
    with pytest.raises(ValueError, match="ROTATION_STORE_MISMATCH"):
        run(case)
    assert (root / "objects" / request["object_sha256"]).exists()


def create_live_case(root):
    return create_case(root, datetime.now(timezone.utc))
