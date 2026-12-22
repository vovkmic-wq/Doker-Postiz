import hashlib

import pytest

from news_inbox_capture import bind_capture, capture_bytes
from source_observation import validate_source_observation
from test_news_inbox import event, source
from test_news_store import pg_connection as pg_connection


@pytest.mark.parametrize("platform", ["telegram", "max"])
def test_capture_binding(platform):
    row = event(platform)
    route = dict(source(platform), rights={"status": "unknown", "basis": "pending", "evidence_hashes": []})
    data = capture_bytes(row, route)
    receipt = dict(sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data),
                   revision=1, receipt_id="receipt1", asset_id="asset1")
    kwargs = dict(instance_id="news", fetched_at="2026-12-24T00:00:00Z")
    item, obs = bind_capture(row, route, receipt=receipt, **kwargs)
    validate_source_observation(obs)
    assert obs["url"] == item["url"]
    assert obs["rights"]["status"] == "unknown"
    assert obs["completeness"] == "partial"
    for patch in ({"size_bytes": len(data)+1}, {"revision": True}, {"asset_id": ""}):
        with pytest.raises(ValueError, match="NEWS_INBOX_RECEIPT_MISMATCH"):
            bind_capture(row, route, receipt={**receipt, **patch}, **kwargs)
    row.event_key = "2"
    with pytest.raises(ValueError, match="NEWS_INBOX_RECEIPT_MISMATCH"):
        bind_capture(row, route, receipt=receipt, **kwargs)
    assert not row.processed


@pytest.mark.parametrize("platform", ["telegram", "max"])
def test_bound_inbox_profile(platform):
    from test_news_store import profile
    from validate_profiles import validate_profile

    config = profile("news-inbox")
    channel = config["sources"][0]
    channel.update(source(platform))
    validate_profile(config)
    from test_profile_activation import request
    with pytest.raises(ValueError, match="ACTIVATION_SOURCE_REQUIRES_DEDICATED_IMPORTER"):
        request(config, source_ids=[channel["source_id"]])
    origin, handle = channel["url"].rsplit("/", 1)
    channel["article_url_policy"] = {"origin": origin, "path_prefixes": [f"/{handle}/"]}
    channel["inbox_reader"] = {"contract": "news-ingest-v1", "automatic_read": True,
                               "storage": True, "evidence_hash": "b" * 64}
    plan = request(config, source_ids=[channel["source_id"]])
    assert plan["capabilities"] == ["fetch_sources"]
    channel["inbox_reader"]["evidence_hash"] = "c" * 64
    with pytest.raises(ValueError):
        request(config, source_ids=[channel["source_id"]])
    channel["inbox_reader"]["evidence_hash"] = "b" * 64
    for patch in ({"external_chat_id": "0"}, {"url": "https://example.org/district"},
                  {"external_chat_id": "9223372036854775808"}, {"kind": "rss"}):
        with pytest.raises(ValueError):
            validate_profile({**config, "sources": [{**channel, **patch}]})
    config["sources"].append({**channel, "source_id": "duplicate"})
    with pytest.raises(ValueError, match="duplicate NEWS Inbox"):
        validate_profile(config)


@pytest.mark.parametrize("platform", ["telegram", "max"])
def test_c05_reopened_capture(platform, tmp_path):
    from artifact_raw_adapter import C05RawAssetAdapter
    from artifact_store import VolumeAssetStore
    from news_inbox_capture import persist_capture

    principal = {"subject": "test-reader", "write_scopes": ["source"], "read_scopes": ["source"]}
    row = event(platform)
    route = dict(source(platform), rights={"status": "restricted", "basis": "fixture",
                                           "evidence_hashes": []})

    def save():
        store = C05RawAssetAdapter(VolumeAssetStore(tmp_path / "assets"), principal=principal)
        return persist_capture(row, route, instance_id="news", fetched_at="2026-12-24T00:00:00Z",
                               raw_store=store)

    first = save()
    assert first == save()
    assert first[2]["sha256"] == hashlib.sha256(capture_bytes(row, route)).hexdigest()
    assert first[1]["rights"]["status"] == "restricted"
    assert not row.processed


def test_postgres_inbox_mirrors(pg_connection, tmp_path):
    from artifact_raw_adapter import C05RawAssetAdapter
    from artifact_store import VolumeAssetStore
    from news_inbox_capture import commit_capture
    from news_store import NewsStoreError, record_candidate
    from test_news_store import profile

    config = profile("news-inbox")
    rss = config["sources"][0]
    principal = {"subject": "test-reader", "write_scopes": ["source"], "read_scopes": ["source"]}
    store = C05RawAssetAdapter(VolumeAssetStore(tmp_path / "assets"), principal=principal)
    from test_news_inbox import TEXT, NOW
    original = record_candidate(pg_connection, profile=config, candidate=dict(
        source_id=rss["source_id"], external_id="rss1", url="https://feed.example.test/1",
        title=TEXT, text=TEXT, published_at=NOW))
    for platform in ("telegram", "max"):
        route = {**rss, **source(platform)}
        config["sources"].append(route)
        kwargs = dict(profile=config, source_id=route["source_id"], row=event(platform),
                      fetched_at="2026-12-24T00:00:00Z", raw_store=store,
                      expected_cursor_revision=0)
        page, result = commit_capture(pg_connection, **kwargs)
        assert page["cursor_revision"] == 1
        assert result["event_id"] == original["event_id"]
        assert not result["eligible_for_preparation"]
        with pytest.raises(NewsStoreError, match="SOURCE_CURSOR_REVISION_CONFLICT"):
            commit_capture(pg_connection, **kwargs)
        kwargs["expected_cursor_revision"] = 1
        replay, duplicate = commit_capture(pg_connection, **kwargs)
        assert replay["cursor_revision"] == 1
        assert duplicate["decision"] == "duplicate"
        assert not duplicate["persisted"] and not duplicate["eligible_for_preparation"]
        row = kwargs["row"]
        if platform == "telegram":
            row.payload["channel_post"]["text"] += "!"
        else:
            row.payload["message"]["body"]["text"] += "!"
        with pytest.raises(NewsStoreError, match="NEWS_INBOX_EVENT_CONFLICT"):
            commit_capture(pg_connection, **kwargs)
    assert pg_connection.execute(
        "SELECT count(*),count(distinct event_id) FROM editorial_news.observations "
        "WHERE instance_id='news-inbox'").fetchone() == (3, 1)
    newer = event("max")
    newer.event_key = "2"
    newer.payload["message"]["body"]["mid"] = "mid.30"
    newer.payload["message"]["url"] = "https://max.ru/district/new"
    newer.payload["message"]["body"]["text"] = "В Выборге завершили ремонт библиотеки"
    kwargs.update(row=newer, source_id="district-max", expected_cursor_revision=1)
    page, _ = commit_capture(pg_connection, **kwargs)
    assert page["cursor_revision"] == 2
    kwargs.update(row=event("max"), expected_cursor_revision=2)
    replay, duplicate = commit_capture(pg_connection, **kwargs)
    assert replay["cursor"] == {"event_key": "2"}
    assert replay["cursor_revision"] == 2 and not duplicate["persisted"]
    assert pg_connection.execute(
        "SELECT count(*) FROM editorial_news.source_observations "
        "WHERE instance_id='news-inbox' AND source_id='district-max'").fetchone() == (2,)
