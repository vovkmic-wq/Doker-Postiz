from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from psycopg.pq import TransactionStatus
import news_prepare_claims
import news_prepare_runner as runner
import news_preview
import news_store
import registry

ROOT = Path(__file__).parent
BLOCKED = "lenobl-47news"
ALLOWED = "city-news"
REC = {"revision": 7, "config": {
    "instance_id": "unit-news", "profile": "news", "freshness": {"max_publish_age_seconds": 7200},
    "pipeline": {"translation": "none", "independent_review": "required"}, "topics": {"languages": ["ru"]},
    "sources": [
        {"source_id": ident, "rights": {"status": "verified", "allowed_uses": ["summary"]}}
        for ident in (BLOCKED, ALLOWED)
    ],
}}


def forbidden(*args, **kwargs):
    pytest.fail("operation must be unreachable")


@pytest.fixture
def prepared(monkeypatch):
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    monkeypatch.setenv("EDITORIAL_NEWS_PREPARE_EXCLUDED_SOURCE_IDS", BLOCKED)
    monkeypatch.delenv("EDITORIAL_NEWS_RECHECK_TITLE_ID", raising=False)
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: REC)
    monkeypatch.setattr(registry, "get_source_polling_activation", lambda *_: {
        "state": "polling", "profile_revision": 7, "source_ids": [BLOCKED, ALLOWED],
    })
    for name in ("read_claim", "recover_active_claim", "begin_claim"):
        monkeypatch.setattr(news_prepare_claims, name, forbidden)
    monkeypatch.setattr(runner, "_profile_source_binding", forbidden)
    monkeypatch.setattr(news_preview, "preview_news_item", forbidden)
    return SimpleNamespace(autocommit=True, info=SimpleNamespace(transaction_status=TransactionStatus.IDLE))


@pytest.mark.parametrize("value", [" lenobl-47news", "lenobl-", "lenobl-47news,lenobl-47news", "lenobl-.*"])
def test_invalid_config_blocks_before_digest(prepared, monkeypatch, value):
    monkeypatch.setenv("EDITORIAL_NEWS_PREPARE_EXCLUDED_SOURCE_IDS", value)
    monkeypatch.setattr(news_store, "read_event_digest", forbidden)
    result = runner.prepare_one(object(), object(), prepared, instance_id="unit-news")
    assert result["error_code"] == "NEWS_PREPARE_EXCLUDED_SOURCE_IDS_INVALID"


def test_empty_compose_default_means_no_exclusions(prepared, monkeypatch):
    monkeypatch.setenv("EDITORIAL_NEWS_PREPARE_EXCLUDED_SOURCE_IDS", "")

    def digest(*_, excluded_source_ids, prepare_title_rechecks):
        assert not excluded_source_ids
        assert prepare_title_rechecks is True
        return {"events": []}

    monkeypatch.setattr(news_store, "read_event_digest", digest)
    assert runner.prepare_one(object(), object(), prepared, instance_id="unit-news")["state"] == "no_candidate"


@pytest.mark.parametrize("specific", [False, True])
def test_digest_and_direct_skip_denied_before_claim(prepared, monkeypatch, specific):
    def digest(*_, excluded_source_ids, prepare_title_rechecks):
        assert excluded_source_ids == {BLOCKED}
        assert prepare_title_rechecks is not specific
        return {"events": [{"observation_id": "denied", "source_id": BLOCKED}]}
    monkeypatch.setattr(news_store, "read_event_digest", digest)
    result = runner.prepare_one(object(), object(), prepared, instance_id="unit-news",
                                observation_id="denied" if specific else None)
    assert result["state"] == "no_candidate"


def test_recheck_exclusion_is_sql_and_before_claim(prepared, monkeypatch):
    monkeypatch.setenv("EDITORIAL_NEWS_RECHECK_TITLE_ID", "a" * 64)
    monkeypatch.setattr(news_store, "read_event_digest", lambda *_, **kw: {"events": []})
    def execute(query, params):
        assert "source_id<>ALL(%s::text[])" in query and params[2] == [BLOCKED]
    # Simulate inconsistent cursor output too, proving the defensive exact check.
    prepared.cursor = lambda: nullcontext(SimpleNamespace(execute=execute, fetchone=lambda: (BLOCKED,)))
    assert runner.prepare_one(object(), object(), prepared, instance_id="unit-news")["state"] == "no_candidate"


