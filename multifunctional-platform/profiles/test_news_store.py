"""Append-only NEWS persistence tests; PostgreSQL cases use a rollback fixture."""

import hashlib
import json
import os
from pathlib import Path
from contextlib import nullcontext
import time

import pytest

from news_store import (DDL, DDL_V9, PREPARE_CLAIMS_DDL, PREPARE_CLAIMS_DDL_V8,
                        SCHEMA_META_DDL, SCHEMA_V4_DDL_SHA256, SCHEMA_V5_DDL_SHA256,
                        SCHEMA_V6_DDL_SHA256,
                        SCHEMA_V7_DDL_SHA256,
                        SCHEMA_V8_DDL_SHA256,
                        SCHEMA_V9_DDL_SHA256,
                        SCHEMA_VERSION, NewsStoreError,
                        commit_source_page, commit_source_poll_batch, commit_source_poll_outcome,
                        ddl_sha256, initialize, migrate_v4_to_v5, migrate_v5_to_v6, migrate_v6_to_v7,
                        migrate_v7_to_v8, migrate_v8_to_v9, migrate_v9_to_v10,
                        record_candidate)
from source_observation import build_source_observation, capture_and_commit
from source_polling import record_poll_outcome


ROOT = Path(__file__).parent
TEST_ACTIVATION_REVISION = 17
TEST_PROFILE_REVISION = "sha256:" + "c" * 64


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


class V8MigrationCursor(MigrationCursor):
    def __init__(self, connection):
        super().__init__(connection)
        self.result_rows = []

    def execute(self, statement, params=None):
        super().execute(statement, params)
        if statement.startswith("SELECT column_name, data_type, is_nullable"):
            self.result_rows = [("activation_revision", "bigint", "YES"),
                                ("profile_revision", "text", "YES")]

    def fetchall(self):
        return self.result_rows


