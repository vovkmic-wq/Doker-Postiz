"""Append-only NEWS persistence tests; PostgreSQL cases use a rollback fixture."""

import hashlib
import json
import os
from pathlib import Path
from contextlib import nullcontext
import time

import pytest

from news_store import (DDL, SCHEMA_META_DDL, SCHEMA_V4_DDL_SHA256, SCHEMA_V5_DDL_SHA256,
                        SCHEMA_V6_DDL_SHA256,
                        SCHEMA_VERSION, NewsStoreError,
                        commit_source_page, commit_source_poll_batch, commit_source_poll_outcome,
                        ddl_sha256, initialize, migrate_v4_to_v5, migrate_v5_to_v6, migrate_v6_to_v7,
                        record_candidate)
from source_observation import build_source_observation, capture_and_commit
from source_polling import record_poll_outcome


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


class MigrationCursor:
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
        elif statement.startswith("UPDATE editorial_news.schema_meta"):
            if self.connection.meta == (self.connection.meta[0], params[2]):
                self.connection.meta = (params[0], params[1])
                self.result = (params[0],)
            else:
                self.result = None

    def fetchone(self):
        return self.result


class MigrationConnection:
    def __init__(self, meta):
        self.meta = meta
        self.statements = []

    def transaction(self):
        return nullcontext()

    def cursor(self):
        return MigrationCursor(self)


class FailureReceiptCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, statement, params=None):
        self.connection.statements.append(statement)
        if statement.startswith("SELECT revision FROM editorial_news.source_poll_state"):
            self.result = (0,)
        elif statement.startswith("INSERT INTO editorial_news.source_poll_events"):
            self.result = ("poll-failure-1",)
        elif statement.startswith("INSERT INTO editorial_news.source_poll_state"):
            self.result = (1,)

    def fetchone(self):
        return self.result


class FailureReceiptConnection:
    def __init__(self):
        self.statements = []

    def transaction(self):
        return nullcontext()

    def cursor(self):
        return FailureReceiptCursor(self)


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


