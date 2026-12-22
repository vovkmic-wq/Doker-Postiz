import base64
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from types import SimpleNamespace

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

import storage_news_renewal as renewal_module
import storage_cycle_pins as cli
from storage_news_delegation import (
    DelegationContext,
    build_delegated_cycle_pins,
    verify_delegated_cycle_pins,
)
from storage_snapshot_producer import canonical_json


NOW = datetime(2026, 12, 16, 18, tzinfo=timezone.utc)
INSTANCE = "news-ru-production-vm113"


def _sign(body, key, key_id):
    return {**body, "signature": {
        "algorithm": "Ed25519", "key_id": key_id,
        "value": base64.b64encode(key.sign(canonical_json(body))).decode(),
    }}


@pytest.fixture
def issuance(monkeypatch, tmp_path):
    owner, verifier = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    rules = {
        "instance_id": INSTANCE, "profile": "news", "publication_authority": False,
        "allowed_operations": ["new_collection", "new_preparation", "new_send"],
        "baseline_manifest_sha256": "a" * 64, "observer_image_digest": "sha256:" + "b" * 64,
        "backup_max_age_seconds": 86400, "restore_max_age_seconds": 604800,
    }
    mandate = _sign({
        "schema": "news-storage-mandate-v1", "instance_id": INSTANCE, "rules": rules,
        "components": ["hub"], "interval_seconds": 43200,
        "verifier_sha256": sha256(verifier.public_key().public_bytes_raw()).hexdigest(),
    }, owner, "news-storage-owner")
    backup, restore = b"exact backup receipt", b"exact restore receipt"
    renewal = _sign({
        "schema": "news-storage-renewal-v1", "sequence": 12, "previous_sha256": "c" * 64,
        "mandate_sha256": sha256(canonical_json(mandate)).hexdigest(),
        "backup_sha256": sha256(backup).hexdigest(), "restore_sha256": sha256(restore).hexdigest(),
    }, verifier, "news-storage-verifier")

    def recovery(**inputs):
        assert inputs["required_components"] == {"hub"}
        if (inputs["backup_pin"] != sha256(inputs["backup_bytes"]).hexdigest()
                or inputs["restore_pin"] != sha256(inputs["restore_bytes"]).hexdigest()):
            raise ValueError("STORAGE_RECOVERY_FIXTURE_PIN_MISMATCH")
        return {"backup_restore": {"last_verified_backup_at": "2026-12-16T17:00:00Z",
                                   "last_restore_test_at": "2026-12-16T17:15:00Z"}}

    monkeypatch.setattr(renewal_module, "verify_storage_recovery", recovery)
    context = DelegationContext(
        project="project-news", policy_key_id="storage-policy-key",
        policy_expires_at=NOW + timedelta(hours=1),
        fixed_pins={name: "d" * 64 for name in ("policy", "tables", "readiness", "plan", "boundary")},
        pinned_rules=rules, previous_pins_sequence=17, previous_manifest_sha256="e" * 64,
        previous_renewal_sequence=11, previous_renewal_sha256="c" * 64,
    )
    args = dict(mandate=mandate, renewal=renewal, context=context, owner_key=owner.public_key(),
                verifier_key=verifier.public_key(), archive=tmp_path, backup=backup, restore=restore, now=NOW)
    return args, verifier


def test_delegation_builds_exact_independent_successor_and_d11_view(issuance):
    args, verifier = issuance
    document = build_delegated_cycle_pins(**args, signer=verifier)
    assert document["sequence"] == 18
    assert document["renewal_sequence"] == 12
    assert document["expires_at"] == "2026-12-16T19:00:00Z"
    result = verify_delegated_cycle_pins(document, **args)
    assert result == {
        "sequence": 18, "pins": {**args["context"].fixed_pins,
                                 "backup": sha256(args["backup"]).hexdigest(),
                                 "restore": sha256(args["restore"]).hexdigest()},
        "policy_key_id": "storage-policy-key",
        "manifest_sha256": sha256(canonical_json(document)).hexdigest(),
    }


@pytest.mark.parametrize("changes", [
    {"sequence": 19}, {"instance_id": "news-foreign"}, {"profile": "finance"},
    {"previous_manifest_sha256": "0" * 64},
    {"issued_at": "2026-12-16T17:14:59Z"},
    {"expires_at": "2026-12-16T20:00:00Z"},
    {"publication_authority": True},
])
def test_valid_verifier_signature_cannot_widen_delegation(issuance, changes):
    args, verifier = issuance
    document = build_delegated_cycle_pins(**args, signer=verifier)
    body = {key: value for key, value in document.items() if key != "signature"}
    with pytest.raises(ValueError, match="STORAGE_DELEGATION_"):
        verify_delegated_cycle_pins(_sign({**body, **changes}, verifier, "news-storage-verifier"), **args)


