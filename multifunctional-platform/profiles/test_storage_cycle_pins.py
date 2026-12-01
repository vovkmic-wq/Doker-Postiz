from datetime import datetime, timezone

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from storage_cycle_pins import verify_cycle_pins
from test_storage_governance_runtime import signed


NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
IMAGE = "sha256:" + "a" * 64


@pytest.fixture
def bundle():
    key = Ed25519PrivateKey.generate()
    scope = {"project": "test-news", "instance_id": "test-news", "profile": "news"}
    return key, {
        **scope, "image_digest": IMAGE, "schema": "storage-cycle-pins-v2", "sequence": 5,
        "issued_at": "2026-12-01T09:00:00Z", "expires_at": "2026-12-01T11:00:00Z",
        "policy_key_id": "policy",
        "pins": {name: "9" * 64 for name in ("policy", "tables", "readiness", "plan", "backup", "restore", "boundary")},
    }


def verify(key, value):
    verify_cycle_pins(value, key=key.public_key(), key_id="test-pin-authority",
                      project="test-news", instance_id="test-news", profile="news", image=IMAGE, now=NOW)


def test_verified_pin_bundle_rejects_tampering(bundle):
    key, value = bundle
    verify(key, signed(value, key_id="test-pin-authority", private_key=key))
    value["pins"]["backup"] = "1" * 64
    with pytest.raises(ValueError, match="STORAGE_CYCLE_MANIFEST_SIGNATURE_INVALID"):
        verify(key, value)


@pytest.mark.parametrize("changes,reason", [
    ({"expires_at": "2026-12-01T10:00:00Z"}, "STORAGE_CYCLE_MANIFEST_TIME_INVALID"),
    ({"issued_at": "2026-12-01T10:00:01Z"}, "STORAGE_CYCLE_MANIFEST_TIME_INVALID"),
    ({"instance_id": "test-foreign"}, "STORAGE_CYCLE_MANIFEST_SCOPE_MISMATCH"),
    ({"image_digest": "sha256:" + "b" * 64}, "STORAGE_CYCLE_MANIFEST_SCOPE_MISMATCH"),
    ({"sequence": True}, "STORAGE_CYCLE_MANIFEST_INVALID"),
    ({"schema": "storage-cycle-pins-v1"}, "STORAGE_CYCLE_MANIFEST_SCOPE_MISMATCH"),
])
def test_valid_signature_does_not_override_time_or_scope(bundle, changes, reason):
    key, value = bundle
    with pytest.raises(ValueError, match=reason):
        verify(key, signed({**value, **changes}, key_id="test-pin-authority", private_key=key))
