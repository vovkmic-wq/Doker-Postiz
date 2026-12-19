"""Input language remains diagnostic only for the opted-in VM113 profile."""
import pytest
from news_filter import evaluate_news_candidate
from news_preview import preview_news_item
from news_store import NewsStoreError
from test_news_filter import candidate, profile_copy
import test_news_preview_ru as preview


def test_language_diagnostic_keeps_rights_topics_age_and_instance(monkeypatch):
    cfg = profile_copy()
    cfg.update(instance_id="news-ru-production-vm113", profile="news")
    cfg["pipeline"]["translation"] = "none"
    cfg["topics"]["languages"] = ["ru"]

    def evaluate(**fields):
        item = candidate(language="unknown", language_gate_reason="NEWS_RU_BODY_LANGUAGE_UNCERTAIN", **fields)
        return evaluate_news_candidate(cfg, item, now=1000)

    assert not evaluate()["accepted"]
    monkeypatch.setenv("NEWS_RU_INPUT_DIAGNOSTIC", "1")
    assert evaluate()["accepted"]
    assert evaluate()["language_diagnostics"] == [
        "LANGUAGE_NOT_ALLOWED_OR_UNKNOWN", "NEWS_RU_BODY_LANGUAGE_UNCERTAIN"]
    assert evaluate(published_at=1005)["reason_codes"] == ["PUBLISHED_AT_IN_FUTURE"]
    assert evaluate(title="Другой раздел")["reason_codes"] == ["INCLUDE_TOPICS_NOT_MATCHED"]
    assert not evaluate(source_id="other")["accepted"]
    cfg["instance_id"] = "other"
    assert not evaluate()["accepted"]


@pytest.mark.parametrize("body", ["Короткий текст.", "This source contains a foreign language."])
def test_input_recheck_records_signal_and_preserves_geography(monkeypatch, body):
    monkeypatch.setattr(preview, "INSTANCE", "news-ru-production-vm113")
    monkeypatch.setenv("NEWS_RU_INPUT_DIAGNOSTIC", "1")
    title = "Наука в Петербурге"
    for place in ["Петербурге", "Выборге"]:
        events, record, _ = preview._preview_fixture(title, body, topics_places=[place])
        if place == "Выборге":
            with pytest.raises(NewsStoreError, match="NEWS_PREVIEW_CURRENT_GATE_REJECTED"):
                preview_news_item(events, record, 7, "synthetic-observation")
        else:
            item, proof = preview_news_item(events, record, 7, "synthetic-observation")
            assert item.text == body
            assert not proof["input_language_diagnostic"]["check"]["accepted"]


def test_diagnostic_recheck_only_language_only_events(monkeypatch):
    import os
    from uuid import uuid4

    import psycopg
    from psycopg.types.json import Jsonb
    import news_store
    import registry

    dsn = os.getenv("EDITORIAL_NEWS_TEST_DSN")
    if not dsn:
        pytest.skip("isolated NEWS claims PostgreSQL unavailable")
    scope = registry.validate_disposable_test_database(
        dsn, disposable_marker=os.getenv("EDITORIAL_CONTROL_TEST_DISPOSABLE", ""),
    )
    if scope["dbname"] != "editorial_news_claims_test":
        pytest.skip("dedicated editorial_news_claims_test database required")
    instance = "news-ru-production-vm113"
    feed = uuid4().hex
    profile = {"revision": 7, "config": {
        "instance_id": instance, "profile": "news", "pipeline": {"translation": "none"},
        "topics": {"languages": ["ru"]}, "freshness": {"max_publish_age_seconds": 7200},
        "sources": [{"source_id": feed, "rights": {"status": "verified", "allowed_uses": ["summary"]}}],
    }}
    language = ["NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"]
    with psycopg.connect(dsn, autocommit=True) as db:
        news_store.initialize(db)
        with db.transaction():
            for kind, reasons, age in (
                ("allow", language, 10), ("geography", language + ["PLACES_NOT_MATCHED"], 10),
                ("expired", language, 8000), ("empty", [], 10), ("duplicate", language, 10),
                ("sibling", language, 10),
            ):
                eid = feed + ("duplicate" if kind == "sibling" else kind)
                db.execute("INSERT INTO editorial_news.events(instance_id,event_id) VALUES (%s,%s) "
                           "ON CONFLICT DO NOTHING", (instance, eid))
                db.execute(
                    "INSERT INTO editorial_news.observations(instance_id, observation_id, event_id, "
                    "source_id,external_id,canonical_url,title,body,text_hash,published_at,decision,"
                    "reason_codes,gate_accepted,gate_reason_codes,gate_requested_use) "
                    "VALUES (%s,%s,%s,%s,%s,'https://example.invalid/','Заголовок','Текст','hash',"
                    "extract(epoch FROM now())-%s,'new_event','[]',false,%s,'summary')",
                    (instance, feed + kind, eid, feed, kind, age, Jsonb(reasons)),
                )
        monkeypatch.delenv("NEWS_RU_INPUT_DIAGNOSTIC", raising=False)
        assert not news_store.read_event_digest(db, profile, prepare_title_rechecks=True)["events"]
        monkeypatch.setenv("NEWS_RU_INPUT_DIAGNOSTIC", "1")
        rows = news_store.read_event_digest(db, profile, prepare_title_rechecks=True)["events"]
        assert [(row["observation_id"], row["recheck_title"]) for row in rows] == [(feed + "allow", True)]
        assert db.execute("SELECT count(*) FROM editorial_news.observations WHERE source_id=%s "
                          "AND NOT gate_accepted", (feed,)).fetchone() == (6,)