@pytest.mark.parametrize("pin", ["policy", "tables", "readiness", "plan", "boundary", "backup", "restore"])
def test_exact_pins_required_even_with_delegated_signature(issuance, pin):
    args, verifier = issuance
    document = build_delegated_cycle_pins(**args, signer=verifier)
    body = {key: value for key, value in document.items() if key != "signature"}
    body["pins"] = {**body["pins"], pin: "0" * 64}
    with pytest.raises(ValueError, match="STORAGE_DELEGATION_PINS_MISMATCH"):
        verify_delegated_cycle_pins(_sign(body, verifier, "news-storage-verifier"), **args)


def test_refuses_wrong_signer_and_replayed_or_mutated_recovery(issuance):
    args, verifier = issuance
    document = build_delegated_cycle_pins(**args, signer=verifier)
    with pytest.raises(ValueError, match="STORAGE_DELEGATION_SIGNER_MISMATCH"):
        build_delegated_cycle_pins(**args, signer=Ed25519PrivateKey.generate())
    with pytest.raises(ValueError, match="STORAGE_RECOVERY_FIXTURE_PIN_MISMATCH"):
        verify_delegated_cycle_pins(document, **(args | {"backup": b"changed"}))
    with pytest.raises(ValueError, match="STORAGE_EVIDENCE_CHAIN"):
        verify_delegated_cycle_pins(document, **(args | {
            "context": replace(args["context"], previous_renewal_sequence=12),
        }))


def test_due_backup_does_not_invalidate_existing_unexpired_pins(issuance):
    args, verifier = issuance
    args["context"] = replace(args["context"], policy_expires_at=None)
    document = build_delegated_cycle_pins(**args, signer=verifier)
    due = args | {"now": NOW + timedelta(hours=11)}
    assert verify_delegated_cycle_pins(document, **due)["sequence"] == 18
    with pytest.raises(ValueError, match="STORAGE_DELEGATION_RENEWAL_STALE"):
        build_delegated_cycle_pins(**due, signer=verifier)
    with pytest.raises(ValueError, match="STORAGE_DELEGATION_TIME_INVALID"):
        verify_delegated_cycle_pins(document, **(args | {"now": NOW + timedelta(hours=12)}))


@pytest.mark.parametrize("attack", ["none", "wrong-owner", "wrong-scope", "wrong-hash", "noncanonical"])
def test_cli_delegation_binds_signed_policy_and_external_context(issuance, tmp_path, monkeypatch, attack):
    import storage_governance_runtime
    from cryptography.hazmat.primitives import serialization

    args, verifier = issuance
    owner = Ed25519PrivateKey.generate()
    mandate_body = {key: value for key, value in args["mandate"].items() if key != "signature"}
    mandate = _sign(mandate_body, owner, "news-storage-owner")
    renewal_body = {key: value for key, value in args["renewal"].items() if key != "signature"}
    renewal_body["mandate_sha256"] = sha256(canonical_json(mandate)).hexdigest()
    renewal = _sign(renewal_body, verifier, "news-storage-verifier")
    policy = _sign({"schema": "storage-policy-v4", "owner_public_key_hex": owner.public_key().public_bytes_raw().hex(),
                    "mandate": mandate}, owner, "vm113-news-ru-storage-policy")
    fixed = {**args["context"].fixed_pins, "policy": sha256(canonical_json(policy)).hexdigest()}
    context = replace(args["context"], fixed_pins=fixed, policy_key_id="vm113-news-ru-storage-policy")
    args.update(owner_key=owner.public_key(), mandate=mandate, renewal=renewal, context=context)
    document = build_delegated_cycle_pins(**args, signer=verifier)
    inputs, trust, policy_root = (tmp_path / suffix for suffix in ("inputs", "trust", "policy"))
    for path in (inputs, trust, policy_root):
        path.mkdir()
    (policy_root / "policy.json").write_bytes(canonical_json(policy))
    (inputs / "backup.json").write_bytes(args["backup"])
    (inputs / "restore.json").write_bytes(args["restore"])
    (inputs / "renewal.json").write_bytes(canonical_json(renewal))
    context_body = {
        "schema": "news-storage-delegation-context-v1", "fixed_pins": fixed,
        "previous_pins_sequence": context.previous_pins_sequence,
        "previous_manifest_sha256": context.previous_manifest_sha256,
        "previous_renewal_sequence": context.previous_renewal_sequence,
        "previous_renewal_sha256": context.previous_renewal_sha256,
    }
    if attack == "wrong-hash":
        context_body["fixed_pins"] = {**fixed, "policy": "f" * 64}

    def pem(key):
        return key.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

    public = owner.public_key() if attack != "wrong-owner" else verifier.public_key()
    trust_contents = {"context.json": canonical_json(context_body),
                      "policy.pub.pem": pem(public), "verifier.pub.pem": pem(verifier.public_key())}
    monkeypatch.setattr(cli, "_read_root_trust", lambda _trust, name, _limit: trust_contents[name])
    monkeypatch.setattr(cli, "_delegated_archive", lambda _paths: tmp_path)
    monkeypatch.setattr(cli, "_read_bytes", lambda path, _limit: path.read_bytes())
    monkeypatch.setattr(storage_governance_runtime, "validate_runtime_policy",
                        lambda checked, *, now: checked if checked == policy else pytest.fail("changed policy"))

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(cli, "datetime", FixedClock)
    settings = SimpleNamespace(key_id="news-storage-verifier", instance=INSTANCE,
                               profile="finance" if attack == "wrong-scope" else "news",
                               project=context.project, image=document["image_digest"])
    digest = sha256(canonical_json(document)).hexdigest() if attack != "noncanonical" else "0" * 64
    if attack == "none":
        assert cli._read_delegated_cycle(document, digest, args=settings,
                                        paths=(inputs, trust, policy_root))["manifest_sha256"] == digest
    else:
        with pytest.raises(ValueError, match="STORAGE_"):
            cli._read_delegated_cycle(document, digest, args=settings, paths=(inputs, trust, policy_root))