def test_v4_to_v7_migrations_are_exact_and_keep_historical_use_unknown():
    connection = MigrationConnection((4, SCHEMA_V4_DDL_SHA256))
    migrate_v4_to_v5(connection)
    assert connection.meta == (5, SCHEMA_V5_DDL_SHA256)
    assert any("ADD COLUMN gate_requested_use text" in statement
               for statement in connection.statements)
    assert not any("UPDATE editorial_news.observations" in statement
                   for statement in connection.statements)
    migrate_v5_to_v6(connection)
    assert connection.meta == (6, SCHEMA_V6_DDL_SHA256)
    migrate_v6_to_v7(connection)
    assert connection.meta == (SCHEMA_VERSION, ddl_sha256())
    assert any("CREATE TABLE IF NOT EXISTS editorial_news.prepare_claims" in statement
               for statement in connection.statements)
    assert any("DROP CONSTRAINT prepare_claim_events_event_type_check" in statement
               and "'language_check'" in statement for statement in connection.statements)
    invalid = MigrationConnection((4, "0" * 64))
    with pytest.raises(NewsStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        migrate_v4_to_v5(invalid)
    assert not any("ALTER TABLE" in statement for statement in invalid.statements)


def test_parse_failure_receipt_and_poll_event_commit_without_cursor_change():
    config = profile("news-parse-failure-receipt")
    payload = b"synthetic malformed RSS"
    digest = hashlib.sha256(payload).hexdigest()
    observation = build_source_observation(
        instance_id=config["instance_id"], source_id="source-a", cursor=None,
        url=config["sources"][0]["url"], fetched_at="2026-11-26T12:00:00Z",
        raw_sha256=digest, parser_version="max-postiz-agent-0.15.28.collect_web-v1",
        rights=config["sources"][0]["rights"], completeness="unknown",
    )
    second_payload = b"synthetic second malformed RSS page"
    second_digest = hashlib.sha256(second_payload).hexdigest()
    second_observation = build_source_observation(
        instance_id=config["instance_id"], source_id="source-a", cursor=None,
        url="https://feed.example.test/rss?cursor=next", fetched_at="2026-11-26T12:00:01Z",
        raw_sha256=second_digest, parser_version="max-postiz-agent-0.15.28.collect_web-v1",
        rights=config["sources"][0]["rights"], completeness="unknown",
    )
    state = record_poll_outcome(
        {"min_interval_seconds": 300, "backoff_base_seconds": 30, "backoff_max_seconds": 3600},
        {}, outcome="failure", now=1795694400, error_code="RSS_PARSE_FAILED",
    )
    connection = FailureReceiptConnection()
    result = commit_source_poll_outcome(
        connection, profile=config, source_id="source-a", poll_id="poll-failure-1",
        state=state, expected_revision=0,
        raw_pages=[
            {"observation": observation,
             "receipt": {"asset_id": "raw-failure-1", "sha256": digest,
                         "size_bytes": len(payload)}},
            {"observation": second_observation,
             "receipt": {"asset_id": "raw-failure-2", "sha256": second_digest,
                         "size_bytes": len(second_payload)}},
        ],
    )
    assert result["revision"] == 1
    assert sum(statement.startswith("INSERT INTO editorial_news.source_observations")
               for statement in connection.statements) == 2
    assert not any("source_cursors" in statement for statement in connection.statements)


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


def candidate(source_id="source-a", url="https://article.example.test/story", **updates):
    value = {"source_id": source_id, "external_id": "fixture-1", "url": url,
             "title": "Central bank statement", "text": "Officials discuss current policy.",
             "language": "en", "published_at": time.time() - 60}
    value.update(updates)
    return value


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
    replayable_candidate = candidate()
    initial = record_candidate(
        pg_connection, profile=first_profile, candidate=replayable_candidate,
    )
    assert initial["decision"] == "new_event" and initial["persisted"] is True
    assert initial["gate"]["accepted"] is True
    assert initial["eligible_for_preparation"] is False
    assert set(initial["preparation_blockers"]) == {"PROFILE_NOT_ACTIVE", "SOURCE_NOT_ENABLED"}

    replay = record_candidate(
        pg_connection, profile=first_profile, candidate=replayable_candidate,
    )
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


def test_postgres_a07_three_sources_update_and_expired_candidate_remain_auditable(pg_connection):
    config = profile("news-a07-three-sources")
    base_source = config["sources"][0]
    config["sources"] = [
        base_source,
        {**base_source, "source_id": "source-b", "url": "https://feed-b.example.test/rss",
         "publisher_group": "agency-b", "publisher_group_evidence_hash": "c" * 64},
        {**base_source, "source_id": "source-c", "url": "https://feed-c.example.test/rss",
         "publisher_group": "agency-c", "publisher_group_evidence_hash": "d" * 64},
    ]
    first = record_candidate(pg_connection, profile=config, candidate=candidate())
    second_item = candidate("source-b", "https://agency-b.example.test/central-bank")
    second_item["external_id"] = "fixture-b"
    second = record_candidate(pg_connection, profile=config, candidate=second_item)
    third_item = candidate("source-c", "https://agency-c.example.test/central-bank")
    third_item["external_id"] = "fixture-c"
    third = record_candidate(pg_connection, profile=config, candidate=third_item)

    assert first["decision"] == "new_event"
    assert second["decision"] == "independent_confirmation"
    assert third["decision"] == "independent_confirmation"
    assert {first["event_id"], second["event_id"], third["event_id"]} == {first["event_id"]}
    assert third["independent_publisher_groups"] == ["agency-a", "agency-b", "agency-c"]

    changed = candidate(text="Officials published a revised central bank policy statement.")
    changed["updated_at"] = first["observation"]["published_at"] + 60
    update = record_candidate(pg_connection, profile=config, candidate=changed)
    assert update["decision"] == "possible_update"
    assert update["event_id"] == first["event_id"]
    assert first["observation"]["observation_id"] in update["related_observation_ids"]

    stale = candidate()
    stale["published_at"] = time.time() - config["freshness"]["max_publish_age_seconds"] - 1
    expired = record_candidate(pg_connection, profile=config, candidate=stale)
    assert expired["gate"]["accepted"] is False
    assert "CANDIDATE_STALE" in expired["gate"]["reason_codes"]
    assert expired["eligible_for_preparation"] is False
    assert expired["persisted"] is True

    with pg_connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(DISTINCT event_id), count(*) FROM editorial_news.observations WHERE instance_id=%s",
            (config["instance_id"],),
        )
        assert cursor.fetchone() == (1, 5)


