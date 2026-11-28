"""Verify rotating E8 inputs and the denominator of the ingestion target."""

from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET

import pytest

from soak_feed import (PROFILES, RU_REJECTION_CASES, SOURCE_ORIGIN, hour_at,
                       identity, render_feed)
from soak_ingestion import measure

START = 1795694400


@pytest.mark.parametrize("profile", PROFILES)
def test_hourly_inputs_stable_across_restart_and_unique_across_hours(profile):
    item_ids = set()
    for hour in (0, 1, 71):
        for source in range(100):
            content = render_feed(profile, source, START, hour)
            assert content == render_feed(profile, source, START, hour)
            items = ET.fromstring(content).findall("channel/item")  # noqa: S314 - renderer output is trusted test data
            assert len(items) == 10
            for item in items:
                guid = item.findtext("guid")
                assert guid not in item_ids
                item_ids.add(guid)
                assert item.findtext("link") == f"{SOURCE_ORIGIN}/materials/{guid}"
                assert parsedate_to_datetime(item.findtext("pubDate")).timestamp() == START + hour * 3600
    for now in (START - 1, START + 72 * 3600):
        assert not ET.fromstring(render_feed(profile, 0, START, hour_at(START, now))).findall("channel/item")  # noqa: S314 - renderer output is trusted test data


def test_unobserved_items_duplicates_and_wrong_source_cannot_pass_target():
    rows = [(f"feed-{s:02}", f"{SOURCE_ORIGIN}/materials/{identity('news', 0, s, n)}",
             START, START + (200 if s >= 95 else 120)) for s in range(100) for n in range(10)]
    full = measure(rows, "news", START, 0, 60)
    assert full["meets_ingestion_target"] and full["detection_p95_seconds"] == 120
    assert full["within_two_polls"] == 950
    assert not measure(rows[:949], "news", START, 0, 60)["meets_ingestion_target"]
    assert measure([*rows, rows[-1]], "news", START, 0, 60)["duplicate_rows"] == 1
    corrupted = measure([*rows[:-1], ("feed-00", *rows[-1][1:])], "news", START, 0, 60)
    assert corrupted["unexpected_rows"] == corrupted["missing_items"] == 1
    assert not corrupted["meets_ingestion_target"]


def test_russian_news_fixture_is_russian_and_other_profiles_cannot_select_it():
    content = render_feed("news", 1, START, 0, language="ru")
    assert content.count(b"<item>") == 10
    assert "Обсерватория".encode() in content
    assert "повреждённую опору зеркала".encode() in content
    assert b"\xd0\x9e" in content
    with pytest.raises(ValueError, match="SOAK_LANGUAGE_INVALID"):
        render_feed("recipes", 1, START, 0, language="ru")
    with pytest.raises(ValueError, match="SOAK_LANGUAGE_INVALID"):
        render_feed("news", 1, START, 0, language="fr")


@pytest.mark.parametrize(("item_index", "expected_reason"), [
    (1, "NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED"),
    (2, "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"),
    (3, "NEWS_RU_MATERIAL_TOO_SHORT"),
])
def test_russian_news_fixture_includes_rejected_language_cases(monkeypatch, item_index, expected_reason):
    from pathlib import Path

    profiles = Path(__file__).resolve().parents[2] / "profiles"
    monkeypatch.syspath_prepend(str(profiles))
    from max_postiz_agent.collectors import detect_language
    from news_ru_language import validate_russian_material
    from soak_feed import item_fields

    token = identity("news", 0, 1, item_index)
    title, text = item_fields("news", token, 1, item_index, language="ru")
    signal = detect_language(title + " " + text)
    result = validate_russian_material(title, text, signal)
    assert result == {"accepted": False, "reason_code": expected_reason}
    assert RU_REJECTION_CASES[item_index] == expected_reason