class V8MigrationConnection(MigrationConnection):
    def cursor(self):
        return V8MigrationCursor(self)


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
        if statement.startswith("INSERT INTO editorial_news.source_poll_events"):
            self.connection.event_params = params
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
        self.event_params = None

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
    assert connection.meta == (7, SCHEMA_V7_DDL_SHA256)
    assert any("CREATE TABLE IF NOT EXISTS editorial_news.prepare_claims" in statement
               for statement in connection.statements)
    assert any("DROP CONSTRAINT prepare_claim_events_event_type_check" in statement
               and "'language_check'" in statement for statement in connection.statements)
    migrate_v7_to_v8(connection)
    assert connection.meta == (8, SCHEMA_V8_DDL_SHA256)
    invalid = MigrationConnection((4, "0" * 64))
    with pytest.raises(NewsStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        migrate_v4_to_v5(invalid)
    assert not any("ALTER TABLE" in statement for statement in invalid.statements)


def test_v7_to_v8_migration_is_exact_repeat_safe_and_rejects_unknown_schema():
    assert hashlib.sha256((SCHEMA_META_DDL + "\n" + DDL_V9).encode()).hexdigest() == SCHEMA_V9_DDL_SHA256
    v8_ddl = DDL_V9.replace(PREPARE_CLAIMS_DDL, PREPARE_CLAIMS_DDL_V8)
    assert hashlib.sha256((SCHEMA_META_DDL + "\n" + v8_ddl).encode()).hexdigest() == SCHEMA_V8_DDL_SHA256
    connection = V8MigrationConnection((7, SCHEMA_V7_DDL_SHA256))
    migrate_v7_to_v8(connection)
    assert connection.meta == (8, SCHEMA_V8_DDL_SHA256)
    alters = [statement for statement in connection.statements
              if statement.startswith("ALTER TABLE editorial_news.source_poll_events")]
    assert alters == [
        "ALTER TABLE editorial_news.source_poll_events "
        "ADD COLUMN activation_revision bigint "
        "CHECK (activation_revision IS NULL OR activation_revision >= 1), "
        "ADD COLUMN profile_revision text "
        "CHECK (profile_revision IS NULL OR profile_revision ~ '^sha256:[a-f0-9]{64}$')"
    ]
    assert "activation_revision" in DDL and "profile_revision" in DDL

    # A retry after an acknowledged migration verifies the live columns and
    # does not apply the ALTER a second time.
    migrate_v7_to_v8(connection)
    assert connection.meta == (8, SCHEMA_V8_DDL_SHA256)
    assert len([s for s in connection.statements if s.startswith("ALTER TABLE")]) == 1

    for unknown in ((6, SCHEMA_V6_DDL_SHA256), (8, "0" * 64), (9, "f" * 64)):
        rejected = V8MigrationConnection(unknown)
        with pytest.raises(NewsStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
            migrate_v7_to_v8(rejected)
        assert not any(s.startswith("ALTER TABLE") for s in rejected.statements)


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
        activation_revision=TEST_ACTIVATION_REVISION,
        profile_revision=TEST_PROFILE_REVISION,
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


@pytest.mark.parametrize("outcome", ["success", "not_modified", "failure"])
def test_poll_outcome_event_persists_required_activation_and_profile_revisions(outcome):
    slug = outcome.replace("_", "-")
    config = profile(f"news-poll-revisions-{slug}")
    policy = {"min_interval_seconds": 300, "backoff_base_seconds": 30,
              "backoff_max_seconds": 3600}
    state = record_poll_outcome(
        policy, {}, outcome=outcome, now=1795694400,
        error_code="SOURCE_HTTP_503" if outcome == "failure" else None,
    )
    connection = FailureReceiptConnection()
    result = commit_source_poll_outcome(
        connection, profile=config, source_id="source-a", poll_id=f"poll-{slug}",
        state=state, expected_revision=0,
        activation_revision=TEST_ACTIVATION_REVISION,
        profile_revision=TEST_PROFILE_REVISION,
    )
    insert = next(s for s in connection.statements
                  if s.startswith("INSERT INTO editorial_news.source_poll_events"))
    assert "activation_revision, " in insert and "profile_revision, " in insert
    # VALUES order: instance, source, poll, state revision, activation revision,
    # profile revision, outcome, outcome time, next poll, error, hash, state.
    assert connection.event_params[4:7] == (
        TEST_ACTIVATION_REVISION, TEST_PROFILE_REVISION, outcome)
    assert result["revision"] == 1


@pytest.mark.parametrize("activation_revision,profile_revision", [
    (0, TEST_PROFILE_REVISION), (True, TEST_PROFILE_REVISION),
    (1, "sha256:" + "Z" * 64), (1, None),
])
def test_poll_outcome_rejects_invalid_revision_bindings_before_database_write(
        activation_revision, profile_revision):
    config = profile("news-poll-invalid-revisions")
    state = record_poll_outcome(
        {"min_interval_seconds": 300, "backoff_base_seconds": 30,
         "backoff_max_seconds": 3600}, {}, outcome="success", now=1795694400)
    connection = FailureReceiptConnection()
    with pytest.raises(NewsStoreError, match="SOURCE_POLL_STATE_INVALID"):
        commit_source_poll_outcome(
            connection, profile=config, source_id="source-a", poll_id="poll-invalid-revision",
            state=state, expected_revision=0,
            activation_revision=activation_revision, profile_revision=profile_revision,
        )
    assert connection.statements == []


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


def test_postgres_news_ready_before_newer_title_recheck(pg_connection):
    from news_store import read_event_digest

    config = profile("news-priority-fixture")
    config["topics"].update(include=["транспорт", "свалка"], languages=["ru"])
    config["pipeline"] = {"translation": "none", "independent_review": "required"}
    config["sources"][0]["collector"]["language_hint"] = "ru"
    record = {"config": config, "revision": 7}
    now = time.time()
    for i, (title, body) in enumerate((
        ("В Петербурге открыли новый маршрут", "В Петербурге общественный транспорт вышел на новый маршрут для жителей города."),
        ("Свалка рядом с дачным посёлком", "Внезапная свалка строительного мусора появилась в Ломоносовском районе Ленобласти."),
    )):
        item = candidate(url=f"https://article.example.test/story-{i}", external_id=f"story-{i}",
                         title=title, text=body, language="ru", requested_use="summary", published_at=now - 90 + i)
        if i:
            item.update(language="und", language_gate_reason="NEWS_RU_TITLE_LANGUAGE_UNCERTAIN")
        result = record_candidate(pg_connection, profile=config, candidate=item)
        assert result["persisted"]
        if i:
            assert result["gate"]["reason_codes"] == ["LANGUAGE_NOT_ALLOWED_OR_UNKNOWN", "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN"]
    events = read_event_digest(pg_connection, record, prepare_title_rechecks=True)["events"]
    assert [row["recheck_title"] for row in events] == [False, True]
    assert events[0]["event_time"] < events[1]["event_time"]
    assert [row["url"] for row in read_event_digest(pg_connection, record)["events"]] == [events[0]["url"]]


def test_postgres_long_russian_original_replay(pg_connection):
    config = profile("news-long-fixture")
    config["topics"].update(include=["транспорт"], languages=["ru"])
    config["pipeline"] = {"translation": "none", "independent_review": "required"}
    config["sources"][0]["collector"]["language_hint"] = "ru"
    text = "В Петербурге открыли новый маршрут транспорта. " * 500
    item = candidate(title="Транспорт Петербурга", text=text, language="ru")
    initial = record_candidate(pg_connection, profile=config, candidate=item)
    assert initial["persisted"] and initial["observation"]["text"] == text
    assert "SOURCE_TEXT_PREPARATION_LIMIT" in initial["gate"]["reason_codes"]
    replay = record_candidate(pg_connection, profile=config, candidate=item)
    assert replay["decision"] == "duplicate" and not replay["persisted"]


@pytest.mark.parametrize("reverse", [False, True])
def test_postgres_possible_incident_not_second_event(pg_connection, reverse):
    from copy import deepcopy
    from news_store import _record_validated_candidate

    p = profile("news-incident-fixture")
    p["topics"]["include"] = ["районе"]
    p["sources"][0]["enabled"] = True
    channel = deepcopy(p["sources"][0])
    channel.update(source_id="source-b", kind="max", url="https://max.ru/example")
    p["sources"].append(channel)
    items = [
        candidate(title="В Курортном районе Петербурга мужчина пострадал при пожаре",
                  text="Возгорание возникло в подвальном помещении.", language="ru"),
        candidate(source_id="source-b", url="https://max.ru/example/1",
                  title="Во время пожара в Курортном районе пострадал человек",
                  text="В подвале дома на улице Тестовой произошёл пожар. Пострадал мужчина.",
                  language="ru"),
    ]
    if reverse:
        items.reverse()
    for attempt in range(2):
        for i, item in enumerate(items):
            result = _record_validated_candidate(pg_connection, profile=p, candidate=item)
            if attempt:
                assert not result["persisted"]
            elif i:
                assert "EVENT_REQUIRES_REVIEW" in result["preparation_blockers"]
                assert not result["eligible_for_preparation"]
            else:
                assert result["gate"]["accepted"]
                assert result["preparation_blockers"] == ["PROFILE_NOT_ACTIVE"]
        rows = pg_connection.execute(
            "SELECT decision, event_id, canonical_url FROM editorial_news.observations WHERE instance_id=%s",
            (p["instance_id"],),
        ).fetchall()
        assert len(rows) == 2 and {r[2] for r in rows} == {item["url"] for item in items}
        assert {r[0] for r in rows} == {"new_event", "ambiguous_cluster_review"}
        assert sum(r[1] is not None for r in rows) == 1


def test_postgres_public_channels_and_rss_one_event(pg_connection):
    from copy import deepcopy
    from datetime import UTC, datetime
    from news_public_channel import public_channel_candidates

    p = profile("news-channel-fixture")
    stamp = datetime.now(UTC).replace(microsecond=0).isoformat()
    body = "Central bank statement on interest rates and local transport"
    batch = [candidate(title=body, text=body)]
    for platform, origin in (("telegram", "https://t.me"), ("max", "https://max.ru")):
        src = deepcopy(p["sources"][0])
        tg = platform == "telegram"
        src.update(source_id=platform, kind="html", url=origin + ("/s/daily" if tg else "/daily"),
                   article_url_policy={"origin": origin, "path_prefixes": ["/daily/"]})
        src["collector"]["extraction_profile"] = platform + "_public_v1"
        p["sources"].append(src)
        url = origin + ("/daily/41" if tg else "/daily/ABC123")
        date = f'<time datetime="{stamp}"></time>'
        page = (f'<div class="tgme_widget_message" data-post="daily/41">'
                f'<a class="tgme_widget_message_date" href="{url}">{date}</a>'
                f'<p class="tgme_widget_message_text">{body}</p></div>' if tg else
                f'<div class="channel-posts__item"><a class="channel-post" href="{url}">'
                f'{date}<p class="channel-post__content">Central bank...</p></a></div>')
        detail = (f'<link rel="canonical" href="{url}"><time class="date" datetime="{stamp}"></time>'
                  f'<p class="paragraph">{body}</p>')
        rows, errors = public_channel_candidates(src, page.encode(), details={url: detail.encode()})
        assert not errors and len(rows) == 1
        batch.extend(rows)
    for attempt in range(2):
        for item in batch:
            result = record_candidate(pg_connection, profile=p, candidate=item)
            assert not result["eligible_for_preparation"]
            if attempt:
                assert result["decision"] == "duplicate" and not result["persisted"]
        rows = pg_connection.execute(
            "SELECT source_id, canonical_url, event_id FROM editorial_news.observations WHERE instance_id=%s",
            (p["instance_id"],),
        ).fetchall()
        assert len(rows) == 3 and len({row[2] for row in rows}) == 1
        assert {(r[0], r[1]) for r in rows} == {(c["source_id"], c["url"]) for c in batch}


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
                    "size_bytes": len(content), "revision": 3, "receipt_id": "fixture-receipt"}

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
            "SELECT raw_sha256, raw_size_bytes, raw_asset_revision, raw_receipt_id "
            "FROM editorial_news.source_observations "
            "WHERE instance_id=%s AND observation_hash=%s",
            (config["instance_id"], result["observation_hash"]))
        assert cursor.fetchone() == (digest, len(payload), 3, "fixture-receipt")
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
        activation_revision=TEST_ACTIVATION_REVISION,
        profile_revision=TEST_PROFILE_REVISION,
    )
    assert stored["revision"] == 1
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "SELECT state, revision FROM editorial_news.source_poll_state "
            "WHERE instance_id=%s AND source_id=%s", (config["instance_id"], "source-a"))
        assert cursor.fetchone() == (state, 1)
        cursor.execute(
            "SELECT activation_revision,profile_revision FROM editorial_news.source_poll_events "
            "WHERE instance_id=%s AND source_id=%s", (config["instance_id"], "source-a"))
        assert cursor.fetchone() == (TEST_ACTIVATION_REVISION, TEST_PROFILE_REVISION)
    with pytest.raises(NewsStoreError, match="SOURCE_POLL_REVISION_CONFLICT"):
        commit_source_poll_outcome(
            pg_connection, profile=config, source_id="source-a", poll_id="poll-2",
            state=state, expected_revision=0,
            activation_revision=TEST_ACTIVATION_REVISION,
            profile_revision=TEST_PROFILE_REVISION,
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


def test_postgres_v7_to_v8_migration_preserves_legacy_nulls_and_binds_new_events(pg_connection):
    config = profile("news-v7-migration")
    policy = {"min_interval_seconds": 60, "backoff_base_seconds": 30,
              "backoff_max_seconds": 300}
    legacy_state = record_poll_outcome(policy, {}, outcome="success", now=1000)
    state_json = json.dumps(legacy_state, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":"))
    state_hash = hashlib.sha256(state_json.encode("utf-8")).hexdigest()
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "ALTER TABLE editorial_news.source_poll_events "
            "DROP COLUMN activation_revision, DROP COLUMN profile_revision"
        )
        cursor.execute(
            "INSERT INTO editorial_news.source_poll_events "
            "(instance_id,source_id,poll_id,state_revision,outcome,outcome_at,next_poll_at,"
            "error_code,state_hash,state) VALUES (%s,%s,%s,1,'success',%s,%s,NULL,%s,%s::jsonb)",
            (config["instance_id"], "source-a", "legacy-v7-poll", legacy_state["last_attempt_at"],
             legacy_state["next_poll_at"], state_hash, state_json),
        )
        cursor.execute(
            "INSERT INTO editorial_news.source_poll_state(instance_id,source_id,state,revision) "
            "VALUES (%s,%s,%s::jsonb,1)",
            (config["instance_id"], "source-a", state_json),
        )
        cursor.execute(
            "UPDATE editorial_news.schema_meta SET version=7,ddl_sha256=%s WHERE singleton=true",
            (SCHEMA_V7_DDL_SHA256,),
        )

    migrate_v7_to_v8(pg_connection)
    migrate_v7_to_v8(pg_connection)
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "SELECT activation_revision,profile_revision FROM editorial_news.source_poll_events "
            "WHERE instance_id=%s AND poll_id='legacy-v7-poll'",
            (config["instance_id"],),
        )
        assert cursor.fetchone() == (None, None)

    next_state = record_poll_outcome(policy, legacy_state, outcome="not_modified", now=1010)
    commit_source_poll_outcome(
        pg_connection, profile=config, source_id="source-a", poll_id="v8-poll",
        state=next_state, expected_revision=1,
        activation_revision=TEST_ACTIVATION_REVISION,
        profile_revision=TEST_PROFILE_REVISION,
    )
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "SELECT activation_revision,profile_revision FROM editorial_news.source_poll_events "
            "WHERE instance_id=%s AND poll_id='v8-poll'",
            (config["instance_id"],),
        )
        assert cursor.fetchone() == (TEST_ACTIVATION_REVISION, TEST_PROFILE_REVISION)


