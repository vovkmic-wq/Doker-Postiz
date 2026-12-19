"""PostgreSQL acceptance tests for the E7 generation-job journal."""

from datetime import datetime, timedelta, timezone
import os
from types import SimpleNamespace

import pytest

from media_generation_store import (
    G2_MEDIA_AUDIT_ROLE,
    G2_MEDIA_PREPARER_ROLE,
    G2_VIDEO_INSTANCE_ID,
    G2_VIDEO_REQUEST_ID,
    MediaGenerationStoreError,
    _g2_policy_approval,
    claim_submission,
    initialize,
    load_events,
    load_job,
    measured_usage,
    prepare_job,
    provider_request_id,
    record_job_state,
    record_reconciliation,
    record_submit_rejected,
    record_submit_result,
    record_submit_unknown,
)


NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)


def snapshot(**changes):
    value = {
        "prompt": "synthetic prompt for isolated generation tests",
        "negative_prompt": "",
        "workflow_sha256": "a" * 64,
        "backend_binding_sha256": "b" * 64,
        "model_id": "test-model-v1",
        "model_sha256": "c" * 64,
        "media_kind": "image",
        "seed": 123,
        "parameters": {"width": 512, "height": 512},
        "deadline": NOW + timedelta(minutes=10),
        "budget_limit": {"amount": "1.25", "currency": "RUB"},
        "estimated_cost": {"amount": "0.20", "currency": "RUB"},
    }
    value.update(changes)
    return value


def _connection():
    dsn = os.environ.get("EDITORIAL_MEDIA_JOBS_TEST_DSN")
    if not dsn:
        pytest.skip("EDITORIAL_MEDIA_JOBS_TEST_DSN is not configured")
    psycopg = pytest.importorskip("psycopg")
    connection = psycopg.connect(dsn)
    with connection.cursor() as cursor:
        name = cursor.execute("SELECT current_database()").fetchone()[0].lower()
    if not name.endswith(("_test", "_fixture")):
        connection.close()
        pytest.fail("EDITORIAL_MEDIA_JOBS_TEST_DSN must target an isolated test database")
    return connection


def test_snapshot_rejects_unbounded_decimal_before_database_access():
    with pytest.raises(MediaGenerationStoreError, match="MEDIA_ESTIMATE_INVALID"):
        prepare_job(
            None,
            instance_id="trend-a",
            request_id="job-large-decimal",
            snapshot=snapshot(estimated_cost={"amount": "1e1000000", "currency": "RUB"}),
            now=NOW,
        )


@pytest.mark.parametrize("drift", [None, "permissive", "foreign", "extra", "event_hash"])
def test_g2_policy_hash_only_comes_from_exact_catalog_predicates(drift):
    pair = (f"(instance_id = '{G2_VIDEO_INSTANCE_ID}'::text) "
            f"AND (request_id = '{G2_VIDEO_REQUEST_ID}'::text)")
    approved = "a" * 64
    job = (f"({pair} AND (request_sha256 = '{approved}'::text) AND (state = 'prepared'::text) "
           "AND (revision = 1) AND (remote_job_id IS NULL) AND (result IS NULL))")
    event = (f"({pair} AND (revision = 1) AND (event_id = 'prepared'::text) AND (state = 'prepared'::text) "
             f"AND ((payload ->> 'request_sha256'::text) = '{approved}'::text))")
    readers = [G2_MEDIA_AUDIT_ROLE, G2_MEDIA_PREPARER_ROLE]
    jobs = ["generation_jobs", "g2_insert_job", "PERMISSIVE", [G2_MEDIA_PREPARER_ROLE], "INSERT", None, job]
    events = ["generation_events", "g2_insert_event", "PERMISSIVE", [G2_MEDIA_PREPARER_ROLE], "INSERT", None, event]
    rows = [jobs, events, *(
        [table, table + "_select_exact", "PERMISSIVE", readers, "SELECT", f"({pair})", None]
        for table in ("generation_jobs", "generation_events")
    )]
    if drift == "permissive":
        jobs[-1] = "true"
    elif drift == "foreign":
        jobs[3].append("different_fixture_writer")
    elif drift == "extra":
        rows.append(["generation_jobs", "extra", "PERMISSIVE", readers, "INSERT", None, "true"])
    elif drift == "event_hash":
        events[-1] = event.replace(approved, "b" * 64)
    cursor = SimpleNamespace(execute=lambda query: None, fetchall=lambda: rows)
    if drift is None:
        assert _g2_policy_approval(cursor) == approved
    else:
        with pytest.raises(MediaGenerationStoreError, match="MEDIA_G2_POLICY_DEFINITION_MISMATCH"):
            _g2_policy_approval(cursor)


