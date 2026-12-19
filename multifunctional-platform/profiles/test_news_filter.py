"""Contract tests for deterministic NEWS topic and freshness gates."""

import json
from pathlib import Path

import pytest

from news_filter import evaluate_news_candidate


PROFILE = json.loads((Path(__file__).parent / "examples" / "news.json").read_text(encoding="utf-8"))
NEWS_RU_PROFILE = json.loads(
    (Path(__file__).parent / "examples" / "news-ru-no-translation.json").read_text(encoding="utf-8")
)


def candidate(**updates):
    value = {
        "source_id": "source-a",
        "title": "Новые данные: космос",
        "text": "Обсерватория открыла новый объект.",
        "published_at": 900,
        "language": "ru",
    }
    value.update(updates)
    return value


def profile_copy():
    value = json.loads(json.dumps(PROFILE, ensure_ascii=False))
    value["topics"]["include"] = ["космос", "робототехника"]
    value["topics"]["exclude"] = ["политика"]
    value["sources"] = [{
        "source_id": "source-a", "enabled": False,
        "rights": {"status": "verified", "basis": "test fixture",
                   "evidence_hashes": ["a" * 64], "allowed_uses": ["summary"]},
    }]
    return value


def test_news_candidate_matches_topic_and_is_fresh_with_explainable_evidence():
    result = evaluate_news_candidate(profile_copy(), candidate(), now=1000)
    assert result == {
        "accepted": True,
        "reason_codes": [],
        "requested_use": "summary",
        "matched_include_terms": ["космос"],
        "matched_exclude_terms": [],
        "topic_match_mode": "any",
        "age_seconds": 100,
        "freshness_timestamp": 900,
        "freshness_timestamp_field": "published_at",
    }


@pytest.mark.parametrize("reason", [
    "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN",
    "NEWS_RU_BODY_LANGUAGE_UNCERTAIN",
    "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN",
    "NEWS_RU_TITLE_NOT_RUSSIAN",
])
def test_ru_language_rejection_is_retained_as_an_explainable_gate_reason(reason):
    result = evaluate_news_candidate(
        profile_copy(), candidate(language="unknown",
                                 language_gate_reason=reason), now=1000,
    )
    assert result["accepted"] is False
    assert "LANGUAGE_NOT_ALLOWED_OR_UNKNOWN" in result["reason_codes"]
    assert reason in result["reason_codes"]


def test_ru_unconfirmed_cyrillic_rejection_is_retained():
    result = evaluate_news_candidate(
        profile_copy(), candidate(language="unknown",
                                 language_gate_reason="NEWS_RU_LANGUAGE_TEXT_UNCONFIRMED"), now=1000,
    )
    assert result["accepted"] is False
    assert "NEWS_RU_LANGUAGE_TEXT_UNCONFIRMED" in result["reason_codes"]


def test_recent_source_update_uses_updated_at_for_freshness_without_changing_original_time():
    result = evaluate_news_candidate(
        profile_copy(), candidate(published_at=100, updated_at=9_900), now=10_000,
    )
    assert result["accepted"] is True
    assert result["age_seconds"] == 100
    assert result["freshness_timestamp"] == 9_900
    assert result["freshness_timestamp_field"] == "updated_at"


@pytest.mark.parametrize("updated_at,reason", [
    (True, "UPDATED_AT_INVALID"),
    (0, "UPDATED_AT_INVALID"),
    (float("inf"), "UPDATED_AT_INVALID"),
    (899, "UPDATED_AT_BEFORE_PUBLISHED_AT"),
    (1001, "PUBLISHED_AT_IN_FUTURE"),
])
def test_update_timestamp_is_validated_and_cannot_bypass_freshness(updated_at, reason):
    result = evaluate_news_candidate(
        profile_copy(), candidate(published_at=900, updated_at=updated_at), now=1000,
    )
    assert result["accepted"] is False
    assert reason in result["reason_codes"]


@pytest.mark.parametrize(("value", "reason"), [
    (candidate(source_id="other"), "SOURCE_NOT_CONFIGURED"),
    (candidate(title="Новый объект", text="данные от обсерватории"), "INCLUDE_TOPICS_NOT_MATCHED"),
    (candidate(text="Исследование космоса, политика и другие факты."), "EXCLUDED_TOPIC_MATCHED"),
    (candidate(language="auto"), "LANGUAGE_NOT_ALLOWED_OR_UNKNOWN"),
    (candidate(published_at=None), "PUBLISHED_AT_MISSING_OR_INVALID"),
    (candidate(published_at=10**1000), "PUBLISHED_AT_MISSING_OR_INVALID"),
    (candidate(published_at=float("inf")), "PUBLISHED_AT_MISSING_OR_INVALID"),
    (candidate(published_at=1001), "PUBLISHED_AT_IN_FUTURE"),
    (candidate(published_at=-10000), "CANDIDATE_STALE"),
])
def test_rejects_unconfigured_unknown_stale_and_excluded_candidates(value, reason):
    result = evaluate_news_candidate(profile_copy(), value, now=1000)
    assert result["accepted"] is False
    assert reason in result["reason_codes"]