def test_postgres_v8_to_v9_preserves_unknown_and_accepts_exact_revision_without_reclaim(pg_connection):
    import psycopg
    from news_prepare_claims import begin_claim, read_claim

    instance = "news-v9-test"
    evidence = "a" * 64
    legacy_id = "00000000-0000-0000-0000-000000000009"
    with pg_connection.cursor() as cursor:
        cursor.execute("DROP TABLE editorial_news.prepare_claim_events, editorial_news.prepare_claims")
        cursor.execute("ALTER TABLE editorial_news.source_observations "
                       "DROP COLUMN raw_asset_revision, DROP COLUMN raw_receipt_id")
        cursor.execute(PREPARE_CLAIMS_DDL_V8)
        cursor.execute(
            "INSERT INTO editorial_news.prepare_claims "
            "(instance_id,observation_id,claim_id,profile_revision,evidence_sha256,state) "
            "VALUES (%s,'legacy',%s,4,%s,'blocked_unknown')",
            (instance, legacy_id, evidence),
        )
        cursor.execute(
            "INSERT INTO editorial_news.prepare_claim_events "
            "(instance_id,observation_id,claim_id,event_type,payload) "
            "VALUES (%s,'legacy',%s,'claimed','{\"profile_revision\":4}'::jsonb)",
            (instance, legacy_id),
        )
        cursor.execute("UPDATE editorial_news.schema_meta SET version=8,ddl_sha256=%s",
                       (SCHEMA_V8_DDL_SHA256,))
    migrate_v8_to_v9(pg_connection)
    migrate_v8_to_v9(pg_connection)
    migrate_v9_to_v10(pg_connection)
    initialize(pg_connection)
    legacy = begin_claim(pg_connection, instance_id=instance, observation_id="legacy",
                         profile_revision=TEST_PROFILE_REVISION, evidence_sha256=evidence)
    assert legacy == {"created": False, "claim_id": legacy_id, "state": "blocked_unknown",
                      "profile_revision": None, "evidence_sha256": evidence}
    new = begin_claim(pg_connection, instance_id=instance, observation_id="new",
                      profile_revision=TEST_PROFILE_REVISION, evidence_sha256=evidence)
    assert new["created"] is True
    assert read_claim(pg_connection, instance_id=instance, observation_id="new")["profile_revision"] == (
        TEST_PROFILE_REVISION
    )
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "SELECT observation_id,legacy_profile_revision,profile_revision "
            "FROM editorial_news.prepare_claims ORDER BY observation_id"
        )
        assert cursor.fetchall() == [("legacy", 4, None), ("new", None, TEST_PROFILE_REVISION)]
        cursor.execute("SELECT payload->'profile_revision' FROM editorial_news.prepare_claim_events ORDER BY event_id")
        assert cursor.fetchall() == [(4,), (TEST_PROFILE_REVISION,)]
    with pytest.raises(psycopg.errors.RaiseException, match="NEWS_PREPARE_CLAIM_IDENTITY_IMMUTABLE"):
        with pg_connection.transaction():
            pg_connection.execute(
                "UPDATE editorial_news.prepare_claims SET profile_revision=%s WHERE observation_id='new'",
                ("sha256:" + "d" * 64,),
            )


