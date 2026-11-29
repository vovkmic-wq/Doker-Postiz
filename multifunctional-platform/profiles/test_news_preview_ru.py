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
            assert params == (INSTANCE, "synthetic-observation")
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


def _preview_fixture(title, body, *, language_hint="auto"):
    raw_digest = hashlib.sha256(b"synthetic captured source page").hexdigest()
    rights = {"status": "verified", "basis": "synthetic source terms",
              "evidence_hashes": [EVIDENCE]}
    fetched_at = datetime.fromtimestamp(NOW - 120, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    page = build_source_observation(
        instance_id=INSTANCE, source_id=SOURCE_ID, cursor=None, url=SOURCE_URL,
        fetched_at=fetched_at, raw_sha256=raw_digest, parser_version="synthetic-rss-v1",
        rights=rights, completeness="complete",
    )
    source = {
        "source_id": SOURCE_ID,
        "url": SOURCE_URL,
        "collector": {"language_hint": language_hint},
        "rights": {**rights, "allowed_uses": ["summary"]},
    }
    profile = {
        "instance_id": INSTANCE,
        "profile": "news",
        "state": "paused",
        "topics": {"include": ["наука"], "exclude": [], "languages": ["ru"]},
        "sources": [source],
        "pipeline": {"translation": "none", "independent_review": "required"},
        "freshness": {"max_publish_age_seconds": 3600},
        "profile_options": {"event_clustering": True},
    }
    observation_row = (
        SOURCE_ID, "synthetic-article", SOURCE_URL, title, body, NOW - 60, None,
        "synthetic-event", NOW - 120, NOW,
    )
    poll_row = ("synthetic-poll", "b" * 64, "success")
    events = FakeEvents(FakeCursor(observation_row, poll_row, [(raw_digest, page)]))
    record = {"config": profile, "revision": 7}
    return events, record, raw_digest


def test_preview_accepts_russian_material_and_returns_source_provenance():
    events, record, raw_digest = _preview_fixture("Наука: новое наблюдение", BODY_RU)

    item, evidence = preview_news_item(events, record, 7, "synthetic-observation")

    assert item.language == "ru"
    assert item.title == "Наука: новое наблюдение"
    assert item.text == BODY_RU
    assert evidence["raw_sha256"] == [raw_digest]
    assert evidence["evidence_sha256"]


@pytest.mark.parametrize(("title", "body", "language_hint", "reason"), [
    ("Наука сегодня", "Короткий текст.", "auto", "NEWS_RU_MATERIAL_TOO_SHORT"),
    ("Наука: новое наблюдение", BODY_RU + " English words mixed into this story." * 2,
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
