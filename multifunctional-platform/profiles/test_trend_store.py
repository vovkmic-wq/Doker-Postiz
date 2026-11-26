"""Synthetic boundaries for E7 durable trend observation history."""

from contextlib import nullcontext
from datetime import datetime, timezone
import json
import os

import pytest

from trend_store import DDL, SCHEMA_META_DDL, SCHEMA_VERSION, TrendStoreError
from trend_store import ddl_sha256, initialize, load_observations, record_observation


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
        elif statement.startswith("SELECT payload FROM editorial_trend.observations"):
            instance, topic, limit = params
            matches = [
                row
                for (row_instance, _), row in self.connection.rows.items()
                if row_instance == instance and row["topic"] == topic
            ]
            matches.sort(key=lambda item: item["observed_at"], reverse=True)
            self.rows = [(row["payload"],) for row in matches[:limit]]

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
                assert record(connection, observation())["persisted"]
                assert record(connection, observation())["state"] == "duplicate"
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT count(*) FROM editorial_trend.observations WHERE instance_id=%s",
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
                raise _RollbackFixture()
        except _RollbackFixture:
            pass
    finally:
        connection.close()


class _RollbackFixture(Exception):
    pass
