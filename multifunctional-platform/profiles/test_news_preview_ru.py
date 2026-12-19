"""Synthetic, database-free tests for the NEWS RU preview language gate."""

from datetime import datetime, timezone
import hashlib

import pytest

from news_preview import preview_news_item
from news_store import NewsStoreError
from source_observation import build_source_observation


NOW = 1_795_913_100.0
INSTANCE = "news-preview-ru-fixture"
SOURCE_ID = "allowed-ru-feed"
SOURCE_URL = "https://fixture.invalid/rss"
EVIDENCE = "a" * 64
BODY_RU = (
    "Российские исследователи сообщили о новом научном наблюдении. "
    "Команда проверит данные и опубликует подробные результаты после завершения анализа."
)


class FakeCursor:
    def __init__(self, observation_row, poll_row, pages):
        self.observation_row = observation_row
        self.poll_row = poll_row
        self.pages = pages
        self.query = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params):
        if "FROM editorial_news.observations o" in sql:
            assert params[:2] == (INSTANCE, "synthetic-observation")
            self.recheck = params[2]
            self.observation_sql = sql
            self.query = 1
        elif "FROM editorial_news.source_poll_events" in sql:
            assert params == (INSTANCE, SOURCE_ID, NOW - 120)
            self.query = 2
        elif "FROM editorial_news.source_observations" in sql:
            assert params == (INSTANCE, SOURCE_ID, NOW - 120)
            self.query = 3
        else:
            raise AssertionError("preview attempted an unexpected SQL query")

    def fetchone(self):
        assert self.query == 1
        return self.observation_row

    def fetchall(self):
        if self.query == 2:
            return [self.poll_row]
        assert self.query == 3
        return self.pages


class FakeEvents:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor


