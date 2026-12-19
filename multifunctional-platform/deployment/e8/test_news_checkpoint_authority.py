import base64
from datetime import datetime, timezone
from hashlib import sha256

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

import news_checkpoint_authority as authority
from storage_snapshot_producer import canonical_json


def _sha(data):
    return sha256(data).hexdigest()


def _pem(key):
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


@pytest.fixture
def issuance(monkeypatch, tmp_path):
    owner, verifier, generation, boundary = (Ed25519PrivateKey.generate() for _ in range(4))
    rules = {"archive_uuid": "separate-archive", "publication_authority": False,
             "expected_writers": ["news-worker"]}
    mandate = {"rules": rules, "components": ["hub"]}
    policy = {"schema": "storage-policy-v4", "owner_public_key_hex": owner.public_key().public_bytes_raw().hex(),
              "mandate": mandate}
    policy = {**policy, "signature": {
        "algorithm": "Ed25519", "key_id": "vm113-news-ru-storage-policy",
        "value": base64.b64encode(owner.sign(canonical_json(policy))).decode("ascii"),
    }}
    documents = {name: canonical_json({"checkpoint_id": "c1", "fixture": name}) for name in (
        "backup", "restore", "capture", "capture_plan", "deployment", "source_runtime", "restored_runtime",
    )}
    documents["policy"] = canonical_json(policy)
    documents["roster"] = canonical_json([{"service": "news-worker"}])
    key_pin = _sha(generation.public_key().public_bytes_raw())
    head = "b" * 64
    lock = {
        "instance_id": authority.INSTANCE, "profile": "news", "operation": "new_collection",
        "publication_authority": False, "checkpoint_id": "c1", "fence_id": "f1",
        "expected_ledger_head_sha256": head, "authority_public_key_sha256": key_pin,
        **{field: _sha(documents[name]) for field, name in (
            ("policy_sha256", "policy"), ("backup_sha256", "backup"), ("restore_sha256", "restore"),
            ("capture_evidence_sha256", "capture"), ("capture_plan_sha256", "capture_plan"),
            ("deployment_sha256", "deployment"), ("source_runtime_sha256", "source_runtime"),
            ("restored_runtime_sha256", "restored_runtime"),
        )},
    }
    documents["owner_lock"] = canonical_json(lock)
    documents["request"] = canonical_json({
        "schema": "storage-owner-generation-issue-request-v1", "request_id": "exact",
        "source_payload": {}, "restored_payload_template": {}, "authority_key_id": "owner-generation",
        "authority_public_key_pem_b64": base64.b64encode(_pem(generation)).decode("ascii"),
        "authority_public_key_sha256": key_pin,
        "restore_receipt_b64": base64.b64encode(documents["restore"]).decode("ascii"),
        "expected_owner_lock_sha256": _sha(documents["owner_lock"]), "expected_fence_id": "f1",
        "expected_checkpoint_id": "c1", "expected_instance_id": authority.INSTANCE, "expected_profile": "news",
        "expected_deployment_sha256": _sha(documents["deployment"]),
        "expected_source_runtime_sha256": _sha(documents["source_runtime"]),
        "expected_restored_runtime_sha256": _sha(documents["restored_runtime"]),
        "sequence_floor": 13, "expected_ledger_head_sha256": head,
    })
    pair = canonical_json({"source_receipt_b64": "YQ==", "restored_receipt_b64": "Yg=="})
    calls = []
    monkeypatch.setattr(authority, "validate_runtime_policy", lambda *a, **k: calls.append("policy"))
    monkeypatch.setattr(authority, "next_checkpoint", lambda *a, **k: (
        calls.append("renewal") or {"sequence": 12, "digest": "c" * 64, "backup_due": False}
    ))
    monkeypatch.setattr(authority, "_roster", lambda raw, pin: ([{"service": "news-worker"}], pin))
    monkeypatch.setattr(authority, "_capture_evidence", lambda *a, **k: calls.append("capture"))
    monkeypatch.setattr(authority, "_normalize_request", lambda **k: calls.append("request"))
    monkeypatch.setattr(authority, "reserve_owner_generation_pair", lambda **k: (
        calls.append("reserve") or {"status": "reserved", "ledger_head_sha256": "d" * 64}
    ))
    monkeypatch.setattr(authority, "commit_reserved_owner_generation_pair", lambda **k: (
        calls.append(("commit", k["expected_ledger_head_sha256"])) or {"status": "issued", "artifact": pair}
    ))
    monkeypatch.setattr(authority, "issue_checkpoint_boundary", lambda **k: (
        calls.append(("boundary", k["owner_generation_evidence"].source_receipt_bytes))
        or {"boundary_bytes": b"signed"}
    ))
    return dict(
        documents=documents, approved_hashes={key: _sha(value) for key, value in documents.items()}, renewal={},
        owner_key=owner.public_key(), verifier_key=verifier.public_key(), owner_generation_signer=generation,
        authority_public_key_bytes=_pem(generation), authority_key_id="owner-generation",
        authority_public_key_sha256=key_pin, boundary_signer=boundary,
        boundary_public_key_bytes=_pem(boundary), boundary_key_id="checkpoint-boundary",
        boundary_public_key_sha256=_sha(boundary.public_key().public_bytes_raw()),
        previous_renewal_sequence=11, previous_renewal_sha256="a" * 64, expected_ledger_head_sha256=head,
        sequence_floor=13, archive=tmp_path, verified_archive_uuid="separate-archive",
        now=datetime(2026, 12, 16, tzinfo=timezone.utc),
    ), calls, pair


