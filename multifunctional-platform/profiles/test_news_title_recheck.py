from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from psycopg.pq import TransactionStatus

from max_postiz_agent.collectors import detect_language
import news_prepare_claims
import news_prepare_runner as runner
import news_preview
from news_ru_language import validate_russian_material
import news_store
import registry
from test_news_preview_ru import _preview_fixture

SOURCE_A = "allowed-ru-feed"
SOURCE_B = "lenobl-47news"
TITLE = "Свалка рядом с дачным посёлком"
BODY = "Внезапная свалка строительного мусора появилась в Ломоносовском районе Ленобласти."
PROFILE = {
    "revision": 7,
    "config": {
        "instance_id": "unit-news", "profile": "news", "freshness": {"max_publish_age_seconds": 7200},
        "pipeline": {"translation": "none", "independent_review": "required"}, "topics": {"languages": ["ru"]},
        "sources": [
            {"source_id": ident, "rights": {"status": "verified", "allowed_uses": ["summary"]}}
            for ident in (SOURCE_A, SOURCE_B)
        ],
    },
}


@pytest.mark.parametrize(("title", "body"), [
    (TITLE, BODY), ("Краткий заголовок новости", "В Петербурге открыли новый музей для посетителей."),
])
def test_title_only_refusal_uses_strict_preview(title, body):
    assert validate_russian_material(title, body, "ru")["reason_code"] == "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN"
    events, record, _ = _preview_fixture(title, body)
    record["config"]["topics"]["include"] = [body.split()[0].casefold()]
    _, proof = news_preview.preview_news_item(
        events, record, 7, "synthetic-observation", recheck_title=True, auto_title_recheck=True,
    )
    assert proof["recheck"] == "news-ru-title-uncertain-auto-v1"
    assert "gate_reason_codes=" in events.cursor().observation_sql
    assert "sibling.observation_id<>o.observation_id" in events.cursor().observation_sql


@pytest.mark.parametrize(("title", "body"), [
    (TITLE + " News", BODY),
    (TITLE.replace("ё", "ї"), BODY),
    ("Снегопад в районе обновлённого посёлка", BODY + " Днес представиха проекта."),
    (TITLE, BODY + " Report."),
    (TITLE, "A foreign report on regional transport and government remains unconfirmed."),
    (TITLE, "Краткий заголовок новости. Заголовок новости."),
])
def test_auto_title_recheck_rejects_mixed_foreign_or_unconfirmed_body(title, body):
    hint = detect_language(title + " " + body)
    assert not validate_russian_material(
        title, body, hint, allow_uncertain_title=True, strict_uncertain_title=True,
    )["accepted"]


def test_default_digest_does_not_read_claims_and_auto_path_filters_before_sort():
    queries = []
    cursor = SimpleNamespace(execute=lambda sql, params=(): queries.append((sql, params)), fetchall=lambda: [])
    db = SimpleNamespace(transaction=nullcontext, cursor=lambda: nullcontext(cursor))
    news_store.read_event_digest(db, PROFILE)
    assert "prepare_claims" not in queries[-1][0]
    news_store.read_event_digest(db, PROFILE, excluded_source_ids=frozenset({SOURCE_B}), prepare_title_rechecks=True)
    sql, params = queries[-1]
    assert params[1] == [SOURCE_A]
    assert "AND decision='new_event'" in sql and "sibling.observation_id<>o.observation_id" in sql
    assert "claim.state IN ('completed','review_required','duplicate','blocked_unknown')" in sql
    assert sql.index("prepare_claims") < sql.index("LIMIT 20")


@pytest.fixture
def prepare(monkeypatch):
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    monkeypatch.setenv("EDITORIAL_NEWS_PREPARE_EXCLUDED_SOURCE_IDS", SOURCE_B)
    monkeypatch.delenv("EDITORIAL_NEWS_RECHECK_TITLE_ID", raising=False)
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: PROFILE)
    monkeypatch.setattr(registry, "get_source_polling_activation", lambda *_: {
        "state": "polling", "profile_revision": 7, "source_ids": [SOURCE_A, SOURCE_B],
    })
    return SimpleNamespace(autocommit=True, info=SimpleNamespace(transaction_status=TransactionStatus.IDLE))


def test_auto_title_recheck_terminal_and_excluded_never_retry(prepare, monkeypatch):
    candidates = [
        {"observation_id": "excluded", "source_id": SOURCE_B, "recheck_title": True},
        {"observation_id": "chosen", "source_id": SOURCE_A, "recheck_title": True},
    ]
    claims = {}
    calls = []

    def digest(*_, excluded_source_ids, prepare_title_rechecks):
        assert excluded_source_ids == {SOURCE_B} and prepare_title_rechecks
        return {"events": candidates[:]}

    def read_claim(*_, observation_id, **_kwargs):
        assert observation_id == "chosen"
        return claims.get(observation_id)

    def fake_preview(*_, recheck_title, auto_title_recheck, expected_source_id):
        assert recheck_title and auto_title_recheck and expected_source_id == SOURCE_A
        calls.append("preview")
        raise news_store.NewsStoreError("NEWS_RU_TITLE_NOT_RUSSIAN")

    def begin_claim(*_, observation_id, **_kwargs):
        assert observation_id not in claims
        claims[observation_id] = {"state": "claimed", "claim_id": "durable-claim", "created": True}
        return claims[observation_id]

    def transition(*_, observation_id, state, details, **_kwargs):
        assert state == "review_required" and details["error_code"] == "NEWS_RU_TITLE_NOT_RUSSIAN"
        claims[observation_id]["state"] = state

    monkeypatch.setattr(news_store, "read_event_digest", digest)
    monkeypatch.setattr(news_prepare_claims, "read_claim", read_claim)
    monkeypatch.setattr(news_prepare_claims, "begin_claim", begin_claim)
    monkeypatch.setattr(news_prepare_claims, "transition_claim", transition)
    monkeypatch.setattr(news_preview, "preview_news_item", fake_preview)
    assert runner.prepare_one(object(), object(), prepare, instance_id="unit-news")["state"] == "review_required"
    assert runner.prepare_one(object(), object(), prepare, instance_id="unit-news")["state"] == "no_candidate"
    assert calls == ["preview"]


def test_active_auto_attempt_recovers_unknown_before_any_preview(prepare, monkeypatch):
    monkeypatch.setattr(news_store, "read_event_digest", lambda *_, **_k: {
        "events": [{"observation_id": "prior", "source_id": SOURCE_A, "recheck_title": True}],
    })
    monkeypatch.setattr(news_prepare_claims, "read_claim", lambda *_, **_k: {
        "state": "model_started", "claim_id": "prior-claim",
    })
    recovery = []
    monkeypatch.setattr(news_prepare_claims, "recover_active_claim", lambda *_, **k: recovery.append(k))
    monkeypatch.setattr(news_preview, "preview_news_item", lambda *_, **_k: pytest.fail("unwanted repeat preview"))
    result = runner.prepare_one(object(), object(), prepare, instance_id="unit-news")
    assert result == {"state": "blocked_unknown", "observation_id": "prior"}
    assert recovery == [{"instance_id": "unit-news", "observation_id": "prior",
                         "claim_id": "prior-claim", "state": "model_started"}]
