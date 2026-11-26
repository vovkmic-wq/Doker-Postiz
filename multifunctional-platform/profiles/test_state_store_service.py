"""Focused checks for the contract-bound C03 service layer."""

import hashlib
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import state_store_service as service


CONTRACT_DIR = Path(__file__).parents[1] / "contracts/recipes-v1/specs/integration"


def test_contract_is_pinned_and_unfinished_operations_are_reported():
    handoffs, openapi, schemas = service._load_contract(CONTRACT_DIR)
    assert handoffs["contract_sha256"] == service.CONTRACT_SHA256
    service._SCHEMA_ROOT = schemas
    credentials = [{"token_sha256": hashlib.sha256(b"synthetic").hexdigest(),
                    "role": "S01", "subject": "test-editor"}]
    app = service.create_app(store=object(), credentials=credentials, contract_dir=CONTRACT_DIR)
    assert "state.write" in app.state.supported_operations
    assert "state.bind_claim" in app.state.missing_operations
    assert "state.begin_effect" in app.state.missing_operations


def test_state_write_hash_excludes_signature_but_not_pin_identity():
    base = {"command_id": "cmd-test-1", "command_hash": "0" * 64,
            "asset_pin_receipts": [{"pin": {"reference_id": "ref-1"}, "signature": "one"}]}
    first = service._command_hash(base)
    base["asset_pin_receipts"][0]["signature"] = "two"
    assert service._command_hash(base) == first
    base["asset_pin_receipts"][0]["pin"]["reference_id"] = "ref-2"
    assert service._command_hash(base) != first


def test_pin_receipt_requires_trusted_ed25519_signature():
    _, _, schemas = service._load_contract(CONTRACT_DIR)
    service._SCHEMA_ROOT = schemas
    private = Ed25519PrivateKey.generate()
    public = private.public_key()
    signed = {
        "pin": {"asset": {"asset_id": "asset-test-1", "revision": 1,
                           "sha256": "a" * 64},
                "reference_id": "recipe-test-1", "scope": "preparation"},
        "pinned_at": "2026-11-26T10:00:00Z", "issuer": "artifact-store",
        "key_id": "test-pin-key",
    }
    import base64
    receipt = {**signed, "signature": base64.urlsafe_b64encode(
        private.sign(service.canonical(signed))).decode("ascii").rstrip("=")}
    refs = service._verify_pin_receipts([receipt], {"test-pin-key": public})
    assert refs == {("asset-test-1", 1, "a" * 64)}
    receipt["signature"] = "A" * 86
    with pytest.raises(service.StateStoreError, match="ASSET_PIN_INVALID"):
        service._verify_pin_receipts([receipt], {"test-pin-key": public})


def test_person_role_write_scopes_are_separate():
    assert service.PERSON_KINDS["viewer"] == set()
    assert service.PERSON_KINDS["operator"] == {"pause"}
    assert "settings" not in service.PERSON_KINDS["editor"]
    assert "pause" not in service.PERSON_KINDS["editor"]
