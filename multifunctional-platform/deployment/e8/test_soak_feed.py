"""Verify rotating E8 inputs and the denominator of the ingestion target."""

from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET

import pytest

from soak_feed import (HOURS, PROFILES, RU_MIRROR_CASE, RU_REJECTION_CASES, SOURCES, SOURCE_ORIGIN, hour_at,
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


def test_russian_worker_fixture_has_one_candidate_and_all_three_negative_inputs():
    primary = ET.fromstring(render_feed("news", 0, START, 0, language="ru",  # noqa: S314 - trusted renderer
                                        russian_worker_fixture=True))
    secondary = ET.fromstring(render_feed("news", 1, START, 0, language="ru",  # noqa: S314 - trusted renderer
                                          russian_worker_fixture=True))
    primary_ids = [item.findtext("guid") for item in primary.findall("channel/item")]
    secondary_ids = [item.findtext("guid") for item in secondary.findall("channel/item")]

    assert primary_ids == [identity("news", 0, 0, 0)]
    assert secondary_ids == [identity("news", 0, 1, index) for index in (0, *RU_REJECTION_CASES)]
    source = primary.find("channel/item")
    mirror = secondary.find("channel/item")
    assert source.findtext("description") == mirror.findtext("description")
    assert source.findtext("title") == mirror.findtext("title")
    description = source.findtext("description")
    assert "Первого декабря" in description
    assert "каталог снимков Сатурна" in description
    assert "только снимки с учебного телескопа" in description
    assert "вымышленное сообщение" not in source.findtext("description")
    with pytest.raises(ValueError, match="SOAK_RUSSIAN_WORKER_FEED_SCOPE_INVALID"):
        render_feed("news", 0, START, 0, language="en", russian_worker_fixture=True)
    with pytest.raises(ValueError, match="SOAK_RUSSIAN_WORKER_FEED_SCOPE_INVALID"):
        render_feed("news", 2, START, 0, language="ru", russian_worker_fixture=True)


def test_russian_worker_hourly_feed_and_ingestion_agree_for_the_entire_window():
    stories = set()
    for hour in range(HOURS):
        edition = []
        for source in (0, 1):
            feed = ET.fromstring(render_feed(  # noqa: S314 - local synthetic XML
                "news", source, START, hour, language="ru", russian_worker_fixture=True,
            ))
            for item in feed.findall("./channel/item"):
                stamp = int(parsedate_to_datetime(item.findtext("pubDate")).timestamp())
                edition.append((f"feed-{source:02}", item.findtext("link"), stamp, START + hour * 3600 + 1))
                if source == 0:
                    story = (item.findtext("title"), item.findtext("description"))
                    assert story not in stories
                    stories.add(story)
        assert len(edition) == 5
        receipt = measure(edition, "news", START, hour, 60, news_russian=True, russian_worker_fixture=True)
        assert receipt["meets_ingestion_target"] and receipt["detected_items"] == 4
        assert receipt["duplicate_rows"] == 1 and receipt["detected_sources"] == 2
    assert len(stories) == HOURS


def test_russian_news_mirror_is_older_same_canonical_story_and_deduplicates(monkeypatch):
    from pathlib import Path

    profiles = Path(__file__).resolve().parents[2] / "profiles"
    monkeypatch.syspath_prepend(str(profiles))
    primary_xml = ET.fromstring(render_feed("news", 0, START, 0, language="ru"))  # noqa: S314 - trusted renderer
    mirror_xml = ET.fromstring(render_feed("news", 1, START, 0, language="ru"))  # noqa: S314 - trusted renderer
    primary = primary_xml.find("channel/item")
    mirror = mirror_xml.find("channel/item")
    assert RU_MIRROR_CASE == {"source_index": 1, "item_index": 0,
                              "reason_code": "SAME_CANONICAL_URL_ALREADY_SEEN"}
    assert primary.findtext("guid") == identity("news", 0, 0, 0)
    assert mirror.findtext("guid") == identity("news", 0, 1, 0)
    assert mirror.findtext("link") == primary.findtext("link")
    assert mirror.findtext("title") == primary.findtext("title")
    assert mirror.findtext("description") == primary.findtext("description")
    primary_time = parsedate_to_datetime(primary.findtext("pubDate")).timestamp()
    mirror_time = parsedate_to_datetime(mirror.findtext("pubDate")).timestamp()
    assert primary_time == START and mirror_time == START - 60

    from news_events import plan_news_observation
    profile = {"profile": "news", "sources": [{"source_id": "feed-00"}, {"source_id": "feed-01"}]}
    common = {"external_id": primary.findtext("guid"), "url": primary.findtext("link"),
              "title": primary.findtext("title"), "text": primary.findtext("description"),
              "published_at": primary_time}
    first = plan_news_observation(profile, [], {**common, "source_id": "feed-00"})
    assert first["decision"] == "new_event"
    mirror_plan = plan_news_observation(
        profile, [{**first["observation"], "event_id": first["event_id"]}],
        {**common, "external_id": mirror.findtext("guid"), "source_id": "feed-01",
         "published_at": mirror_time},
    )
    assert mirror_plan["decision"] == "duplicate"
    assert mirror_plan["reason_codes"] == [RU_MIRROR_CASE["reason_code"]]
    assert mirror_plan["event_id"] == first["event_id"]
    assert mirror_plan["related_observation_ids"] == [first["observation"]["observation_id"]]


def test_russian_news_mirror_is_accounted_without_inflating_unique_ingestion():
    rows = []
    for source in range(SOURCES):
        for item in range(10):
            ident = identity("news", 0, source, item)
            url_ident = identity("news", 0, 0, 0) if source == 1 and item == 0 else ident
            stamp = START - 60 if source == 1 and item == 0 else START
            rows.append((f"feed-{source:02}", f"{SOURCE_ORIGIN}/materials/{url_ident}", stamp, stamp + 5))
    receipt = measure(rows, "news", START, 0, 60, news_russian=True)
    assert receipt["expected_items"] == receipt["detected_items"] == 999
    assert receipt["missing_items"] == 0
    assert receipt["duplicate_rows"] == 1 and receipt["unexpected_rows"] == 0
    assert receipt["detected_sources"] == 100 and receipt["meets_ingestion_target"]

    mirror_url = f"{SOURCE_ORIGIN}/materials/{identity('news', 0, 0, 0)}"
    missing_mirror = [row for row in rows if not (row[0] == "feed-01" and row[1] == mirror_url)]
    assert not measure(missing_mirror, "news", START, 0, 60, news_russian=True)["meets_ingestion_target"]
    unrelated_url = f"{SOURCE_ORIGIN}/materials/{identity('news', 0, 0, 1)}"
    wrong_duplicate = list(missing_mirror)
    wrong_duplicate.append(next(row for row in missing_mirror
                                if row[0] == "feed-00" and row[1] == unrelated_url))
    wrong_receipt = measure(wrong_duplicate, "news", START, 0, 60, news_russian=True)
    assert wrong_receipt["duplicate_rows"] == 1 and not wrong_receipt["meets_ingestion_target"]
    swapped_timestamps = [
        (source, url, START - 60 if source == "feed-00" else START, received)
        if url == mirror_url and source in {"feed-00", "feed-01"}
        else (source, url, stamp, received)
        for source, url, stamp, received in rows
    ]
    assert not measure(swapped_timestamps, "news", START, 0, 60,
                       news_russian=True)["meets_ingestion_target"]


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
    from news_filter import evaluate_news_candidate
    from soak_feed import RU_NEWS_TOPIC, item_fields
    from soak_seed import fixture_config

    templates = Path(__file__).resolve().parents[2] / "profiles/examples"
    default = fixture_config(template_dir=templates, instance="e8-news-en", profile="news", source_count=1)
    russian = fixture_config(template_dir=templates, instance="e8-news-ru", profile="news", source_count=1,
                             news_russian=True)
    assert default["topics"]["languages"] == ["en"]
    assert default["topics"]["include"] == ["observatory"]
    assert default["pipeline"]["translation"] == "when_needed"
    assert russian["topics"]["languages"] == ["ru"]
    assert russian["topics"]["include"] == [RU_NEWS_TOPIC]
    title, text = item_fields("news", identity("news", 0, 0, 0), 0, 0, language="ru")
    assert evaluate_news_candidate(russian, {
        "source_id": "feed-00", "title": title, "text": text, "language": "ru", "published_at": START,
    }, now=START)["accepted"]
    assert russian["pipeline"] == {"translation": "none", "independent_review": "required"}
    paired_russian = fixture_config(template_dir=templates, instance="e8-news-ru-pair", profile="news",
                                    source_count=2, news_russian=True)
    assert paired_russian["freshness"]["poll_concurrency"] == 1
    assert russian["sources"][0]["collector"]["language_hint"] == "ru"
    with pytest.raises(ValueError, match="SOAK_RU_NEWS_PROFILE_REQUIRED"):
        fixture_config(template_dir=templates, instance="e8-recipes-ru", profile="recipes", news_russian=True)


def test_russian_model_fixture_has_qwen_reviewers_without_madlad_service(tmp_path):
    import json
    from pathlib import Path
    from max_postiz_agent.config import Settings
    from soak_feed import RU_NEWS_TOPIC
    from soak_hub_setup import create_tree

    source = Path(__file__).resolve().parents[3] / "data/platform-e0/build-source-20261125"
    root = tmp_path / "settings"
    create_tree(source, root, "news", source / "config/app.example.json", pinned_news_russian=True)
    assert not (root / "config/translation.json").exists()
    editor_prompt = Path("prompts/EDITOR_AGENT_PROMPT.md")
    evidence_rules = Path(__file__).resolve().parents[2] / "prompts/NEWS_MODEL_EVIDENCE.md"
    assert (root / editor_prompt).read_bytes() == evidence_rules.read_bytes()
    settings = Settings.load(root)
    assert settings.channel("main")["include_topics"] == [RU_NEWS_TOPIC]
    assert settings.channel("main")["name"] == "Новости Санкт-Петербурга"
    assert settings.channel("main")["publication"]["max_chars"] == 360
    assert settings.app["opencode"]["task_timeout_seconds"] == 900
    sources = json.loads((root / "config/sources.json").read_bytes())
    assert {row["language_hint"] for row in sources["sources"]} == {"ru"}
    assert all(row["article_url_policy"] == {
        "origin": "https://93.184.216.34", "path_prefixes": ["/materials/"]
    } for row in sources["sources"])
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