def test_postgres_v9_to_v10_keeps_legacy_raw_observation_without_inventing_receipt(pg_connection):
    with pg_connection.cursor() as cursor:
        cursor.execute("ALTER TABLE editorial_news.source_observations "
                       "DROP COLUMN raw_asset_revision, DROP COLUMN raw_receipt_id")
        cursor.execute(
            "INSERT INTO editorial_news.source_observations "
            "(instance_id,observation_hash,source_id,raw_asset_id,raw_sha256,raw_size_bytes,observation) "
            "VALUES ('news-a','history','source-a','raw-a',%s,10,'{}')",
            ("a" * 64,),
        )
        cursor.execute("UPDATE editorial_news.schema_meta SET version=9,ddl_sha256=%s",
                       (SCHEMA_V9_DDL_SHA256,))
    migrate_v9_to_v10(pg_connection)
    migrate_v9_to_v10(pg_connection)
    initialize(pg_connection)
    with pg_connection.cursor() as cursor:
        cursor.execute("SELECT raw_asset_id,raw_sha256,raw_size_bytes,observation,raw_asset_revision,raw_receipt_id "
                       "FROM editorial_news.source_observations WHERE instance_id='news-a'")
        assert cursor.fetchone() == ("raw-a", "a" * 64, 10, {}, None, None)


