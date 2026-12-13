"""Long RSS originals retain exact identity without entering model preparation."""

import hashlib
import json
from pathlib import Path

import pytest

from legacy_collector_adapter import candidate_from_legacy_item, candidates_from_legacy_items
from max_postiz_agent.collectors import Item
from news_events import MAX_NEWS_RU_RSS_ORIGINAL_CHARS, MAX_TEXT_CHARS
from news_pipeline import plan_news_candidate


NOW = 1_798_000_000.0
ORIGIN = "https://news.example.test"
SOURCE = "district-news"


def _profile():
    record = json.loads((Path(__file__).parent / "examples" / "news.json").read_text(encoding="utf-8"))
    record["topics"].update(include=["транспорт"], languages=["ru"])
    record["pipeline"] = {"translation": "none", "independent_review": "required"}
    record["sources"] = [{
        "source_id": SOURCE, "url": ORIGIN + "/rss/", "kind": "rss", "enabled": False,
        "collector": {"max_items_per_run": 10, "language_hint": "ru", "full_text": False},
        "article_url_policy": {"origin": ORIGIN, "path_prefixes": ["/news/"]},
        "rights": {"status": "verified", "basis": "Synthetic source grant",
                   "allowed_uses": ["summary"], "evidence_hashes": ["a" * 64]},
    }]
    return record


def _item(ident, text):
    return Item(ident, "Транспорт Петербурга", text, ORIGIN + "/news/" + ident, NOW - 60, "ru")


def test_native_rss_keeps_full_original_and_short_neighbours():
    title = "Транспорт Петербурга"
    original = "я" * 29_921 + "б"
    candidates = candidates_from_legacy_items(
        SOURCE, [_item("before", "Первый текст."), _item("long", original), _item("after", "Второй текст.")],
    )
    config = _profile()
    before, long, after = [plan_news_candidate(config, [], item, now=NOW) for item in candidates]
    assert before["gate"]["accepted"] and after["gate"]["accepted"]
    assert long["decision"] == "new_event"
    assert long["observation"]["text"] == original
    assert long["observation"]["text_hash"] == hashlib.sha256(
        (title.lower() + "\n" + original).encode(),
    ).hexdigest()
    assert long["gate"]["reason_codes"] == ["SOURCE_TEXT_PREPARATION_LIMIT"]
    assert not long["eligible_for_preparation"]

    recorded = {**long["observation"], "event_id": long["event_id"]}
    repeat = plan_news_candidate(config, [recorded], candidates[1], now=NOW)
    assert repeat["decision"] == "duplicate"
    assert repeat["observation"]["observation_id"] == recorded["observation_id"]
    updated = {**candidates[1], "text": original[:-1] + "в", "updated_at": NOW - 30}
    changed = plan_news_candidate(config, [recorded], updated, now=NOW)
    assert changed["decision"] == "possible_update"
    assert changed["event_id"] == long["event_id"]
    assert changed["observation"]["text_hash"] != recorded["text_hash"]
    assert not changed["eligible_for_preparation"]


def test_long_original_bounds_and_scope():
    config = _profile()
    limits = (MAX_TEXT_CHARS, MAX_NEWS_RU_RSS_ORIGINAL_CHARS)
    for size in limits:
        candidate = candidate_from_legacy_item(SOURCE, _item("a", "я" * size))
        plan = plan_news_candidate(config, [], candidate, now=NOW)
        assert plan["gate"]["accepted"] == (size == MAX_TEXT_CHARS)
    with pytest.raises(ValueError, match="LEGACY_ITEM_TEXT_INVALID"):
        candidate_from_legacy_item(SOURCE, _item("a", "я" * (limits[-1] + 1)))

    config["topics"]["languages"] = ["ru", "en"]
    config["pipeline"]["translation"] = "required"
    with pytest.raises(ValueError, match="NEWS_CANDIDATE_TEXT_INVALID"):
        plan_news_candidate(config, [], candidate, now=NOW)


def test_long_repost_still_uses_content_similarity():
    config = _profile()
    text = "В Петербурге открыли новый маршрут транспорта. " * 500
    first, mirror = candidates_from_legacy_items(
        SOURCE, [_item("a", text), _item("b", text + "Подробности позже.")],
    )
    plan = plan_news_candidate(config, [], first, now=NOW)
    history = [{**plan["observation"], "event_id": plan["event_id"]}]
    replay = plan_news_candidate(config, history, mirror, now=NOW)
    assert replay["event_id"] == plan["event_id"]
    assert replay["decision"] != "new_event"
    assert not replay["eligible_for_preparation"]


def test_bad_entry_does_not_hide_valid_neighbours():
    from legacy_collector_adapter import partition_rss_items

    first, bad, last = [_item("a", "Первый"), _item("b", "я" * 32001), _item("c", "Последний")]
    assert partition_rss_items(SOURCE, [first, bad, last]) == (
        [first, last], {"LEGACY_ITEM_TEXT_INVALID": [2]},
    )
    with pytest.raises(ValueError, match="LEGACY_ITEM_TEXT_INVALID"):
        partition_rss_items(SOURCE, [bad])
