"""Synthetic-only tests for read-only D10-D12 capacity and retention planning."""

from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path

import pytest
import jsonschema

from storage_governance import evaluate_storage, plan_retention, validate_storage_policy
from storage_governance_cli import main as governance_main


NOW = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
STAMP = "2026-11-28T12:00:00Z"


def policy():
    return {
        "schema": "storage-policy-v1", "policy_id": "synthetic-news-storage", "revision": 1,
        "profile": "news", "mode": "dry_run", "synthetic_only": True,
        "metric_max_age_seconds": 600, "backup_max_age_seconds": 86400,
        "restore_max_age_seconds": 604800,
        "volumes": [{
            "volume_id": "news-data", "mount_path": "/srv/news", "sharing_scope": "shared",
            "consumers": ["postgres", "artifact-store"], "hard_free_bytes": 100,
            "soft_free_bytes": 1200, "hard_free_inodes": 100, "soft_free_inodes": 800,
            "wal_peak_bytes": 100, "temporary_peak_bytes": 100, "restore_reserve_bytes": 100,
            "log_reserve_bytes": 10, "backup_build_reserve_bytes": 200, "measured_peak_bytes": 1000,
            "temporary_peak_inodes": 40, "restore_reserve_inodes": 40,
            "log_reserve_inodes": 10, "backup_build_reserve_inodes": 100,
            "measured_peak_inodes": 1000,
        }],
        "data_classes": [{
            "class_id": "raw", "owner": "news", "locations": [
                {"kind": "table", "reference": "editorial_news.observations"},
                {"kind": "path", "reference": "/srv/news/raw"},
            ],
            "restore_procedure": "restore by stable observation ID and verify SHA-256",
            "dedupe_keys_hot": True, "protected_states": ["sending", "unknown", "quarantine", "disputed"],
            "max_hot_bytes": 10000, "hot_retention_days": 30, "archive_allowed": True,
            "archive_after_days": 60, "archive_retention_days": 365, "auto_expire": False,
        }],
    }


def snapshot():
    return {
        "schema": "storage-snapshot-v1", "instance_id": "news-a", "profile": "news",
        "observed_at": STAMP,
        "volumes": [{"volume_id": "news-data", "mount_path": "/srv/news", "mounted": True,
                     "consumers": ["postgres", "artifact-store"], "total_bytes": 10000,
                     "free_bytes": 5000, "total_inodes": 10000, "free_inodes": 5000}],
        "postgres": [{"cluster_id": "pg-a", "database": "news-a", "database_bytes": 1200,
                       "wal_bytes": 300, "relation_size_method": "pg_total_relation_size",
                       "relation_scope": "non_toast_user_tables",
                       "relations": [{"name": "observations", "total_bytes": 500},
                                     {"name": "events", "total_bytes": 100}]}],
        "components": [{"component_id": name, "volume_id": "news-data", "path": f"/srv/news/{name}",
                        "state": "measured", "bytes": 100, "inodes": 2}
                       for name in ("postgres_database", "postgres_wal", "c05_media_raw", "postiz",
                                    "temporal", "search", "backup_archive", "docker", "temporary")],
        "data_class_bytes": {"raw": 1000},
        "critical_services": {"editorial_db": "ready", "job_api": "ready",
                              "artifact_store": "ready", "durable_attempt_journal": "ready"},
        "backup_restore": {"last_verified_backup_at": STAMP, "last_restore_test_at": STAMP,
                           "last_restore_test_state": "passed"},
    }


def test_clear_report_counts_each_view_without_adding_component_bytes():
    result = evaluate_storage(snapshot(), policy(), now=NOW)
    assert result["state"] == "ready"
    assert result["gates"]["new_collection"] == "allowed"
    assert result["gates"]["new_send"] == "allowed"
    assert result["volumes"][0]["hard_free_floor_bytes"] == 760
    assert result["volumes"][0]["hard_free_floor_inodes"] == 440
    assert result["postgres"][0]["wal_bytes_cluster_total"] == 300
    assert result["postgres"][0]["top_relations"][0]["name"] == "observations"
    assert len(result["components"]) == 9
    assert "non-additive" in result["accounting_note"]


