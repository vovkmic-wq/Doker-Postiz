import hashlib

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

import storage_support_issue as issuer
from storage_snapshot_producer import _verify, canonical_json
from test_storage_governance import snapshot
from test_storage_governance_runtime import NOW, POLICY_KEY_ID, POLICY_PRIVATE_KEY, public_key_pem, runtime_policy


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