def test_all_topic_mode_requires_every_include_phrase():
    profile = profile_copy()
    profile["topics"]["include"] = ["космос", "робототехника"]
    profile["profile_options"]["topic_match_mode"] = "all"
    result = evaluate_news_candidate(profile, candidate(), now=1000)
    assert result["reason_codes"] == ["INCLUDE_TOPICS_NOT_MATCHED"]
    assert result["matched_include_terms"] == ["космос"]


def test_any_token_topic_mode_accepts_one_whole_word_but_preserves_other_gates():
    profile = profile_copy()
    profile["topics"]["languages"] = ["ru"]
    profile["pipeline"]["translation"] = "none"
    profile["topics"]["include"] = ["санкт петербург"]
    profile["profile_options"]["topic_match_mode"] = "any_token"
    item = candidate(title="Петербург", text="В городе опубликовано новое сообщение.")
    assert evaluate_news_candidate(profile, item, now=1000)["accepted"] is True

    profile["sources"][0]["rights"]["status"] = "unknown"
    rejected = evaluate_news_candidate(profile, item, now=1000)
    assert rejected["accepted"] is False
    assert "SOURCE_RIGHTS_NOT_VERIFIED" in rejected["reason_codes"]

    profile["sources"][0]["rights"]["status"] = "verified"
    profile["profile_options"].pop("topic_match_mode")
    rejected = evaluate_news_candidate(profile, item, now=1000)
    assert rejected["accepted"] is False
    assert "INCLUDE_TOPICS_NOT_MATCHED" in rejected["reason_codes"]


@pytest.mark.parametrize("title,matched", [
    ("Новости в Санкт-Петербурге", "петербурге"),
    ("Петербуржцы увидят изменения", "петербуржцы"),
    ("В Ленобласти открыли участок", "ленобласти"),
    ("Ленинградской области выделили средства", "ленинградской"),
])
def test_news_ru_example_accepts_explicit_geographic_word_forms(title, matched):
    profile = profile_copy()
    profile["topics"]["languages"] = ["ru"]
    profile["pipeline"]["translation"] = "none"
    profile["topics"]["include"] = NEWS_RU_PROFILE["topics"]["include"]
    profile["profile_options"]["topic_match_mode"] = "any_token"

    result = evaluate_news_candidate(
        profile, candidate(title=title, text="Опубликовано официальное сообщение."), now=1000,
    )

    assert result["accepted"] is True
    assert matched in result["matched_include_terms"]


def test_news_ru_example_still_rejects_unrelated_geography():
    profile = profile_copy()
    profile["topics"]["languages"] = ["ru"]
    profile["pipeline"]["translation"] = "none"
    profile["topics"]["include"] = NEWS_RU_PROFILE["topics"]["include"]
    profile["profile_options"]["topic_match_mode"] = "any_token"

    result = evaluate_news_candidate(
        profile, candidate(title="Новости из Пскова", text="Открыли новый объект."), now=1000,
    )

    assert result["accepted"] is False
    assert "INCLUDE_TOPICS_NOT_MATCHED" in result["reason_codes"]


def test_news_ru_example_accepts_items_up_to_twelve_hours_but_rejects_older_items():
    profile = json.loads(json.dumps(NEWS_RU_PROFILE, ensure_ascii=False))
    profile["sources"] = [{
        "source_id": "source-a",
        "enabled": False,
        "rights": {"status": "verified", "basis": "test fixture",
                   "evidence_hashes": ["a" * 64], "allowed_uses": ["summary"]},
    }]
    now = 100_000
    fresh = evaluate_news_candidate(
        profile,
        candidate(title="Новости в Петербурге", published_at=now - 43_200),
        now=now,
    )
    stale = evaluate_news_candidate(
        profile,
        candidate(title="Новости в Петербурге", published_at=now - 43_201),
        now=now,
    )

    assert profile["freshness"]["max_publish_age_seconds"] == 43_200
    assert fresh["accepted"] is True
    assert fresh["age_seconds"] == 43_200
    assert stale["accepted"] is False
    assert "CANDIDATE_STALE" in stale["reason_codes"]


