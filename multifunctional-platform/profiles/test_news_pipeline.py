"""Side-effect-free integration tests for the NEWS candidate decision flow."""

import copy
import json
from pathlib import Path

from news_pipeline import plan_news_candidate


ROOT = Path(__file__).parent


def profile():
    value = json.loads((ROOT / "examples" / "news.json").read_text(encoding="utf-8"))
    value["topics"]["include"] = ["космос"]
    value["topics"]["exclude"] = ["политика"]
    value["sources"] = [{
        "source_id": "source-a", "kind": "rss", "url": "https://feed.example.test/rss",
        "enabled": False,
        "collector": {"max_items_per_run": 20, "language_hint": "ru", "full_text": False},
        "rights": {"status": "verified", "basis": "synthetic permission fixture",
                   "evidence_hashes": ["a" * 64], "allowed_uses": ["summary"]},
    }]
    return value


def candidate(**updates):
    value = {"source_id": "source-a", "external_id": "news-1",
             "url": "https://news.example.test/story", "title": "Новости: космос",
             "text": "Обсерватория открыла новый объект.", "language": "ru",
             "published_at": 900}
    value.update(updates)
    return value


def test_full_news_gate_and_event_planner_keep_lifecycle_pause():
    config, item = profile(), candidate()
    original_config, original_item = copy.deepcopy(config), copy.deepcopy(item)
    result = plan_news_candidate(config, [], item, now=1000)
    assert result["decision"] == "new_event"
    assert result["gate"]["accepted"] is True
    assert result["eligible_for_preparation"] is False
    assert result["preparation_blockers"] == ["PROFILE_NOT_ACTIVE", "SOURCE_NOT_ENABLED"]
    assert config == original_config and item == original_item


def test_rejected_rights_and_stale_candidates_keep_reasons_and_never_prepare():
    config = profile()
    config["sources"][0]["rights"] = {
        "status": "unknown", "basis": "unreviewed", "evidence_hashes": [], "allowed_uses": [],
    }
    rights_result = plan_news_candidate(config, [], candidate(), now=1000)
    assert rights_result["decision"] == "new_event"
    assert rights_result["gate"]["accepted"] is False
    assert "SOURCE_RIGHTS_NOT_VERIFIED" in rights_result["preparation_blockers"]
    assert "SOURCE_USE_NOT_PERMITTED" in rights_result["preparation_blockers"]

    config = profile()
    stale_result = plan_news_candidate(config, [], candidate(published_at=1000), now=10000)
    assert stale_result["gate"]["accepted"] is False
    assert "CANDIDATE_STALE" in stale_result["preparation_blockers"]
    assert stale_result["eligible_for_preparation"] is False


def test_event_update_and_duplicate_require_review_in_combined_flow():
    config = profile()
    original = plan_news_candidate(config, [], candidate(), now=1000)
    history = [{**original["observation"], "event_id": original["event_id"]}]
    duplicate = plan_news_candidate(config, history, candidate(), now=1000)
    assert duplicate["decision"] == "duplicate"
    assert "EVENT_REQUIRES_REVIEW" in duplicate["preparation_blockers"]
    assert duplicate["eligible_for_preparation"] is False

    updated = plan_news_candidate(config, history,
                                  candidate(text="Обсерватория сообщила новые данные об объекте.",
                                            updated_at=950), now=1000)
    assert updated["decision"] == "possible_update"
    assert updated["eligible_for_preparation"] is False
    assert "EVENT_REQUIRES_REVIEW" in updated["preparation_blockers"]