def test_postgres_a08_exact_requested_use_is_persisted_per_news_observation(pg_connection):
    config = profile("news-a08-rights-use")
    summary = record_candidate(
        pg_connection, profile=config, candidate=candidate(requested_use="summary")
    )
    full_translation = record_candidate(
        pg_connection, profile=config,
        candidate=candidate(url="https://article.example.test/other", external_id="fixture-2",
                            requested_use="full_translation", title="Central bank report",
                            text="Officials discuss a separate current policy report."),
    )
    assert summary["gate"]["accepted"] is True
    assert summary["gate"]["requested_use"] == "summary"
    assert full_translation["gate"]["accepted"] is False
    assert full_translation["gate"]["requested_use"] == "full_translation"
    assert "SOURCE_USE_NOT_PERMITTED" in full_translation["gate"]["reason_codes"]
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "SELECT gate_requested_use, gate_accepted FROM editorial_news.observations "
            "WHERE instance_id=%s ORDER BY gate_requested_use",
            (config["instance_id"],),
        )
        rows = cursor.fetchall()
    assert rows == [("full_translation", False), ("summary", True)]


def test_postgres_source_observation_and_cursor_advance_are_atomic(pg_connection):
    config = profile("news-source-cursor")
    payload = b"synthetic source response"
    digest = hashlib.sha256(payload).hexdigest()
    envelope = build_source_observation(
        instance_id=config["instance_id"], source_id="source-a", cursor=None,
        url=config["sources"][0]["url"], fetched_at="2026-11-26T12:00:00Z",
        raw_sha256=digest, parser_version="rss-v1", rights=config["sources"][0]["rights"],
        completeness="complete",
    )

    class FixtureRawStore:
        def put(self, content, *, expected_sha256):
            assert content == payload
            return {"asset_id": "fixture-raw-1", "sha256": expected_sha256,
                    "size_bytes": len(content)}

    result = capture_and_commit(
        content=payload, raw_store=FixtureRawStore(), observation=envelope,
        next_cursor={"etag": '"next"'}, expected_cursor_revision=0,
        commit_page=lambda observation, receipt, cursor, revision: commit_source_page(
            pg_connection, profile=config, observation=observation, raw_receipt=receipt,
            next_cursor=cursor, expected_cursor_revision=revision,
        ),
    )
    assert result["cursor_revision"] == 1
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "SELECT cursor_state, cursor_revision FROM editorial_news.source_cursors "
            "WHERE instance_id=%s AND source_id=%s", (config["instance_id"], "source-a"))
        assert cursor.fetchone() == ({"etag": '"next"'}, 1)
        cursor.execute(
            "SELECT raw_sha256, raw_size_bytes FROM editorial_news.source_observations "
            "WHERE instance_id=%s AND observation_hash=%s",
            (config["instance_id"], result["observation_hash"]))
        assert cursor.fetchone() == (digest, len(payload))
    with pytest.raises(NewsStoreError, match="SOURCE_CURSOR_REVISION_CONFLICT"):
        commit_source_page(pg_connection, profile=config, observation=envelope,
                           raw_receipt={"asset_id": "fixture-raw-1", "sha256": digest,
                                        "size_bytes": len(payload)},
                           next_cursor={"etag": '"other"'}, expected_cursor_revision=0)


