"""Append-only NEWS persistence tests; PostgreSQL cases use a rollback fixture."""

import json
import os
from pathlib import Path
from contextlib import nullcontext
import time

import pytest

from news_store import DDL, SCHEMA_META_DDL, SCHEMA_VERSION, NewsStoreError, ddl_sha256, initialize, record_candidate


ROOT = Path(__file__).parent


class InitCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, statement, params=None):
        self.connection.statements.append(statement)
        if statement.startswith("SELECT version, ddl_sha256"):
            self.result = self.connection.meta
        elif statement.startswith("SELECT to_regclass"):
            self.result = (("editorial_news.events" if self.connection.has_events else None),)
        elif statement.startswith("INSERT INTO editorial_news.schema_meta"):
            self.connection.meta = (params[0], params[1])
        elif statement == DDL:
            self.connection.has_events = True

    def fetchone(self):
        return self.result


class InitConnection:
    def __init__(self, meta=None, has_events=False):
        self.meta, self.has_events = meta, has_events
        self.statements = []

    def transaction(self):
        return nullcontext()

    def cursor(self):
        return InitCursor(self)


def test_initializer_is_versioned_idempotent_and_rejects_implicit_upgrade():
    connection = InitConnection()
    initialize(connection)
    assert connection.meta == (SCHEMA_VERSION, ddl_sha256())
    initialize(connection)
    assert connection.statements.count(DDL) == 2
    assert sum(statement.startswith("INSERT INTO editorial_news.schema_meta")
               for statement in connection.statements) == 1

    incompatible = InitConnection((SCHEMA_VERSION, "wrong-digest"))
    with pytest.raises(NewsStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        initialize(incompatible)
    assert DDL not in incompatible.statements

    unversioned = InitConnection(has_events=True)
    with pytest.raises(NewsStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        initialize(unversioned)
    assert DDL not in unversioned.statements
    assert SCHEMA_META_DDL in connection.statements


def profile(instance_id):
    value = json.loads((ROOT / "examples" / "news.json").read_text(encoding="utf-8"))
    value["instance_id"] = instance_id
    value["topics"]["include"] = ["central bank"]
    value["sources"] = [{
        "source_id": "source-a", "kind": "rss", "url": "https://feed.example.test/rss",
        "enabled": False,
        "collector": {"max_items_per_run": 10, "language_hint": "en", "full_text": False},
        "rights": {"status": "verified", "basis": "synthetic test grant",
                   "evidence_hashes": ["b" * 64], "allowed_uses": ["summary"]},
        "publisher_group": "agency-a", "publisher_group_evidence_hash": "a" * 64,
    }]
    return value


def candidate(source_id="source-a", url="https://article.example.test/story"):
    return {"source_id": source_id, "external_id": "fixture-1", "url": url,
            "title": "Central bank statement", "text": "Officials discuss current policy.",
            "published_at": time.time() - 60}


@pytest.fixture
def pg_connection():
    dsn = os.environ.get("EDITORIAL_NEWS_TEST_DSN")
    if not dsn:
        pytest.skip("EDITORIAL_NEWS_TEST_DSN is not configured")
    psycopg = pytest.importorskip("psycopg")
    connection = psycopg.connect(dsn)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            name = cursor.fetchone()[0].lower()
        if not name.endswith(("_test", "_fixture")):
            pytest.fail("EDITORIAL_NEWS_TEST_DSN must target a database ending _test or _fixture")
        try:
            with connection.transaction():
                initialize(connection)
                yield connection
                raise _RollbackFixture()
        except _RollbackFixture:
            pass
    finally:
        connection.close()


class _RollbackFixture(Exception):
    pass


def test_postgres_append_only_dedup_and_instance_isolation(pg_connection):
    first_profile = profile("news-fixture-a")
    initial = record_candidate(pg_connection, profile=first_profile, candidate=candidate())
    assert initial["decision"] == "new_event" and initial["persisted"] is True
    assert initial["gate"]["accepted"] is True
    assert initial["eligible_for_preparation"] is False
    assert set(initial["preparation_blockers"]) == {"PROFILE_NOT_ACTIVE", "SOURCE_NOT_ENABLED"}

    replay = record_candidate(pg_connection, profile=first_profile, candidate=candidate())
    assert replay["decision"] == "duplicate" and replay["persisted"] is False

    copy_profile = profile("news-fixture-b")
    isolated = record_candidate(pg_connection, profile=copy_profile, candidate=candidate())
    assert isolated["decision"] == "new_event" and isolated["persisted"] is True
    assert isolated["instance_id"] != initial["instance_id"]

    rejected_candidate = candidate()
    rejected_candidate["text"] += " politics"
    first_profile["topics"]["exclude"] = ["politics"]
    rejected = record_candidate(pg_connection, profile=first_profile, candidate=rejected_candidate)
    assert rejected["gate"]["accepted"] is False
    assert "EXCLUDED_TOPIC_MATCHED" in rejected["gate"]["reason_codes"]
    assert rejected["persisted"] is True

    with pg_connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM editorial_news.observations WHERE instance_id=%s",
                       (first_profile["instance_id"],))
        assert cursor.fetchone()[0] == 2
        cursor.execute("SELECT count(*) FROM editorial_news.observations WHERE instance_id=%s",
                       (copy_profile["instance_id"],))
        assert cursor.fetchone()[0] == 1

    psycopg = pytest.importorskip("psycopg")
    for statement, params in (
        ("UPDATE editorial_news.observations SET decision='changed' WHERE instance_id=%s",
         (first_profile["instance_id"],)),
        ("DELETE FROM editorial_news.events WHERE instance_id=%s",
         (first_profile["instance_id"],)),
    ):
        with pytest.raises(psycopg.Error, match="NEWS_HISTORY_IMMUTABLE"):
            with pg_connection.transaction():
                with pg_connection.cursor() as cursor:
                    cursor.execute(statement, params)
