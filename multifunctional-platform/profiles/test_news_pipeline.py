"""Side-effect-free integration tests for the NEWS candidate decision flow."""

import copy
import json
from pathlib import Path

import pytest

from news_pipeline import plan_news_candidate, plan_news_update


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
    assert updated["update_review"]["eligible_for_review"] is True
    assert updated["update_review"]["eligible_for_preparation"] is False


def test_update_review_binds_exact_lineage_hashes_and_is_deterministic():
    config = profile()
    original = plan_news_candidate(config, [], candidate(), now=1000)
    history = [{**original["observation"], "event_id": original["event_id"]}]
    changed = candidate(text="Обсерватория сообщила новые данные об объекте.", updated_at=950)

    first = plan_news_update(config, history, changed, now=1000)
    replay = plan_news_update(config, history, changed, now=1000)
    proposal = first["update_review"]
    assert first == replay
    assert first["decision"] == "possible_update"
    assert proposal["proposal_version"] == "news-update-review-v1"
    assert proposal["event_id"] == original["event_id"]
    assert proposal["previous_observations"][0]["observation_id"] == original["observation"]["observation_id"]
    assert proposal["current_observation"]["observation_id"] == first["observation"]["observation_id"]
    assert set(proposal["changed_fields"]) == {"text", "updated_at"}
    assert proposal["freshness"] == {
        "status": "current", "timestamp_field": "updated_at", "timestamp": 950,
        "age_seconds": 50, "max_age_seconds": config["freshness"]["max_publish_age_seconds"],
    }
    assert proposal["requires_editor_explanation"] is True
    assert proposal["eligible_for_review"] is True
    assert first["eligible_for_update_review"] is True
    assert first["eligible_for_preparation"] is False
    assert proposal["publish_as_fresh"] is False


def test_stale_changed_update_is_retrospective_only_and_never_fresh():
    config = profile()
    original = plan_news_candidate(config, [], candidate(), now=1000)
    history = [{**original["observation"], "event_id": original["event_id"]}]
    result = plan_news_update(
        config, history,
        candidate(text="Обсерватория уточнила данные об объекте.", updated_at=2_000),
        now=10_000,
    )
    proposal = result["update_review"]
    assert result["decision"] == "possible_update"
    assert proposal["status"] == "retrospective_review"
    assert proposal["review_route"] == "retrospective_only"
    assert proposal["freshness"]["status"] == "expired"
    assert proposal["eligible_for_review"] is False
    assert proposal["eligible_for_preparation"] is False
    assert proposal["publish_as_fresh"] is False
    assert "CANDIDATE_STALE" in proposal["blockers"]


@pytest.mark.parametrize(("age", "expected_status"), [
    (7200, "current_review"),
    (7201, "retrospective_review"),
])
def test_update_review_ttl_boundary_is_strict_and_uses_updated_at(age, expected_status):
    config = profile()
    original = plan_news_candidate(config, [], candidate(published_at=100), now=10_000)
    history = [{**original["observation"], "event_id": original["event_id"]}]
    result = plan_news_update(
        config, history,
        candidate(text="Обсерватория уточнила данные о космосе.",
                  published_at=100, updated_at=10_000 - age),
        now=10_000,
    )
    assert result["decision"] == "possible_update"
    assert result["update_review"]["status"] == expected_status
    assert result["update_review"]["eligible_for_preparation"] is False