def _preview_fixture(
    title,
    body,
    *,
    language_hint="auto",
    source_url=SOURCE_URL,
    article_url=SOURCE_URL,
    topics_include=None,
    topics_places=None,
):
    raw_digest = hashlib.sha256(b"synthetic captured source page").hexdigest()
    rights = {"status": "verified", "basis": "synthetic source terms",
              "evidence_hashes": [EVIDENCE]}
    fetched_at = datetime.fromtimestamp(NOW - 120, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    page = build_source_observation(
        instance_id=INSTANCE, source_id=SOURCE_ID, cursor=None, url=source_url,
        fetched_at=fetched_at, raw_sha256=raw_digest, parser_version="synthetic-rss-v1",
        rights=rights, completeness="complete",
    )
    source = {
        "source_id": SOURCE_ID,
        "url": source_url,
        "collector": {"language_hint": language_hint},
        "rights": {**rights, "allowed_uses": ["summary"]},
    }
    profile = {
        "instance_id": INSTANCE,
        "profile": "news",
        "state": "paused",
        "topics": {
            "include": topics_include if topics_include is not None else ["наука"],
            "exclude": [],
            "languages": ["ru"],
            "places": topics_places if topics_places is not None else [],
        },
        "sources": [source],
        "pipeline": {"translation": "none", "independent_review": "required"},
        "freshness": {"max_publish_age_seconds": 3600},
        "profile_options": {"event_clustering": True},
    }
    observation_row = (
        SOURCE_ID, "synthetic-article", article_url, title, body, NOW - 60, None,
        "synthetic-event", NOW - 120, NOW,
    )
    poll_row = ("synthetic-poll", "b" * 64, "success")
    events = FakeEvents(FakeCursor(observation_row, poll_row, [(raw_digest, page)]))
    record = {"config": profile, "revision": 7}
    return events, record, raw_digest


def test_preview_accepts_exact_47news_296955_with_lenoblast_topic_and_place():
    title = "Избранный избранному металлолом не прощает"
    body = (
        "Депутаты двух районов Ленобласти разошлись во взглядах на тонны старого железа. "
        "К спору подключился Следственный комитет. На одного депутата может стать меньше."
    )
    article_url = "https://47news.ru/articles/296955/"
    events, record, raw_digest = _preview_fixture(
        title,
        body,
        source_url="https://47news.ru/rss/",
        article_url=article_url,
        topics_include=["депутаты"],
        topics_places=["Ленобласти"],
    )

    item, evidence = preview_news_item(events, record, 7, "synthetic-observation")

    assert item.title == title
    assert item.text == body
    assert item.url == article_url
    assert item.language == "ru"
    assert evidence["raw_sha256"] == [raw_digest]


def test_title_recheck_keeps_provenance_and_requires_only_one_specific_refusal():
    events, record, raw_digest = _preview_fixture("Петербург: наука — новое наблюдение", BODY_RU)
    _, original = preview_news_item(events, record, 7, "synthetic-observation")
    _, reviewed = preview_news_item(events, record, 7, "synthetic-observation", recheck_title=True)
    sql = events.cursor().observation_sql
    assert events.cursor().recheck is True
    assert "NOT gate_accepted" in sql and "sibling.event_id=o.event_id" in sql
    assert "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN" in sql and "gate_reason_codes=" in sql
    assert reviewed["recheck"] == "news-ru-title-uncertain-v1"
    assert reviewed["raw_sha256"] == [raw_digest]
    assert reviewed["evidence_sha256"] != original["evidence_sha256"]
    record["config"]["pipeline"]["translation"] = "when_needed"
    with pytest.raises(NewsStoreError, match="NEWS_RU_NO_TRANSLATION_PROFILE_REQUIRED"):
        preview_news_item(events, record, 7, "synthetic-observation", recheck_title=True)


def test_preview_accepts_russian_material_and_returns_source_provenance():
    events, record, raw_digest = _preview_fixture("Петербург: наука — новое наблюдение", BODY_RU)

    item, evidence = preview_news_item(events, record, 7, "synthetic-observation")

    assert item.language == "ru"
    assert item.title == "Петербург: наука — новое наблюдение"
    assert item.text == BODY_RU
    assert evidence["raw_sha256"] == [raw_digest]
    assert evidence["evidence_sha256"]


def test_preview_rejects_legacy_any_token_mode_outside_ru_only_profile():
    events, record, _raw_digest = _preview_fixture(
        "Петербург: новая новость", BODY_RU, topics_include=["Санкт-Петербург"],
    )
    record["config"]["profile_options"]["topic_match_mode"] = "any_token"
    record["config"]["topics"]["languages"] = ["ru", "en"]
    record["config"]["pipeline"]["translation"] = "when_needed"

    with pytest.raises(ValueError, match="TOPIC_MATCH_MODE_INVALID"):
        preview_news_item(events, record, 7, "synthetic-observation")


@pytest.mark.parametrize(("title", "body", "language_hint", "reason"), [
    ("Наука сегодня", "Короткий текст.", "auto", "NEWS_RU_MATERIAL_TOO_SHORT"),
    ("Петербург: наука — новое наблюдение", BODY_RU + " English words mixed into this story." * 2,
     "auto", "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"),
    ("Science: new observation", "Scientists shared an important scientific discovery today.",
     "auto", "NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED"),
    ("Science: new observation", "Scientists shared an important scientific discovery today.",
     "ru", "NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED"),
])
def test_preview_rejects_short_mixed_or_non_russian_text_before_preparation(title, body, language_hint, reason):
    events, record, _raw_digest = _preview_fixture(title, body, language_hint=language_hint)

    with pytest.raises(NewsStoreError, match=reason):
        preview_news_item(events, record, 7, "synthetic-observation")

@pytest.mark.parametrize("scenario", ["valid", "duplicate-terms", "missing-receipt", "raw-hash-mismatch"])
@pytest.mark.parametrize("region", [None, "78", "47"])
def test_preview_preserves_terms_evidence_and_requires_one_bound_receipt(scenario, region):
    from source_observation import TERMS_47NEWS_FORMAT, TERMS_47NEWS_URL

    source_url = "https://47news.ru/rss/"
    article_url = "https://47news.ru/articles/296955/"
    terms_url, terms_format = TERMS_47NEWS_URL, TERMS_47NEWS_FORMAT
    if region:
        terms_format = "mchs-regional-cc-by-v1"
        terms_url = f"https://{region}.mchs.gov.ru/deyatelnost/press-centr/novosti"
        source_url = terms_url + "/rss"
        article_url = terms_url + "/123"
    events, record, raw_digest = _preview_fixture(
        "Избранный избранному металлолом не прощает",
        "Депутаты двух районов Ленобласти разошлись во взглядах на тонны старого железа. "
        "К спору подключился Следственный комитет. На одного депутата может стать меньше.",
        source_url=source_url, article_url=article_url,
        topics_include=["депутаты"], topics_places=["Ленобласти"],
    )
    terms_pin, terms_raw = "c" * 64, "d" * 64
    rights = record["config"]["sources"][0]["rights"]
    rights.update(license_url=terms_url, license_terms_format=terms_format,
                  license_terms_sha256=terms_pin, evidence_hashes=[EVIDENCE, terms_pin])
    feed = build_source_observation(
        instance_id=INSTANCE, source_id=SOURCE_ID, cursor=None, url=source_url,
        fetched_at="2026-11-29T11:58:00Z", raw_sha256=raw_digest,
        parser_version="synthetic-rss-v1", rights=rights, completeness="complete",
    )
    terms = build_source_observation(
        instance_id=INSTANCE, source_id=SOURCE_ID, cursor=None, url=terms_url,
        fetched_at=feed["fetched_at"], raw_sha256=terms_raw, parser_version="synthetic-rss-v1",
        rights=rights, completeness="complete",
        license_terms={"format": terms_format, "sha256": terms_pin},
    )
    receipt_id = "sha256:" + "e" * 64
    terms_receipt_id = None if scenario == "missing-receipt" else receipt_id
    terms_digest = "f" * 64 if scenario == "raw-hash-mismatch" else terms_raw
    terms_row = (terms_digest, terms, "terms-asset", 320, 3, terms_receipt_id)
    events.cursor().pages = [(raw_digest, feed, "feed-asset", 200, 1, receipt_id), terms_row]
    if scenario == "duplicate-terms":
        events.cursor().pages.append(terms_row)
    if scenario != "valid":
        expected = ("NEWS_PREVIEW_PROVENANCE_CHANGED" if scenario == "raw-hash-mismatch"
                    else "NEWS_PREVIEW_RAW_UNAVAILABLE")
        with pytest.raises(NewsStoreError, match=expected):
            preview_news_item(events, record, 7, "synthetic-observation")
        return

    item, evidence = preview_news_item(events, record, 7, "synthetic-observation")
    assert item.url == article_url
    assert evidence["raw_sha256"] == [raw_digest]
    assert evidence["license_terms_format"] == terms_format
    assert evidence["license_terms_sha256"] == terms_pin
    assert evidence["license_terms_raw_sha256"] == terms_raw
