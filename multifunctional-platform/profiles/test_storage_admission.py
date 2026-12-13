"""Fail-closed D11 admission adapter contracts (no runtime services)."""

from datetime import datetime, timedelta, timezone
import json
import hashlib
from threading import Event, Lock, Thread
import time

import pytest
from psycopg.pq import TransactionStatus

from storage_admission import SNAPSHOT_READY_FILE, SNAPSHOT_READY_SCHEMA, check_storage_admission


NOW = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)


def inputs(tmp_path, *, policy=None, snapshot=None):
    policy = policy or {"schema": "storage-policy-v1", "policy_id": "news-test", "revision": 3,
                        "profile": "news", "mode": "dry_run", "synthetic_only": True}
    snapshot = snapshot or {"schema": "storage-snapshot-v1", "instance_id": "news-a", "profile": "news"}
    (tmp_path / "policy.json").write_text(json.dumps(policy), encoding="utf-8")
    (tmp_path / "snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
    return {"EDITORIAL_STORAGE_ADMISSION_MODE": "synthetic_test",
            "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(tmp_path),
            "E8_SYNTHETIC_TRANSPORT": "1"}


def _install_required_file_read_test_seam(monkeypatch):
    """Keep signature tests independent of the host mount layout.

    Mount/device enforcement is covered by the Linux descriptor-boundary
    tests. This seam only substitutes file reads for portable signature tests.
    """
    import storage_admission

    monkeypatch.setattr(storage_admission, "_read_directory_file",
                        lambda directory, filename, _env: (directory / filename).read_bytes())


def test_unset_mode_preserves_non_compose_harnesses_without_reading_inputs():
    result = check_storage_admission("new_collection", instance_id="news-a", profile="news", env={})
    assert result == {"allowed": True, "state": "disabled", "reason_code": "STORAGE_ADMISSION_MODE_UNSET",
                      "policy_id": None, "policy_revision": None}
    # Legacy non-Compose call sites may not expose the full scoped identity.
    # Strict identity checks remain mandatory whenever admission is enabled.
    assert check_storage_admission("new_preparation", instance_id=None, profile=None, env={}) == result


def test_unknown_mode_and_invalid_operation_fail_closed():
    unknown = check_storage_admission("new_collection", instance_id="news-a", profile="news",
                                      env={"EDITORIAL_STORAGE_ADMISSION_MODE": "sometimes"})
    invalid = check_storage_admission("read", instance_id="news-a", profile="news", env={})
    assert unknown["reason_code"] == "STORAGE_ADMISSION_MODE_INVALID" and not unknown["allowed"]
    assert invalid["reason_code"] == "STORAGE_ADMISSION_OPERATION_INVALID" and not invalid["allowed"]


def test_configured_input_without_mode_fails_closed():
    result = check_storage_admission("new_collection", instance_id="news-a", profile="news",
                                     env={"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": "/missing"})
    assert result["reason_code"] == "STORAGE_ADMISSION_MODE_REQUIRED" and not result["allowed"]


def test_required_mode_missing_mount_pin_blocks_before_reading_any_input(tmp_path, monkeypatch):
    import storage_admission

    env = inputs(tmp_path)
    env["EDITORIAL_STORAGE_ADMISSION_MODE"] = "required"
    env.pop("E8_SYNTHETIC_TRANSPORT")
    monkeypatch.setattr(storage_admission, "_read_directory_file",
                        lambda *_args: pytest.fail("missing mount pin must block before input reads"))
    result = check_storage_admission("new_preparation", instance_id="news-a", profile="news", env=env)
    assert result["reason_code"] == "STORAGE_ADMISSION_MOUNT_PIN_REQUIRED"
    assert not result["allowed"]


def test_required_mode_rejects_synthetic_policy_and_legacy_runtime_policy(tmp_path, monkeypatch):
    _install_required_file_read_test_seam(monkeypatch)
    env = inputs(tmp_path)
    env["EDITORIAL_STORAGE_ADMISSION_MODE"] = "required"
    env.update(STORAGE_ADMISSION_DEVICE="8:1", STORAGE_ADMISSION_MOUNT_ROOT="/",
               STORAGE_ADMISSION_DIRECTORY_INODE="1")
    env.pop("E8_SYNTHETIC_TRANSPORT")
    synthetic = check_storage_admission("new_preparation", instance_id="news-a", profile="news", env=env)
    runtime_policy = {"schema": "storage-policy-v1", "policy_id": "news-live", "revision": 1,
                      "profile": "news", "mode": "admission", "synthetic_only": False}
    inputs(tmp_path, policy=runtime_policy)
    unsupported = check_storage_admission("new_preparation", instance_id="news-a", profile="news", env=env)
    assert synthetic["reason_code"] == "STORAGE_ADMISSION_RUNTIME_POLICY_REQUIRED"
    assert unsupported["reason_code"] == "STORAGE_ADMISSION_RUNTIME_POLICY_REQUIRED"
    assert not synthetic["allowed"] and not unsupported["allowed"]


def test_required_runtime_v2_requires_exact_deployment_policy_pin(tmp_path, monkeypatch):
    _install_required_file_read_test_seam(monkeypatch)
    from test_storage_governance_runtime import (
        POLICY_KEY_ID, POLICY_PRIVATE_KEY, SNAPSHOT_KEY_ID, SNAPSHOT_PRIVATE_KEY,
        public_key_pem, runtime_policy, runtime_snapshot,
    )

    policy = runtime_policy()
    snapshot = runtime_snapshot()
    (tmp_path / "policy.json").write_text(json.dumps(policy), encoding="utf-8")
    (tmp_path / "snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
    trusted_dir = tmp_path.parent / (tmp_path.name + "-trusted")
    trusted_dir.mkdir()
    (trusted_dir / "policy-public.pem").write_bytes(public_key_pem(POLICY_PRIVATE_KEY))
    (trusted_dir / "snapshot-public.pem").write_bytes(public_key_pem(SNAPSHOT_PRIVATE_KEY))
    env = {"EDITORIAL_STORAGE_ADMISSION_MODE": "required",
           "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(tmp_path),
           "STORAGE_ADMISSION_DEVICE": "8:1", "STORAGE_ADMISSION_MOUNT_ROOT": "/",
           "STORAGE_ADMISSION_DIRECTORY_INODE": "1",
           "EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID": POLICY_KEY_ID,
           "EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE": str(trusted_dir / "policy-public.pem"),
           "EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID": SNAPSHOT_KEY_ID,
           "EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE": str(trusted_dir / "snapshot-public.pem")}
    missing_pin = check_storage_admission("new_collection", instance_id="news-a", profile="news",
                                          env=env, now=NOW)
    assert missing_pin["reason_code"] == "STORAGE_ADMISSION_POLICY_PIN_REQUIRED"
    env["EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256"] = "0" * 64
    wrong_pin = check_storage_admission("new_collection", instance_id="news-a", profile="news",
                                        env=env, now=NOW)
    assert wrong_pin["reason_code"] == "STORAGE_ADMISSION_POLICY_PIN_MISMATCH"
    env["EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256"] = hashlib.sha256(
        (tmp_path / "policy.json").read_bytes()).hexdigest()
    unavailable = check_storage_admission("new_collection", instance_id="news-a", profile="news", env=env, now=NOW)
    assert unavailable["reason_code"] == "STORAGE_ADMISSION_PUBLICATION_UNAVAILABLE" and not unavailable["allowed"]
    readiness = tmp_path / SNAPSHOT_READY_FILE
    ready = {"schema": SNAPSHOT_READY_SCHEMA, "snapshot_sha256": "0" * 64}
    readiness.write_text(json.dumps(ready), encoding="utf-8")
    mismatch = check_storage_admission("new_send", instance_id="news-a", profile="news", env=env, now=NOW)
    assert mismatch["reason_code"] == "STORAGE_ADMISSION_PUBLICATION_UNAVAILABLE" and not mismatch["allowed"]
    ready["snapshot_sha256"] = hashlib.sha256((tmp_path / "snapshot.json").read_bytes()).hexdigest()
    readiness.write_text(json.dumps(ready), encoding="utf-8")
    allowed = check_storage_admission("new_collection", instance_id="news-a", profile="news",
                                      env=env, now=NOW)
    send = check_storage_admission("new_send", instance_id="news-a", profile="news",
                                   env=env, now=NOW)
    assert allowed["allowed"] and allowed["state"] == "allowed"
    assert send["allowed"] and send["state"] == "allowed"

    assert send["operation"] == "new_send"
    assert allowed["policy_sha256"] == env["EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256"]
    assert allowed["snapshot_sha256"] == hashlib.sha256(
        (tmp_path / "snapshot.json").read_bytes()).hexdigest()
    # A failed observer refresh can retain the exact ready bytes, but cannot
    # lengthen the TTL for any of the NEWS mutation roles.
    expired = NOW + timedelta(seconds=policy["metric_max_age_seconds"] + 1)
    for operation in ("new_collection", "new_preparation", "new_send"):
        stale = check_storage_admission(operation, instance_id="news-a", profile="news", env=env, now=expired)
        assert stale["reason_code"] == "STORAGE_ADMISSION_SAMPLE_STALE" and not stale["allowed"]
    readiness.unlink()
    suspended = check_storage_admission("new_send", instance_id="news-a", profile="news", env=env, now=NOW)
    assert suspended["reason_code"] == "STORAGE_ADMISSION_PUBLICATION_UNAVAILABLE" and not suspended["allowed"]
    snapshot["metrics"]["volumes"][0]["free_bytes"] += 1
    (tmp_path / "snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
    tampered = check_storage_admission("new_collection", instance_id="news-a", profile="news",
                                       env=env, now=NOW)
    assert tampered["reason_code"] == "STORAGE_ADMISSION_SNAPSHOT_SIGNATURE_INVALID"
    assert not tampered["allowed"]
    env["EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE"] = str(trusted_dir / "snapshot-public.pem")
    copied_key = tmp_path / "copied-public.pem"
    copied_key.write_bytes(public_key_pem(SNAPSHOT_PRIVATE_KEY))
    env["EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE"] = str(copied_key)
    inside_input = check_storage_admission("new_collection", instance_id="news-a", profile="news",
                                           env=env, now=NOW)
    assert inside_input["reason_code"] == "STORAGE_ADMISSION_SNAPSHOT_SIGNATURE_INVALID"
    assert not inside_input["allowed"]


def test_required_runtime_v3_collection_continuity_keeps_signatures_pin_and_ready_hash(
        tmp_path, monkeypatch):
    _install_required_file_read_test_seam(monkeypatch)
    from test_storage_governance_runtime import (
        POLICY_KEY_ID, POLICY_PRIVATE_KEY, SNAPSHOT_KEY_ID, SNAPSHOT_PRIVATE_KEY,
        collection_continuity_policy, public_key_pem, runtime_snapshot,
    )

    policy = collection_continuity_policy()
    snapshot = runtime_snapshot()
    snapshot["instance_id"] = snapshot["metrics"]["instance_id"] = policy["instance_id"]
    from test_storage_governance_runtime import signed
    snapshot = signed(snapshot, key_id=SNAPSHOT_KEY_ID, private_key=SNAPSHOT_PRIVATE_KEY)
    policy_path = tmp_path / "policy.json"
    snapshot_path = tmp_path / "snapshot.json"
    policy_path.write_text(json.dumps(policy), encoding="utf-8")
    snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
    trusted_dir = tmp_path.parent / (tmp_path.name + "-trusted")
    trusted_dir.mkdir()
    policy_key = trusted_dir / "policy-public.pem"
    snapshot_key = trusted_dir / "snapshot-public.pem"
    policy_key.write_bytes(public_key_pem(POLICY_PRIVATE_KEY))
    snapshot_key.write_bytes(public_key_pem(SNAPSHOT_PRIVATE_KEY))
    env = {"EDITORIAL_STORAGE_ADMISSION_MODE": "required",
           "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(tmp_path),
           "STORAGE_ADMISSION_DEVICE": "8:1", "STORAGE_ADMISSION_MOUNT_ROOT": "/",
           "STORAGE_ADMISSION_DIRECTORY_INODE": "1",
           "EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID": POLICY_KEY_ID,
           "EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE": str(policy_key),
           "EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID": SNAPSHOT_KEY_ID,
           "EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE": str(snapshot_key),
           "EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256": hashlib.sha256(policy_path.read_bytes()).hexdigest()}
    readiness = tmp_path / SNAPSHOT_READY_FILE
    readiness.write_text(json.dumps({
        "schema": SNAPSHOT_READY_SCHEMA,
        "snapshot_sha256": hashlib.sha256(snapshot_path.read_bytes()).hexdigest(),
    }), encoding="utf-8")

    allowed = check_storage_admission(
        "new_collection", instance_id=policy["instance_id"], profile="news", env=env, now=NOW,
    )
    forbidden = check_storage_admission(
        "new_send", instance_id=policy["instance_id"], profile="news", env=env, now=NOW,
    )
    assert allowed["allowed"] is True, allowed
    assert forbidden["allowed"] is False

    readiness.unlink()
    missing_ready = check_storage_admission(
        "new_collection", instance_id=policy["instance_id"], profile="news", env=env, now=NOW,
    )
    assert missing_ready["allowed"] is False
    readiness.write_text(json.dumps({"schema": SNAPSHOT_READY_SCHEMA, "snapshot_sha256": "0" * 64}),
                         encoding="utf-8")
    bad_ready_hash = check_storage_admission(
        "new_collection", instance_id=policy["instance_id"], profile="news", env=env, now=NOW,
    )
    assert bad_ready_hash["allowed"] is False

    policy["allowed_operations"] = ["new_collection", "new_send"]
    policy_path.write_text(json.dumps(policy), encoding="utf-8")
    env["EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256"] = hashlib.sha256(policy_path.read_bytes()).hexdigest()
    invalid_signature = check_storage_admission(
        "new_collection", instance_id=policy["instance_id"], profile="news", env=env, now=NOW,
    )
    assert invalid_signature["allowed"] is False
    assert invalid_signature["reason_code"] == "STORAGE_ADMISSION_POLICY_SIGNATURE_INVALID"

    policy = collection_continuity_policy()
    policy_path.write_text(json.dumps(policy), encoding="utf-8")
    env["EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256"] = hashlib.sha256(policy_path.read_bytes()).hexdigest()
    snapshot["metrics"]["volumes"][0]["free_bytes"] += 1
    snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
    env["EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256"] = hashlib.sha256(policy_path.read_bytes()).hexdigest()
    (tmp_path / SNAPSHOT_READY_FILE).write_text(json.dumps({
        "schema": SNAPSHOT_READY_SCHEMA,
        "snapshot_sha256": hashlib.sha256(snapshot_path.read_bytes()).hexdigest(),
    }), encoding="utf-8")
    invalid_snapshot_signature = check_storage_admission(
        "new_collection", instance_id=policy["instance_id"], profile="news", env=env, now=NOW,
    )
    assert invalid_snapshot_signature["allowed"] is False
    assert invalid_snapshot_signature["reason_code"] == "STORAGE_ADMISSION_SNAPSHOT_SIGNATURE_INVALID"


@pytest.mark.parametrize(("error", "expected"), [
    (ValueError("STORAGE_RUNTIME_POLICY_EXPIRED"), "STORAGE_ADMISSION_POLICY_EXPIRED"),
    (ValueError("private diagnostic detail"), "STORAGE_ADMISSION_EVALUATION_INVALID"),
])
def test_required_runtime_policy_evaluation_reports_only_expiry_reason_code(
        tmp_path, monkeypatch, error, expected):
    _install_required_file_read_test_seam(monkeypatch)
    from test_storage_governance_runtime import (
        POLICY_KEY_ID, POLICY_PRIVATE_KEY, SNAPSHOT_KEY_ID, SNAPSHOT_PRIVATE_KEY,
        public_key_pem, runtime_policy, runtime_snapshot,
    )
    import storage_governance_runtime

    policy = runtime_policy()
    snapshot = runtime_snapshot()
    (tmp_path / "policy.json").write_text(json.dumps(policy), encoding="utf-8")
    (tmp_path / "snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
    trusted_dir = tmp_path.parent / (tmp_path.name + "-trusted")
    trusted_dir.mkdir()
    (trusted_dir / "policy-public.pem").write_bytes(public_key_pem(POLICY_PRIVATE_KEY))
    (trusted_dir / "snapshot-public.pem").write_bytes(public_key_pem(SNAPSHOT_PRIVATE_KEY))
    env = {"EDITORIAL_STORAGE_ADMISSION_MODE": "required",
           "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(tmp_path),
           "STORAGE_ADMISSION_DEVICE": "8:1", "STORAGE_ADMISSION_MOUNT_ROOT": "/",
           "STORAGE_ADMISSION_DIRECTORY_INODE": "1",
           "EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID": POLICY_KEY_ID,
           "EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE": str(trusted_dir / "policy-public.pem"),
           "EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID": SNAPSHOT_KEY_ID,
           "EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE": str(trusted_dir / "snapshot-public.pem"),
           "EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256": hashlib.sha256(
               (tmp_path / "policy.json").read_bytes()).hexdigest()}
    def raise_error(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(storage_governance_runtime, "evaluate_runtime_storage", raise_error)

    result = check_storage_admission(
        "new_collection", instance_id="news-a", profile="news", env=env, now=NOW,
    )

    assert result["allowed"] is False
    assert result["state"] == "blocked"
    assert result["reason_code"] == expected
    assert "private diagnostic detail" not in repr(result)
    assert "STORAGE_RUNTIME_POLICY_EXPIRED" not in repr(result)


def test_synthetic_test_requires_explicit_e8_marker_and_exact_scope(tmp_path, monkeypatch):
    import storage_admission

    env = inputs(tmp_path)
    monkeypatch_report = {"schema": "storage-report-v1", "instance_id": "news-a", "profile": "news",
                         "gates": {"new_collection": "allowed", "new_preparation": "allowed",
                                   "new_generation": "allowed"}}
    monkeypatch.setattr(storage_admission, "evaluate_storage", lambda *_a, **_kw: monkeypatch_report)
    no_marker = dict(env)
    no_marker.pop("E8_SYNTHETIC_TRANSPORT")
    denied = check_storage_admission("new_collection", instance_id="news-a", profile="news", env=no_marker)
    allowed = check_storage_admission("new_collection", instance_id="news-a", profile="news", env=env, now=NOW)
    wrong_scope = check_storage_admission("new_collection", instance_id="news-b", profile="news", env=env)
    assert denied["reason_code"] == "STORAGE_ADMISSION_SYNTHETIC_MARKER_REQUIRED"
    assert allowed == {"allowed": True, "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED",
                      "policy_id": "news-test", "policy_revision": 3,
                      "policy_sha256": hashlib.sha256((tmp_path / "policy.json").read_bytes()).hexdigest(),
                      "snapshot_sha256": hashlib.sha256((tmp_path / "snapshot.json").read_bytes()).hexdigest(),
                      "operation": "new_collection", "profile": "news", "instance_id": "news-a"}
    assert wrong_scope["reason_code"] == "STORAGE_ADMISSION_SNAPSHOT_SCOPE_MISMATCH"


def test_durable_receipt_is_bound_to_operation_instance_profile_and_input_hashes():
    from storage_admission import valid_durable_admission_receipt

    receipt = {"allowed": True, "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED",
               "policy_id": "policy-4", "policy_revision": 4,
               "policy_sha256": "d" * 64, "snapshot_sha256": "e" * 64,
               "operation": "new_collection", "profile": "news", "instance_id": "news-a"}
    assert valid_durable_admission_receipt(
        receipt, operation="new_collection", instance_id="news-a", profile="news")
    assert not valid_durable_admission_receipt(
        {**receipt, "snapshot_sha256": "invalid"}, operation="new_collection")
    assert not valid_durable_admission_receipt(
        receipt, operation="new_preparation", instance_id="news-a", profile="news")
    assert not valid_durable_admission_receipt(
        {**receipt, "reason_code": "STORAGE_ADMISSION_WARNING"}, operation="new_collection")
    assert not valid_durable_admission_receipt(
        {**receipt, "state": "warning", "reason_code": "STORAGE_ADMISSION_ALLOWED"},
        operation="new_collection")


def test_admission_recovery_distinguishes_capacity_from_operator_errors():
    from storage_admission import storage_admission_recovery

    assert storage_admission_recovery("STORAGE_ADMISSION_HARD_FLOOR") == "wait"
    assert storage_admission_recovery("STORAGE_ADMISSION_SAMPLE_STALE") == "wait"
    assert storage_admission_recovery("STORAGE_ADMISSION_CLASS_BUDGET_EXCEEDED") == "wait"
    assert storage_admission_recovery("STORAGE_ADMISSION_PUBLICATION_UNAVAILABLE") == "wait"
    assert storage_admission_recovery("STORAGE_ADMISSION_POLICY_SIGNATURE_INVALID") == "operator"
    assert storage_admission_recovery("STORAGE_ADMISSION_RECEIPT_INVALID") == "operator"
    for structural_issue in (
        "STORAGE_ADMISSION_VOLUME_SCOPE_MISMATCH",
        "STORAGE_ADMISSION_CLASS_UNBUDGETED",
        "STORAGE_ADMISSION_METRIC_UNSAFE",
        "STORAGE_ADMISSION_METRIC_INVALID",
        "STORAGE_ADMISSION_GOVERNANCE_BLOCKED",
        "STORAGE_ADMISSION_UNKNOWN_REASON",
    ):
        assert storage_admission_recovery(structural_issue) == "operator"


def test_missing_or_invalid_inputs_are_bounded_fail_closed(tmp_path):
    env = {"EDITORIAL_STORAGE_ADMISSION_MODE": "synthetic_test",
           "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(tmp_path), "E8_SYNTHETIC_TRANSPORT": "1"}
    missing = check_storage_admission("new_generation", instance_id="news-a", profile="news", env=env)
    assert missing["reason_code"] == "STORAGE_ADMISSION_INPUT_UNAVAILABLE"
    inputs(tmp_path)
    (tmp_path / "snapshot.json").write_text("{not json", encoding="utf-8")
    invalid = check_storage_admission("new_generation", instance_id="news-a", profile="news", env=env)
    assert invalid["reason_code"] == "STORAGE_ADMISSION_INPUT_UNAVAILABLE"


def test_governance_block_and_warning_are_reduced_to_reason_codes(tmp_path, monkeypatch):
    import storage_admission

    env = inputs(tmp_path)
    report = {"schema": "storage-report-v1", "instance_id": "news-a", "profile": "news",
              "gates": {"new_collection": "blocked", "new_preparation": "allowed_with_warning",
                        "new_generation": "allowed"}}
    monkeypatch.setattr(storage_admission, "evaluate_storage", lambda *_a, **_kw: report)
    blocked = check_storage_admission("new_collection", instance_id="news-a", profile="news", env=env)
    warning = check_storage_admission("new_preparation", instance_id="news-a", profile="news", env=env)
    assert blocked["reason_code"] == "STORAGE_ADMISSION_GOVERNANCE_BLOCKED" and not blocked["allowed"]
    assert warning["allowed"] and warning["reason_code"] == "STORAGE_ADMISSION_WARNING"


@pytest.mark.parametrize(("issue", "expected"), [
    ("CAPACITY_SAMPLE_STALE", "STORAGE_ADMISSION_SAMPLE_STALE"),
    ("REQUIRED_MOUNT_MISSING", "STORAGE_ADMISSION_VOLUME_UNAVAILABLE"),
    ("HARD_CAPACITY_FLOOR", "STORAGE_ADMISSION_HARD_FLOOR"),
    ("COMPONENT_METRIC_MISSING", "STORAGE_ADMISSION_METRIC_UNAVAILABLE"),
])
def test_governance_issue_details_map_to_bounded_reason_codes(tmp_path, monkeypatch, issue, expected):
    import storage_admission

    env = inputs(tmp_path)
    report = {"instance_id": "news-a", "profile": "news",
              "gates": {"new_collection": "blocked"},
              "issues": [{"code": issue, "scope": "synthetic-private-path"}]}
    monkeypatch.setattr(storage_admission, "evaluate_storage", lambda *_a, **_kw: report)
    result = check_storage_admission("new_collection", instance_id="news-a", profile="news", env=env)
    assert result["reason_code"] == expected
    assert result["state"] == "blocked" and not result["allowed"]
    assert "synthetic-private-path" not in repr(result)


def test_policy_profile_mismatch_blocks_before_evaluator(tmp_path, monkeypatch):
    import storage_admission

    env = inputs(tmp_path, policy={"schema": "storage-policy-v1", "policy_id": "other-profile",
                                   "revision": 1, "profile": "finance", "mode": "dry_run",
                                   "synthetic_only": True})
    monkeypatch.setattr(storage_admission, "evaluate_storage",
                        lambda *_a, **_k: pytest.fail("scope mismatch must block before evaluation"))
    result = check_storage_admission("new_preparation", instance_id="news-a", profile="news", env=env)
    assert result["reason_code"] == "STORAGE_ADMISSION_PROFILE_MISMATCH"
    assert not result["allowed"]


def test_snapshot_identity_mismatch_blocks_before_evaluator(tmp_path, monkeypatch):
    import storage_admission

    env = inputs(tmp_path, snapshot={"schema": "storage-snapshot-v1", "instance_id": "news-other",
                                    "profile": "news"})
    monkeypatch.setattr(storage_admission, "evaluate_storage",
                        lambda *_a, **_k: pytest.fail("scope mismatch must block before evaluation"))
    result = check_storage_admission("new_collection", instance_id="news-a", profile="news", env=env)
    assert result["reason_code"] == "STORAGE_ADMISSION_SNAPSHOT_SCOPE_MISMATCH"
    assert not result["allowed"]


def test_duplicate_json_keys_fail_closed(tmp_path):
    env = inputs(tmp_path)
    (tmp_path / "snapshot.json").write_text(
        '{"schema":"storage-snapshot-v1","schema":"storage-snapshot-v1",'
        '"instance_id":"news-a","profile":"news"}', encoding="utf-8")
    result = check_storage_admission("new_collection", instance_id="news-a", profile="news", env=env)
    assert result["reason_code"] == "STORAGE_ADMISSION_INPUT_UNAVAILABLE"
    assert not result["allowed"]


def test_symlink_input_file_is_rejected(tmp_path):
    env = inputs(tmp_path)
    target = tmp_path / "snapshot-target.json"
    (tmp_path / "snapshot.json").replace(target)
    try:
        (tmp_path / "snapshot.json").symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is unavailable in this environment")
    result = check_storage_admission("new_collection", instance_id="news-a", profile="news", env=env)
    assert result["reason_code"] == "STORAGE_ADMISSION_INPUT_UNAVAILABLE"
    assert not result["allowed"]


def test_non_regular_or_oversized_input_is_rejected(tmp_path):
    env = inputs(tmp_path)
    oversized = tmp_path / "snapshot.json"
    with oversized.open("wb") as stream:
        stream.truncate(2 * 1024 * 1024 + 1)
    result = check_storage_admission("new_collection", instance_id="news-a", profile="news", env=env)
    assert result["reason_code"] == "STORAGE_ADMISSION_INPUT_UNAVAILABLE"
    assert not result["allowed"]


def test_directory_symlink_is_rejected(tmp_path):
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    inputs(real_dir)
    link = tmp_path / "linked"
    try:
        link.symlink_to(real_dir, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("directory symlink creation is unavailable in this environment")
    env = {"EDITORIAL_STORAGE_ADMISSION_MODE": "synthetic_test",
           "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(link), "E8_SYNTHETIC_TRANSPORT": "1"}
    result = check_storage_admission("new_collection", instance_id="news-a", profile="news", env=env)
    assert result["reason_code"] == "STORAGE_ADMISSION_INPUT_UNAVAILABLE"
    assert not result["allowed"]


def test_poll_runner_caps_concurrency_at_one_for_warning(monkeypatch):
    from contextlib import nullcontext
    from pathlib import Path
    import storage_admission
    from news_poll_runner import run_cycle

    activation = {"state": "polling", "source_ids": ["source-one", "source-two"]}
    record = {"config": {"profile": "news", "freshness": {"poll_concurrency": 2}}}
    monkeypatch.setattr(storage_admission, "check_storage_admission", lambda *_a, **_kw: {
        "allowed": True, "state": "warning", "reason_code": "STORAGE_ADMISSION_WARNING",
        "policy_id": "synthetic-policy", "policy_revision": 4,
    })
    lock = Lock()
    active = 0
    peak = 0
    first_started = Event()
    release_first = Event()

    class HTTP:
        def close(self):
            pass

    def poll(**_kwargs):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
            if active == 1:
                first_started.set()
        if not first_started.wait(timeout=2):
            raise AssertionError("poll worker failed to start")
        if not release_first.wait(timeout=2):
            raise AssertionError("test did not release first poll")
        with lock:
            active -= 1
        return {"status": "success"}

    def release_after_observation():
        assert first_started.wait(timeout=2)
        time.sleep(0.1)
        release_first.set()

    releaser = Thread(target=release_after_observation)
    releaser.start()
    results = run_cycle(
        instance_id="news-channel", control_connect=lambda: nullcontext(object()),
        news_connect=lambda: nullcontext(object()), http_factory=HTTP, raw_store=object(),
        source_root=Path("."), authorization_loader=lambda *_: (record, activation), poll=poll,
        launch_max_concurrency=2,
    )
    releaser.join(timeout=2)
    assert not releaser.is_alive()
    assert len(results) == 2 and peak == 1


def test_poll_success_carries_sanitized_warning_receipt(monkeypatch, tmp_path):
    from contextlib import nullcontext
    import test_news_poll_worker as fixtures
    import news_poll_worker as worker
    monkeypatch.setattr(worker, "snapshot_admission_lock", nullcontext)

    record = fixtures.profile_record()
    activation = fixtures.activation_for(record)
    current = fixtures.snapshot()
    current["cursor"] = {"etag": '"feed-v1"', "last_modified": None}
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *_a, **_kw: current)
    persisted = {}
    def commit(_connection, **kwargs):
        persisted.update(kwargs["state"])
        return {"revision": 2}
    monkeypatch.setattr(worker, "commit_source_poll_outcome", commit)
    decision = {
        "allowed": True, "state": "warning", "reason_code": "STORAGE_ADMISSION_WARNING",
        "policy_id": "synthetic-policy", "policy_revision": 4,
        "policy_sha256": "d" * 64, "snapshot_sha256": "e" * 64,
        "operation": "new_collection", "profile": "news", "instance_id": "news-template",
    }
    assertion_id = "00000000-0000-4000-8000-000000000001"
    def request_admission(**kwargs):
        return {"status": "issued", "assertion_id": assertion_id,
                "request_id": kwargs["request_id"], "admission_state": "warning",
                "reason_code": "STORAGE_ADMISSION_WARNING"}

    _fixture, http = fixtures.make_http(status=304, body=b"")
    result = worker.poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        poll_lease_begin=lambda **_kw: {"status": "leased", "admission_receipt": decision},
        poll_admission_request=request_admission,
        activation_fence=lambda: nullcontext(activation), connection=fixtures.LockConnection(),
        http=http, raw_store=object(), root=fixtures.ROOT, collector=fixtures.collectors.collect_web,
        now=lambda: fixtures.NOW,
    )
    http.close()
    assert result["status"] == "not_modified"
    assert result["storage_admission"] == {
        "state": "warning", "reason_code": "STORAGE_ADMISSION_WARNING",
    }
    assert persisted["storage_admission"] == decision
    from news_poll_snapshot import _validate_poll_state
    _validate_poll_state(persisted, instance_id="news-template", profile="news")


def test_required_poll_reads_back_durable_receipt_before_fetch(monkeypatch):
    from contextlib import nullcontext
    import test_news_poll_worker as fixtures
    import news_poll_worker as worker
    import httpx
    monkeypatch.setattr(worker, "snapshot_admission_lock", nullcontext)

    record = fixtures.profile_record()
    activation = fixtures.activation_for(record)
    current = fixtures.snapshot()
    current["cursor"] = {"etag": '"feed-v1"', "last_modified": None}
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *_a, **_kw: current)
    receipt = {
        "allowed": True, "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED",
        "policy_id": "poll-policy", "policy_revision": 3,
        "policy_sha256": "a" * 64, "snapshot_sha256": "b" * 64,
        "ready_sha256": "c" * 64, "operation": "new_collection",
        "profile": "news", "instance_id": record["config"]["instance_id"],
    }
    events = []
    assertion_id = "00000000-0000-4000-8000-000000000002"

    def request_admission(**kwargs):
        events.append("admission")
        return {"status": "issued", "assertion_id": assertion_id,
                "request_id": kwargs["request_id"], "admission_state": "allowed",
                "reason_code": "STORAGE_ADMISSION_ALLOWED"}

    def begin_lease(**kwargs):
        assert kwargs["assertion_id"] == assertion_id
        events.append("lease")
        return {"status": "leased", "admission_receipt": receipt}

    def fetch(request):
        events.append("fetch")
        return httpx.Response(304, request=request)

    monkeypatch.setattr(worker, "commit_source_poll_outcome", lambda *_a, **_kw: {"revision": 1})
    http = fixtures.network.SafeHTTP(
        transport=httpx.MockTransport(fetch),
        resolver=lambda _host, port, **_kwargs: [(None, None, None, None, ("93.184.216.34", port))],
    )
    result = worker.poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation, poll_lease_begin=begin_lease,
        poll_admission_request=request_admission,
        activation_fence=lambda: nullcontext(activation), connection=fixtures.LockConnection(),
        http=http, raw_store=object(), root=fixtures.ROOT,
        collector=fixtures.collectors.collect_web, now=lambda: fixtures.NOW,
    )
    http.close()
    assert result["status"] == "not_modified"
    assert events == ["admission", "lease", "fetch"]


def test_required_poll_admission_block_never_creates_lease_or_fetch(monkeypatch):
    from contextlib import nullcontext
    import test_news_poll_worker as fixtures
    import news_poll_worker as worker
    import httpx
    monkeypatch.setattr(worker, "snapshot_admission_lock", nullcontext)

    record = fixtures.profile_record()
    activation = fixtures.activation_for(record)
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *_a, **_kw: fixtures.snapshot())
    leases = []
    fetches = []
    blocked = {"status": "STORAGE_ADMISSION_HARD_FLOOR", "assertion_id": None,
               "admission_state": None, "reason_code": "STORAGE_ADMISSION_HARD_FLOOR"}
    http = fixtures.network.SafeHTTP(
        transport=httpx.MockTransport(lambda request: fetches.append(request)
                                      or httpx.Response(200, content=fixtures.FEED, request=request)),
        resolver=lambda _host, port, **_kwargs: [(None, None, None, None, ("93.184.216.34", port))],
    )
    result = worker.poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        poll_admission_request=lambda **_kwargs: blocked,
        poll_lease_begin=lambda **kwargs: leases.append(kwargs) or {"status": "leased"},
        activation_fence=lambda: nullcontext(activation), connection=fixtures.LockConnection(),
        http=http, raw_store=object(), root=fixtures.ROOT,
        collector=fixtures.collectors.collect_web, now=lambda: fixtures.NOW,
    )
    assert result["status"] == "storage_blocked"
    assert result["error_code"] == "STORAGE_ADMISSION_HARD_FLOOR"
    assert leases == [] and fetches == []
    http.close()


def test_prepare_review_result_carries_sanitized_warning_receipt(monkeypatch):
    from types import SimpleNamespace
    import news_prepare_claims
    import news_prepare_runner
    import news_preview
    import news_store
    import registry

    observation_id = "synthetic-warning-review"
    record = {"config": {"instance_id": "news-channel", "profile": "news",
                          "topics": {"languages": ["ru"]},
                          "pipeline": {"translation": "none", "independent_review": "required"}},
              "revision": 5}
    item = SimpleNamespace(language="ru", title="Проверка допуска",
                           text="Синтетический текст новости для проверки предупреждения ёмкости.")
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)
    monkeypatch.setattr(registry, "get_source_polling_activation", lambda *_: {
        "state": "polling", "profile_revision": 5, "source_ids": ["source-a"],
    })
    monkeypatch.setattr(news_store, "read_event_digest", lambda *_, **_kwargs: {
        "events": [{"observation_id": observation_id, "source_id": "source-a"}],
    })
    monkeypatch.setattr(news_preview, "preview_news_item", lambda *_: (item, {
        "source_id": "source-a", "evidence_sha256": "a" * 64,
    }))
    monkeypatch.setattr(news_prepare_runner, "_profile_source_binding", lambda *_: {})
    decision = {
        "allowed": True, "state": "warning", "reason_code": "STORAGE_ADMISSION_WARNING",
        "policy_id": "synthetic-policy", "policy_revision": 4,
        "policy_sha256": "d" * 64, "snapshot_sha256": "e" * 64,
        "operation": "new_preparation", "profile": "news", "instance_id": "news-channel",
    }
    monkeypatch.setattr(news_prepare_runner, "_check_new_prepare_admission", lambda *_: decision)
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    monkeypatch.setattr(news_prepare_claims, "read_claim", lambda *_a, **_kw: None)
    claim_receipts = []
    def begin_claim(*_args, **kwargs):
        claim_receipts.append(kwargs.get("admission_receipt"))
        return {
        "created": True, "claim_id": "synthetic-claim",
        }
    monkeypatch.setattr(news_prepare_claims, "begin_claim", begin_claim)
    monkeypatch.setattr(news_prepare_claims, "record_language_check", lambda *_a, **_kw: "recorded")
    transitions = []
    monkeypatch.setattr(news_prepare_claims, "transition_claim",
                        lambda *_a, **kwargs: transitions.append(kwargs))
    monkeypatch.setattr(news_prepare_runner, "_language_check_receipt",
                        lambda result, usage, **_kw: {"language": result["language"],
                            "confidence": result["confidence"], "reason_code": result["reason_code"],
                            "model": usage, "context_sha256": "b" * 64, "result_sha256": "c" * 64,
                            "native_completion": {"synthetic": True}})

    class Editor:
        def run(self, task, _context):
            model = "proxmox/qwen35-9b" if task == "language" else "proxmox/qwen25-coder-7b"
            return {"language": "en", "confidence": 0.4, "reason_code": "LANGUAGE_UNCONFIRMED"}, model

    class Core:
        editor = Editor()

        def ingest(self, *_args):
            raise AssertionError("language review failure must not ingest")

        def edit_story(self, *_args):
            raise AssertionError("language review failure must not draft")

    events = SimpleNamespace(autocommit=True, info=SimpleNamespace(transaction_status=TransactionStatus.IDLE))
    result = news_prepare_runner.prepare_one(Core(), object(), events, instance_id="news-channel",
                                             observation_id=observation_id)
    assert result["state"] == "review_required"
    assert result["storage_admission"] == {
        "state": "warning", "reason_code": "STORAGE_ADMISSION_WARNING",
        "policy_id": "synthetic-policy", "policy_revision": 4,
    }
    assert claim_receipts == [decision]
    assert "private_detail" not in result["storage_admission"]
    assert transitions[-1]["state"] == "review_required"