def test_e8_news_seed_preserves_multilingual_default_and_has_explicit_russian_mode():
    from pathlib import Path
    from soak_seed import fixture_config

    templates = Path(__file__).resolve().parents[2] / "profiles/examples"
    default = fixture_config(template_dir=templates, instance="e8-news-en", profile="news", source_count=1)
    russian = fixture_config(template_dir=templates, instance="e8-news-ru", profile="news", source_count=1,
                             news_russian=True)
    assert default["topics"]["languages"] == ["en"]
    assert default["pipeline"]["translation"] == "when_needed"
    assert russian["topics"]["languages"] == ["ru"]
    assert russian["pipeline"] == {"translation": "none", "independent_review": "required"}
    assert russian["sources"][0]["collector"]["language_hint"] == "ru"
    with pytest.raises(ValueError, match="SOAK_RU_NEWS_PROFILE_REQUIRED"):
        fixture_config(template_dir=templates, instance="e8-recipes-ru", profile="recipes", news_russian=True)


def test_russian_model_fixture_has_qwen_reviewers_without_madlad_service(tmp_path):
    import json
    from pathlib import Path
    from soak_hub_setup import create_tree

    source = Path(__file__).resolve().parents[3] / "data/platform-e0/build-source-20261125"
    root = tmp_path / "settings"
    create_tree(source, root, "news", source / "config/app.example.json", pinned_news_russian=True)
    assert not (root / "config/translation.json").exists()
    sources = json.loads((root / "config/sources.json").read_bytes())
    assert {row["language_hint"] for row in sources["sources"]} == {"ru"}
    with pytest.raises(ValueError, match="SOAK_NEWS_MODEL_MODE_CONFLICT"):
        create_tree(source, tmp_path / "conflict", "news", source / "config/app.example.json",
                    pinned_news_models=True, pinned_news_russian=True)

def test_read_hour_against_disposable_postgres(monkeypatch):
    import os
    import psycopg
    from uuid import uuid4
    from soak_ingestion import read_hour

    dsn = os.environ.get("EDITORIAL_NEWS_TEST_DSN")
    if not dsn:
        pytest.skip("dedicated test PostgreSQL unavailable")
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "profiles"))
    from news_store import initialize
    from registry import validate_disposable_test_database

    validate_disposable_test_database(dsn, disposable_marker=os.environ.get("EDITORIAL_CONTROL_TEST_DISPOSABLE"))
    instance = "soak-measure-" + uuid4().hex[:8]
    with psycopg.connect(dsn) as db:
        initialize(db)
        with db.cursor() as cur:
            cur.execute("INSERT INTO editorial_news.observations "
                        "(instance_id, observation_id, source_id, external_id, canonical_url, title, body, text_hash,"
                        "published_at, decision, reason_codes, gate_accepted, gate_reason_codes, received_at) "
                        "SELECT %s, s::text, 'feed-' || lpad((s/10)::text,2,'0'), s::text, "
                        "%s || lpad((s/10)::text,2,'0') || '-' || (s%%10)::text, 'fixture', 'fixture', 'fixture', "
                        "%s, 'fixture', '[]', true, '[]', to_timestamp(%s) FROM generate_series(0,999) s",
                        (instance, SOURCE_ORIGIN + "/materials/soak-recipes-01-", START+3600, START+3675))
    with psycopg.connect(dsn) as db:
        actual = read_hour(db, instance, "recipes", START, 1, 60)
    assert actual["meets_ingestion_target"] and actual["detected_sources"] == 100
    assert actual["within_two_polls"] == 1000 and actual["detection_p95_seconds"] == 75


def test_hourly_finance_archive_is_independent_and_conflicting_reports_remain_flagged():
    from news_events import plan_news_observation
    from soak_feed import item_fields
    profile = {"profile":"finance", "sources":[{"source_id":"feed-00"}, {"source_id":"feed-01"}]}
    history = []
    for hour in range(72):
        current = []
        for source, item in ((0, 0), (0, 2), (1, 2)):
            token = identity("finance", hour, source, item)
            title, text = item_fields("finance", token, source, item)
            candidate = {"source_id":f"feed-{source:02}", "external_id":token,
                         "url":SOURCE_ORIGIN + "/materials/" + token, "published_at":START + hour * 3600,
                         "title":title, "text":text}
            result = plan_news_observation(profile, history + current, candidate)
            if item == 0:
                assert result["decision"] == "new_event"
                history.append({**result["observation"], "event_id":result["event_id"]})
            else:
                current.append({**result["observation"], "event_id":result["event_id"]})
                if source == 1:
                    assert result["decision"] == "conflict_review"