def test_postgres_source_poll_state_is_durable_append_only_and_revision_guarded(pg_connection):
    config = profile("news-poll-state")
    policy = {"min_interval_seconds": 60, "backoff_base_seconds": 30,
              "backoff_max_seconds": 300}
    state = record_poll_outcome(policy, {}, outcome="failure", now=1000,
                                error_code="SOURCE_HTTP_429", retry_after="120")
    stored = commit_source_poll_outcome(
        pg_connection, profile=config, source_id="source-a", poll_id="poll-1",
        state=state, expected_revision=0,
    )
    assert stored["revision"] == 1
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "SELECT state, revision FROM editorial_news.source_poll_state "
            "WHERE instance_id=%s AND source_id=%s", (config["instance_id"], "source-a"))
        assert cursor.fetchone() == (state, 1)
        cursor.execute(
            "SELECT count(*) FROM editorial_news.source_poll_events "
            "WHERE instance_id=%s AND source_id=%s", (config["instance_id"], "source-a"))
        assert cursor.fetchone()[0] == 1
    with pytest.raises(NewsStoreError, match="SOURCE_POLL_REVISION_CONFLICT"):
        commit_source_poll_outcome(
            pg_connection, profile=config, source_id="source-a", poll_id="poll-2",
            state=state, expected_revision=0,
        )
    psycopg = pytest.importorskip("psycopg")
    with pytest.raises(psycopg.Error, match="NEWS_HISTORY_IMMUTABLE"):
        with pg_connection.transaction():
            with pg_connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM editorial_news.source_poll_events "
                    "WHERE instance_id=%s AND source_id=%s AND poll_id=%s",
                    (config["instance_id"], "source-a", "poll-1"),
                )


def test_postgres_source_page_candidates_cursor_and_poll_are_one_transaction(pg_connection):
    config = profile("news-atomic-poll-batch")
    payload = b"synthetic complete RSS page"
    digest = hashlib.sha256(payload).hexdigest()
    envelope = build_source_observation(
        instance_id=config["instance_id"], source_id="source-a", cursor=None,
        url=config["sources"][0]["url"], fetched_at="2026-11-26T12:00:00Z",
        raw_sha256=digest, parser_version="rss-v1", rights=config["sources"][0]["rights"],
        completeness="complete",
    )
    receipt = {"asset_id": "raw-batch-1", "sha256": digest, "size_bytes": len(payload)}
    state = record_poll_outcome(
        {"min_interval_seconds": 300, "backoff_base_seconds": 30, "backoff_max_seconds": 3600},
        {}, outcome="success", now=1795694400,
    )
    kwargs = {
        "profile": config,
        "source_observation": envelope,
        "raw_receipt": receipt,
        "next_cursor": {"etag": '"batch-2"'},
        "expected_cursor_revision": 0,
        "poll_id": "poll-batch-1",
        "poll_state": state,
        "expected_poll_revision": 0,
    }
    with pytest.raises(NewsStoreError, match="NEWS_CANDIDATE_INVALID"):
        commit_source_poll_batch(pg_connection, **kwargs, candidates=[{"source_id": "source-a"}])
    with pg_connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM editorial_news.source_observations WHERE instance_id=%s",
                       (config["instance_id"],))
        assert cursor.fetchone()[0] == 0
        cursor.execute("SELECT count(*) FROM editorial_news.source_poll_events WHERE instance_id=%s",
                       (config["instance_id"],))
        assert cursor.fetchone()[0] == 0
        cursor.execute("SELECT count(*) FROM editorial_news.source_cursors WHERE instance_id=%s",
                       (config["instance_id"],))
        assert cursor.fetchone()[0] == 0

    result = commit_source_poll_batch(pg_connection, **kwargs, candidates=[candidate()])
    assert result["page"]["cursor_revision"] == 1
    assert result["poll"]["revision"] == 1
    assert result["candidates"][0]["persisted"] is True