def test_postgres_wal_is_reported_once_per_cluster():
    sample = snapshot()
    database = sample["postgres"][0]
    sample["postgres"].extend([
        {**database, "database": "postiz"},
        {**database, "cluster_id": "pg-b", "wal_bytes": 100},
    ])
    result = evaluate_storage(sample, policy(), now=NOW)
    assert result["state"] == "ready"
    assert len(result["postgres"]) == 3
    assert result["postgres_clusters"] == [
        {"cluster_id": "pg-a", "wal_bytes_cluster_total": 300},
        {"cluster_id": "pg-b", "wal_bytes_cluster_total": 100},
    ]


def test_conflicting_wal_counters_block_admission_and_retention(tmp_path):
    from storage_admission import check_storage_admission, storage_admission_recovery
    from test_storage_admission import inputs

    sample = snapshot()
    database = sample["postgres"][0]
    sample["postgres"].extend([
        {**database, "database": "postiz", "wal_bytes": 400},
        {**database, "database": "temporal"},
    ])
    report = evaluate_storage(sample, policy(), now=NOW)
    assert report["postgres_clusters"] == [
        {"cluster_id": "pg-a", "wal_bytes_cluster_total": None},
    ]
    assert report["issues"] == [{"code": "POSTGRES_WAL_ACCOUNTING_UNSAFE", "scope": "pg-a"}]
    assert set(report["gates"].values()) == {"blocked"}
    assert report["retention_apply_allowed"] is False

    env = inputs(tmp_path, policy=policy(), snapshot=sample)
    decision = check_storage_admission("new_send", instance_id="news-a", profile="news", env=env, now=NOW)
    assert decision["allowed"] is False
    assert decision["reason_code"] == "STORAGE_ADMISSION_METRIC_UNSAFE"
    assert storage_admission_recovery(decision["reason_code"]) == "operator"


def test_repeated_database_in_one_cluster_is_rejected():
    sample = snapshot()
    sample["postgres"].append(sample["postgres"][0].copy())
    with pytest.raises(ValueError, match="STORAGE_DATABASE_SAMPLE_DUPLICATE"):
        evaluate_storage(sample, policy(), now=NOW)


@pytest.mark.parametrize(("field", "error"), [
    ("observed_at", "STORAGE_SAMPLE_TIME_INVALID"),
    ("last_verified_backup_at", "STORAGE_BACKUP_TIME_INVALID"),
    ("last_restore_test_at", "STORAGE_RESTORE_TIME_INVALID"),
])
def test_future_capacity_backup_and_restore_timestamps_fail_closed(field, error):
    sample = snapshot()
    future = "2026-11-28T12:00:01Z"
    if field == "observed_at":
        sample[field] = future
    else:
        sample["backup_restore"][field] = future

    with pytest.raises(ValueError, match=error):
        evaluate_storage(sample, policy(), now=NOW)


def test_evaluation_time_must_be_timezone_aware():
    with pytest.raises(ValueError, match="STORAGE_EVALUATION_TIME_INVALID"):
        evaluate_storage(snapshot(), policy(), now=datetime(2026, 11, 28, 12))


@pytest.mark.parametrize(("field", "value"), [("free_bytes", 760), ("free_inodes", 440)])
def test_hard_floor_stops_collection_preparation_generation_and_new_send(field, value):
    sample = snapshot()
    sample["volumes"][0][field] = value
    result = evaluate_storage(sample, policy(), now=NOW)
    assert result["state"] == "blocked"
    assert all(result["gates"][gate] == "blocked" for gate in
               ("new_collection", "new_preparation", "new_generation", "new_send", "retention_apply"))
    assert result["retention_apply_allowed"] is False


@pytest.mark.parametrize(("damage", "reason"), [
    (lambda sample: sample["volumes"][0].update(mounted=False), "REQUIRED_MOUNT_MISSING"),
    (lambda sample: sample["components"].pop(), "COMPONENT_METRIC_MISSING"),
    (lambda sample: sample["postgres"][0].update(relation_scope="includes_toast"),
     "POSTGRES_RELATION_ACCOUNTING_UNSAFE"),
])
def test_fresh_backup_cannot_allow_retention_with_incomplete_capacity_evidence(damage, reason):
    sample = snapshot()
    damage(sample)
    result = evaluate_storage(sample, policy(), now=NOW)
    assert reason in {issue["code"] for issue in result["issues"]}
    assert result["gates"]["retention_apply"] == "blocked"
    assert result["retention_apply_allowed"] is False


