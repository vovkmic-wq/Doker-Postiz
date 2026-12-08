import hashlib
import json
import os

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

import storage_support_issue as issuer
from storage_snapshot_producer import _verify, canonical_json
import storage_host_docker_metrics as host_metrics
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


def prepare_host_docker_v3(issue_inputs, *, v2=False):
    kwargs, facts, signer = issue_inputs
    inputs = kwargs["inputs"]
    policy = runtime_policy()
    policy["instance_id"] = "news-ru-production-vm113"
    if not v2:
        policy["volumes"][0]["mount_path"] = "/srv/editorial-containers"
    else:
        base_volume = dict(policy["volumes"][0])
        mounts = {"news-project": "/srv/max-postiz-e1", "docker-data": "/srv/editorial-containers",
                  "vm-root": "/"}
        policy["volumes"] = []
        for volume_id, mount_path in mounts.items():
            row = dict(base_volume, volume_id=volume_id, mount_path=mount_path)
            policy["volumes"].append(row)
        policy["measurement_evidence"]["volume_ids"] = list(mounts)
        policy["measurement_evidence"]["volume_peaks"] = [
            {"volume_id": volume_id, "measured_peak_bytes": 1000, "measured_peak_inodes": 1000}
            for volume_id in mounts
        ]
    plan = json.loads((inputs / "recovery-plan.json").read_bytes())
    plan["instance_id"] = policy["instance_id"]
    plan_bytes = canonical_json(plan)
    (inputs / "recovery-plan.json").write_bytes(plan_bytes)
    kwargs["plan_pin"] = hashlib.sha256(plan_bytes).hexdigest()
    helper_config = {
        "schema": "storage-host-docker-config-v2" if v2 else "storage-host-docker-config-v1",
        "instance_id": policy["instance_id"], "profile": "news",
        "component_id": "docker", "volume_id": "docker-data" if v2 else "news-data",
        "policy_path": "/etc/max-postiz/storage-observer/storage-policy.json",
        "expected_device": {"major": 8, "minor": 16}, "max_age_seconds": 300,
        "max_entries": 5_000_000, "deadline_seconds": 120,
        "allowed_excluded_mounts": {"mode": "exclude-nested", "allowed_fstypes": ["overlay"],
                                    "require_different_device": True, "descend": False},
        "helper_id": "storage-docker-stat", "helper_version": "1.0.0", "helper_sha256": "a" * 64,
    }
    helper_config_sha = hashlib.sha256(canonical_json(helper_config)).hexdigest()
    if v2:
        alias_specs = [("news-project", "/srv/max-postiz-e1", "/volume/project", "8:32"),
                       ("docker-data", "/srv/editorial-containers", "/volume/docker", "8:16"),
                       ("vm-root", "/", "/volume/root", "8:1")]
        volume_rows, aliases = [], []
        for volume_id, policy_path, observer_path, device in alias_specs:
            observer = {"mount_path": observer_path, "mount_root": "/", "device": device,
                        "consumers": [volume_id]}
            volume_rows.append({"volume_id": volume_id, **observer})
            aliases.append({"volume_id": volume_id, "filesystem_uuid": "aaaaaaaa-1111-2222-3333-bbbbbbbbbbbb",
                            "policy_mount_path": policy_path, "observer": observer})
        observer_volume = {"mount_path": "/volume/docker", "mount_root": "/", "device": "8:16",
                           "consumers": ["docker-data"]}
    else:
        observer_volume = {"mount_path": "/volume/news-data", "mount_root": "/", "device": "8:16",
                           "consumers": policy["volumes"][0]["consumers"]}
        volume_rows = [{"volume_id": "news-data", **observer_volume}]
        aliases = [{"volume_id": "news-data", "filesystem_uuid": "a" * 8 + "-1111-2222-3333-" + "b" * 12,
                    "policy_mount_path": "/srv/editorial-containers", "observer": observer_volume}]
    config = {"schema": "storage-collector-config-v2", "observer_id": "fixture-observer",
              "observer_version": "test-only", "postgres": [],
              "components": {"volumes": volume_rows}, "max_entries": 100,
              "budget_seconds": 5, "policy_key_id": POLICY_KEY_ID, "support_key_id": "support",
              "observer_key_id": "observer",
              "host_docker_receipt": {"schema": "storage-host-docker-observer-config-v1",
                                      "helper_config": helper_config,
                                      "helper_config_sha256": helper_config_sha},
              "volume_aliases": aliases}
    config_bytes = canonical_json(config)
    config_pin = hashlib.sha256(config_bytes).hexdigest()
    policy["measurement_evidence"]["observer_config_sha256"] = config_pin
    del policy["signature"]
    signed(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)
    policy_bytes = canonical_json(policy)
    policy_pin = hashlib.sha256(policy_bytes).hexdigest()
    (inputs / "policy.json").write_bytes(policy_bytes)
    facts.update(instance_id=policy["instance_id"], policy_sha256=policy_pin)
    (inputs / "collector.json").write_bytes(config_bytes)
    (inputs / "application.json").write_bytes(canonical_json(facts))
    nonce = "9" * 64
    receipt = {
        "schema": "storage-host-docker-receipt-v2" if v2 else "storage-host-docker-receipt-v1",
        "instance_id": policy["instance_id"], "profile": "news",
        "helper_config_sha256": helper_config_sha, "policy_sha256": policy_pin,
        "collector_config_sha256": config_pin, "image_digest": policy["measurement_evidence"]["observer_image_digest"],
        "nonce": nonce, "observed_at": facts["observed_at"], "expires_at": "2026-11-28T12:05:00Z",
        "component_id": "docker", "volume_id": "docker-data" if v2 else "news-data",
        "path": "/srv/editorial-containers/docker",
        "device": {"major": 8, "minor": 16, "mount_id": "42", "mount_root": "/"},
        "metrics": {"allocated_bytes": 793, "allocated_inodes": 45, "entries_scanned": 50,
                    "elapsed_ms": 4, "complete": True},
        "nested_mounts": {"policy_sha256": hashlib.sha256(canonical_json(host_metrics._OVERLAY_POLICY)).hexdigest(),
                           "excluded_count": 23, "excluded_digest": "b" * 64},
    }
    if v2:
        receipt["components"] = [
            {"component_id": "postgres_database", "volume_id": "news-project",
             "path": "/srv/max-postiz-e1/news-ru-production-vm113/instance-data/news-ru-production-vm113/postgres/base",
             "state": "measured", "bytes": 1200, "inodes": 30},
            {"component_id": "postgres_wal", "volume_id": "news-project",
             "path": "/srv/max-postiz-e1/news-ru-production-vm113/instance-data/news-ru-production-vm113/postgres/pg_wal",
             "state": "measured", "bytes": 300, "inodes": 5},
            {"component_id": "temporal", "volume_id": "docker-data",
             "path": "/srv/editorial-containers/docker/volumes/news-ru-vm113-postiz_postiz-db-data/_data/base/17775",
             "state": "measured", "bytes": 200, "inodes": 40},
            {"component_id": "temporary", "volume_id": "vm-root", "path": chr(47) + "tmp",
             "state": "measured", "bytes": 100, "inodes": 8},
        ]
    receipt_bytes = canonical_json(receipt)
    receipt_name = f"host-docker-{nonce}.json"
    (inputs / receipt_name).write_bytes(receipt_bytes)
    return kwargs | {
        "policy_pin": policy_pin, "collector_config_pin": config_pin,
        "image_digest": policy["measurement_evidence"]["observer_image_digest"],
        "docker_receipt_name": receipt_name, "docker_receipt_pin": hashlib.sha256(receipt_bytes).hexdigest(),
        "docker_receipt_nonce": nonce,
    }, facts, signer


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