def test_postgres_v7_to_v8_rejects_wrong_metadata_and_rolls_back_mid_migration(pg_connection):
    psycopg = pytest.importorskip("psycopg")
    # Recreate a v7 catalog inside this fixture's rollback transaction.
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "ALTER TABLE editorial_news.source_poll_events "
            "DROP COLUMN activation_revision, DROP COLUMN profile_revision"
        )
        cursor.execute(
            "UPDATE editorial_news.schema_meta SET version=7,ddl_sha256=%s WHERE singleton=true",
            ("0" * 64,),
        )

    with pytest.raises(NewsStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        migrate_v7_to_v8(pg_connection)
    with pg_connection.cursor() as cursor:
        cursor.execute("SELECT version,ddl_sha256 FROM editorial_news.schema_meta WHERE singleton=true")
        assert cursor.fetchone() == (7, "0" * 64)
        cursor.execute(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_schema='editorial_news' AND table_name='source_poll_events' "
            "AND column_name IN ('activation_revision','profile_revision')"
        )
        assert cursor.fetchone()[0] == 0

        cursor.execute(
            "UPDATE editorial_news.schema_meta SET version=9,ddl_sha256=%s WHERE singleton=true",
            (SCHEMA_V8_DDL_SHA256,),
        )
    with pytest.raises(NewsStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        migrate_v7_to_v8(pg_connection)
    with pg_connection.cursor() as cursor:
        cursor.execute("SELECT version,ddl_sha256 FROM editorial_news.schema_meta WHERE singleton=true")
        assert cursor.fetchone() == (9, SCHEMA_V8_DDL_SHA256)
        cursor.execute(
            "UPDATE editorial_news.schema_meta SET version=7,ddl_sha256=%s WHERE singleton=true",
            (SCHEMA_V7_DDL_SHA256,),
        )
        # Force failure after ALTER succeeds but while the version receipt is
        # being written. The migration savepoint must roll back both columns.
        cursor.execute(
            "ALTER TABLE editorial_news.schema_meta "
            "ADD CONSTRAINT test_news_v8_mid_migration_failure CHECK (version <> 8)"
        )

    with pytest.raises(psycopg.Error):
        migrate_v7_to_v8(pg_connection)
    with pg_connection.cursor() as cursor:
        cursor.execute("SELECT version,ddl_sha256 FROM editorial_news.schema_meta WHERE singleton=true")
        assert cursor.fetchone() == (7, SCHEMA_V7_DDL_SHA256)
        cursor.execute(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_schema='editorial_news' AND table_name='source_poll_events' "
            "AND column_name IN ('activation_revision','profile_revision')"
        )
        assert cursor.fetchone()[0] == 0


def test_postgres_poll_event_and_state_rollback_when_state_write_fails_after_event(pg_connection):
    config = profile("news-poll-commit-failure")
    policy = {"min_interval_seconds": 60, "backoff_base_seconds": 30,
              "backoff_max_seconds": 300}
    state = record_poll_outcome(policy, {}, outcome="success", now=1000)
    # This target-specific constraint fails at the second durable write, after
    # the immutable event INSERT has succeeded. The enclosing transaction must
    # remove both writes and return an ambiguous-commit receipt to the caller.
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "ALTER TABLE editorial_news.source_poll_state "
            "ADD CONSTRAINT test_news_poll_state_failure CHECK "
            "(instance_id <> 'news-poll-commit-failure')"
        )
    with pytest.raises(NewsStoreError, match="SOURCE_POLL_COMMIT_UNKNOWN"):
        commit_source_poll_outcome(
            pg_connection, profile=config, source_id="source-a", poll_id="fault-after-event",
            state=state, expected_revision=0,
            activation_revision=TEST_ACTIVATION_REVISION,
            profile_revision=TEST_PROFILE_REVISION,
        )
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM editorial_news.source_poll_events "
            "WHERE instance_id=%s AND source_id=%s AND poll_id=%s",
            (config["instance_id"], "source-a", "fault-after-event"),
        )
        assert cursor.fetchone()[0] == 0
        cursor.execute(
            "SELECT count(*) FROM editorial_news.source_poll_state "
            "WHERE instance_id=%s AND source_id=%s", (config["instance_id"], "source-a"),
        )
        assert cursor.fetchone()[0] == 0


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
    receipt = {"asset_id": "raw-batch-1", "sha256": digest, "size_bytes": len(payload),
               "revision": 2, "receipt_id": "receipt-batch"}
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
        "activation_revision": TEST_ACTIVATION_REVISION,
        "profile_revision": TEST_PROFILE_REVISION,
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
    with pg_connection.cursor() as cursor:
        cursor.execute("SELECT raw_asset_id,raw_asset_revision,raw_receipt_id "
                       "FROM editorial_news.source_observations WHERE instance_id=%s",
                       (config["instance_id"],))
        assert cursor.fetchall() == [("raw-batch-1", 2, "receipt-batch")]
        cursor.execute(
            "SELECT activation_revision,profile_revision FROM editorial_news.source_poll_events "
            "WHERE instance_id=%s AND source_id=%s AND poll_id=%s",
            (config["instance_id"], "source-a", "poll-batch-1"))
        assert cursor.fetchone() == (TEST_ACTIVATION_REVISION, TEST_PROFILE_REVISION)

