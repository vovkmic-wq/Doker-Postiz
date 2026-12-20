from datetime import datetime, timezone, timedelta

import pytest

from news_ingest_reader import validate_version
from test_news_store import pg_connection as pg_connection


def test_reader_activation_fence(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from psycopg.pq import TransactionStatus
    from news_ingest_reader import active_reader, commit_version
    from news_store import NewsStoreError
    from test_news_store import profile
    from test_news_inbox import source
    from test_profile_activation import request

    cfg = profile("news-reader")
    channel = {**cfg["sources"][0], **source("telegram")}
    channel["inbox_reader"] = dict(contract="news-ingest-v1", automatic_read=True,
                                    storage=True, evidence_hash="b"*64)
    channel["article_url_policy"] = dict(origin="https://t.me", path_prefixes=["/district/"])
    cfg["sources"].append(channel)
    sid = channel["source_id"]
    plan = request(cfg, source_ids=[sid])
    activation = dict(plan, source_ids=[sid], activation_revision=2)
    record = dict(config=cfg, revision=plan["profile_revision"])
    assert active_reader(record, activation, sid) == channel
    with pytest.raises(ValueError, match="NEWS_INBOX_NOT_ACTIVATED"):
        active_reader(record, activation, "source-a")
    with pytest.raises(NewsStoreError, match="POLL_ACTIVATION_INACTIVE"):
        active_reader(record, dict(activation, state="paused"), sid)
    with pytest.raises(NewsStoreError, match="POLL_ACTIVATION_HASH_MISMATCH"):
        active_reader(record, dict(activation, plan_sha256="0"*64), sid)
    monkeypatch.setattr("news_ingest_reader.verified_event", lambda *_: object())
    conn = SimpleNamespace(info=SimpleNamespace(transaction_status=TransactionStatus.IDLE))
    admission = dict(allowed=True, state="allowed", reason_code="STORAGE_ADMISSION_ALLOWED",
                     policy_id="fixture", policy_revision=1, policy_sha256="b"*64,
                     snapshot_sha256="c"*64, operation="new_collection", profile="news",
                     instance_id=cfg["instance_id"])
    with pytest.raises(ValueError, match="NEWS_INBOX_PROFILE_CHANGED"):
        commit_version(conn, version=dict(source_id=sid), profile_record=record,
                       activation=activation, activation_fence=lambda: nullcontext(
                           dict(activation, activation_revision=3)), admission=admission,
                       raw_store=None, expected_cursor_revision=0, expected_poll_revision=0)


def test_large_reader_poll(pg_connection):
    from news_ingest_reader import READ_VERSIONS, read_versions
    pg_connection.execute("""
        CREATE SCHEMA news_ingest;
        CREATE TABLE news_ingest.sources AS SELECT 'daily'::text id, true enabled,
            'telegram'::text platform,'telegram_user'::text connector,'https://t.me/daily'::text url;
        CREATE TABLE news_ingest.messages AS SELECT 'daily'::text source_id,'telegram'::text platform,
            '-42'::text channel_id, i::text external_id,'News'::text body,'https://t.me/daily/'||i AS url,
            now() published_at, NULL::timestamptz edited_at, repeat('a',64) content_hash, now() updated_at
            FROM generate_series(1,201) i;
        CREATE TABLE news_ingest.fetch_runs AS SELECT 'daily'::text source_id, 8 id,
            now() started_at, now() finished_at, 'success'::text outcome,201 inserted,0 updated;
        CREATE TABLE news_ingest.message_revisions AS SELECT source_id,external_id,content_hash,
            updated_at observed_at,jsonb_build_object('id',external_id,'message',
              CASE WHEN external_id='100' THEN 'different' ELSE 'News' END,
              'date',published_at,'_news_ingest',jsonb_build_object('channel_id',-42,'username','daily')) raw
            FROM news_ingest.messages;
    """)
    assert len(pg_connection.execute(READ_VERSIONS, ("daily", 8)).fetchall()) == 201
    route = dict(source_id="daily", kind="telegram", external_chat_id="-42", url="https://t.me/daily")
    for _ in range(2):
        rows = list(read_versions(pg_connection, route, 8))
        assert {v["external_id"] for v, _ in rows if v} == {str(i) for i in range(1,202)} - {"100"}
        assert [issue for _, issue in rows if issue] == [
            dict(source_id="daily", run_id=8, external_id="100", error_code="NEWS_INBOX_VERSION_MISMATCH")]
    assert not list(read_versions(pg_connection, route, 9))
    pg_connection.execute("UPDATE news_ingest.messages SET url='https://t.me/daily/200' "
                          "WHERE external_id='199'")
    rows = list(read_versions(pg_connection, route, 8))
    assert {issue["external_id"]: issue["error_code"] for _, issue in rows if issue} == {
        "100": "NEWS_INBOX_VERSION_MISMATCH", "199": "NEWS_INBOX_LINK_MISMATCH"}
    assert len([v for v, _ in rows if v]) == 199


@pytest.mark.parametrize("kind", ["telegram", "max"])
def test_reader_binds_original_and_run(kind):
    tg = kind == "telegram"
    base = ("https://t.me/" if tg else "https://max.ru/") + "daily"
    stamp = datetime(2026, 12, 20, tzinfo=timezone.utc)
    route = dict(source_id="daily", kind=kind, external_chat_id="-42", url=base)
    connector = "telegram_user" if tg else "max_user_pymax"
    link = base + ("/11" if tg else "/AAAAAAAAAAs")
    proof = (dict(channel_id=-42, username="daily") if tg else
             dict(chat_id="-42", canonical=link, connector=connector))
    data = dict(source_id="daily", platform=kind, channel_id="-42", base=base, url=link,
                raw_id="11", external_id="11", raw_chat=None, matches=1, run_id=5,
                published_at=stamp, finished_at=stamp + timedelta(seconds=1), edited_at=None,
                content_hash="a"*64, body="News", original="News", provenance=proof,
                original_time=stamp.isoformat() if tg else str(int(stamp.timestamp()*1000)),
                connector=connector)
    validate_version(data, route)
    wrong = base.replace("daily", "another") + "/11"
    with pytest.raises(ValueError, match="NEWS_INBOX_LINK_MISMATCH"):
        validate_version(dict(data, url=wrong, provenance=dict(proof, canonical=wrong)), route)
    if tg:
        with pytest.raises(ValueError, match="NEWS_INBOX_LINK_MISMATCH"):
            validate_version(dict(data, url=base + "/12"), route)
    else:
        for slug in ("AAAAAAAAAAw", "AAAAAAAAAAt", "ABCDE"):
            other = base + "/" + slug
            with pytest.raises(ValueError, match="NEWS_INBOX_LINK_MISMATCH"):
                validate_version(dict(data, url=other, provenance=dict(proof, canonical=other)), route)
    for patch in ({"matches": 2}, {"original": "News continued"}, {"raw_id": None},
                  {"finished_at": stamp - timedelta(seconds=1)}, {"run_id": False},
                  {"channel_id": "-99"}, {"provenance": {}}, {"original_time": "0"}):
        with pytest.raises(ValueError):
            validate_version({**data, **patch}, route)


@pytest.mark.parametrize("kind", ["telegram", "max"])
def test_atomic_inbox_poll(pg_connection, tmp_path, kind):
    from artifact_raw_adapter import C05RawAssetAdapter
    from artifact_store import VolumeAssetStore
    from news_ingest_reader import _journal_event
    from news_store import NewsStoreError
    from registry import canonical_config
    from test_news_inbox import event, source
    from test_news_store import profile

    cfg = profile("news-reader")
    route = cfg["sources"][0]
    route.update(source(kind))
    store = C05RawAssetAdapter(VolumeAssetStore(tmp_path / "assets"), principal={
        "subject": "fixture", "write_scopes": ["source"], "read_scopes": ["source"]})
    admission = dict(allowed=True, state="allowed", reason_code="STORAGE_ADMISSION_ALLOWED",
                     policy_id="fixture", policy_revision=1, policy_sha256="b"*64,
                     snapshot_sha256="c"*64, operation="new_collection", profile="news",
                     instance_id=cfg["instance_id"])
    args = dict(row=event(kind), source=route, finished_at=datetime(2026,12,24,tzinfo=timezone.utc),
                run_id=76, profile=cfg, activation_revision=3, profile_revision=canonical_config(cfg)[1],
                admission=admission, raw_store=store, expected_cursor_revision=0, expected_poll_revision=1)
    with pytest.raises(NewsStoreError, match="SOURCE_POLL_REVISION_CONFLICT"):
        _journal_event(pg_connection, **args)
    for table in ("source_cursors", "source_observations", "observations", "source_poll_events"):
        assert pg_connection.execute(
            f"SELECT count(*) FROM editorial_news.{table} WHERE instance_id='news-reader'"
        ).fetchone() == (0,)
    args["expected_poll_revision"] = 0
    page, result, poll = _journal_event(pg_connection, **args)
    assert poll["poll_id"] == "inbox:76:" + page["observation_hash"]
    assert result["persisted"]
    args.update(expected_cursor_revision=1, expected_poll_revision=1)
    replay = _journal_event(pg_connection, **args)[2]
    assert replay["replayed"] and replay["state_hash"] == poll["state_hash"]
    assert pg_connection.execute(
        "SELECT count(*) FROM editorial_news.observations o "
        "JOIN editorial_news.source_poll_events p USING(instance_id, source_id) "
        "JOIN editorial_news.source_observations s USING(instance_id, source_id) "
        "WHERE o.instance_id='news-reader' AND p.created_at=o.received_at "
        "AND s.created_at=o.received_at AND p.poll_id='inbox:76:'||s.observation_hash"
    ).fetchone() == (1,)