def test_class_budget_exceeded_preserves_archive_review_with_sufficient_capacity():
    sample = snapshot()
    sample["data_class_bytes"]["raw"] = 10001
    result = evaluate_storage(sample, policy(), now=NOW)
    assert result["gates"]["new_collection"] == "blocked"
    assert result["gates"]["retention_apply"] == "requires_concrete_archive_package"
    assert result["retention_apply_allowed"] is True


def test_wal_peak_reserve_contributes_to_the_hard_byte_floor():
    reserve_policy = policy()
    reserve_policy["volumes"][0]["wal_peak_bytes"] = 4500
    result = evaluate_storage(snapshot(), reserve_policy, now=NOW)
    assert result["volumes"][0]["hard_free_floor_bytes"] == 5160
    assert result["gates"]["new_collection"] == "blocked"


@pytest.mark.parametrize(
    ("reserve_field", "capacity_field", "floor_field", "reserve_group"),
    [
        ("temporary_peak_bytes", "free_bytes", "hard_free_floor_bytes", "bytes"),
        ("restore_reserve_bytes", "free_bytes", "hard_free_floor_bytes", "bytes"),
        ("log_reserve_bytes", "free_bytes", "hard_free_floor_bytes", "bytes"),
        ("backup_build_reserve_bytes", "free_bytes", "hard_free_floor_bytes", "bytes"),
        ("temporary_peak_inodes", "free_inodes", "hard_free_floor_inodes", "inodes"),
        ("restore_reserve_inodes", "free_inodes", "hard_free_floor_inodes", "inodes"),
        ("log_reserve_inodes", "free_inodes", "hard_free_floor_inodes", "inodes"),
        ("backup_build_reserve_inodes", "free_inodes", "hard_free_floor_inodes", "inodes"),
    ],
)
def test_each_temporary_restore_log_and_backup_reserve_blocks_at_its_floor(
    reserve_field, capacity_field, floor_field, reserve_group,
):
    configured = policy()
    volume = configured["volumes"][0]
    reserve_fields = (
        ("wal_peak_bytes", "temporary_peak_bytes", "restore_reserve_bytes",
         "log_reserve_bytes", "backup_build_reserve_bytes")
        if reserve_group == "bytes" else
        ("temporary_peak_inodes", "restore_reserve_inodes", "log_reserve_inodes",
         "backup_build_reserve_inodes")
    )
    volume[reserve_field] = 2000
    reserve_prefix = 250 if reserve_group == "bytes" else 250
    expected_floor = reserve_prefix + sum(volume[field] for field in reserve_fields)
    sample = snapshot()
    sample["volumes"][0][capacity_field] = expected_floor

    result = evaluate_storage(sample, configured, now=NOW)

    assert result["volumes"][0][floor_field] == expected_floor
    assert result["volumes"][0]["threshold"] == "hard"
    assert all(result["gates"][gate] == "blocked" for gate in (
        "new_collection", "new_preparation", "new_generation", "new_send",
    ))


def test_soft_floor_warns_but_keeps_bounded_work_allowed():
    sample = snapshot()
    sample["volumes"][0]["free_bytes"] = 900
    result = evaluate_storage(sample, policy(), now=NOW)
    assert result["state"] == "warning"
    assert result["gates"]["new_collection"] == "allowed_with_warning"
    assert result["gates"]["new_send"] == "allowed_with_warning"


def test_durable_attempt_journal_unavailable_blocks_new_send():
    sample = snapshot()
    sample["critical_services"]["durable_attempt_journal"] = "not_ready"
    result = evaluate_storage(sample, policy(), now=NOW)
    assert result["gates"]["new_send"] == "blocked"


def test_inode_soft_floor_warns_and_growth_projects_time_to_hard_floor():
    sample = snapshot()
    sample["volumes"][0]["free_inodes"] = 600
    old = deepcopy(sample)
    old["observed_at"] = "2026-11-27T12:00:00Z"
    old["volumes"][0]["free_bytes"] = 6000
    result = evaluate_storage(sample, policy(), history=[old], now=NOW)
    assert result["volumes"][0]["threshold"] == "soft"
    assert result["volumes"][0]["growth"]["hours_to_hard_floor"] > 0


