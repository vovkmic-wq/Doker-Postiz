import base64
from copy import deepcopy
import hashlib

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from storage_owner_generation import verify_owner_generation_pair
from storage_snapshot_producer import canonical_json


def _key_material():
    private = Ed25519PrivateKey.generate()
    public = private.public_key()
    pem = public.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private, public, pem, hashlib.sha256(public.public_bytes_raw()).hexdigest()


def _receipt(private, *, role, sequence, source_hash=None, restore_hash=None, runtime_hash=None, **changes):
    payload = {
        "schema": "storage-owner-generation-receipt-v1",
        "role": role,
        "owner_lock_sha256": "1" * 64,
        "fence_id": "fence-113-4",
        "checkpoint_id": "checkpoint-113-4",
        "instance_id": "vm113",
        "profile": "news",
        "deployment_sha256": "2" * 64,
        "runtime_sha256": runtime_hash or ("3" * 64 if role == "source" else "4" * 64),
        "sequence": sequence,
        "source_receipt_sha256": source_hash,
        "restore_receipt_sha256": restore_hash,
        **changes,
    }
    key_id = "owner-generation-authority"
    signature = base64.b64encode(private.sign(canonical_json(payload))).decode("ascii")
    return canonical_json({**payload, "signature": {"algorithm": "Ed25519", "key_id": key_id, "value": signature}})


def _case():
    private, public, pem, fingerprint = _key_material()
    restore = canonical_json({"schema": "synthetic-restore-receipt", "state": "passed"})
    restore_hash = hashlib.sha256(restore).hexdigest()
    source = _receipt(private, role="source", sequence=7)
    source_hash = hashlib.sha256(source).hexdigest()
    restored = _receipt(
        private, role="restored", sequence=8,
        source_hash=source_hash, restore_hash=restore_hash,
    )
    arguments = {
        "source_receipt_bytes": source,
        "restored_receipt_bytes": restored,
        "restore_receipt_bytes": restore,
        "expected_restore_receipt_sha256": restore_hash,
        "authority_public_key_bytes": pem,
        "authority_key_id": "owner-generation-authority",
        "authority_public_key_sha256": fingerprint,
        "expected_owner_lock_sha256": "1" * 64,
        "expected_fence_id": "fence-113-4",
        "expected_checkpoint_id": "checkpoint-113-4",
        "expected_instance_id": "vm113",
        "expected_profile": "news",
        "expected_deployment_sha256": "2" * 64,
        "expected_source_runtime_sha256": "3" * 64,
        "expected_restored_runtime_sha256": "4" * 64,
        "sequence_floor": 7,
    }
    return private, public, pem, restore, source, restored, arguments


def test_verifies_canonical_signed_source_restore_pair_and_returns_raw_hash_generations():
    _, _, _, _, source, restored, arguments = _case()
    result = verify_owner_generation_pair(**arguments)
    assert result["status"] == "verified_not_authorized"
    assert result["source_owner_generation"] == hashlib.sha256(source).hexdigest()
    assert result["restored_owner_generation"] == hashlib.sha256(restored).hexdigest()
    assert result["source_sequence"] == 7 and result["restored_sequence"] == 8
    assert result["rollback_protection"] == "not_provided"
    assert result["runtime_admission"] == "not_performed"
    assert result["source_runtime_sha256"] == "3" * 64
    assert result["restored_runtime_sha256"] == "4" * 64


@pytest.mark.parametrize("field,expected", [
    ("expected_owner_lock_sha256", "9" * 64),
    ("expected_fence_id", "other-fence"),
    ("expected_checkpoint_id", "other-checkpoint"),
    ("expected_instance_id", "vm112"),
    ("expected_profile", "recipes"),
    ("expected_deployment_sha256", "9" * 64),
    ("expected_source_runtime_sha256", "9" * 64),
    ("expected_restored_runtime_sha256", "9" * 64),
])
def test_rejects_mismatched_independent_scope_and_runtime_pins(field, expected):
    *_, arguments = _case()
    arguments = deepcopy(arguments)
    arguments[field] = expected
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_SCOPE_MISMATCH"):
        verify_owner_generation_pair(**arguments)


