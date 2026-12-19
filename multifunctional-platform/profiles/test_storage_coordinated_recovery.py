from datetime import datetime, timezone
import hashlib
from pathlib import PurePosixPath

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

import storage_coordinated_recovery as proof
from storage_snapshot_producer import canonical_json
from test_storage_governance_runtime import signed
from test_storage_owner_generation import _case


@pytest.fixture
def inputs():
    key = Ed25519PrivateKey.generate()
    result = {
        "schema": "storage-checkpoint-boundary-v1", "instance_id": "news-a", "profile": "news",
        "checkpoint_id": "paused-checkpoint", "fence_id": "exclusive-run",
        "source_owner_generation": "g1", "restored_owner_generation": "g2",
        "backup_sha256": "1" * 64, "restore_sha256": "2" * 64,
        "opened_at": "2026-12-01T10:00:00Z", "closed_at": "2026-12-01T10:01:00Z",
        "writers": ["editorial", "postiz"], "captures": [
            {"component_id": "hub", "started_at": "2026-12-01T10:00:01Z", "finished_at": "2026-12-01T10:00:30Z"},
            {"component_id": "uploads", "started_at": "2026-12-01T10:00:31Z", "finished_at": "2026-12-01T10:00:59Z"},
        ],
    }
    return key, result


def verify(key, value):
    return proof.verify_coordinated_recovery(
        boundary_bytes=canonical_json(signed(value, key_id="checkpoint-witness", private_key=key)),
        boundary_key=key.public_key(), boundary_key_id="checkpoint-witness", expected_writers={"editorial", "postiz"},
        required_components={"hub", "uploads"}, backup_bytes=b'{"checkpoint_id":"paused-checkpoint"}',
        restore_bytes=b"restore", instance_id="news-a", profile="news", archive=PurePosixPath("/archive"),
        now=datetime(2026, 12, 1, 10, 5, tzinfo=timezone.utc),
    )


def test_verifies_recovery_pair_inside_signed_boundary(monkeypatch, inputs):
    calls = []

    def verified(**params):
        calls.append(params)
        return {"backup_restore": {"last_verified_backup_at": "2026-12-01T10:01:00Z"}}

    monkeypatch.setattr(proof, "verify_storage_recovery", verified)
    key, value = inputs
    result = verify(key, value)
    assert calls[0]["required_components"] == {"hub", "uploads"}
    assert calls[0]["backup_pin"] == value["backup_sha256"]
    assert result["source_owner_generation"] == "g1" and result["restored_owner_generation"] == "g2"


@pytest.mark.parametrize("changes,reason", [
    ({"restored_owner_generation": "g1"}, "STORAGE_CHECKPOINT_BOUNDARY_SCOPE_INVALID"),
    ({"writers": ["editorial"]}, "STORAGE_CHECKPOINT_WRITER_SET_MISMATCH"),
    ({"captures": []}, "STORAGE_CHECKPOINT_CAPTURES_INCOMPLETE"),
    ({"closed_at": "2026-12-01T10:00:58Z"}, "STORAGE_CHECKPOINT_CAPTURE_OUTSIDE_FENCE"),
])
def test_refuses_unfenced_capture_or_unchanged_clone_generation(inputs, changes, reason):
    key, value = inputs
    with pytest.raises(ValueError, match=reason):
        verify(key, {**value, **changes})


@pytest.mark.parametrize("change", [None, "generation", "authority"])
def test_boundary_requires_exact_independent_owner_generations_when_supplied(monkeypatch, inputs, change):
    key, boundary = inputs
    authority_private, authority, pem, restore, source, restored, pins = _case()
    backup = b'{"checkpoint_id":"checkpoint-113-4"}'
    boundary.update(
        instance_id="vm113", checkpoint_id=pins["expected_checkpoint_id"],
        fence_id=pins["expected_fence_id"], backup_sha256=hashlib.sha256(backup).hexdigest(),
        restore_sha256=hashlib.sha256(restore).hexdigest(),
        source_owner_generation=hashlib.sha256(source).hexdigest(),
        restored_owner_generation=hashlib.sha256(restored).hexdigest(),
    )
    if change == "generation":
        boundary["source_owner_generation"] = "0" * 64
    if change == "authority":
        # A boundary signed by the same authority is refused even under another key ID.
        key = authority_private
    evidence = proof.OwnerGenerationEvidence(
        source, restored, pem, pins["authority_key_id"],
        hashlib.sha256(authority.public_bytes_raw()).hexdigest(),
        pins["expected_owner_lock_sha256"], pins["expected_deployment_sha256"],
        pins["expected_source_runtime_sha256"], pins["expected_restored_runtime_sha256"],
        pins["sequence_floor"],
    )
    monkeypatch.setattr(proof, "verify_storage_recovery", lambda **_: {
        "backup_restore": {"last_verified_backup_at": "2026-12-01T10:01:00Z"},
    })

    def run():
        return proof.verify_coordinated_recovery(
            boundary_bytes=canonical_json(signed(boundary, key_id="checkpoint-witness", private_key=key)),
            boundary_key=key.public_key(), boundary_key_id="checkpoint-witness",
            expected_writers={"editorial", "postiz"}, required_components={"hub", "uploads"},
            backup_bytes=backup, restore_bytes=restore, instance_id="vm113", profile="news",
            archive=PurePosixPath("/archive"), now=datetime(2026, 12, 1, 10, 5, tzinfo=timezone.utc),
            owner_generation_evidence=evidence,
        )
    if change:
        code = ("OWNER_GENERATION_MISMATCH" if change == "generation" else "OWNER_AUTHORITY_NOT_INDEPENDENT")
        with pytest.raises(ValueError, match=code):
            run()
    else:
        assert run()["restored_owner_generation"] == hashlib.sha256(restored).hexdigest()
