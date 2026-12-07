from datetime import timedelta
import hashlib
import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from storage_admission import SNAPSHOT_READY_FILE, SNAPSHOT_READY_SCHEMA, check_storage_admission
from storage_snapshot_producer import canonical_json, produce_storage_snapshot
from test_storage_governance import snapshot
from test_storage_governance_runtime import (
    NOW, POLICY_KEY_ID, POLICY_PRIVATE_KEY, SNAPSHOT_KEY_ID, SNAPSHOT_PRIVATE_KEY,
    public_key_pem, runtime_policy, signed,
)


@pytest.fixture
def inputs():
    policy = runtime_policy()
    raw = canonical_json(policy)
    pin = hashlib.sha256(raw).hexdigest()
    support_key = Ed25519PrivateKey.generate()
    source = snapshot()
    support = {
        "schema": "storage-support-evidence-v2", "instance_id": "news-a", "profile": "news",
        "policy_sha256": pin, "observed_at": source["observed_at"],
        "backup_receipt_sha256": "1" * 64, "restore_receipt_sha256": "2" * 64, "boundary_sha256": "3" * 64,
        **{key: source[key] for key in ("data_class_bytes", "critical_services", "backup_restore")},
    }
    evidence = policy["measurement_evidence"]
    kwargs = {
        "policy_bytes": raw, "policy_pin": pin, "boundary_pin": support["boundary_sha256"],
        "policy_key": POLICY_PRIVATE_KEY.public_key(),
        "policy_key_id": POLICY_KEY_ID, "support_key": support_key.public_key(),
        "support_key_id": "independent-support-test",
        "observer_key": SNAPSHOT_PRIVATE_KEY, "observer_key_id": SNAPSHOT_KEY_ID,
        "collector": {
            "observer_id": evidence["observer_id"], "observer_version": evidence["observer_version"],
            "image_digest": evidence["observer_image_digest"], "config_sha256": evidence["observer_config_sha256"],
        },
        "collect": lambda: {key: source[key] for key in ("volumes", "postgres", "components")},
        "clock": lambda: NOW,
    }
    return kwargs, support, support_key, source


@pytest.mark.parametrize("free_bytes,result", [(5000, "STORAGE_ADMISSION_ALLOWED"), (1, "STORAGE_ADMISSION_HARD_FLOOR")])
@pytest.mark.parametrize("policy_mode", ["normal", "window_exception", "bootstrap", "bootstrap_deferred_peaks"])
def test_snapshot_is_accepted_by_the_normal_admission_verifier(
        tmp_path, inputs, free_bytes, result, policy_mode, monkeypatch):
    import storage_admission

    # This fixture validates signed governance behavior, not a Linux mount.
    monkeypatch.setattr(storage_admission, "_read_directory_file",
                        lambda directory, filename, _env: (directory / filename).read_bytes())
    kwargs, support, key, source = inputs
    instance_id = "news-a"
    if policy_mode != "normal":
        instance_id = "news-ru-production-vm113"
        policy = json.loads(kwargs["policy_bytes"])
        policy["instance_id"] = instance_id
        policy["approval"]["window_exception"] = "vm113-news-ru-resource-window-shortfall-v1"
        policy["approval"]["window_journal_sha256"] = (
            "62def0cd9f05d7771e862a4b113822e9abb50eab7a4a57119bb80e7c6cbdccb1"
        )
        policy["measurement_evidence"]["window_id"] = "d12-vm113-omv-20261201T043009Z"
        policy["measurement_evidence"]["window_ended_at"] = "2026-11-28T11:59:59.137138Z"
        if policy_mode.startswith("bootstrap"):
            policy.update(valid_from="2026-11-28T12:00:00Z", valid_until="2026-11-29T12:00:00Z")
            policy["approval"]["bootstrap"] = "vm113-news-ru-measure-on-start-v1"
            policy["measurement_evidence"]["throughput_per_hour"] = None
        if policy_mode == "bootstrap_deferred_peaks":
            policy["measurement_evidence"]["volume_peaks"] = None
            policy["volumes"][0].update(
                measured_peak_bytes=0, measured_peak_inodes=0, hard_free_bytes=700, hard_free_inodes=250,
            )
        del policy["signature"]
        signed(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)
        kwargs["policy_bytes"] = canonical_json(policy)
        kwargs["policy_pin"] = hashlib.sha256(kwargs["policy_bytes"]).hexdigest()
        support.update(instance_id=instance_id, policy_sha256=kwargs["policy_pin"])
    source["volumes"][0]["free_bytes"] = free_bytes
    signed(support, key_id=kwargs["support_key_id"], private_key=key)
    receipt = produce_storage_snapshot(**kwargs, support=support)
    root = tmp_path / "inputs"
    root.mkdir()
    (root / "policy.json").write_bytes(kwargs["policy_bytes"])
    payload = canonical_json(receipt)
    (root / "snapshot.json").write_bytes(payload)
    (root / SNAPSHOT_READY_FILE).write_bytes(canonical_json({
        "schema": SNAPSHOT_READY_SCHEMA, "snapshot_sha256": hashlib.sha256(payload).hexdigest(),
    }))
    policy_public = tmp_path / "policy.pem"
    policy_public.write_bytes(public_key_pem(POLICY_PRIVATE_KEY))
    observer_public = tmp_path / "observer.pem"
    observer_public.write_bytes(public_key_pem(SNAPSHOT_PRIVATE_KEY))
    env = {
        "EDITORIAL_STORAGE_ADMISSION_MODE": "required", "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(root),
        "STORAGE_ADMISSION_DEVICE": "8:1", "STORAGE_ADMISSION_MOUNT_ROOT": "/",
        "STORAGE_ADMISSION_DIRECTORY_INODE": "1",
        "EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256": kwargs["policy_pin"],
        "EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID": POLICY_KEY_ID,
        "EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE": str(policy_public),
        "EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID": SNAPSHOT_KEY_ID,
        "EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE": str(observer_public),
    }
    operation = "new_send" if policy_mode == "normal" else "new_collection"
    decision = check_storage_admission(operation, instance_id=instance_id, profile="news", env=env, now=NOW)
    assert decision["reason_code"] == result
    if policy_mode.startswith("bootstrap"):
        for operation in ("new_preparation", "new_generation", "new_send"):
            assert not check_storage_admission(operation, instance_id=instance_id, profile="news",
                                               env=env, now=NOW)["allowed"]