def test_missing_mount_and_stale_metrics_block_new_ingestion():
    sample = snapshot()
    sample["volumes"][0]["mounted"] = False
    sample["observed_at"] = "2026-11-28T11:00:00Z"
    result = evaluate_storage(sample, policy(), now=NOW)
    assert "REQUIRED_MOUNT_MISSING" in {row["code"] for row in result["issues"]}
    assert "CAPACITY_SAMPLE_STALE" in {row["code"] for row in result["issues"]}
    assert result["gates"]["new_collection"] == "blocked"


def test_backup_or_restore_staleness_blocks_retention_not_safe_reading_or_preparation():
    sample = snapshot()
    sample["backup_restore"]["last_restore_test_state"] = "failed"
    result = evaluate_storage(sample, policy(), now=NOW)
    assert result["gates"]["new_preparation"] == "allowed_with_warning"
    assert result["gates"]["retention_apply"] == "blocked"


def test_durable_attempt_unavailable_blocks_send_and_general_admission():
    sample = snapshot()
    sample["critical_services"]["durable_attempt_journal"] = "unavailable"
    result = evaluate_storage(sample, policy(), now=NOW)
    assert result["gates"]["new_send"] == "blocked"
    assert result["gates"]["new_preparation"] == "blocked"


def test_unavailable_component_and_unbudgeted_class_are_reported_fail_closed():
    sample = snapshot()
    sample["components"][0].update(state="unavailable", bytes=None, inodes=None)
    sample["data_class_bytes"]["unregistered"] = 20
    result = evaluate_storage(sample, policy(), now=NOW)
    codes = {row["code"] for row in result["issues"]}
    assert {"COMPONENT_METRIC_UNAVAILABLE", "DATA_CLASS_WITHOUT_POLICY"} <= codes
    assert result["gates"]["new_collection"] == "blocked"


def test_missing_component_inventory_blocks_admission_and_outside_mount_is_invalid():
    sample = snapshot()
    sample["components"].pop()
    result = evaluate_storage(sample, policy(), now=NOW)
    assert "COMPONENT_METRIC_MISSING" in {row["code"] for row in result["issues"]}
    assert result["gates"]["new_preparation"] == "blocked"
    sample = snapshot()
    sample["components"][0]["path"] = "/var/lib/docker"
    with pytest.raises(ValueError, match="STORAGE_COMPONENT_OUTSIDE_MOUNT"):
        evaluate_storage(sample, policy(), now=NOW)


def test_unsafe_postgres_accounting_blocks_admission():
    sample = snapshot()
    sample["postgres"][0]["relation_scope"] = "all_tables_and_toast"
    result = evaluate_storage(sample, policy(), now=NOW)
    assert result["state"] == "blocked"
    assert result["gates"]["new_collection"] == "blocked"


def retention_record(**changes):
    record = {
        "resource_id": "raw-1", "instance_id": "news-a", "profile": "news", "data_class": "raw",
        "state": "completed", "created_at": "2026-01-01T00:00:00Z", "bytes": 100,
        "sha256": "a" * 64, "asset_revision": None, "ref_count": 0,
        "dedup_key_hot": True, "used_or_cancelled": False,
        "temporary": False, "expires_at": None, "archive_ref": None,
        "archive_readback_verified": False, "archive_restore_verified": False,
        "active": False, "pinned": False, "has_live_links": False, "has_claim": False,
        "has_approval": False, "has_dispatch": False, "has_receipt": False,
        "sending_or_unknown": False, "quarantined": False, "disputed": False, "legal_hold": False,
    }
    record.update(changes)
    return record


def test_retention_plan_protects_active_unknown_and_used_without_hot_dedupe():
    records = [retention_record(resource_id="unknown", state="unknown", sending_or_unknown=True),
               retention_record(resource_id="used", used_or_cancelled=True, dedup_key_hot=False),
               retention_record(resource_id="held", legal_hold=True)]
    plan = plan_retention(records, policy(), now=NOW)
    assert plan["applied"] is False and plan["purge_invoked"] is False
    assert [item["action"] for item in plan["items"]] == ["preserve"] * 3


