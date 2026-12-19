"""Read-only snapshot tests; SQL fixtures never connect to a real database."""

import json
from pathlib import Path

import pytest

from news_poll_snapshot import EMPTY_POLL_STATE, load_source_poll_snapshot
from news_store import NewsStoreError


ROOT = Path(__file__).parent


def profile():
    value = json.loads((ROOT / "examples" / "news.json").read_text(encoding="utf-8"))
    value["instance_id"] = "news-snapshot-fixture"
    value["sources"] = [{
        "source_id": "source-a", "kind": "rss", "url": "https://feed.example.test/rss",
        "enabled": False,
        "collector": {"max_items_per_run": 10, "language_hint": "en", "full_text": False},
        "rights": {"status": "verified", "basis": "fixture", "evidence_hashes": ["b" * 64],
                   "allowed_uses": ["summary"]},
        "publisher_group": "agency-a", "publisher_group_evidence_hash": "a" * 64,
    }]
    return value


class Cursor:
    def __init__(self, row):
        self.row = row
        self.query = None
        self.params = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params):
        self.query, self.params = query, params

    def fetchone(self):
        return self.row


class Connection:
    def __init__(self, row):
        self.sql = Cursor(row)

    def cursor(self):
        return self.sql


def test_missing_rows_are_revision_zero_and_keep_profile_paused():
    connection = Connection((None, None, None, None))
    result = load_source_poll_snapshot(connection, profile=profile(), source_id="source-a")
    assert result["cursor"] is None and result["cursor_revision"] == 0
    assert result["poll_state"] == EMPTY_POLL_STATE and result["poll_revision"] == 0
    assert connection.sql.params == ("news-snapshot-fixture", "source-a")
    assert "LEFT JOIN editorial_news.source_cursors" in connection.sql.query
    assert "LEFT JOIN editorial_news.source_poll_state" in connection.sql.query


def test_existing_state_is_returned_without_mutation():
    state = {"etag": '"v2"'}
    poll = {"consecutive_failures": 1, "last_attempt_at": 100.0,
            "last_success_at": None, "next_poll_at": 130.0,
            "last_error_code": "SOURCE_HTTP_503", "last_outcome": "failure",
            "backoff_seconds": 30}
    connection = Connection((state, 4, poll, 2))
    result = load_source_poll_snapshot(connection, profile=profile(), source_id="source-a")
    assert result["cursor"] == state and result["cursor_revision"] == 4
    assert result["poll_state"] == poll and result["poll_revision"] == 2


@pytest.mark.parametrize("source_id", ["missing", ""])
def test_unconfigured_source_is_rejected_before_database_read(source_id):
    connection = Connection(None)
    with pytest.raises(NewsStoreError, match="SOURCE_SNAPSHOT_SCOPE_INVALID"):
        load_source_poll_snapshot(connection, profile=profile(), source_id=source_id)
    assert connection.sql.query is None


def test_invalid_persisted_poll_state_fails_closed():
    connection = Connection((None, None, {"last_outcome": "failure"}, 1))
    with pytest.raises(NewsStoreError, match="SOURCE_POLL_STATE_INVALID"):
        load_source_poll_snapshot(connection, profile=profile(), source_id="source-a")


@pytest.mark.parametrize("changes", [
    {"consecutive_failures": True},
    {"last_attempt_at": float("nan")},
    {"last_attempt_at": 10**1000},
    {"next_poll_at": "later"},
    {"last_error_code": "unsafe code"},
    {"backoff_seconds": 0},
])
def test_invalid_poll_state_values_fail_closed(changes):
    state = {"consecutive_failures": 1, "last_attempt_at": 100.0,
             "last_success_at": None, "next_poll_at": 130.0,
             "last_error_code": "SOURCE_HTTP_503", "last_outcome": "failure",
             "backoff_seconds": 30}
    state.update(changes)
    connection = Connection((None, None, state, 1))
    with pytest.raises(NewsStoreError, match="SOURCE_POLL_STATE_INVALID"):
        load_source_poll_snapshot(connection, profile=profile(), source_id="source-a")


def test_unhashable_outcome_is_reported_as_invalid_state():
    state = {"consecutive_failures": 0, "last_attempt_at": 100.0,
             "last_success_at": 100.0, "next_poll_at": 200.0,
             "last_error_code": None, "last_outcome": ["success"]}
    connection = Connection((None, None, state, 1))
    with pytest.raises(NewsStoreError, match="SOURCE_POLL_STATE_INVALID"):
        load_source_poll_snapshot(connection, profile=profile(), source_id="source-a")