@pytest.mark.parametrize("case,reason", [
    ("tampered", "STORAGE_PRODUCER_SUPPORT_SIGNATURE_INVALID"),
    ("wrong_policy", "STORAGE_PRODUCER_SUPPORT_SCOPE_MISMATCH"),
    ("wrong_boundary", "STORAGE_PRODUCER_SUPPORT_SCOPE_MISMATCH"),
    ("legacy_support", "STORAGE_PRODUCER_SUPPORT_SCOPE_MISMATCH"),
    ("stale", "STORAGE_PRODUCER_SUPPORT_TIME_INVALID"),
    ("slow_run", "STORAGE_PRODUCER_UNSAFE_METRICS"),
    ("missing_component", "STORAGE_PRODUCER_COVERAGE_INCOMPLETE"),
    ("missing_mount", "STORAGE_PRODUCER_UNSAFE_METRICS"),
    ("backup_after_restore", "STORAGE_PRODUCER_RECOVERY_INVALID"),
])
def test_incomplete_or_unbound_snapshot_is_refused(inputs, case, reason):
    kwargs, support, key, source = inputs
    if case == "wrong_policy":
        support["policy_sha256"] = "0" * 64
    elif case == "wrong_boundary":
        support["boundary_sha256"] = "0" * 64
    elif case == "legacy_support":
        support["schema"] = "storage-support-evidence-v1"
        del support["boundary_sha256"]
    elif case == "stale":
        support["observed_at"] = "2026-11-28T11:00:00Z"
    elif case == "slow_run":
        kwargs["clock"] = iter((NOW, NOW + timedelta(hours=1))).__next__
    elif case == "missing_component":
        source["components"].pop()
    elif case == "missing_mount":
        source["volumes"][0]["mounted"] = False
    elif case == "backup_after_restore":
        support["backup_restore"]["last_verified_backup_at"] = "2026-11-28T12:00:01Z"
    signed(support, key_id=kwargs["support_key_id"], private_key=key)
    if case == "tampered":
        support["restore_receipt_sha256"] = "a" * 64
    with pytest.raises(ValueError, match=reason):
        produce_storage_snapshot(**kwargs, support=support)


def test_observer_key_cannot_also_authorize_support_evidence(inputs):
    kwargs, support, _, _ = inputs
    kwargs["support_key"] = SNAPSHOT_PRIVATE_KEY.public_key()
    signed(support, key_id=kwargs["support_key_id"], private_key=SNAPSHOT_PRIVATE_KEY)
    with pytest.raises(ValueError, match="STORAGE_PRODUCER_KEYS_NOT_SEPARATE"):
        produce_storage_snapshot(**kwargs, support=support)
