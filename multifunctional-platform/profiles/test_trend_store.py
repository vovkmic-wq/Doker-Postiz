"""Synthetic boundaries for E7 durable trend observation history."""

from contextlib import nullcontext
from datetime import datetime, timezone
import json
import os

import pytest

from trend_store import DDL, SCHEMA_META_DDL, SCHEMA_VERSION, TrendStoreError
from trend_store import (
    ddl_sha256,
    initialize,
    load_observations,
    load_selection_receipt,
    load_score_snapshot,
    record_observation,
    record_score,
    record_selection,
    replay_score_snapshot,
    replay_selection,
)


NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def observation(observation_id="obs-a", **changes):
    row = {
        "observation_id": observation_id,
        "topic_id": "topic-ai",
        "topic_label": "AI research",
        "source_id": "source-a",
        "publisher_group": "publisher-a",
        "region": "US",
        "language": "en",
        "window_start": "2026-11-26T11:00:00Z",
        "window_end": "2026-11-26T12:00:00Z",
        "observed_at": "2026-11-26T11:59:30Z",
        "source_url": "https://source-a.example.test/trends",
        "rights_status": "verified",
        "rights_evidence_sha256": "a" * 64,
        "terms_sha256": "b" * 64,
        "content_sha256": "c" * 64,
        "publisher_group_evidence_sha256": "d" * 64,
        "current_count": 90,
        "previous_count": 60,
        "source_max_count": 100,
        "relevance": "0.8",
    }
    row.update(changes)
    return row


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.one = None
        self.rows = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, statement, params=None):
        self.connection.statements.append(statement)
        self.one = None
        self.rows = []
        if statement.startswith("SELECT version, ddl_sha256"):
            self.one = self.connection.meta
        elif statement.startswith("SELECT to_regclass"):
            self.one = ("editorial_trend.observations" if self.connection.initialized else None,)
        elif statement.startswith("INSERT INTO editorial_trend.schema_meta"):
            self.connection.meta = (params[0], params[1])
        elif statement == DDL:
            self.connection.initialized = True
        elif "SELECT fingerprint_sha256 FROM editorial_trend.observations" in statement:
            item = self.connection.rows.get((params[0], params[1]))
            self.one = (item["fingerprint"],) if item else None
        elif (
            "WHERE instance_id=%s AND observation_id=%s" in statement
            and "editorial_trend.observations" in statement
        ):
            item = self.connection.rows.get((params[0], params[1]))
            self.one = (item["fingerprint"], item["payload"]) if item else None
        elif statement.startswith("INSERT INTO editorial_trend.observations"):
            instance, obs_id, topic, source, publisher, observed_at, fingerprint, payload = params
            key = (instance, obs_id)
            fingerprint_key = (instance, fingerprint)
            if (
                key not in self.connection.rows
                and fingerprint_key not in self.connection.fingerprints
            ):
                self.connection.rows[key] = {
                    "fingerprint": fingerprint,
                    "topic": topic,
                    "observed_at": observed_at,
                    "payload": json.loads(payload),
                }
                self.connection.fingerprints[fingerprint_key] = obs_id
                self.one = (obs_id,)
        elif "SELECT observation_id FROM editorial_trend.observations" in statement:
            obs_id = self.connection.fingerprints.get((params[0], params[1]))
            self.one = (obs_id,) if obs_id else None
        elif statement.startswith("INSERT INTO editorial_trend.score_snapshots"):
            (
                instance,
                snapshot_id,
                topic,
                version,
                policy_hash,
                score_at,
                ids,
                fingerprint,
                payload,
            ) = params
            existing = self.connection.score_fingerprints.get((instance, fingerprint))
            if not existing:
                self.connection.scores[(instance, snapshot_id)] = json.loads(payload)
                self.connection.score_fingerprints[(instance, fingerprint)] = snapshot_id
                self.one = (snapshot_id,)
        elif "SELECT snapshot_id FROM editorial_trend.score_snapshots" in statement:
            snapshot_id = self.connection.score_fingerprints.get((params[0], params[1]))
            self.one = (snapshot_id,) if snapshot_id else None
        elif "SELECT fingerprint_sha256, payload FROM editorial_trend.score_snapshots" in statement:
            payload = self.connection.scores.get((params[0], params[1]))
            if payload:
                snapshot_id = params[1]
                fingerprint = next(
                    digest
                    for (instance, digest), stored_id in self.connection.score_fingerprints.items()
                    if instance == params[0] and stored_id == snapshot_id
                )
                self.one = (fingerprint, payload)
        elif "SELECT request_sha256, selection_id FROM editorial_trend.selection_runs" in statement:
            item = self.connection.selection_operations.get((params[0], params[1]))
            self.one = (item["request_sha256"], item["selection_id"]) if item else None
        elif statement.startswith("INSERT INTO editorial_trend.selection_runs"):
            (
                instance,
                selection_id,
                operation_id,
                request_hash,
                fingerprint,
                selected_at,
                payload,
            ) = params
            op_key = (instance, operation_id)
            if op_key not in self.connection.selection_operations:
                self.connection.selection_runs[(instance, selection_id)] = {
                    "request_sha256": request_hash,
                    "fingerprint": fingerprint,
                    "payload": json.loads(payload),
                }
                self.connection.selection_operations[op_key] = {
                    "request_sha256": request_hash,
                    "selection_id": selection_id,
                }
                self.one = (selection_id,)
        elif statement.startswith(
            "SELECT request_sha256, fingerprint_sha256, payload FROM editorial_trend.selection_runs"
        ):
            item = self.connection.selection_runs.get((params[0], params[1]))
            self.one = (
                (item["request_sha256"], item["fingerprint"], item["payload"]) if item else None
            )
        elif statement.startswith(
            "SELECT topic_id, selected_at FROM editorial_trend.selected_topics"
        ):
            instance, cutoff = params
            self.rows = [
                (row["topic_id"], row["selected_at"])
                for row in self.connection.selected_topics
                if row["instance_id"] == instance and row["selected_at"] >= cutoff
            ]
        elif statement.startswith("INSERT INTO editorial_trend.selected_topics"):
            instance, selection_id, topic_id, snapshot_id, category, selected_at = params
            self.connection.selected_topics.append(
                {
                    "instance_id": instance,
                    "selection_id": selection_id,
                    "topic_id": topic_id,
                    "snapshot_id": snapshot_id,
                    "category": category,
                    "selected_at": selected_at,
                }
            )
        elif statement.startswith(
            "SELECT fingerprint_sha256, payload FROM editorial_trend.observations"
        ):
            instance, topic = params[:2]
            window = params[2:4] if len(params) == 5 else None
            limit = params[-1]
            matches = [
                row
                for (row_instance, _), row in self.connection.rows.items()
                if row_instance == instance
                and row["topic"] == topic
                and (
                    window is None
                    or tuple(datetime.fromisoformat(row["payload"][k]) for k in ("window_start", "window_end")) == window
                )
            ]
            matches.sort(key=lambda item: item["observed_at"], reverse=True)
            self.rows = [(row["fingerprint"], row["payload"]) for row in matches[:limit]]

    def fetchone(self):
        return self.one

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self, meta=None, initialized=False):
        self.meta = meta
        self.initialized = initialized
        self.rows = {}
        self.fingerprints = {}
        self.scores = {}
        self.score_fingerprints = {}
        self.selection_runs = {}
        self.selection_operations = {}
        self.selected_topics = []
        self.statements = []

    def transaction(self):
        return nullcontext()

    def cursor(self):
        return FakeCursor(self)