def test_retention_plan_emits_only_idempotent_dry_run_candidates():
    record = retention_record(used_or_cancelled=True)
    plan = plan_retention([record], policy(), now=NOW)
    assert plan["items"][0]["action"] == "archive_candidate"
    assert plan["items"][0]["state"] == "dry_run_not_applied"
    assert plan["purge_invoked"] is False


def test_retention_record_v1_schema_requires_asset_revision_for_archive_reference():
    schema_path = Path(__file__).with_name("retention-record.schema.json")
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)
    assert validator.is_valid(retention_record())
    archived = retention_record(archive_ref="archive-1", asset_revision=3)
    assert validator.is_valid(archived)
    archived["asset_revision"] = None
    assert not validator.is_valid(archived)
    invalid_time = retention_record(created_at="not-a-timeZ")
    with pytest.raises(ValueError, match="RETENTION_RECORD_TIME_INVALID"):
        plan_retention([invalid_time], policy(), now=NOW)


def test_missing_policy_and_corrupt_archive_preserve_source():
    missing_class = retention_record(data_class="unregistered")
    broken_archive = retention_record(resource_id="archive", archive_ref="archive-1",
                                      asset_revision=1,
                                      archive_readback_verified=True,
                                      archive_restore_verified=True)
    result = plan_retention([missing_class, broken_archive], policy(), now=NOW)
    assert [item["reason"] for item in result["items"]] == [
        "NO_EXPLICIT_DATA_CLASS_POLICY", "ARCHIVE_READBACK_OR_RESTORE_UNVERIFIED"]
    assert all(item["action"] == "preserve" for item in result["items"])


@pytest.mark.parametrize("mutate", [
    lambda p: p.update(mode="apply"),
    lambda p: p.update(synthetic_only=False),
    lambda p: p["volumes"][0].update(soft_free_bytes=50),
    lambda p: p["data_classes"][0].update(locations=[]),
])
def test_invalid_or_non_synthetic_policy_is_rejected(mutate):
    value = deepcopy(policy())
    mutate(value)
    with pytest.raises(ValueError):
        validate_storage_policy(value)


def test_duplicate_retention_identity_and_cross_profile_rows_are_rejected():
    with pytest.raises(ValueError, match="RETENTION_RESOURCE_DUPLICATE"):
        plan_retention([retention_record(), retention_record()], policy(), now=NOW)
    with pytest.raises(ValueError, match="RETENTION_RECORD_IDENTITY_INVALID"):
        plan_retention([retention_record(profile="finance")], policy(), now=NOW)


def test_read_only_cli_emits_report_and_dry_run_plan(tmp_path, monkeypatch, capsys):
    (tmp_path / "policy.json").write_text(json.dumps(policy()), encoding="utf-8")
    (tmp_path / "snapshot.json").write_text(json.dumps(snapshot()), encoding="utf-8")
    (tmp_path / "records.json").write_text(json.dumps([retention_record()]), encoding="utf-8")
    monkeypatch.setenv("STORAGE_GOVERNANCE_INPUT_DIR", str(tmp_path))
    assert governance_main(["--retention-records", "records.json"]) == 0
    emitted = json.loads(capsys.readouterr().out)
    assert emitted["report"]["instance_id"] == "news-a"
    assert emitted["retention_plan"]["applied"] is False