@pytest.mark.parametrize("v2", [False, True])
def test_v3_support_signs_exact_fresh_docker_receipt_without_new_signer(monkeypatch, issue_inputs, v2):
    kwargs, facts, signer = prepare_host_docker_v3(issue_inputs, v2=v2)

    def verified(**params):
        return {
            "backup_receipt_sha256": kwargs["backup_pin"], "restore_receipt_sha256": kwargs["restore_pin"],
            "boundary_sha256": kwargs["boundary_pin"],
            "backup_restore": {"last_verified_backup_at": facts["observed_at"],
                               "last_restore_test_at": facts["observed_at"], "last_restore_test_state": "passed"},
        }

    monkeypatch.setattr(issuer, "verify_coordinated_recovery", verified)
    support = issuer.issue_storage_support(**kwargs, application_pin=hashlib.sha256(canonical_json(facts)).hexdigest())
    _verify(support, signer.public_key(), "support", "BAD_SUPPORT_SIGNATURE")
    assert support["schema"] == "storage-support-evidence-v3"
    assert support["host_docker"]["receipt_sha256"] == kwargs["docker_receipt_pin"]
    assert support["host_docker"]["receipt"]["nonce"] == kwargs["docker_receipt_nonce"]
    assert len(support["host_docker"]["receipt"].get("components", [])) == (4 if v2 else 0)


@pytest.mark.parametrize("change,reason", [
    ({"collector_config_pin": "0" * 64}, "STORAGE_SUPPORT_DOCKER_CONFIG_PIN_MISMATCH"),
    ({"docker_receipt_nonce": "0" * 64}, "STORAGE_HOST_RECEIPT_SCOPE_MISMATCH"),
])
def test_v3_refuses_unbound_host_receipt_before_signing(monkeypatch, issue_inputs, change, reason):
    kwargs, facts, _ = prepare_host_docker_v3(issue_inputs)
    kwargs.update(change)
    monkeypatch.setattr(issuer, "verify_coordinated_recovery", lambda **_params: {
        "backup_receipt_sha256": kwargs["backup_pin"], "restore_receipt_sha256": kwargs["restore_pin"],
        "boundary_sha256": kwargs["boundary_pin"],
        "backup_restore": {"last_verified_backup_at": facts["observed_at"],
                           "last_restore_test_at": facts["observed_at"], "last_restore_test_state": "passed"},
    })
    with pytest.raises(ValueError, match=reason):
        issuer.issue_storage_support(**kwargs, application_pin=hashlib.sha256(canonical_json(facts)).hexdigest())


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