def test_rejects_wrong_profile_or_invalid_match_mode():
    profile = profile_copy()
    profile["profile"] = "finance"
    assert evaluate_news_candidate(profile, candidate(), now=1000)["accepted"]
    profile["profile"] = "science"
    with pytest.raises(ValueError, match="PROFILE_KIND_NOT_NEWS"):
        evaluate_news_candidate(profile, candidate(), now=1000)
    profile["profile"] = "news"
    profile["profile_options"]["topic_match_mode"] = "fuzzy"
    with pytest.raises(ValueError, match="TOPIC_MATCH_MODE_INVALID"):
        evaluate_news_candidate(profile, candidate(), now=1000)


def test_unknown_source_rights_block_candidate_even_when_topics_match():
    profile = profile_copy()
    profile["sources"][0]["rights"]["status"] = "unknown"
    profile["sources"][0]["rights"]["allowed_uses"] = []
    result = evaluate_news_candidate(profile, candidate(), now=1000)
    assert result["accepted"] is False
    assert set(result["reason_codes"]) == {
        "SOURCE_RIGHTS_NOT_VERIFIED", "SOURCE_USE_NOT_PERMITTED",
    }


@pytest.mark.parametrize("requested_use", ["link", "quote", "full_translation", "full_repost"])
def test_summary_permission_does_not_authorize_other_text_uses(requested_use):
    result = evaluate_news_candidate(
        profile_copy(), candidate(requested_use=requested_use), now=1000
    )
    assert result["accepted"] is False
    assert "SOURCE_USE_NOT_PERMITTED" in result["reason_codes"]


def test_unknown_requested_use_fails_closed():
    result = evaluate_news_candidate(profile_copy(), candidate(requested_use="video"), now=1000)
    assert result["accepted"] is False
    assert "SOURCE_USE_INVALID" in result["reason_codes"]
    assert "SOURCE_USE_NOT_PERMITTED" in result["reason_codes"]


def test_non_string_requested_use_fails_closed_without_exception():
    result = evaluate_news_candidate(profile_copy(), candidate(requested_use=[]), now=1000)
    assert result["accepted"] is False
    assert "SOURCE_USE_INVALID" in result["reason_codes"]


def test_exact_full_translation_permission_allows_only_that_requested_use():
    profile = profile_copy()
    profile["sources"][0]["rights"]["allowed_uses"] = ["full_translation"]
    allowed = evaluate_news_candidate(
        profile, candidate(requested_use="full_translation"), now=1000
    )
    denied = evaluate_news_candidate(profile, candidate(requested_use="summary"), now=1000)
    assert allowed["accepted"] is True
    assert denied["accepted"] is False
    assert "SOURCE_USE_NOT_PERMITTED" in denied["reason_codes"]


@pytest.mark.parametrize("now", [True, "1000", float("nan"), float("inf"), 10**1000])
def test_invalid_clock_is_operational_error_not_a_freshness_bypass(now):
    with pytest.raises(ValueError, match="CURRENT_TIME_INVALID"):
        evaluate_news_candidate(profile_copy(), candidate(), now=now)


def test_optional_news_filters_require_text_evidence_typed_byline_and_bound_publisher():
    profile = profile_copy()
    profile["sources"][0].update(publisher_group="observatory", publisher_group_evidence_hash="a"*64)
    profile["topics"].update(entities=["Телескоп"], places=["Казань"], authors=["Ирина Петрова"],
                             publisher_groups=["observatory"])
    item = candidate(text="Казань. Телескоп. Ирина Петрова упомянута в тексте.")
    first = evaluate_news_candidate(profile, item, now=1000)
    assert first["reason_codes"] == ["AUTHOR_NOT_MATCHED"]
    item["authors"] = ["Ирина Петрова"]
    assert evaluate_news_candidate(profile, item, now=1000)["accepted"]
    profile["sources"][0].pop("publisher_group_evidence_hash")
    assert "PUBLISHER_GROUP_NOT_MATCHED" in evaluate_news_candidate(profile, item, now=1000)["reason_codes"]


@pytest.mark.parametrize("profile_name", ["finance", "news"])
def test_metadata_filter_profile_is_accepted_by_registry_validator(profile_name):
    from validate_profiles import validate_profile

    config = json.loads((Path(__file__).parent / "examples" / (profile_name + ".json")).read_bytes())
    config["topics"].update(entities=["regulator"], places=["Helsinki"],
                            authors=["Fixture Reporter"], publisher_groups=["fixture-regulator"])
    validate_profile(config)