def test_mismatched_preview_proof_is_rejected(prepared, monkeypatch):
    monkeypatch.setattr(news_store, "read_event_digest", lambda *_, **kw: {
        "events": [{"observation_id": "allowed", "source_id": ALLOWED}],
    })
    monkeypatch.setattr(news_prepare_claims, "read_claim", lambda *_, **kw: None)
    def preview(*_, expected_source_id):
        assert expected_source_id == ALLOWED
        return None, {"source_id": BLOCKED}
    monkeypatch.setattr(news_preview, "preview_news_item", preview)
    with pytest.raises(news_store.NewsStoreError, match="NEWS_PREPARE_SOURCE_PROOF_MISMATCH"):
        runner.prepare_one(object(), object(), prepared, instance_id="unit-news")


def test_digest_filters_before_distinct_limit():
    def execute(query, params=()):
        if params:
            assert params[1] == [ALLOWED]
            assert query.index("source_id=ANY") < query.index("ORDER BY event_id") < query.index("LIMIT 20")
    cursor = SimpleNamespace(execute=execute, fetchall=lambda: [])
    db = SimpleNamespace(transaction=nullcontext, cursor=lambda: nullcontext(cursor))
    assert news_store.read_event_digest(db, REC, excluded_source_ids=frozenset({BLOCKED}))["events"] == []


def test_preview_binds_source_before_processing():
    def execute(query, params):
        assert "source_id=%s" in query
        assert params == ("unit-news", "allowed", False, ALLOWED, ALLOWED)
    db = SimpleNamespace(cursor=lambda: nullcontext(SimpleNamespace(execute=execute, fetchone=lambda: None)))
    with pytest.raises(news_store.NewsStoreError, match="NEWS_PREVIEW_OBSERVATION_UNAVAILABLE"):
        news_preview.preview_news_item(db, REC, 7, "allowed", expected_source_id=ALLOWED)


def test_postgres_exclusion_precedes_distinct_and_limit():
    import os
    from uuid import uuid4

    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict

    dsn = os.getenv("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("explicit disposable PostgreSQL test DB required")
    settings = conninfo_to_dict(dsn)
    database = settings.get("dbname", "")
    if not (database.startswith("test_") or database.endswith("_tests")):
        pytest.fail("explicit disposable PostgreSQL test DB required")

    schema = "test_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as db:
        with db.cursor() as pg:
            pg.execute(f"CREATE SCHEMA {schema}")
        try:
            with db.cursor() as pg:
                pg.execute(f"""CREATE TABLE {schema}.observations (
                    instance_id text, event_id text, observation_id text, source_id text,
                    canonical_url text, title text, published_at double precision, updated_at double precision,
                    received_at timestamptz, decision text, gate_accepted boolean, gate_requested_use text
                )""")
                pg.execute(f"""CREATE TABLE {schema}.source_poll_events (
                    instance_id text, source_id text, created_at timestamptz, error_code text
                )""")
                pg.execute(sql.SQL("""INSERT INTO {}.observations
                    SELECT 'unit-news','event-'||n, '47news-'||n,%s,'https://example.invalid','fixture',
                           extract(epoch FROM now())-n, NULL, now(), 'new_event', true, 'summary'
                    FROM generate_series(1,21) AS n""").format(sql.Identifier(schema)), (BLOCKED,))
                pg.execute(sql.SQL("""INSERT INTO {}.observations
                    VALUES ('unit-news','event-1','permitted-peer',%s,'https://example.invalid','fixture',
                          extract(epoch FROM now())-30,NULL,now(),'new_event',true,'summary'),
                           ('unit-news','second-event','permitted-older',%s,'https://example.invalid','fixture',
                           extract(epoch FROM now())-31,NULL,now(),'new_event',true,'summary')""")
                    .format(sql.Identifier(schema)), (ALLOWED, ALLOWED))

            from contextlib import contextmanager

            @contextmanager
            def cursor():
                with db.cursor() as pg:
                    def execute(query, params=()):
                        pg.execute(query.replace("editorial_news.", schema + "."), params)
                    yield SimpleNamespace(execute=execute, fetchall=pg.fetchall)

            isolated = SimpleNamespace(transaction=db.transaction, cursor=cursor)
            baseline = news_store.read_event_digest(isolated, REC)["events"]
            assert len(baseline) == 20 and {row["source_id"] for row in baseline} == {BLOCKED}
            filtered = news_store.read_event_digest(isolated, REC, excluded_source_ids=frozenset({BLOCKED}))["events"]
            assert [row["observation_id"] for row in filtered] == ["permitted-peer", "permitted-older"]
        finally:
            db.execute(f"DROP SCHEMA {schema} CASCADE")