def test_read_only_cli_rejects_path_traversal(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("STORAGE_GOVERNANCE_INPUT_DIR", str(tmp_path))
    assert governance_main(["--policy", "../secret.json"]) == 2
    assert capsys.readouterr().err.strip() == "STORAGE_INPUT_FILE_INVALID"


def test_read_only_cli_rejects_incomplete_retention_review_input(tmp_path, monkeypatch, capsys):
    sample = snapshot()
    fresh_stamp = datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    sample["observed_at"] = fresh_stamp
    sample["backup_restore"].update(last_verified_backup_at=fresh_stamp, last_restore_test_at=fresh_stamp)
    (tmp_path / "policy.json").write_text(json.dumps(policy()), encoding="utf-8")
    (tmp_path / "snapshot.json").write_text(json.dumps(sample), encoding="utf-8")
    (tmp_path / "review.json").write_text(json.dumps({}), encoding="utf-8")
    monkeypatch.setenv("STORAGE_GOVERNANCE_INPUT_DIR", str(tmp_path))

    assert governance_main(["--retention-review", "review.json"]) == 2
    assert capsys.readouterr().err.strip() == "RETENTION_PROPOSAL_INPUT_INVALID"


def test_read_only_cli_blocks_retention_review_when_backup_restore_gate_is_closed(
    tmp_path, monkeypatch, capsys,
):
    sample = snapshot()
    sample["backup_restore"]["last_restore_test_state"] = "failed"
    fresh_stamp = datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    sample["observed_at"] = fresh_stamp
    sample["backup_restore"].update(last_verified_backup_at=fresh_stamp, last_restore_test_at=fresh_stamp)
    (tmp_path / "policy.json").write_text(json.dumps(policy()), encoding="utf-8")
    (tmp_path / "snapshot.json").write_text(json.dumps(sample), encoding="utf-8")
    (tmp_path / "review.json").write_text(json.dumps({"record": {}, "archive_proof": {}}), encoding="utf-8")
    monkeypatch.setenv("STORAGE_GOVERNANCE_INPUT_DIR", str(tmp_path))

    assert governance_main(["--retention-review", "review.json"]) == 2
    assert capsys.readouterr().err.strip() == "RETENTION_PROPOSAL_STORAGE_GATE_BLOCKED"


def test_read_only_cli_rejects_retention_review_for_another_instance(
    tmp_path, monkeypatch, capsys,
):
    sample = snapshot()
    fresh_stamp = datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    sample["observed_at"] = fresh_stamp
    sample["backup_restore"].update(last_verified_backup_at=fresh_stamp, last_restore_test_at=fresh_stamp)
    review = {"record": {"instance_id": "news-b"}, "record_revision": 1, "archive_proof": {}}
    (tmp_path / "policy.json").write_text(json.dumps(policy()), encoding="utf-8")
    (tmp_path / "snapshot.json").write_text(json.dumps(sample), encoding="utf-8")
    (tmp_path / "review.json").write_text(json.dumps(review), encoding="utf-8")
    monkeypatch.setenv("STORAGE_GOVERNANCE_INPUT_DIR", str(tmp_path))

    assert governance_main(["--retention-review", "review.json"]) == 2
    assert capsys.readouterr().err.strip() == "RETENTION_PROPOSAL_INSTANCE_SCOPE_MISMATCH"


def test_versioned_storage_examples_match_schemas():
    from pathlib import Path

    root = Path(__file__).parent
    policy_value = json.loads((root / "examples" / "storage-policy-news-synthetic.json").read_text())
    policy_schema = json.loads((root / "storage-policy.schema.json").read_text())
    jsonschema.validate(policy_value, policy_schema)
    validate_storage_policy(policy_value)
    snapshot_schema = json.loads((root / "storage-snapshot.schema.json").read_text())
    jsonschema.validate(snapshot(), snapshot_schema)


def test_storage_governance_image_includes_non_executable_retention_proposal_contract():
    dockerfile = (Path(__file__).parent / "Dockerfile.storage-governance").read_text(encoding="utf-8")

    assert "COPY multifunctional-platform/profiles/retention_proposal.py ./" in dockerfile
    assert "COPY multifunctional-platform/profiles/retention-review-proposal.schema.json ./" in dockerfile
    assert 'ENTRYPOINT ["/opt/venv/bin/python", "-m", "storage_governance_cli"]' in dockerfile


def test_storage_governance_image_includes_mount_identity_dependency():
    dockerfile = (Path(__file__).parent / "Dockerfile.storage-governance").read_text(encoding="utf-8")

    assert "COPY multifunctional-platform/profiles/storage_mount_identity.py ./" in dockerfile
    assert "COPY multifunctional-platform/profiles/storage_host_docker_metrics.py ./" in dockerfile


def test_storage_governance_image_includes_owner_generation_dependency():
    dockerfile = (Path(__file__).parent / "Dockerfile.storage-governance").read_text(encoding="utf-8")
    assert "COPY multifunctional-platform/profiles/storage_owner_generation.py ./" in dockerfile
    assert 'RUN /opt/venv/bin/python -B -c "import storage_support_issue"' in dockerfile