def test_mandate_validates_then_reserves_commits_and_issues_boundary(issuance):
    args, calls, pair = issuance
    result = authority.issue_mandated_checkpoint(**args)
    assert calls == ["policy", "renewal", "capture", "request", "reserve", ("commit", "d" * 64), ("boundary", b"a")]
    assert result["owner_pair_bytes"] == pair
    assert result["boundary_bytes"] == b"signed" and result["renewal_sequence"] == 12


@pytest.mark.parametrize("attack", ["foreign-archive", "changed-bytes", "writer-roster", "wrong-ledger", "same-signer"])
def test_refuses_untrusted_inputs_without_ledger_mutation(issuance, monkeypatch, attack):
    args, calls, _ = issuance
    if attack == "foreign-archive":
        args["verified_archive_uuid"] = "elsewhere"
    elif attack == "changed-bytes":
        args["documents"]["capture"] = b"changed"
    elif attack == "writer-roster":
        monkeypatch.setattr(authority, "_roster", lambda raw, pin: ([{"service": "other"}], pin))
    elif attack == "wrong-ledger":
        args["expected_ledger_head_sha256"] = "0" * 64
    else:
        args["boundary_signer"] = args["owner_generation_signer"]
    with pytest.raises(ValueError, match="STORAGE_CHECKPOINT_AUTHORITY_"):
        authority.issue_mandated_checkpoint(**args)
    assert "reserve" not in calls


def test_exact_retry_uses_the_previously_issued_pair(issuance, monkeypatch):
    args, calls, pair = issuance
    monkeypatch.setattr(authority, "reserve_owner_generation_pair", lambda **k: (
        calls.append("reserve") or {"status": "issued", "request_artifact": pair}
    ))
    assert authority.issue_mandated_checkpoint(**args)["owner_pair_bytes"] == pair
    assert calls[-2:] == ["reserve", ("boundary", b"a")]


def test_generation_request_stable_and_bound():
    import json

    key = Ed25519PrivateKey.generate()
    pins = {k: _sha(k.encode()) for k in authority._HASHED_INPUTS - {"request", "owner_lock"}}
    args = dict(pins=pins, checkpoint_id="news-vm113-111122223333", fence_id="fence-1",
                authority_key_id="owner-generation", authority_public_key_bytes=_pem(key),
                authority_public_key_sha256=_sha(key.public_key().public_bytes_raw()),
                expected_ledger_head_sha256="b" * 64, sequence_floor=15, restore_bytes=b"restore")
    lock, request = authority.prepare_generation_request(**args)
    assert authority.prepare_generation_request(**args) == (lock, request)
    assert json.loads(lock)["publication_authority"] is False
    parsed = json.loads(request)
    assert parsed["expected_owner_lock_sha256"] == _sha(lock)
    assert parsed["source_payload"]["sequence"] == 15
    assert parsed["restored_payload_template"]["sequence"] == 16
    assert parsed["restored_payload_template"]["restore_receipt_sha256"] == pins["restore"]
    for change in (dict(restore_bytes=b"wrong"), dict(checkpoint_id="foreign"),
                   dict(sequence_floor=True), dict(pins=dict(pins, policy=""))):
        with pytest.raises(ValueError):
            authority.prepare_generation_request(**(args | change))