def test_a07_three_sources_link_one_update_and_expire_without_fresh_preparation():
    config = profile()
    config["sources"] = [
        {**config["sources"][0], "source_id": source_id,
         "rights": {**config["sources"][0]["rights"],
                    "evidence_hashes": [hash_char * 64]},
         "publisher_group": group, "publisher_group_evidence_hash": hash_char * 64}
        for source_id, group, hash_char in (
            ("source-a", "publisher-a", "a"),
            ("source-b", "publisher-b", "b"),
            ("source-c", "publisher-c", "c"),
        )
    ]
    first_candidate = candidate(published_at=900)
    first = plan_news_candidate(config, [], first_candidate, now=1000)
    history = [{**first["observation"], "event_id": first["event_id"]}]

    for source_id in ("source-b", "source-c"):
        corroboration = candidate(
            source_id=source_id, external_id=f"item-{source_id}",
            url=f"https://{source_id}.example.test/story", published_at=900,
        )
        result = plan_news_candidate(config, history, corroboration, now=1000)
        assert result["event_id"] == first["event_id"]
        assert result["decision"] in {"independent_confirmation", "confirmation_unverified"}
        history.append({**result["observation"], "event_id": result["event_id"]})

    revised = candidate(
        text="Обсерватория открыла новый объект сегодня.",
        published_at=900, updated_at=1000,
    )
    current = plan_news_update(config, history, revised, now=1000)
    assert current["decision"] == "possible_update"
    assert current["event_id"] == first["event_id"]
    assert len(current["update_review"]["previous_observations"]) == 3
    assert current["update_review"]["eligible_for_review"] is True
    assert current["update_review"]["eligible_for_preparation"] is False

    expired = plan_news_update(
        config, history, {**revised, "updated_at": 1000}, now=10_000,
    )
    assert expired["decision"] == "possible_update"
    assert expired["update_review"]["status"] == "retrospective_review"
    assert expired["update_review"]["publish_as_fresh"] is False
    assert expired["eligible_for_preparation"] is False


def test_numeric_conflict_and_older_revision_never_create_update_proposals():
    config = profile()
    original = plan_news_candidate(
        config, [], candidate(text="Обсерватория открыла 4 объекта в космосе.", updated_at=950),
        now=1000,
    )
    history = [{**original["observation"], "event_id": original["event_id"]}]

    conflict = plan_news_update(
        config, history,
        candidate(text="Обсерватория открыла 5 объектов в космосе.", updated_at=980), now=1000,
    )
    assert conflict["decision"] == "conflict_review"
    assert conflict["update_review"] is None
    assert conflict["eligible_for_preparation"] is False

    plain_original = plan_news_candidate(config, [], candidate(updated_at=950), now=1000)
    plain_history = [{**plain_original["observation"], "event_id": plain_original["event_id"]}]
    older = plan_news_update(
        config, plain_history,
        candidate(text="Обсерватория сообщила иные данные о космосе.", updated_at=940), now=1000,
    )
    assert older["decision"] == "older_revision_seen"
    assert older["update_review"] is None
    assert older["eligible_for_preparation"] is False


def test_update_review_rejects_history_without_exact_observation_identity():
    config = profile()
    original = plan_news_candidate(config, [], candidate(), now=1000)
    prior = {**original["observation"], "event_id": original["event_id"]}
    prior.pop("observation_id")
    with pytest.raises(ValueError, match="NEWS_UPDATE_LINEAGE_INVALID"):
        plan_news_update(
            config, [prior], candidate(text="Обсерватория сообщила новые данные.", updated_at=950),
            now=1000,
        )


def test_update_review_rejects_tampered_previous_snapshot_even_when_ids_remain():
    config = profile()
    original = plan_news_candidate(config, [], candidate(), now=1000)
    prior = {**original["observation"], "event_id": original["event_id"]}
    prior["text"] = "Подменённый текст при старом идентификаторе"
    with pytest.raises(ValueError, match="NEWS_UPDATE_LINEAGE_INVALID"):
        plan_news_update(
            config, [prior], candidate(text="Обсерватория сообщила новые данные.", updated_at=950),
            now=1000,
        )


def test_first_seen_old_article_cannot_use_recent_updated_at_as_freshness():
    config = profile()
    result = plan_news_candidate(
        config, [], candidate(published_at=100, updated_at=9_900), now=10_000,
    )
    assert result["decision"] == "new_event"
    assert result["eligible_for_preparation"] is False
    assert "FIRST_SEEN_OLD_ARTICLE_REQUIRES_REVIEW" in result["preparation_blockers"]


def test_first_seen_old_article_guard_also_runs_with_store_default_clock(monkeypatch):
    monkeypatch.setattr("news_pipeline.time.time", lambda: 10_000)
    config = profile()
    result = plan_news_candidate(
        config, [], candidate(published_at=100, updated_at=9_900),
    )
    assert result["eligible_for_preparation"] is False
    assert "FIRST_SEEN_OLD_ARTICLE_REQUIRES_REVIEW" in result["preparation_blockers"]