@pytest.mark.parametrize("outcome", ["success", "not_modified"])
@pytest.mark.parametrize("scenario", ["missing-terms", "duplicate-terms", "missing-receipt", "malformed-page"])
def test_poll_outcome_rejects_incomplete_47news_terms_before_writing(outcome, scenario):
    from registry import canonical_config
    from source_observation import TERMS_47NEWS_FORMAT, TERMS_47NEWS_URL

    config = json.loads((ROOT / "examples" / "news.json").read_bytes())
    terms_sha = "b" * 64
    raw_sha = "c" * 64
    rights = {
        "status": "verified", "basis": "synthetic 47news terms", "evidence_hashes": [terms_sha],
        "allowed_uses": ["summary"], "license_url": TERMS_47NEWS_URL, "license_terms_sha256": terms_sha,
        "license_terms_format": TERMS_47NEWS_FORMAT,
    }
    config["sources"] = [{
        "source_id": "source-a", "kind": "rss", "url": "https://47news.ru/rss/", "enabled": False,
        "collector": {"max_items_per_run": 10, "language_hint": "ru", "full_text": False},
        "rights": rights,
    }]
    _, revision = canonical_config(config)
    terms = build_source_observation(
        instance_id=config["instance_id"], source_id="source-a", cursor=None,
        url=TERMS_47NEWS_URL, fetched_at="2026-11-29T11:58:00Z", raw_sha256=raw_sha,
        parser_version="synthetic-rss-v1", rights=rights, completeness="complete",
        license_terms={"format": TERMS_47NEWS_FORMAT, "sha256": terms_sha},
    )
    receipt = {"asset_id": "synthetic-terms", "sha256": raw_sha, "size_bytes": 320, "revision": 3,
               "receipt_id": "receipt-3"}
    page = {"observation": terms, "receipt": receipt}
    if scenario == "missing-terms":
        terms.pop("license_terms")
    elif scenario == "missing-receipt":
        del receipt["receipt_id"]
    pages = [page] * (2 if scenario == "duplicate-terms" else 1)
    if scenario == "malformed-page":
        pages = [None]
    state = {"last_outcome": outcome, "last_attempt_at": 1000, "last_success_at": 1000,
             "next_poll_at": 1060, "consecutive_failures": 0, "last_error_code": None}

    with pytest.raises(NewsStoreError, match="SOURCE_POLL_STATE_INVALID"):
        commit_source_poll_outcome(
            object(), profile=config, source_id="source-a", poll_id="synthetic",
            state=state, expected_revision=0, activation_revision=TEST_ACTIVATION_REVISION,
            profile_revision=revision, raw_pages=pages,
        )