def record(connection, row, *, instance="trend-a"):
    return record_observation(
        connection,
        instance_id=instance,
        observation=row,
        now=NOW,
        window_seconds=3600,
        ttl_seconds=300,
    )


def stored_topic_score(connection, topic_id):
    row = observation(
        f"obs-{topic_id}",
        topic_id=topic_id,
        topic_label=topic_id.replace("-", " ").title(),
        source_id=f"source-{topic_id}",
        publisher_group=f"publisher-{topic_id}",
        source_url=f"https://{topic_id}.example.test/trends",
    )
    record(connection, row)
    score_policy = {
        "version": "trend-score-v1",
        "topic_id": topic_id,
        "region": "US",
        "language": "en",
        "window_seconds": 3600,
        "ttl_seconds": 300,
        "min_independent_sources": 1,
        "min_regions": 1,
        "weights": {
            "level": "0.35",
            "growth": "0.35",
            "freshness": "0.15",
            "relevance": "0.15",
        },
    }
    return record_score(
        connection,
        instance_id="trend-a",
        observations=[row],
        policy=score_policy,
        now=NOW,
    )["snapshot_id"]


def test_initializer_is_versioned_idempotent_and_rejects_unknown_schema():
    connection = FakeConnection()
    initialize(connection)
    assert connection.meta == (SCHEMA_VERSION, ddl_sha256())
    initialize(connection)
    assert connection.statements.count(DDL) == 2
    assert SCHEMA_META_DDL in connection.statements

    incompatible = FakeConnection((SCHEMA_VERSION, "wrong-digest"))
    with pytest.raises(TrendStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        initialize(incompatible)
    assert DDL not in incompatible.statements

    unversioned = FakeConnection(initialized=True)
    with pytest.raises(TrendStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        initialize(unversioned)


def test_observation_is_durable_idempotent_and_instance_scoped():
    connection = FakeConnection()
    first = record(connection, observation())
    replay = record(connection, observation())
    other_instance = record(connection, observation(), instance="trend-b")

    assert first["persisted"] is True and first["state"] == "recorded"
    assert replay["persisted"] is False and replay["state"] == "duplicate"
    assert other_instance["persisted"] is True
    assert len(connection.rows) == 2
    loaded = load_observations(connection, instance_id="trend-a", topic_id="topic-ai")
    assert loaded == [observation()]
    assert (
        load_observations(
            connection,
            instance_id="trend-a",
            topic_id="topic-ai",
            window_start="2026-11-26T11:00:00Z",
            window_end="2026-11-26T12:00:00Z",
        )
        == loaded
    )
    with pytest.raises(TrendStoreError, match="TREND_WINDOW_FILTER_INVALID"):
        load_observations(
            connection,
            instance_id="trend-a",
            topic_id="topic-ai",
            window_start="2026-11-26T11:00:00Z",
        )


def test_observation_id_cannot_be_rewritten_and_invalid_rights_are_not_stored():
    connection = FakeConnection()
    record(connection, observation())
    with pytest.raises(TrendStoreError, match="TREND_OBSERVATION_ID_CONFLICT"):
        record(connection, observation(current_count=91))
    with pytest.raises(TrendStoreError, match="TREND_OBSERVATION_INVALID"):
        record(connection, observation("obs-unknown", rights_status="unknown"))
    assert len(connection.rows) == 1


def test_identical_payload_with_different_id_resolves_to_existing_observation():
    connection = FakeConnection()
    record(connection, observation())
    duplicate = record(connection, observation("obs-second"))
    assert duplicate["state"] == "duplicate"
    assert duplicate["observation_id"] == "obs-a"
    assert len(connection.rows) == 1


def test_exact_durable_inputs_create_idempotent_replayable_score_receipt():
    connection = FakeConnection()
    rows = [
        observation("obs-a"),
        observation("obs-b", source_id="source-b", publisher_group="publisher-b", region="GB"),
        observation("obs-c", source_id="source-c", publisher_group="publisher-c", region="JP"),
    ]
    for row in rows:
        record(connection, row)
    policy = {
        "version": "trend-score-v1",
        "topic_id": "topic-ai",
        "region": "global",
        "language": "en",
        "window_seconds": 3600,
        "ttl_seconds": 300,
        "min_independent_sources": 3,
        "min_regions": 2,
        "weights": {
            "level": "0.35",
            "growth": "0.35",
            "freshness": "0.15",
            "relevance": "0.15",
        },
    }

    first = record_score(
        connection, instance_id="trend-a", observations=rows, policy=policy, now=NOW
    )
    duplicate = record_score(
        connection, instance_id="trend-a", observations=list(reversed(rows)), policy=policy, now=NOW
    )
    replay = replay_score_snapshot(
        connection, instance_id="trend-a", snapshot_id=first["snapshot_id"]
    )

    assert first["persisted"] is True and first["state"] == "scored"
    assert duplicate["persisted"] is False
    assert duplicate["snapshot_id"] == first["snapshot_id"]
    assert replay["matches_recorded"] is True
    assert (
        replay["score"]
        == load_score_snapshot(connection, instance_id="trend-a", snapshot_id=first["snapshot_id"])[
            "score"
        ]
    )


def test_score_rejects_duplicate_observation_ids_before_persistence():
    connection = FakeConnection()
    row = observation()
    record(connection, row)
    policy = {
        "version": "trend-score-v1",
        "topic_id": "topic-ai",
        "region": "global",
        "language": "en",
        "window_seconds": 3600,
        "ttl_seconds": 300,
        "min_independent_sources": 1,
        "min_regions": 1,
        "weights": {
            "level": "0.35",
            "growth": "0.35",
            "freshness": "0.15",
            "relevance": "0.15",
        },
    }
    with pytest.raises(TrendStoreError, match="TREND_SCORE_INPUT_INVALID"):
        record_score(
            connection,
            instance_id="trend-a",
            observations=[row, row],
            policy=policy,
            now=NOW,
        )
    assert connection.scores == {}


def test_score_receipt_requires_every_input_to_be_durable():
    connection = FakeConnection()
    rows = [
        observation("obs-a"),
        observation("obs-b", source_id="source-b", publisher_group="publisher-b", region="GB"),
        observation("obs-c", source_id="source-c", publisher_group="publisher-c", region="JP"),
    ]
    for row in rows[:2]:
        record(connection, row)
    policy = {
        "version": "trend-score-v1",
        "topic_id": "topic-ai",
        "region": "global",
        "language": "en",
        "window_seconds": 3600,
        "ttl_seconds": 300,
        "min_independent_sources": 3,
        "min_regions": 2,
        "weights": {"level": "0.35", "growth": "0.35", "freshness": "0.15", "relevance": "0.15"},
    }
    with pytest.raises(TrendStoreError, match="TREND_SCORE_INPUT_NOT_DURABLE"):
        record_score(connection, instance_id="trend-a", observations=rows, policy=policy, now=NOW)
    assert connection.scores == {}


def test_score_receipt_payload_tampering_is_detected_on_read():
    connection = FakeConnection()
    rows = [
        observation("obs-a"),
        observation("obs-b", source_id="source-b", publisher_group="publisher-b", region="GB"),
        observation("obs-c", source_id="source-c", publisher_group="publisher-c", region="JP"),
    ]
    for row in rows:
        record(connection, row)
    policy = {
        "version": "trend-score-v1",
        "topic_id": "topic-ai",
        "region": "global",
        "language": "en",
        "window_seconds": 3600,
        "ttl_seconds": 300,
        "min_independent_sources": 3,
        "min_regions": 2,
        "weights": {"level": "0.35", "growth": "0.35", "freshness": "0.15", "relevance": "0.15"},
    }
    receipt = record_score(
        connection, instance_id="trend-a", observations=rows, policy=policy, now=NOW
    )
    connection.scores[("trend-a", receipt["snapshot_id"])]["score"]["score"] = "0"
    with pytest.raises(TrendStoreError, match="TREND_SCORE_RECORD_INVALID"):
        load_score_snapshot(connection, instance_id="trend-a", snapshot_id=receipt["snapshot_id"])


def test_selection_retries_are_idempotent_and_topic_cooldown_is_durable():
    connection = FakeConnection()
    score_ids = [
        stored_topic_score(connection, "topic-alpha"),
        stored_topic_score(connection, "topic-beta"),
    ]
    selection_policy = {
        "version": "trend-selection-v1",
        "region": "US",
        "language": "en",
        "max_topics": 2,
        "max_score_age_seconds": 3600,
        "cooldown_seconds": 3600,
        "min_score": "0.5",
        "min_confidence": "0.5",
        "max_per_category": 1,
        "topic_categories": {"topic-alpha": "science", "topic-beta": "culture"},
    }
    first = record_selection(
        connection,
        instance_id="trend-a",
        operation_id="selection-command-1",
        score_snapshot_ids=score_ids,
        policy=selection_policy,
        now=NOW,
    )
    retry = record_selection(
        connection,
        instance_id="trend-a",
        operation_id="selection-command-1",
        score_snapshot_ids=score_ids,
        policy=selection_policy,
        now=NOW,
    )
    replay = replay_selection(connection, instance_id="trend-a", selection_id=first["selection_id"])

    assert first["persisted"] is True
    assert retry["persisted"] is False
    assert retry["selection_id"] == first["selection_id"]
    assert replay["matches_recorded"] is True
    assert len(connection.selected_topics) == 2
    assert (
        len(
            load_selection_receipt(
                connection, instance_id="trend-a", selection_id=first["selection_id"]
            )["selection"]["selected"]
        )
        == 2
    )

    changed_policy = {**selection_policy, "min_score": "0.6"}
    with pytest.raises(TrendStoreError, match="TREND_SELECTION_OPERATION_CONFLICT"):
        record_selection(
            connection,
            instance_id="trend-a",
            operation_id="selection-command-1",
            score_snapshot_ids=score_ids,
            policy=changed_policy,
            now=NOW,
        )
    later = record_selection(
        connection,
        instance_id="trend-a",
        operation_id="selection-command-2",
        score_snapshot_ids=score_ids,
        policy=selection_policy,
        now=NOW.replace(minute=5),
    )
    assert later["selection"]["selected"] == []
    assert {item["reason"] for item in later["selection"]["rejected"]} == {"TOPIC_COOLDOWN"}
    assert len(connection.selected_topics) == 2


def test_postgres_store_isolated_transaction_and_immutable_history():
    dsn = os.environ.get("EDITORIAL_TREND_TEST_DSN")
    if not dsn:
        pytest.skip("EDITORIAL_TREND_TEST_DSN is not configured")
    psycopg = pytest.importorskip("psycopg")
    connection = psycopg.connect(dsn)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            database = cursor.fetchone()[0].lower()
        if not database.endswith(("_test", "_fixture")):
            pytest.fail("EDITORIAL_TREND_TEST_DSN must target an isolated test database")
        try:
            with connection.transaction():
                initialize(connection)
                rows = [
                    observation("obs-a"),
                    observation(
                        "obs-b", source_id="source-b", publisher_group="publisher-b", region="GB"
                    ),
                    observation(
                        "obs-c", source_id="source-c", publisher_group="publisher-c", region="JP"
                    ),
                ]
                for row in rows:
                    assert record(connection, row)["persisted"]
                    assert record(connection, row)["state"] == "duplicate"
                policy = {
                    "version": "trend-score-v1",
                    "topic_id": "topic-ai",
                    "region": "global",
                    "language": "en",
                    "window_seconds": 3600,
                    "ttl_seconds": 300,
                    "min_independent_sources": 3,
                    "min_regions": 2,
                    "weights": {
                        "level": "0.35",
                        "growth": "0.35",
                        "freshness": "0.15",
                        "relevance": "0.15",
                    },
                }
                receipt = record_score(
                    connection,
                    instance_id="trend-a",
                    observations=rows,
                    policy=policy,
                    now=NOW,
                )
                assert receipt["persisted"] and receipt["state"] == "scored"
                for kind, start in (("rolling_hour", "2026-11-26T11:00:00Z"),
                                    ("today", "2026-11-25T21:00:00Z")):
                    rules = {**policy, "version": "trend-score-v2",
                             "window_kind": kind, "timezone": "Europe/Moscow", "window_end": NOW.isoformat()}
                    del rules["window_seconds"]
                    sample = [dict(row, window_start=start, observed_at=NOW.isoformat(), observation_id=kind + "-" + row["observation_id"])
                              for row in rows]
                    for row in sample:
                        record_observation(connection, instance_id="trend-calendar", observation=row,
                                           now=NOW, window_seconds=86400, ttl_seconds=300)
                    # Equivalent offset spellings must retrieve the same durable inputs.
                    query_start = datetime.fromisoformat(start).isoformat()
                    loaded = load_observations(connection, instance_id="trend-calendar", topic_id="topic-ai",
                                               window_start=query_start, window_end="2026-11-26T15:00:00+03:00")
                    assert {row["observation_id"] for row in loaded} == {row["observation_id"] for row in sample}
                    calendar = record_score(connection, instance_id="trend-calendar",
                                            observations=sample, policy=rules, now=NOW)
                    replayed = replay_score_snapshot(connection, instance_id="trend-calendar",
                                                     snapshot_id=calendar["snapshot_id"])
                    assert replayed["matches_recorded"] and replayed["score"]["state"] == "scored"
                    assert replayed["score"]["policy_snapshot"]["window_kind"] == kind
                selection_policy = {
                    "version": "trend-selection-v1",
                    "region": "global",
                    "language": "en",
                    "max_topics": 1,
                    "max_score_age_seconds": 3600,
                    "cooldown_seconds": 3600,
                    "min_score": "0.5",
                    "min_confidence": "0.5",
                    "max_per_category": 1,
                    "topic_categories": {"topic-ai": "science"},
                }
                selected = record_selection(
                    connection,
                    instance_id="trend-a",
                    operation_id="trend-fixture-selection",
                    score_snapshot_ids=[receipt["snapshot_id"]],
                    policy=selection_policy,
                    now=NOW,
                )
                retry = record_selection(
                    connection,
                    instance_id="trend-a",
                    operation_id="trend-fixture-selection",
                    score_snapshot_ids=[receipt["snapshot_id"]],
                    policy=selection_policy,
                    now=NOW,
                )
                assert selected["persisted"] and not retry["persisted"]
                assert retry["selection_id"] == selected["selection_id"]
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT count(*) FROM editorial_trend.observations WHERE instance_id=%s",
                        ("trend-a",),
                    )
                    assert cursor.fetchone()[0] == 3
                    cursor.execute(
                        "SELECT count(*) FROM editorial_trend.score_snapshots WHERE instance_id=%s",
                        ("trend-a",),
                    )
                    assert cursor.fetchone()[0] == 1
                    cursor.execute(
                        "SELECT count(*) FROM editorial_trend.selection_runs WHERE instance_id=%s",
                        ("trend-a",),
                    )
                    assert cursor.fetchone()[0] == 1
                    cursor.execute(
                        "SELECT count(*) FROM editorial_trend.selected_topics WHERE instance_id=%s",
                        ("trend-a",),
                    )
                    assert cursor.fetchone()[0] == 1
                with pytest.raises(psycopg.Error, match="TREND_HISTORY_IMMUTABLE"):
                    with connection.transaction():
                        with connection.cursor() as cursor:
                            cursor.execute(
                                "DELETE FROM editorial_trend.observations WHERE instance_id=%s",
                                ("trend-a",),
                            )
                with pytest.raises(psycopg.Error, match="TREND_HISTORY_IMMUTABLE"):
                    with connection.transaction():
                        with connection.cursor() as cursor:
                            cursor.execute(
                                "DELETE FROM editorial_trend.selected_topics WHERE instance_id=%s",
                                ("trend-a",),
                            )
                with pytest.raises(psycopg.Error, match="TREND_HISTORY_IMMUTABLE"):
                    with connection.transaction():
                        with connection.cursor() as cursor:
                            cursor.execute(
                                "DELETE FROM editorial_trend.selection_runs WHERE instance_id=%s",
                                ("trend-a",),
                            )
                with pytest.raises(psycopg.Error, match="TREND_HISTORY_IMMUTABLE"):
                    with connection.transaction():
                        with connection.cursor() as cursor:
                            cursor.execute(
                                "DELETE FROM editorial_trend.score_snapshots WHERE instance_id=%s",
                                ("trend-a",),
                            )
                raise _RollbackFixture()
        except _RollbackFixture:
            pass
    finally:
        connection.close()


class _RollbackFixture(Exception):
    pass