def test_rejects_unpinned_authority_key():
    _, _, _, _, _, _, arguments = _case()
    arguments["authority_public_key_sha256"] = "9" * 64
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_AUTHORITY_KEY_PIN_MISMATCH"):
        verify_owner_generation_pair(**arguments)


def test_rejects_receipts_signed_by_wrong_authority_root():
    wrong_root = Ed25519PrivateKey.generate()
    *_, arguments = _case()
    arguments["source_receipt_bytes"] = _receipt(wrong_root, role="source", sequence=7)
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_SIGNATURE_INVALID"):
        verify_owner_generation_pair(**arguments)


@pytest.mark.parametrize(("role", "runtime_hash", "expected_code"), [
    ("source", "9" * 64, "STORAGE_OWNER_GENERATION_SCOPE_MISMATCH"),
    ("restored", "9" * 64, "STORAGE_OWNER_GENERATION_SCOPE_MISMATCH"),
])
def test_rejects_signed_runtime_digest_outside_independent_pin(role, runtime_hash, expected_code):
    private, _, _, restore, source, _, arguments = _case()
    if role == "source":
        arguments["source_receipt_bytes"] = _receipt(
            private, role=role, sequence=7, runtime_hash=runtime_hash,
        )
        source_hash = hashlib.sha256(arguments["source_receipt_bytes"]).hexdigest()
        arguments["restored_receipt_bytes"] = _receipt(
            private, role="restored", sequence=8, source_hash=source_hash,
            restore_hash=hashlib.sha256(restore).hexdigest(),
        )
    else:
        arguments["restored_receipt_bytes"] = _receipt(
            private, role=role, sequence=8,
            source_hash=hashlib.sha256(source).hexdigest(),
            restore_hash=hashlib.sha256(restore).hexdigest(), runtime_hash=runtime_hash,
        )
    with pytest.raises(ValueError, match=expected_code):
        verify_owner_generation_pair(**arguments)


def test_rejects_repeated_expected_runtime_identity():
    *_, arguments = _case()
    arguments["expected_restored_runtime_sha256"] = arguments["expected_source_runtime_sha256"]
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_RUNTIME_IDENTITIES_REPEATED"):
        verify_owner_generation_pair(**arguments)


def test_rejects_sequence_below_independent_floor():
    *_, arguments = _case()
    arguments["sequence_floor"] = 9
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_SEQUENCE_BELOW_FLOOR"):
        verify_owner_generation_pair(**arguments)


def test_rejects_noncanonical_raw_receipt_bytes():
    *_, arguments = _case()
    arguments["source_receipt_bytes"] += b"\n"
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_RECEIPT_NOT_CANONICAL"):
        verify_owner_generation_pair(**arguments)


def test_rejects_wrong_role_even_when_signature_is_valid():
    private, _, _, _, _, _, arguments = _case()
    arguments["source_receipt_bytes"] = _receipt(private, role="restored", sequence=7)
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_ROLE_INVALID"):
        verify_owner_generation_pair(**arguments)


def test_rejects_restored_receipt_with_wrong_source_link():
    private, _, _, restore, _, _, arguments = _case()
    wrong_source = "a" * 64
    arguments["restored_receipt_bytes"] = _receipt(
        private, role="restored", sequence=8,
        source_hash=wrong_source, restore_hash=hashlib.sha256(restore).hexdigest(),
    )
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_LINKAGE_INVALID"):
        verify_owner_generation_pair(**arguments)


def test_rejects_restore_receipt_hash_mismatch():
    *_, arguments = _case()
    arguments["restore_receipt_bytes"] += b"x"
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_RESTORE_RECEIPT_PIN_MISMATCH"):
        verify_owner_generation_pair(**arguments)


def test_rejects_restored_sequence_not_after_source():
    private, _, _, restore, source, _, arguments = _case()
    arguments["restored_receipt_bytes"] = _receipt(
        private, role="restored", sequence=7,
        source_hash=hashlib.sha256(source).hexdigest(),
        restore_hash=hashlib.sha256(restore).hexdigest(),
    )
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_LINKAGE_INVALID"):
        verify_owner_generation_pair(**arguments)