@pytest.mark.parametrize(
    ("decision", "matches"),
    [("absent", 1), ("ambiguous", 1), ("absent", True), ("ambiguous", False)],
)
def test_reconciliation_rejects_inconsistent_or_non_integer_match_evidence(decision, matches):
    evidence = {
        "provider": "comfy-history-and-queue",
        "request_id": "job-a",
        "provider_request_id": provider_request_id("trend-a", "job-a"),
        "matches": matches,
        "evidence_sha256": "a" * 64,
    }
    with pytest.raises(MediaGenerationStoreError, match="MEDIA_RECONCILIATION_EVIDENCE_INVALID"):
        record_reconciliation(
            None,
            instance_id="trend-a",
            request_id="job-a",
            event_id="check-invalid",
            decision=decision,
            remote_job_id=None,
            evidence=evidence,
            now=NOW,
        )


def test_warning_admission_serializes_claim_and_blocks_when_generation_is_active():
    class _Cursor:
        def __init__(self):
            self.statements = []
            self.result = None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, statement, parameters=None):
            self.statements.append((statement, parameters))
            if "SELECT count(*) FROM editorial_media.generation_jobs" in statement:
                self.result = (1,)

        def fetchone(self):
            return self.result

    class _Connection:
        def __init__(self):
            self.sql = _Cursor()

        def transaction(self):
            return self

        def cursor(self):
            return self.sql

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    connection = _Connection()
    receipt = {
        "allowed": True, "state": "warning", "reason_code": "STORAGE_ADMISSION_WARNING",
        "policy_id": "trend-storage-v1", "policy_revision": 1,
        "policy_sha256": "d" * 64, "snapshot_sha256": "e" * 64,
        "operation": "new_generation", "profile": "trend_media",
        "instance_id": "trend-a",
    }
    result = claim_submission(
        connection, instance_id="trend-a", request_id="job-new",
        admission_receipt=receipt, now=NOW,
    )
    assert result == {
        "instance_id": "trend-a", "request_id": "job-new", "state": "prepared",
        "result": "storage_admission_warning_limit",
        "reason_code": "STORAGE_ADMISSION_WARNING_CONCURRENCY_LIMIT",
    }
    assert connection.sql.statements[0][0] == "SET TRANSACTION ISOLATION LEVEL READ COMMITTED"
    assert "pg_advisory_xact_lock" in connection.sql.statements[1][0]
    assert "SELECT count(*) FROM editorial_media.generation_jobs" in connection.sql.statements[2][0]


