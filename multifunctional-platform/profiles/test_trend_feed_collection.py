"""Integration of the registered trend and recipe profiles with the existing feed collector."""
from contextlib import nullcontext
from email.utils import formatdate
import hashlib
import json
from pathlib import Path
import time

import pytest

from artifact_raw_adapter import C05RawAssetAdapter
from artifact_store import VolumeAssetStore
from news_poll_worker import poll_activated_source
from registry import canonical_config
from test_news_poll_worker import FEED, ROOT, activation_for, collectors, make_http, profile_record
from test_news_store import pg_connection as _pg_connection_fixture  # noqa: F401


@pytest.fixture(name="pg_connection")
def shared_pg_connection(request):
    return request.getfixturevalue("_pg_connection_fixture")


@pytest.mark.parametrize("profile", ["trend-media", "recipes", "news"])
def test_profile_runs_pinned_collector_into_own_feed_journal(profile, pg_connection, tmp_path, monkeypatch):
    config = json.loads((Path(__file__).parent / "examples" / (profile + ".json")).read_text(encoding="utf8"))
    config["instance_id"] = profile + "-rss-fixture"
    config["topics"]["include"] = ["synthetic"]
    source = profile_record()["config"]["sources"][0]
    source.update(publisher_group="agency-a", publisher_group_evidence_hash="b" * 64)
    config["sources"] = [source]
    _, revision = canonical_config(config)
    record = {"config": config, "revision": revision}
    activation = activation_for(record)
    checked_at = time.time()
    feed = FEED.replace(b"Thu, 26 Nov 2026 11:00:00 GMT", formatdate(checked_at - 120, usegmt=True).encode())
    feed = feed.replace(b"Thu, 26 Nov 2026 11:30:00 GMT", formatdate(checked_at - 60, usegmt=True).encode())
    requests, http = make_http(body=feed)
    raw = C05RawAssetAdapter(VolumeAssetStore(tmp_path / "source-raw"),
                             principal={"subject": profile + "-fixture", "write_scopes": ["source"],
                                        "read_scopes": ["source"]})
    try:
        result = poll_activated_source(profile_record=record, activation=activation, source_id="feed-one",
                                       activation_reader=lambda: activation,
                                       poll_lease_begin=lambda **_lease: {"status": "leased"},
                                       activation_fence=lambda: nullcontext(activation),
                                       connection=pg_connection, http=http,
                                       raw_store=raw, root=ROOT, collector=collectors.collect_web, now=lambda: checked_at)
    finally:
        http.close()
    assert result["status"] == "success" and result["items_seen"] == 1
    assert [r.method for r in requests.requests] == ["GET"]
    with pg_connection.cursor() as cursor:
        cursor.execute("SELECT gate_accepted,gate_reason_codes,publisher_group FROM editorial_news.observations "
                       "WHERE instance_id=%s", (config["instance_id"],))
        assert cursor.fetchall() == [(True, [], "agency-a")]
        cursor.execute("SELECT raw_sha256 FROM editorial_news.source_observations WHERE instance_id=%s",
                       (config["instance_id"],))
        assert cursor.fetchall() == [(hashlib.sha256(feed).hexdigest(),)]
        if profile == "news":
            from news_preview import preview_news_item
            from news_store import NewsStoreError
            cursor.execute("SELECT observation_id FROM editorial_news.observations WHERE instance_id=%s",
                           (config["instance_id"],))
            ident, = cursor.fetchone()
            item, evidence = preview_news_item(pg_connection, record, revision, ident)
            assert item.title == "Synthetic news" and item.external_id == "news-1"
            assert evidence["raw_sha256"] == [hashlib.sha256(feed).hexdigest()]
            monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "deployment/e8"))
            from soak_news_translation_review import original_asset_refs
            from news_translation_policy import NewsTranslationPolicyError
            ref, = original_asset_refs(pg_connection, evidence)
            assert ref["sha256"] == hashlib.sha256(feed).hexdigest()
            assert raw.store.head(raw.principal, {"asset": ref})["metadata"]["kind"] == "source_original"
            with pytest.raises(NewsTranslationPolicyError, match="NEWS_TRANSLATION_ORIGINAL_C05_REF_AMBIGUOUS"):
                original_asset_refs(pg_connection, {**evidence, "poll_id": "foreign-poll"})
            with pytest.raises(NewsStoreError, match="NEWS_PROFILE_REVISION_MISMATCH"):
                preview_news_item(pg_connection, record, "stale-revision", ident)
            prior_uses = source["rights"]["allowed_uses"]
            source["rights"]["allowed_uses"] = ["link"]
            _, changed_revision = canonical_config(config)
            with pytest.raises(NewsStoreError, match="NEWS_PREVIEW_CURRENT_GATE_REJECTED"):
                preview_news_item(pg_connection, {"config": config, "revision": changed_revision}, changed_revision, ident)
            source["rights"]["allowed_uses"] = prior_uses
            from news_store import record_candidate
            conflict = record_candidate(pg_connection, profile=config, candidate={
                "source_id": "feed-one", "external_id": item.external_id, "url": item.url,
                "title": item.title, "text": item.text + " A second account recorded 127 units.",
                "published_at": item.published_at, "language": item.language,
            })
            assert conflict["decision"] == "conflict_review" and conflict["event_id"] == evidence["event_id"]
            with pytest.raises(NewsStoreError, match="NEWS_PREVIEW_OBSERVATION_UNAVAILABLE"):
                preview_news_item(pg_connection, record, revision, ident)