@pytest.mark.parametrize("sqlstate", ["22021", "53100"])
def test_postgres_poll_rejects_bad_row_but_rolls_back_disk_error(pg_connection, sqlstate):
    config = profile("news-atomic-poll-batch")
    payload = b"synthetic complete RSS page"
    digest = hashlib.sha256(payload).hexdigest()
    envelope = build_source_observation(
        instance_id=config["instance_id"], source_id="source-a", cursor=None,
        url=config["sources"][0]["url"], fetched_at="2026-11-26T12:00:00Z",
        raw_sha256=digest, parser_version="rss-v1", rights=config["sources"][0]["rights"],
        completeness="complete",
    )
    receipt = {"asset_id": "raw-batch-1", "sha256": digest, "size_bytes": len(payload),
               "revision": 2, "receipt_id": "receipt-batch"}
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
        "activation_revision": TEST_ACTIVATION_REVISION,
        "profile_revision": TEST_PROFILE_REVISION,
    }
    config["topics"]["languages"] = ["ru"]
    config["pipeline"] = {"translation": "none", "independent_review": "required"}
    config["sources"][0]["collector"]["language_hint"] = "ru"
    with pg_connection.cursor() as cur:
        cur.execute("""
            CREATE FUNCTION pg_temp.simulate_failure() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF NEW.external_id = 'bad' THEN
                    RAISE EXCEPTION 'fixture' USING ERRCODE = TG_ARGV[0];
                END IF;
                RETURN NEW;
            END $$;
        """)
        from psycopg import sql

        cur.execute(sql.SQL("""
            CREATE TRIGGER synthetic_error BEFORE INSERT ON editorial_news.observations
            FOR EACH ROW EXECUTE FUNCTION pg_temp.simulate_failure({})
        """).format(sql.Literal(sqlstate)))
    items = [candidate(url="https://article.example.test/" + key, external_id=key,
                       title=key, text=key, language="ru") for key in ("first", "bad", "last")]
    if sqlstate == "53100":
        with pytest.raises(NewsStoreError, match="NEWS_BATCH_COMMIT_UNKNOWN"):
            commit_source_poll_batch(pg_connection, **kwargs, candidates=items)
    else:
        commit_source_poll_batch(pg_connection, **kwargs, candidates=items)
    with pg_connection.cursor() as cur:
        cur.execute("SELECT external_id FROM editorial_news.observations ORDER BY external_id")
        assert cur.fetchall() == ([("first",), ("last",)] if sqlstate == "22021" else [])
        cur.execute("SELECT state FROM editorial_news.source_poll_events")
        states = cur.fetchall()
        if sqlstate == "22021":
            assert states[0][0]["item_rejected"] == {"ITEM_ENCODING_INVALID": [2]}
            from news_poll_snapshot import load_source_poll_snapshot

            recovered = load_source_poll_snapshot(pg_connection, profile=config, source_id="source-a")
            assert recovered["poll_state"] == states[0][0]
        else:
            assert not states
            cur.execute("SELECT count(*) FROM editorial_news.source_cursors")
            assert cur.fetchone()[0] == 0