def _ttl_fixture(issuance, ttl):
    args, verifier = issuance
    owner = Ed25519PrivateKey.generate()
    def unsigned(body):
        return {k: v for k, v in body.items() if k != "signature"}
    mandate = _sign(unsigned(args["mandate"]) | {
        "interval_seconds": 39600, "delegation_ttl_seconds": ttl,
    }, owner, "news-storage-owner")
    renewal = _sign(unsigned(args["renewal"]) | {
        "mandate_sha256": sha256(canonical_json(mandate)).hexdigest(),
    }, verifier, "news-storage-verifier")
    return args | dict(owner_key=owner.public_key(), mandate=mandate, renewal=renewal,
                       context=replace(args["context"], policy_expires_at=None)), verifier


def test_signed_overlap(issuance):
    args, verifier = _ttl_fixture(issuance, 46800)
    doc = build_delegated_cycle_pins(**args, signer=verifier)
    assert doc["expires_at"] == "2026-12-17T07:00:00Z"
    due = args | {"now": NOW + timedelta(hours=10)}
    with pytest.raises(ValueError, match="STORAGE_DELEGATION_RENEWAL_STALE"):
        build_delegated_cycle_pins(**due, signer=verifier)
    assert verify_delegated_cycle_pins(doc, **(args | {"now": NOW + timedelta(hours=12)}))
    with pytest.raises(ValueError, match="STORAGE_DELEGATION_TIME_INVALID"):
        verify_delegated_cycle_pins(doc, **(args | {"now": NOW + timedelta(hours=13)}))
    args["mandate"]["delegation_ttl_seconds"] += 1
    with pytest.raises(ValueError, match="STORAGE_MANDATE_SIGNATURE"):
        verify_delegated_cycle_pins(doc, **args)


@pytest.mark.parametrize("ttl", [True, None, "46800", 39600.1, 39599, 86401])
def test_bad_overlap(issuance, ttl):
    args, verifier = _ttl_fixture(issuance, ttl)
    with pytest.raises(ValueError, match="STORAGE_MANDATE_SCHEDULE"):
        build_delegated_cycle_pins(**args, signer=verifier)


def test_overlap_limited_by_evidence(issuance):
    args, verifier = _ttl_fixture(issuance, 86400)
    doc = build_delegated_cycle_pins(**args, signer=verifier)
    assert doc["expires_at"] == "2026-12-17T17:00:00Z"


@pytest.mark.parametrize("legacy", [True, False])
def test_verifier_cannot_add_a_second(issuance, legacy):
    args, verifier = issuance if legacy else _ttl_fixture(issuance, 46800)
    args["context"] = replace(args["context"], policy_expires_at=None)
    doc = build_delegated_cycle_pins(**args, signer=verifier)
    del doc["signature"]
    assert doc["expires_at"] == ("2026-12-17T06:00:00Z" if legacy else "2026-12-17T07:00:00Z")
    doc["expires_at"] = doc["expires_at"].replace(":00Z", ":01Z")
    with pytest.raises(ValueError, match="STORAGE_DELEGATION_TIME_INVALID"):
        verify_delegated_cycle_pins(_sign(doc, verifier, "news-storage-verifier"), **args)
