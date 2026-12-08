import hashlib
import json
import os

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

import storage_support_issue as issuer
from storage_snapshot_producer import _verify, canonical_json
from test_storage_governance import snapshot
from test_storage_governance_runtime import NOW, POLICY_KEY_ID, POLICY_PRIVATE_KEY, public_key_pem, runtime_policy, signed
from test_storage_owner_generation import _receipt


@pytest.fixture
def issue_inputs(monkeypatch, tmp_path):
    support_key = Ed25519PrivateKey.generate()
    policy_path = tmp_path / "policy.json"
    policy_bytes = canonical_json(runtime_policy())
    policy_path.write_bytes(policy_bytes)
    pin = hashlib.sha256(policy_bytes).hexdigest()
    plan = {"schema": "storage-recovery-plan-v2", "instance_id": "news-a", "profile": "news",
            "required_components": ["hub", "uploads"], "policy_key_id": POLICY_KEY_ID, "support_key_id": "support",
            "boundary_key_id": "witness", "expected_writers": ["editorial"]}
    plan_bytes = canonical_json(plan)
    (tmp_path / "recovery-plan.json").write_bytes(plan_bytes)
    (tmp_path / "policy.pub.pem").write_bytes(public_key_pem(POLICY_PRIVATE_KEY))
    (tmp_path / "boundary.pub.pem").write_bytes(public_key_pem(Ed25519PrivateKey.generate()))
    (tmp_path / "support.pem").write_bytes(support_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    (tmp_path / "backup.json").write_bytes(b"backup")
    (tmp_path / "restore.json").write_bytes(b"restore")
    (tmp_path / "boundary.json").write_bytes(b"boundary")
    app_metrics = snapshot()
    facts = {"schema": "storage-application-evidence-v1", "instance_id": "news-a", "profile": "news",
             "policy_sha256": pin, **{key: app_metrics[key] for key in ("observed_at", "data_class_bytes", "critical_services")}}
    monkeypatch.setattr(issuer, "_read_bytes", lambda path, *_args, **_kwargs: path.read_bytes())
    return {
        "inputs": tmp_path, "keys": tmp_path, "archive": tmp_path, "policy_pin": pin,
        "plan_pin": hashlib.sha256(plan_bytes).hexdigest(),
        "backup_pin": "1" * 64, "restore_pin": "2" * 64, "boundary_pin": hashlib.sha256(b"boundary").hexdigest(),
        "clock": lambda: NOW,
    }, facts, support_key


def issue(kwargs, facts, *, pin=None):
    payload = canonical_json(facts)
    (kwargs["inputs"] / "application.json").write_bytes(payload)
    return issuer.issue_storage_support(**kwargs, application_pin=pin or hashlib.sha256(payload).hexdigest())


def test_issues_only_after_independent_recovery_verification(monkeypatch, issue_inputs):
    kwargs, facts, signer = issue_inputs

    def verified(**params):
        assert params["backup_bytes"] == b"backup" and params["restore_bytes"] == b"restore"
        assert params["required_components"] == {"hub", "uploads"}
        assert params["expected_writers"] == {"editorial"} and params["boundary_key_id"] == "witness"
        assert params["boundary_bytes"] == b"boundary"
        assert params["now"] == NOW
        return {
            "backup_receipt_sha256": kwargs["backup_pin"], "restore_receipt_sha256": kwargs["restore_pin"],
            "boundary_sha256": kwargs["boundary_pin"],
            "backup_restore": {"last_verified_backup_at": facts["observed_at"],
                               "last_restore_test_at": facts["observed_at"], "last_restore_test_state": "passed"},
        }

    monkeypatch.setattr(issuer, "verify_coordinated_recovery", verified)
    support = issue(kwargs, facts)
    _verify(support, signer.public_key(), "support", "BAD_SUPPORT_SIGNATURE")
    assert support["schema"] == "storage-support-evidence-v2"
    assert support["backup_receipt_sha256"] == kwargs["backup_pin"]
    assert support["restore_receipt_sha256"] == kwargs["restore_pin"]
    assert support["boundary_sha256"] == kwargs["boundary_pin"]


def test_refuses_boundary_substitution(issue_inputs):
    kwargs, facts, _ = issue_inputs
    (kwargs["inputs"] / "boundary.json").write_bytes(b"foreign boundary")
    with pytest.raises(ValueError, match="STORAGE_SUPPORT_BOUNDARY_PIN_MISMATCH"):
        issue(kwargs, facts)


def test_v3_uses_only_pinned_owner_evidence_and_requires_both_receipts(monkeypatch, issue_inputs):
    kwargs, facts, _ = issue_inputs
    inputs = kwargs["inputs"]
    plan_path = inputs / "recovery-plan.json"
    plan = json.loads(plan_path.read_bytes())
    authority = Ed25519PrivateKey.generate()
    fingerprint = hashlib.sha256(authority.public_key().public_bytes_raw()).hexdigest()
    plan.update(schema="storage-recovery-plan-v3", owner_generation={
        "authority_key_id": "owner-authority", "authority_public_key_sha256": fingerprint,
        "owner_lock_sha256": "3" * 64, "deployment_sha256": "4" * 64,
        "source_runtime_sha256": "5" * 64, "restored_runtime_sha256": "6" * 64, "sequence_floor": 7,
    })
    plan_bytes = canonical_json(plan)
    plan_path.write_bytes(plan_bytes)
    kwargs["plan_pin"] = hashlib.sha256(plan_bytes).hexdigest()
    (inputs / "owner-source.json").write_bytes(b"source")
    (inputs / "owner-generation.pub.pem").write_bytes(public_key_pem(authority))
    with pytest.raises(OSError):
        issue(kwargs, facts)


    (inputs / "owner-restored.json").write_bytes(b"restored")

    def reject(**params):
        evidence = params["owner_generation_evidence"]
        assert evidence.source_receipt_bytes == b"source"
        assert evidence.restored_receipt_bytes == b"restored"
        assert evidence.authority_public_key_sha256 == fingerprint
        assert evidence.sequence_floor == 7
        raise ValueError("STORAGE_CHECKPOINT_OWNER_GENERATION_MISMATCH")

    monkeypatch.setattr(issuer, "verify_coordinated_recovery", reject)
    with pytest.raises(ValueError, match="STORAGE_CHECKPOINT_OWNER_GENERATION_MISMATCH"):
        issue(kwargs, facts)


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="archive verification requires POSIX directory descriptors")
def test_v3_signs_support_only_for_verified_archive_and_owner_pair(issue_inputs):
    kwargs, facts, signer = issue_inputs
    inputs = kwargs["inputs"]
    plan_path = inputs / "recovery-plan.json"
    plan = json.loads(plan_path.read_bytes())
    authority = Ed25519PrivateKey.generate()
    scope = {"instance_id": "news-a", "profile": "news", "checkpoint_id": "checkpoint-113-4"}
    plan.update(schema="storage-recovery-plan-v3", required_components=["hub"], owner_generation={
        "authority_key_id": "owner-generation-authority",
        "authority_public_key_sha256": hashlib.sha256(authority.public_key().public_bytes_raw()).hexdigest(),
        "owner_lock_sha256": "1" * 64, "deployment_sha256": "2" * 64,
        "source_runtime_sha256": "3" * 64, "restored_runtime_sha256": "4" * 64, "sequence_floor": 7,
    })

    def write_json(name, value):
        raw = canonical_json(value)
        (inputs / name).write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    kwargs["plan_pin"] = write_json("recovery-plan.json", plan)
    artifact = b"synthetic archive"
    (inputs / "hub.dump").write_bytes(artifact)
    kwargs["backup_pin"] = write_json("backup.json", {
        **scope, "schema": "storage-backup-receipt-v1", "state": "verified",
        "verified_at": facts["observed_at"], "components": [{
            "component_id": "hub", "artifact": "hub.dump", "byte_length": len(artifact),
            "sha256": hashlib.sha256(artifact).hexdigest(), "source_fingerprint_sha256": "b" * 64,
        }],
    })
    kwargs["restore_pin"] = write_json("restore.json", {
        **scope, "schema": "storage-restore-receipt-v1", "state": "passed",
        "verified_at": facts["observed_at"], "isolated": True, "paused": True,
        "backup_receipt_sha256": kwargs["backup_pin"],
        "components": [{"component_id": "hub", "restored_fingerprint_sha256": "b" * 64}],
    })
    source = _receipt(authority, role="source", sequence=7, **scope)
    source_hash = hashlib.sha256(source).hexdigest()
    restored = _receipt(authority, role="restored", sequence=8, source_hash=source_hash,
                        restore_hash=kwargs["restore_pin"], **scope)
    (inputs / "owner-source.json").write_bytes(source)
    (inputs / "owner-restored.json").write_bytes(restored)
    (inputs / "owner-generation.pub.pem").write_bytes(public_key_pem(authority))
    boundary_key = Ed25519PrivateKey.generate()
    (inputs / "boundary.pub.pem").write_bytes(public_key_pem(boundary_key))
    kwargs["boundary_pin"] = write_json("boundary.json", signed({
        **scope, "schema": "storage-checkpoint-boundary-v1", "fence_id": "fence-113-4",
        "backup_sha256": kwargs["backup_pin"], "restore_sha256": kwargs["restore_pin"],
        "source_owner_generation": source_hash, "restored_owner_generation": hashlib.sha256(restored).hexdigest(),
        "opened_at": facts["observed_at"], "closed_at": facts["observed_at"], "writers": ["editorial"],
        "captures": [{"component_id": "hub", "started_at": facts["observed_at"],
                      "finished_at": facts["observed_at"]}],
    }, key_id="witness", private_key=boundary_key))
    support = issue(kwargs, facts)
    _verify(support, signer.public_key(), "support", "BAD_SUPPORT_SIGNATURE")
    assert support["restore_receipt_sha256"] == kwargs["restore_pin"]
    (inputs / "hub.dump").write_bytes(b"synthetic damage!")
    with pytest.raises(ValueError, match="STORAGE_RECOVERY_ARTIFACT_MISMATCH"):
        issue(kwargs, facts)
@pytest.mark.parametrize("changes,pin,reason", [
    ({}, "0" * 64, "STORAGE_SUPPORT_APPLICATION_PIN_MISMATCH"),
    ({"instance_id": "news-b"}, None, "STORAGE_SUPPORT_APPLICATION_SCOPE_MISMATCH"),
    ({"observed_at": "2026-11-28T10:00:00Z"}, None, "STORAGE_SUPPORT_APPLICATION_TIME_INVALID"),
    ({"data_class_bytes": {"unbudgeted": 1}}, None, "STORAGE_SUPPORT_APPLICATION_METRICS_INVALID"),
])
def test_refuses_untrusted_application_facts_before_archive_read(issue_inputs, changes, pin, reason):
    kwargs, facts, _ = issue_inputs
    with pytest.raises(ValueError, match=reason):
        issue(kwargs, {**facts, **changes}, pin=pin)
