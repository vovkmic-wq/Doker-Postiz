"""Per-source rate limiting and bounded retry planning tests."""

import json
from datetime import UTC, datetime
from email.utils import format_datetime
from pathlib import Path

import pytest

from source_polling import poll_due, record_poll_outcome, source_poll_policy


ROOT = Path(__file__).parent


def test_source_override_is_bounded_and_does_not_enable_source():
    profile = json.loads((ROOT / "examples" / "news.json").read_text(encoding="utf-8"))
    source = {
        "source_id": "source-a",
        "enabled": False,
        "collector": {
            "polling": {
                "min_interval_seconds": 600,
                "backoff_base_seconds": 45,
                "backoff_max_seconds": 900,
            }
        },
    }
    profile["sources"] = [source]
    assert source_poll_policy(profile, source) == {
        "min_interval_seconds": 600,
        "backoff_base_seconds": 45,
        "backoff_max_seconds": 900,
    }
    assert source["enabled"] is False


def test_backoff_is_exponential_bounded_and_rate_limit_is_respected():
    policy = {"min_interval_seconds": 60, "backoff_base_seconds": 30, "backoff_max_seconds": 180}
    state = {}
    delays = []
    for _ in range(5):
        state = record_poll_outcome(
            policy, state, outcome="failure", now=1000, error_code="SOURCE_HTTP_503"
        )
        delays.append(state["backoff_seconds"])
    assert delays == [60, 60, 120, 180, 180]
    assert state["consecutive_failures"] == 5
    assert poll_due(state, now=1179)["due"] is False
    assert poll_due(state, now=1180)["due"] is True
    assert state["last_error_code"] == "SOURCE_HTTP_503"


@pytest.mark.parametrize(
    "retry_after,expected",
    [
        ("600", 300),
        ("invalid", 60),
        ("Thu, 01 Jan 1970 00:30:00 GMT", 300),
    ],
)
def test_retry_after_is_parsed_and_capped(retry_after, expected):
    policy = {"min_interval_seconds": 60, "backoff_base_seconds": 30, "backoff_max_seconds": 300}
    state = record_poll_outcome(policy, {}, outcome="failure", now=1000, retry_after=retry_after)
    assert state["backoff_seconds"] == expected


def test_success_and_not_modified_reset_failures():
    policy = {"min_interval_seconds": 60, "backoff_base_seconds": 30, "backoff_max_seconds": 300}
    failed = record_poll_outcome(policy, {}, outcome="failure", now=1000)
    success = record_poll_outcome(policy, failed, outcome="not_modified", now=1100)
    assert success["consecutive_failures"] == 0
    assert success["last_success_at"] == 1100
    assert success["next_poll_at"] == 1160
    assert poll_due(success, now=1159)["delay_seconds"] == 1
    assert failed["consecutive_failures"] == 1


def test_retry_after_http_date_uses_utc_wall_clock():
    policy = {"min_interval_seconds": 60, "backoff_base_seconds": 30, "backoff_max_seconds": 600}
    now = datetime(2026, 11, 26, 12, 0, tzinfo=UTC).timestamp()
    retry_at = datetime(2026, 11, 26, 12, 5, tzinfo=UTC)
    result = record_poll_outcome(
        policy, {}, outcome="failure", now=now, retry_after=format_datetime(retry_at, usegmt=True)
    )
    assert result["backoff_seconds"] == 300

def test_first_poll_has_no_historical_lag():
    now = 1795763734
    for initial in ({}, {"next_poll_at": 0}):
        assert poll_due(initial, now=now)["lag_seconds"] == 0
        assert poll_due(initial, now=now)["due"]
    assert poll_due({"next_poll_at": now - 17}, now=now)["lag_seconds"] == 17
