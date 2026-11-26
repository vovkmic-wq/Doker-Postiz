"""Focused checks for the contract-bound C03 service layer."""

import hashlib
from datetime import datetime, timedelta, timezone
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
    assert "state.ack_outbox" in app.state.supported_operations
    assert "state.bind_claim" in app.state.supported_operations
    assert "state.inspect_binding" in app.state.supported_operations
    assert "state.renew_claim" in app.state.supported_operations
    assert "state.revoke_claim" in app.state.supported_operations
    assert "state.ack_outbox" not in app.state.missing_operations
    assert "state.bind_claim" not in app.state.missing_operations
    assert "state.begin_effect" in app.state.missing_operations


def test_claim_reply_preserves_revocation_barrier_and_marks_expiry():
    now = datetime.now(timezone.utc)
    row = {"state": "active", "kind": "recipe", "resource_id": "recipe-claim-test",
           "binding_id": "binding-claim-test", "job_id": "job-claim-test", "queue_epoch": 1,
           "operation_id": "op-claim-test", "input_hash": "a" * 64, "worker_id": "worker-test",
           "resource_fence": 7, "not_after": now - timedelta(seconds=1), "barrier": None}
    expired = service._binding_reply(row, now)
    assert expired["state"] == "expired" and expired["grant"]["resource_fence"] == 7
    row["state"] = "revoked"
    row["barrier"] = {"resource": {"kind": "recipe", "id": "recipe-claim-test"},
                      "binding_id": "binding-claim-test", "resource_fence": 8,
                      "blocked_at": service.utc_text(now)}
    assert service._binding_reply(row, now) == {"state": "revoked", "barrier": row["barrier"]}


def test_outbox_ack_is_contract_gated_to_s02_and_returns_correlated_receipt():
    from fastapi.testclient import TestClient

    class AckStore:
        def __init__(self):
            self.request = None

        def ack_outbox(self, request):
            self.request = request
            return {"event_id": request["event_id"], "job_id": request["job_id"],
                    "acked_at": "2026-11-26T12:00:00Z"}

    raw_tokens = {"relay": "synthetic-relay-token", "editor": "synthetic-editor-token"}
    credentials = [
        {"token_sha256": hashlib.sha256(token.encode()).hexdigest(), "role": role,
         "subject": f"test-{role.lower()}"}
        for role, token in (("S02", raw_tokens["relay"]), ("S01", raw_tokens["editor"]))
    ]
    store = AckStore()
    app = service.create_app(store=store, credentials=credentials, contract_dir=CONTRACT_DIR)
    headers = {"X-Recept-Contract": service.CONTRACT_VERSION,
               "X-Recept-Contract-SHA256": service.CONTRACT_SHA256,
               "Authorization": f"Bearer {raw_tokens['relay']}"}
    payload = {"event_id": "event-ack-test-1", "idempotency_key": "outbox-ack-test-1",
               "job_id": "job-ack-test-1", "input_hash": "a" * 64}
    with TestClient(app) as client:
        accepted = client.post("/v1/state-store/ack-outbox", json=payload, headers=headers)
        assert accepted.status_code == 200
        assert accepted.json() == {"event_id": payload["event_id"], "job_id": payload["job_id"],
                                   "acked_at": "2026-11-26T12:00:00Z"}
        assert store.request == payload
        denied = client.post("/v1/state-store/ack-outbox", json=payload,
                             headers={**headers, "Authorization": f"Bearer {raw_tokens['editor']}"})
        assert denied.status_code == 403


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
