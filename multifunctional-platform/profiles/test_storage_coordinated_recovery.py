from datetime import datetime, timezone
from pathlib import PurePosixPath

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

import storage_coordinated_recovery as proof
from storage_snapshot_producer import canonical_json
from test_storage_governance_runtime import signed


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
