"""PostgreSQL acceptance tests for the E7 generation-job journal."""

from datetime import datetime, timedelta, timezone
import os

import pytest

from media_generation_store import (
    MediaGenerationStoreError,
    claim_submission,
    initialize,
    load_events,
    load_job,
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
                found = record_reconciliation(
                    connection,
                    instance_id="trend-a",
                    request_id="job-a",
                    event_id="check-2",
                    decision="found",
                    remote_job_id="remote-a",
                    evidence={
                        "provider": "comfy-history-and-queue",
                        "request_id": "job-a",
                        "provider_request_id": provider_request_id("trend-a", "job-a"),
                        "remote_job_id": "remote-a",
                        "matches": 1,
                        "evidence_sha256": "d" * 64,
                    },
                    now=NOW,
                )
                assert found["state"] == "submitted" and found["remote_job_id"] == "remote-a"
                found_replay = record_reconciliation(
                    connection,
                    instance_id="trend-a",
                    request_id="job-a",
                    event_id="check-2",
                    decision="found",
                    remote_job_id="remote-a",
                    evidence={
                        "provider": "comfy-history-and-queue",
                        "request_id": "job-a",
                        "remote_job_id": "remote-a",
                        "matches": 1,
                        "evidence_sha256": "d" * 64,
                    },
                    now=NOW,
                )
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
                completed_result = {
                    "asset_id": "asset-a",
                    "sha256": "e" * 64,
                    "byte_length": 128,
                    "media_type": "image/png",
                    "rights_status": "unknown",
                    "qa_status": "pending",
                    "publishable": False,
                    "actual_usage": {
                        "elapsed_ms": 1250,
                        "cost": {"amount": "0.25", "currency": "RUB"},
                        "resource_ref": "synthetic-cpu",
                    },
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
