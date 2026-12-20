"""Synthetic Inbox events share the RSS event history without real deliveries."""

import pytest

from max_postiz_agent.db import Inbox
from news_events import plan_news_observation
from news_inbox import inbox_candidate

TEXT = "В Петербурге открыли новый автобусный маршрут"
NOW = 1798000000


def event(platform):
    if platform == "telegram":
        payload = {
            "update_id": 1,
            "channel_post": {
                "chat": {"id": -123, "type": "channel", "username": "district"},
                "message_id": 29,
                "text": TEXT,
                "date": NOW,
            },
        }
    else:
        payload = {
            "update_type": "message_created",
            "message": {
                "recipient": {"chat_id": -123},
                "body": {"mid": "mid.29", "text": TEXT},
                "url": "https://max.ru/district/xyz",
                "timestamp": NOW * 1000,
            },
        }
    return Inbox(platform=platform, event_key="1", processed=False, payload=payload)


def source(platform):
    return {
        "source_id": "district-" + platform,
        "kind": platform,
        "external_chat_id": "-123",
        "url": "https://" + ("t.me" if platform == "telegram" else "max.ru") + "/district",
    }


@pytest.mark.parametrize("platform", ["telegram", "max"])
def test_repeat_and_rss_mirror(platform):
    row = event(platform)
    route = source(platform)
    candidate = inbox_candidate(row, route)
    assert candidate["published_at"] == NOW
    assert candidate["url"] == route["url"] + ("/29" if platform == "telegram" else "/xyz")
    assert not row.processed
    profile = {"profile": "news", "sources": [route, source("rss")]}
    first = plan_news_observation(profile, [], candidate)
    history = [dict(first["observation"], event_id=first["event_id"])]
    assert plan_news_observation(profile, history, candidate)["decision"] == "duplicate"
    mirror = dict(
        candidate, source_id="district-rss", url="https://example.org/news/1", external_id="rss1"
    )
    matched = plan_news_observation(profile, history, mirror)
    assert matched["event_id"] == first["event_id"]
    assert matched["decision"] == "confirmation_unverified"


@pytest.mark.parametrize("platform", ["telegram", "max"])
def test_reject_wrong_channel_or_changed_link(platform):
    for change in (
        {"external_chat_id": "-999"},
        {"url": source(platform)["url"] + "2"},
        {"kind": "rss"},
        {"url": "https://example.org/district"},
    ):
        with pytest.raises(ValueError):
            inbox_candidate(event(platform), {**source(platform), **change})


def test_reject_invalid_message_identity():
    row = event("telegram")
    row.payload["channel_post"]["message_id"] = True
    with pytest.raises(ValueError):
        inbox_candidate(row, source("telegram"))
    row = event("max")
    row.payload["message"]["url"] += "?next=unsafe"
    with pytest.raises(ValueError):
        inbox_candidate(row, source("max"))


@pytest.mark.parametrize("key", ["channel_post", "edited_channel_post"])
def test_telegram_preserves_edit_time_without_refreshing_publication(key):
    row = event("telegram")
    msg = row.payload.pop("channel_post")
    row.payload[key] = msg
    msg["edit_date"] = NOW + 60
    candidate = inbox_candidate(row, source("telegram"))
    assert candidate["published_at"] == NOW
    assert candidate["updated_at"] == NOW + 60
    for invalid in (True, NOW - 1, "123", 253402300800):
        msg["edit_date"] = invalid
        with pytest.raises(ValueError, match="NEWS_INBOX_TIMESTAMP_INVALID"):
            inbox_candidate(row, source("telegram"))
