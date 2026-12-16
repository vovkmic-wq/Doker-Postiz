"""Contract tests for storage runtime v2 using synthetic-only fixture data.

These fixtures exercise validation logic; they are not D12 measurements, approval,
or production evidence and must never be deployed as admission inputs.
"""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import base64
import json
import os
import stat
from pathlib import Path

import jsonschema
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from storage_governance_runtime import evaluate_runtime_storage, validate_runtime_policy
from test_storage_governance import policy as v1_policy
from test_storage_governance import snapshot as v1_snapshot


NOW = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
POLICY_KEY_ID = "policy-authority-unit-test"
SNAPSHOT_KEY_ID = "storage-observer-unit-test"
# Ephemeral test-only keys are generated per process; no reusable private key is
# stored in source or can be installed as a production trust anchor.
POLICY_PRIVATE_KEY = Ed25519PrivateKey.generate()
SNAPSHOT_PRIVATE_KEY = Ed25519PrivateKey.generate()


def public_key_pem(private_key):
    return private_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def signed(document, *, key_id, private_key):
    document.pop("signature", None)
    canonical = json.dumps(document, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"), allow_nan=False).encode("utf-8")
    document["signature"] = {"algorithm": "Ed25519", "key_id": key_id,
                             "value": base64.b64encode(private_key.sign(canonical)).decode("ascii")}
    return document


def runtime_policy():
    policy = v1_policy()
    policy.update({
        "schema": "storage-policy-v2", "mode": "runtime", "synthetic_only": False,
        "instance_id": "news-a", "valid_from": "2026-11-27T12:00:00Z",
        "valid_until": "2026-12-04T12:00:00Z",
        "measurement_evidence": {
            "window_id": "fixture-window", "report_sha256": "a" * 64,
            "report_schema_sha256": "b" * 64, "observer_id": "fixture-observer",
            "observer_version": "test-only", "observer_image_digest": "sha256:" + "c" * 64,
            "observer_config_sha256": "d" * 64,
            "window_started_at": "2026-11-25T12:00:00Z",
            "window_ended_at": "2026-11-28T12:00:00Z", "sample_count": 73,
            "sample_interval_seconds": 3600, "volume_ids": ["news-data"],
            "volume_peaks": [{"volume_id": "news-data", "measured_peak_bytes": 1000,
                               "measured_peak_inodes": 1000}],
            "registry_sha256": "e" * 64, "registry_coverage": "complete",
            "backup_receipt_sha256": "f" * 64, "restore_receipt_sha256": "1" * 64,
            "throughput_per_hour": 1, "minimum_guest_elapsed_fraction": 0.99,
        },
        "approval": {"decision_id": "fixture-decision", "approval_ref": "fixture-ref",
                     "approval_record_sha256": "2" * 64, "approved_by": "fixture-reviewer",
                     "approved_at": "2026-11-28T12:00:00Z"},
    })
    return signed(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)


@pytest.mark.parametrize(("change", "reason"), [
    ({}, None),
    ({"instance_id": "news-a"}, "WINDOW_EXCEPTION_INVALID"),
    ({"window_id": "other-window"}, "WINDOW_EXCEPTION_INVALID"),
    ({"window_journal_sha256": "0" * 64}, "WINDOW_EXCEPTION_INVALID"),
    ({"window_journal_sha256": None}, "WINDOW_EXCEPTION_INVALID"),
    ({"window_ended_at": "2026-11-28T11:59:58.999999Z"}, "WINDOW_EXCEPTION_INVALID"),
    ({"throughput_per_hour": 0}, "WINDOW_INVALID"),
])
def test_vm113_window_exception_is_limited_to_approved_journal(change, reason):
    policy = runtime_policy()
    change = change.copy()
    policy["instance_id"] = change.pop("instance_id", "news-ru-production-vm113")
    policy["approval"]["window_exception"] = "vm113-news-ru-resource-window-shortfall-v1"
    digest = change.pop(
        "window_journal_sha256", "62def0cd9f05d7771e862a4b113822e9abb50eab7a4a57119bb80e7c6cbdccb1",
    )
    if digest is not None:
        policy["approval"]["window_journal_sha256"] = digest
    policy["measurement_evidence"].update(
        {"window_id": "d12-vm113-omv-20261201T043009Z", "window_ended_at": "2026-11-28T11:59:59.137138Z"} | change,
    )
    schema = json.loads(Path(__file__).with_name("storage-policy-v2.schema.json").read_text(encoding="utf-8"))
    if "window_ended_at" not in change:
        assert jsonschema.Draft202012Validator(schema).is_valid(policy) == (reason is None)
    if reason is None:
        assert validate_runtime_policy(policy, now=NOW) == policy
    else:
        with pytest.raises(ValueError, match=reason):
            validate_runtime_policy(policy, now=NOW)


@pytest.mark.parametrize("defer_peaks", [False, True])
def test_vm113_bootstrap_limits_operations(defer_peaks):
    policy = runtime_policy()
    policy.update(instance_id="news-ru-production-vm113", valid_from="2026-11-28T12:00:00Z",
                  valid_until="2026-11-29T12:00:00Z")
    policy["approval"]["bootstrap"] = "vm113-news-ru-measure-on-start-v1"
    policy["measurement_evidence"]["throughput_per_hour"] = None
    if defer_peaks:
        evidence = policy["measurement_evidence"]
        evidence.update(volume_peaks=None, window_started_at="2026-11-28T11:59:30Z",
                        sample_count=2, sample_interval_seconds=30)
        volume = policy["volumes"][0]
        volume.update(measured_peak_bytes=0, measured_peak_inodes=0, hard_free_bytes=700, hard_free_inodes=250)
        volume["hard_free_bytes"] = 600
        with pytest.raises(ValueError, match="BOOTSTRAP_RESERVE_INVALID"):
            validate_runtime_policy(policy, now=NOW)
        volume["hard_free_bytes"] = 700
        evidence["window_started_at"] = "2026-11-28T11:59:31Z"
        with pytest.raises(ValueError, match="WINDOW_INVALID"):
            validate_runtime_policy(policy, now=NOW)
        evidence["window_started_at"] = "2026-11-28T11:59:30Z"
        policy["approval"]["approved_at"] = "2026-11-28T12:15:01Z"
        with pytest.raises(ValueError, match="BOOTSTRAP_BASELINE_STALE"):
            validate_runtime_policy(policy, now=NOW + timedelta(minutes=16))
        policy["approval"]["approved_at"] = "2026-11-28T12:00:00Z"
    schema = json.loads(Path(__file__).with_name("storage-policy-v2.schema.json").read_text(encoding="utf-8"))
    assert jsonschema.Draft202012Validator(schema).is_valid(policy)
    sample = runtime_snapshot()
    sample["instance_id"] = sample["metrics"]["instance_id"] = policy["instance_id"]
    gates = evaluate_runtime_storage(sample, policy, now=NOW)["gates"]
    assert gates["new_collection"] == "allowed"
    assert all(gates[key] == "blocked" for key in ("new_preparation", "new_generation", "new_send"))
    policy["valid_until"] = "2026-11-29T12:00:01Z"
    with pytest.raises(ValueError, match="BOOTSTRAP_INVALID"):
        validate_runtime_policy(policy, now=NOW)
    del policy["approval"]["bootstrap"]
    assert not jsonschema.Draft202012Validator(schema).is_valid(policy)
    with pytest.raises(ValueError, match="RESERVE_UNMEASURED" if defer_peaks else "WINDOW_INVALID"):
        validate_runtime_policy(policy, now=NOW)


def runtime_snapshot():
    metrics = v1_snapshot()
    result = {
        "schema": "storage-snapshot-v2", "snapshot_id": "fixture-snapshot",
        "instance_id": "news-a", "profile": "news", "policy_id": "synthetic-news-storage",
        "policy_revision": 1, "observed_at": metrics["observed_at"],
        "collector": {"observer_id": "fixture-observer", "observer_version": "test-only",
                      "image_digest": "sha256:" + "c" * 64, "config_sha256": "d" * 64},
        "coverage": {"complete": True,
                     "expected_components": sorted({
                         "postgres_database", "postgres_wal", "c05_media_raw", "postiz", "temporal",
                         "search", "backup_archive", "docker", "temporary"}),
                     "missing_components": [], "unavailable_metrics": []},
        "metrics": metrics,
    }
    return signed(result, key_id=SNAPSHOT_KEY_ID, private_key=SNAPSHOT_PRIVATE_KEY)


def collection_continuity_policy():
    policy = runtime_policy()
    policy.update({
        "schema": "storage-policy-v3",
        "instance_id": "news-ru-production-vm113",
        "continuity_mode": "collection_only_until_revoked",
        "allowed_operations": ["new_collection"],
    })
    policy.pop("valid_from")
    policy.pop("valid_until")
    policy["approval"]["bootstrap"] = "vm113-news-ru-measure-on-start-v1"
    policy["measurement_evidence"]["throughput_per_hour"] = None
    return signed(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)


def test_v3_collection_continuity_bootstrap_still_requires_fresh_runtime_metrics():
    policy = collection_continuity_policy()
    schema = json.loads(Path(__file__).with_name("storage-policy-v3.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    assert jsonschema.Draft202012Validator(schema).is_valid(policy)

    later = NOW + timedelta(days=14)
    sample = runtime_snapshot()
    sample["instance_id"] = sample["metrics"]["instance_id"] = policy["instance_id"]
    fresh_stamp = later.strftime("%Y-%m-%dT%H:%M:%SZ")
    sample["observed_at"] = sample["metrics"]["observed_at"] = fresh_stamp
    sample["metrics"]["backup_restore"].update(
        last_verified_backup_at=fresh_stamp, last_restore_test_at=fresh_stamp,
    )
    sample = signed(sample, key_id=SNAPSHOT_KEY_ID, private_key=SNAPSHOT_PRIVATE_KEY)
    report = evaluate_runtime_storage(sample, policy, now=later)
    assert report["gates"]["new_collection"] == "allowed"
    assert all(report["gates"][operation] == "blocked" for operation in (
        "new_preparation", "new_generation", "new_send",
    ))

    stale_capacity = deepcopy(sample)
    old_stamp = (later - timedelta(seconds=policy["metric_max_age_seconds"] + 1)).strftime(
        "%Y-%m-%dT%H:%M:%SZ",
    )
    stale_capacity["observed_at"] = stale_capacity["metrics"]["observed_at"] = old_stamp
    stale_capacity["metrics"]["backup_restore"].update(
        last_verified_backup_at=old_stamp, last_restore_test_at=old_stamp,
    )
    stale_capacity = signed(stale_capacity, key_id=SNAPSHOT_KEY_ID, private_key=SNAPSHOT_PRIVATE_KEY)
    stale_report = evaluate_runtime_storage(stale_capacity, policy, now=later)
    assert stale_report["gates"]["new_collection"] == "blocked"

    stale = deepcopy(sample)
    stale["metrics"]["volumes"][0]["free_bytes"] = 1
    stale = signed(stale, key_id=SNAPSHOT_KEY_ID, private_key=SNAPSHOT_PRIVATE_KEY)
    blocked = evaluate_runtime_storage(stale, policy, now=later)
    assert blocked["gates"]["new_collection"] == "blocked"


@pytest.mark.parametrize(("field", "value"), [
    ("instance_id", "news-other"),
    ("profile", "finance"),
    ("allowed_operations", ["new_collection", "new_send"]),
    ("unknown_field", True),
])
def test_v3_collection_continuity_rejects_broader_or_unknown_scope(field, value):
    policy = collection_continuity_policy()
    if field == "unknown_field":
        policy[field] = value
    else:
        policy[field] = value
    policy.pop("signature")
    policy = signed(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)
    with pytest.raises(ValueError):
        validate_runtime_policy(policy, now=NOW)


@pytest.mark.parametrize("permit_send", [False, True])
def test_v3_bounded_news_gates_only_allow_selected_operations(permit_send):
    policy = runtime_policy()
    operations = ["new_collection", "new_preparation"]
    if permit_send:
        operations.append("new_send")
    policy.update({
        "schema": "storage-policy-v3",
        "continuity_mode": "bounded",
        "allowed_operations": operations,
    })
    policy = signed(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)

    report = evaluate_runtime_storage(runtime_snapshot(), policy, now=NOW)

    assert report["gates"]["new_collection"] == "allowed"
    assert report["gates"]["new_preparation"] == "allowed"
    assert report["gates"]["new_generation"] == "blocked"
    assert report["gates"]["new_send"] == ("allowed" if permit_send else "blocked")


def short_control_policy():
    policy = runtime_policy()
    policy.update(
        schema="storage-policy-v3", instance_id="news-ru-production-vm113",
        continuity_mode="bounded", allowed_operations=["new_collection", "new_preparation", "new_send"],
        valid_from="2026-11-28T12:00:00Z", valid_until="2026-11-29T12:00:00Z",
    )
    journal_sha = "3" * 64
    policy["approval"].update(
        window_exception="vm113-news-ru-short-control-window-v1", window_journal_sha256=journal_sha,
    )
    policy["measurement_evidence"].update(
        window_id="vm113-news-ru-control-" + journal_sha, window_started_at="2026-11-28T11:58:00Z",
        sample_count=3, sample_interval_seconds=60,
    )
    return signed(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)


def test_standing_mandate_validates_after_expiry_without_extending_original():
    from hashlib import sha256
    from storage_snapshot_producer import canonical_json

    original = short_control_policy()
    later = NOW + timedelta(days=12)
    with pytest.raises(ValueError, match="POLICY_EXPIRED"):
        validate_runtime_policy(original, now=later)
    policy = deepcopy(original)
    for k in ("valid_from", "valid_until"):
        del policy[k]
    rules = {k: deepcopy(policy[k]) for k in (
        "instance_id", "profile", "allowed_operations", "volumes", "data_classes",
        "metric_max_age_seconds", "backup_max_age_seconds", "restore_max_age_seconds")}
    for k in ("observer_image_digest", "observer_config_sha256"):
        rules[k] = policy["measurement_evidence"][k]
    rules.update(publication_authority=False, baseline_manifest_sha256="b" * 64, expected_writers=["poll"])
    mandate = signed(dict(schema="news-storage-mandate-v1", instance_id=policy["instance_id"],
                          components=["news"], rules=rules, verifier_sha256="a" * 64, interval_seconds=60),
                     key_id="news-storage-owner", private_key=POLICY_PRIVATE_KEY)
    policy.update(schema="storage-policy-v4", continuity_mode="verified_news_renewals",
                  mandate=mandate, owner_public_key_hex=POLICY_PRIVATE_KEY.public_key().public_bytes_raw().hex())
    policy["approval"]["approval_record_sha256"] = sha256(canonical_json(mandate)).hexdigest()

    def seal():
        return signed(policy, key_id="vm113-news-ru-storage-policy", private_key=POLICY_PRIVATE_KEY)

    validate_runtime_policy(seal(), now=later)
    policy["volumes"][0]["hard_free_bytes"] -= 1
    with pytest.raises(ValueError, match="MANDATE_INVALID"):
        validate_runtime_policy(seal(), now=later)
    policy["volumes"][0]["hard_free_bytes"] += 1
    mandate["rules"]["publication_authority"] = True
    with pytest.raises(ValueError, match="MANDATE_INVALID"):
        validate_runtime_policy(seal(), now=later)


def test_vm113_short_control_opens_only_news_cycle_and_keeps_capacity_gate():
    policy = short_control_policy()
    schema = json.loads(Path(__file__).with_name("storage-policy-v3.schema.json").read_text(encoding="utf-8"))
    assert jsonschema.Draft202012Validator(schema).is_valid(policy)
    sample = runtime_snapshot()
    sample["instance_id"] = sample["metrics"]["instance_id"] = policy["instance_id"]
    sample = signed(sample, key_id=SNAPSHOT_KEY_ID, private_key=SNAPSHOT_PRIVATE_KEY)
    assert evaluate_runtime_storage(sample, policy, now=NOW)["gates"] == {
        "new_collection": "allowed", "new_preparation": "allowed", "new_generation": "blocked", "new_send": "allowed",
        "retention_apply": "requires_concrete_archive_package",
    }
    sample["metrics"]["volumes"][0]["free_bytes"] = 1
    sample = signed(sample, key_id=SNAPSHOT_KEY_ID, private_key=SNAPSHOT_PRIVATE_KEY)
    gates = evaluate_runtime_storage(sample, policy, now=NOW)["gates"]
    assert all(gates[operation] == "blocked" for operation in (
        "new_collection", "new_preparation", "new_generation", "new_send",
    ))


def test_vm113_short_control_measured_zero_keeps_fixed_reserve_buffer():
    policy = short_control_policy()
    volume = policy["volumes"][0]
    volume.update(measured_peak_bytes=0, measured_peak_inodes=0, hard_free_bytes=700, hard_free_inodes=250)
    policy["measurement_evidence"]["volume_peaks"][0].update(measured_peak_bytes=0, measured_peak_inodes=0)
    schema = json.loads(Path(__file__).with_name("storage-policy-v3.schema.json").read_text(encoding="utf-8"))
    assert jsonschema.Draft202012Validator(schema).is_valid(policy)
    assert validate_runtime_policy(policy, now=NOW) == policy

    volume["hard_free_bytes"] = 600
    with pytest.raises(ValueError, match="SHORT_CONTROL_RESERVE_INVALID"):
        validate_runtime_policy(policy, now=NOW)

    for field in ("window_exception", "window_journal_sha256"):
        del policy["approval"][field]
    assert not jsonschema.Draft202012Validator(schema).is_valid(policy)
    with pytest.raises(ValueError, match="RESERVE_UNMEASURED"):
        validate_runtime_policy(policy, now=NOW)


@pytest.mark.parametrize(("section", "field", "value", "code"), [
    (None, "instance_id", "news-other", "WINDOW_EXCEPTION_INVALID"),
    (None, "allowed_operations", ["new_collection", "new_preparation", "new_generation"], "WINDOW_EXCEPTION_INVALID"),
    (None, "valid_until", "2026-11-29T12:00:01Z", "WINDOW_EXCEPTION_INVALID"),
    ("approval", "window_journal_sha256", "4" * 64, "WINDOW_EXCEPTION_INVALID"),
    ("approval", "bootstrap", "vm113-news-ru-measure-on-start-v1", "BOOTSTRAP_INVALID"),
    ("measurement_evidence", "sample_count", 2, "WINDOW_INVALID"),
    ("measurement_evidence", "window_started_at", "2026-11-28T11:58:01Z", "WINDOW_INVALID"),
    ("measurement_evidence", "throughput_per_hour", 0, "WINDOW_INVALID"),
    ("measurement_evidence", "volume_peaks", None, "PEAK_EVIDENCE_INVALID"),
])
def test_vm113_short_control_rejects_different_scope_or_missing_measurements(section, field, value, code):
    policy = short_control_policy()
    target = policy[section] if section else policy
    target[field] = value
    with pytest.raises(ValueError, match=code):
        validate_runtime_policy(policy, now=NOW)


def test_v3_other_profiles_require_bounded_validity():
    policy = runtime_policy()
    policy.update({
        "schema": "storage-policy-v3", "instance_id": "finance-a", "profile": "finance",
        "continuity_mode": "bounded", "allowed_operations": ["new_collection"],
        "valid_from": "2026-11-28T11:00:00Z", "valid_until": "2026-11-29T11:00:00Z",
    })
    policy.pop("signature")
    policy = signed(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)
    assert validate_runtime_policy(policy, now=NOW) == policy
    policy.pop("valid_until")
    policy = signed(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)
    with pytest.raises(ValueError, match="STORAGE_RUNTIME_POLICY_SHAPE_INVALID"):
        validate_runtime_policy(policy, now=NOW)


def test_synthetic_fixture_runtime_contract_evaluates_and_binds_identity():
    # This verifies code paths only. Fixture evidence is not valid deployment evidence.
    report = evaluate_runtime_storage(runtime_snapshot(), runtime_policy(), now=NOW)
    assert report["instance_id"] == "news-a"
    assert report["profile"] == "news"
    assert report["policy_schema"] == "storage-policy-v2"
    assert report["policy_id"] == "synthetic-news-storage"
    assert report["snapshot_id"] == "fixture-snapshot"
    assert report["gates"]["new_collection"] == "allowed"
    assert report["gates"]["new_send"] == "allowed"


@pytest.mark.parametrize(("mutate", "reason"), [
    (lambda p: p["measurement_evidence"].pop("minimum_guest_elapsed_fraction"),
     "STORAGE_RUNTIME_POLICY_EVIDENCE_SHAPE_INVALID"),
    (lambda p: p["measurement_evidence"].update(window_ended_at="2026-11-28T11:59:59Z"),
     "STORAGE_RUNTIME_POLICY_WINDOW_INVALID"),
    (lambda p: p["measurement_evidence"].update(registry_coverage="partial"),
     "STORAGE_RUNTIME_POLICY_COVERAGE_INCOMPLETE"),
    (lambda p: p["measurement_evidence"]["volume_peaks"][0].update(measured_peak_bytes=999),
     "STORAGE_RUNTIME_POLICY_PEAK_EVIDENCE_MISMATCH"),
    (lambda p: p["measurement_evidence"].update(restore_receipt_sha256="bad"),
     "STORAGE_RUNTIME_POLICY_EVIDENCE_DIGEST_INVALID"),
    (lambda p: p.update(valid_until="2026-11-28T11:00:00Z"),
     "STORAGE_RUNTIME_POLICY_EXPIRED"),
    (lambda p: p["measurement_evidence"].update(window_ended_at="2026-11-20T12:00:00Z"),
     "STORAGE_RUNTIME_POLICY_EVIDENCE_STALE"),
    (lambda p: p.update(valid_until="2026-12-20T12:00:00Z"),
     "STORAGE_RUNTIME_POLICY_VALIDITY_TOO_LONG"),
])
def test_incomplete_or_invalid_runtime_evidence_fails_closed(mutate, reason):
    candidate = deepcopy(runtime_policy())
    mutate(candidate)
    with pytest.raises(ValueError, match=reason):
        validate_runtime_policy(candidate, now=NOW)


@pytest.mark.parametrize("ratio", [0, 1.01, float("nan"), True, "0.99"])
def test_runtime_policy_rejects_invalid_guest_uptime_ratio(ratio):
    candidate = runtime_policy()
    candidate["measurement_evidence"]["minimum_guest_elapsed_fraction"] = ratio

    with pytest.raises(ValueError, match="STORAGE_RUNTIME_POLICY_EVIDENCE_GUEST_RATIO_INVALID"):
        validate_runtime_policy(candidate, now=NOW)


@pytest.mark.parametrize(("field", "value", "reason"), [
    ("instance_id", "finance-a", "STORAGE_RUNTIME_SNAPSHOT_SCOPE_MISMATCH"),
    ("policy_revision", 2, "STORAGE_RUNTIME_SNAPSHOT_SCOPE_MISMATCH"),
    ("policy_revision", True, "STORAGE_RUNTIME_SNAPSHOT_SCOPE_MISMATCH"),
    ("observed_at", "2026-12-02T00:00:00Z", "STORAGE_RUNTIME_SNAPSHOT_TIME_INVALID"),
])
def test_runtime_snapshot_scope_and_time_are_bound(field, value, reason):
    candidate = runtime_snapshot()
    candidate[field] = value
    with pytest.raises(ValueError, match=reason):
        evaluate_runtime_storage(candidate, runtime_policy(), now=NOW)


@pytest.mark.parametrize(("field", "error"), [
    ("last_verified_backup_at", "STORAGE_BACKUP_TIME_INVALID"),
    ("last_restore_test_at", "STORAGE_RESTORE_TIME_INVALID"),
])
def test_signed_runtime_snapshot_rejects_future_backup_and_restore_times(field, error):
    candidate = runtime_snapshot()
    candidate["metrics"]["backup_restore"][field] = "2026-11-28T12:00:01Z"
    signed(candidate, key_id=SNAPSHOT_KEY_ID, private_key=SNAPSHOT_PRIVATE_KEY)

    with pytest.raises(ValueError, match=error):
        evaluate_runtime_storage(candidate, runtime_policy(), now=NOW)


def test_collector_and_component_coverage_must_match_approved_evidence():
    sample = runtime_snapshot()
    sample["collector"]["image_digest"] = "sha256:" + "9" * 64
    with pytest.raises(ValueError, match="STORAGE_RUNTIME_COLLECTOR_MISMATCH"):
        evaluate_runtime_storage(sample, runtime_policy(), now=NOW)


def test_required_docker_cannot_be_marked_not_applicable_in_complete_snapshot():
    sample = runtime_snapshot()
    docker = next(row for row in sample["metrics"]["components"] if row["component_id"] == "docker")
    docker.update(state="not_applicable", bytes=None, inodes=None)
    with pytest.raises(ValueError, match="STORAGE_RUNTIME_SNAPSHOT_COVERAGE_INCOMPLETE"):
        evaluate_runtime_storage(sample, runtime_policy(), now=NOW)


def test_signed_documents_are_invalidated_by_any_payload_change(tmp_path):
    from storage_admission import _verify_runtime_signature

    policy = runtime_policy()
    key_path = tmp_path / "trusted-policy.pem"
    (tmp_path / "inputs").mkdir()
    key_path.write_bytes(public_key_pem(POLICY_PRIVATE_KEY))
    env = {"EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID": POLICY_KEY_ID,
           "EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE": str(key_path)}
    _verify_runtime_signature(policy, env=env, input_directory=tmp_path / "inputs",
                              key_id_env="EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID",
                              key_file_env="EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE",
                              failure_code="STORAGE_ADMISSION_POLICY_SIGNATURE_INVALID")
    policy["instance_id"] = "finance-a"
    with pytest.raises(ValueError, match="STORAGE_ADMISSION_POLICY_SIGNATURE_INVALID"):
        _verify_runtime_signature(policy, env=env, input_directory=tmp_path / "inputs",
                                  key_id_env="EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID",
                                  key_file_env="EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE",
                                  failure_code="STORAGE_ADMISSION_POLICY_SIGNATURE_INVALID")
    sample = runtime_snapshot()
    sample["coverage"]["missing_components"] = ["postgres_wal"]
    with pytest.raises(ValueError, match="STORAGE_RUNTIME_SNAPSHOT_COVERAGE_INCOMPLETE"):
        evaluate_runtime_storage(sample, runtime_policy(), now=NOW)


def test_public_key_reader_rejects_opened_inode_mismatch(tmp_path, monkeypatch):
    import storage_admission

    policy = runtime_policy()
    key_path = tmp_path / "trusted-policy.pem"
    alternate_path = tmp_path / "alternate-policy.pem"
    input_directory = tmp_path / "inputs"
    input_directory.mkdir()
    pem = public_key_pem(POLICY_PRIVATE_KEY)
    key_path.write_bytes(pem)
    alternate_path.write_bytes(pem)
    env = {"EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID": POLICY_KEY_ID,
           "EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE": str(key_path)}
    original_open = os.open

    def swapped_open(path, flags, *args, **kwargs):
        if Path(path) == key_path:
            return original_open(alternate_path, flags, *args, **kwargs)
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(storage_admission.os, "open", swapped_open)
    with pytest.raises(ValueError, match="STORAGE_ADMISSION_POLICY_SIGNATURE_INVALID"):
        storage_admission._verify_runtime_signature(
            policy, env=env, input_directory=input_directory,
            key_id_env="EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID",
            key_file_env="EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE",
            failure_code="STORAGE_ADMISSION_POLICY_SIGNATURE_INVALID",
        )


def test_public_key_reader_rejects_group_or_world_writable_mode(tmp_path):
    import storage_admission

    if os.name != "posix":
        pytest.skip("POSIX permission bits are not meaningful on this platform")

    policy = runtime_policy()
    key_path = tmp_path / "trusted-policy.pem"
    input_directory = tmp_path / "inputs"
    input_directory.mkdir()
    key_path.write_bytes(public_key_pem(POLICY_PRIVATE_KEY))
    try:
        key_path.chmod(0o666)
    except OSError:
        pytest.skip("file permission changes are unavailable on this platform")
    if not stat.S_IMODE(key_path.stat().st_mode) & 0o022:
        pytest.skip("POSIX group/world write bits are unavailable on this platform")
    env = {"EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID": POLICY_KEY_ID,
           "EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE": str(key_path)}
    with pytest.raises(ValueError, match="STORAGE_ADMISSION_POLICY_SIGNATURE_INVALID"):
        storage_admission._verify_runtime_signature(
            policy, env=env, input_directory=input_directory,
            key_id_env="EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID",
            key_file_env="EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE",
            failure_code="STORAGE_ADMISSION_POLICY_SIGNATURE_INVALID",
        )


def test_v2_schemas_are_valid_and_accept_only_test_fixture_contract_shape():
    profiles = Path(__file__).parent
    policy_schema = json.loads((profiles / "storage-policy-v2.schema.json").read_text(encoding="utf-8"))
    snapshot_schema = json.loads((profiles / "storage-snapshot-v2.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(policy_schema)
    jsonschema.Draft202012Validator.check_schema(snapshot_schema)
    assert jsonschema.Draft202012Validator(policy_schema).is_valid(runtime_policy())
    assert jsonschema.Draft202012Validator(snapshot_schema).is_valid(runtime_snapshot())
    invalid = deepcopy(runtime_policy())
    invalid["measurement_evidence"].pop("restore_receipt_sha256")
    assert not jsonschema.Draft202012Validator(policy_schema).is_valid(invalid)
    invalid = deepcopy(runtime_policy())
    invalid["measurement_evidence"].pop("minimum_guest_elapsed_fraction")
    assert not jsonschema.Draft202012Validator(policy_schema).is_valid(invalid)


@pytest.mark.parametrize(
    ("mount_path", "valid"),
    [("/", True), ("/srv/news", True), ("relative", False), ("/../srv", False),
     ("/srv/../news", False), ("/srv/..", False)],
)
def test_policy_mount_path_schema_accepts_root_and_rejects_parent_segments(mount_path, valid):
    profiles = Path(__file__).parent
    for schema_name in ("storage-policy.schema.json", "storage-policy-v2.schema.json"):
        schema = json.loads((profiles / schema_name).read_text(encoding="utf-8"))
        path_rule = schema["$defs"]["volume"]["properties"]["mount_path"]
        assert jsonschema.Draft202012Validator(path_rule).is_valid(mount_path) is valid


@pytest.mark.parametrize("ratio", [0, 1.01, True, "0.99"])
def test_v2_schema_rejects_invalid_guest_uptime_fraction(ratio):
    profiles = Path(__file__).parent
    policy_schema = json.loads((profiles / "storage-policy-v2.schema.json").read_text(encoding="utf-8"))
    candidate = deepcopy(runtime_policy())
    candidate["measurement_evidence"]["minimum_guest_elapsed_fraction"] = ratio
    assert not jsonschema.Draft202012Validator(policy_schema).is_valid(candidate)