def test_postgres_unknown_generation_is_reconciled_without_reclaim_or_repost():
    connection = _connection()
    try:
        try:
            with connection.transaction():
                initialize(connection)
                with pytest.raises(MediaGenerationStoreError, match="MEDIA_KIND_INVALID"):
                    prepare_job(
                        connection,
                        instance_id="trend-a",
                        request_id="job-bad-kind",
                        snapshot=snapshot(media_kind=[]),
                        now=NOW,
                    )
                prepare_job(
                    connection,
                    instance_id="trend-a",
                    request_id="job-over-budget",
                    snapshot=snapshot(estimated_cost={"amount": "2.00", "currency": "RUB"}),
                    now=NOW,
                )
                blocked = claim_submission(
                    connection, instance_id="trend-a", request_id="job-over-budget", now=NOW
                )
                assert blocked["state"] == "rejected"
                with pytest.raises(MediaGenerationStoreError, match="MEDIA_USAGE_CLOCK_INVALID"):
                    measured_usage(connection, instance_id="trend-a", request_id="job-over-budget",
                                   cost="0", resource_ref="synthetic-cpu")
                assert (
                    load_job(connection, instance_id="trend-a", request_id="job-over-budget")[
                        "state"
                    ]
                    == "rejected"
                )
                assert (
                    claim_submission(
                        connection,
                        instance_id="trend-a",
                        request_id="job-over-budget",
                        now=NOW + timedelta(minutes=20),
                    )["result"]
                    == "duplicate"
                )
                prepare_job(
                    connection,
                    instance_id="trend-a",
                    request_id="job-expired",
                    snapshot=snapshot(deadline=NOW + timedelta(seconds=1)),
                    now=NOW,
                )
                expired = claim_submission(
                    connection,
                    instance_id="trend-a",
                    request_id="job-expired",
                    now=NOW + timedelta(seconds=2),
                )
                assert expired["state"] == "rejected"
                assert (
                    load_job(connection, instance_id="trend-a", request_id="job-expired")["state"]
                    == "rejected"
                )
                created = prepare_job(
                    connection,
                    instance_id="trend-a",
                    request_id="job-a",
                    snapshot=snapshot(),
                    now=NOW,
                )
                assert created["state"] == "prepared" and created["result"] == "created"
                with pytest.raises(MediaGenerationStoreError, match="MEDIA_PROVIDER_STATE_INVALID"):
                    record_job_state(
                        connection,
                        instance_id="trend-a",
                        request_id="job-a",
                        state=[],
                        event_id="bad-state",
                        evidence={},
                        result=None,
                        now=NOW,
                    )
                with pytest.raises(Exception, match="MEDIA_GENERATION_SNAPSHOT_IMMUTABLE"):
                    with connection.transaction():
                        connection.execute(
                            "UPDATE editorial_media.generation_jobs SET snapshot='{}'::jsonb "
                            "WHERE instance_id='trend-a' AND request_id='job-a'"
                        )
                duplicate = prepare_job(
                    connection,
                    instance_id="trend-a",
                    request_id="job-a",
                    snapshot=snapshot(),
                    now=NOW,
                )
                assert duplicate["result"] == "duplicate"
                with pytest.raises(MediaGenerationStoreError, match="REQUEST_ID_CONFLICT"):
                    prepare_job(
                        connection,
                        instance_id="trend-a",
                        request_id="job-a",
                        snapshot=snapshot(seed=124),
                        now=NOW,
                    )

                claim = claim_submission(
                    connection, instance_id="trend-a", request_id="job-a", now=NOW
                )
                assert claim["state"] == "submitting" and claim["result"] == "transitioned"
                duplicate_claim = claim_submission(
                    connection, instance_id="trend-a", request_id="job-a", now=NOW
                )
                assert duplicate_claim["result"] == "duplicate"
                unknown = record_submit_unknown(
                    connection,
                    instance_id="trend-a",
                    request_id="job-a",
                    error_code="COMFY_TIMEOUT",
                    now=NOW,
                )
                assert unknown["state"] == "submit_unknown"
                again = record_submit_unknown(
                    connection,
                    instance_id="trend-a",
                    request_id="job-a",
                    error_code="COMFY_TIMEOUT",
                    now=NOW,
                )
                assert again["result"] == "duplicate"

                with pytest.raises(
                    MediaGenerationStoreError, match="RECONCILIATION_EVIDENCE_INVALID"
                ):
                    record_reconciliation(
                        connection,
                        instance_id="trend-a",
                        request_id="job-a",
                        event_id="check-invalid",
                        decision="found",
                        remote_job_id="remote-a",
                        evidence={"provider": "comfy-history-and-queue", "matches": 1},
                        now=NOW,
                    )
                with pytest.raises(MediaGenerationStoreError, match="MEDIA_RECONCILIATION_INVALID"):
                    record_reconciliation(
                        connection,
                        instance_id="trend-a",
                        request_id="job-a",
                        event_id="check-invalid-decision",
                        decision=[],
                        remote_job_id=None,
                        evidence={},
                        now=NOW,
                    )

                absent = record_reconciliation(
                    connection,
                    instance_id="trend-a",
                    request_id="job-a",
                    event_id="check-1",
                    decision="absent",
                    remote_job_id=None,
                    evidence={
                        "provider": "comfy-history-and-queue",
                        "request_id": "job-a",
                        "provider_request_id": provider_request_id("trend-a", "job-a"),
                        "matches": 0,
                        "evidence_sha256": "d" * 64,
                    },
                    now=NOW,
                )
                assert absent["state"] == "submit_unknown"
                ambiguous = record_reconciliation(
                    connection,
                    instance_id="trend-a",
                    request_id="job-a",
                    event_id="check-ambiguous",
                    decision="ambiguous",
                    remote_job_id=None,
                    evidence={
                        "provider": "comfy-history-and-queue",
                        "request_id": "job-a",
                        "provider_request_id": provider_request_id("trend-a", "job-a"),
                        "matches": 2,
                        "evidence_sha256": "e" * 64,
                    },
                    now=NOW,
                )
                assert ambiguous["state"] == "submit_unknown"
                found_event = {
                    "instance_id": "trend-a", "request_id": "job-a", "event_id": "check-2",
                    "decision": "found", "remote_job_id": "remote-a", "now": NOW,
                    "evidence": {
                        "provider": "comfy-history-and-queue",
                        "request_id": "job-a",
                        "provider_request_id": provider_request_id("trend-a", "job-a"),
                        "remote_job_id": "remote-a",
                        "matches": 1,
                        "evidence_sha256": "d" * 64,
                    },
                }
                found = record_reconciliation(connection, **found_event)
                assert found["state"] == "submitted" and found["remote_job_id"] == "remote-a"
                found_replay = record_reconciliation(connection, **found_event)
                assert found_replay["result"] == "duplicate"

                running = record_job_state(
                    connection,
                    instance_id="trend-a",
                    request_id="job-a",
                    state="running",
                    event_id="poll-1",
                    evidence={"provider_state": "running"},
                    result=None,
                    now=NOW,
                )
                assert running["state"] == "running"
                usage = measured_usage(connection, instance_id="trend-a", request_id="job-a",
                                       cost="0.25", resource_ref="synthetic-cpu")
                assert usage["elapsed_ms"] >= 0 and usage["cost"] == {"amount": "0.25", "currency": "RUB"}
                completed_result = {
                    "asset_id": "asset-a",
                    "sha256": "e" * 64,
                    "byte_length": 128,
                    "media_type": "image/png",
                    "rights_status": "unknown",
                    "qa_status": "pending",
                    "publishable": False,
                    "actual_usage": usage,
                }
                completed = record_job_state(
                    connection,
                    instance_id="trend-a",
                    request_id="job-a",
                    state="completed",
                    event_id="poll-2",
                    evidence={"provider_state": "success"},
                    result=completed_result,
                    now=NOW,
                )
                assert completed["state"] == "completed"
                final_claim_replay = claim_submission(
                    connection, instance_id="trend-a", request_id="job-a", now=NOW
                )
                assert final_claim_replay["result"] == "duplicate"
                altered_result = {**completed_result, "asset_id": "asset-other"}
                with pytest.raises(MediaGenerationStoreError, match="MEDIA_EVENT_ID_CONFLICT"):
                    record_job_state(
                        connection,
                        instance_id="trend-a",
                        request_id="job-a",
                        state="completed",
                        event_id="poll-2",
                        evidence={"provider_state": "success"},
                        result=altered_result,
                        now=NOW,
                    )

                prepare_job(
                    connection,
                    instance_id="trend-a",
                    request_id="job-b",
                    snapshot=snapshot(seed=456),
                    now=NOW,
                )
                claim_submission(connection, instance_id="trend-a", request_id="job-b", now=NOW)
                acknowledged = record_submit_result(
                    connection,
                    instance_id="trend-a",
                    request_id="job-b",
                    remote_job_id="remote-b",
                    now=NOW,
                )
                assert acknowledged["state"] == "submitted"
                replay_ack = record_submit_result(
                    connection,
                    instance_id="trend-a",
                    request_id="job-b",
                    remote_job_id="remote-b",
                    now=NOW,
                )
                assert replay_ack["result"] == "duplicate"
                with pytest.raises(MediaGenerationStoreError, match="MEDIA_EVENT_ID_CONFLICT"):
                    record_submit_result(
                        connection,
                        instance_id="trend-a",
                        request_id="job-b",
                        remote_job_id="remote-other",
                        now=NOW,
                    )
                prepare_job(
                    connection,
                    instance_id="trend-a",
                    request_id="job-rejected",
                    snapshot=snapshot(seed=789),
                    now=NOW,
                )
                claim_submission(
                    connection, instance_id="trend-a", request_id="job-rejected", now=NOW
                )
                rejected = record_submit_rejected(
                    connection,
                    instance_id="trend-a",
                    request_id="job-rejected",
                    error_code="WORKFLOW_REJECTED",
                    now=NOW,
                )
                assert rejected["state"] == "rejected"

                loaded = load_job(connection, instance_id="trend-a", request_id="job-a")
                assert loaded["state"] == "completed" and loaded["result"] == completed_result
                assert load_job(connection, instance_id="trend-b", request_id="job-a") is None
                events = load_events(connection, instance_id="trend-a", request_id="job-a")
                assert [event["state"] for event in events] == [
                    "prepared",
                    "submitting",
                    "submit_unknown",
                    "submit_unknown",
                    "submit_unknown",
                    "submitted",
                    "running",
                    "completed",
                ]
                with pytest.raises(Exception, match="MEDIA_GENERATION_HISTORY_IMMUTABLE"):
                    with connection.transaction():
                        connection.execute(
                            "UPDATE editorial_media.generation_events SET state='failed' "
                            "WHERE instance_id='trend-a' AND request_id='job-a' AND revision=1"
                        )
                raise _RollbackFixture()
        except _RollbackFixture:
            pass
    finally:
        connection.close()


class _RollbackFixture(Exception):
    """Откатить схему и строки PostgreSQL после каждого acceptance сценария."""
