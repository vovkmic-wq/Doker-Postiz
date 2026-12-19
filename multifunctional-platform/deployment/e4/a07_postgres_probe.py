"""Run the NEWS A07 persistence path against an isolated PostgreSQL fixture."""

from __future__ import annotations

import json
import os
from pathlib import Path
import time

import psycopg

from news_store import initialize, record_candidate


class _RollbackFixture(Exception):
    """Roll back all synthetic schema and rows after the assertions finish."""


def _profile() -> dict:
    """Build the same paused, source-disabled fixture used by the A07 DB test."""
    value = json.loads(
        (Path("/run/profiles/examples/news.json")).read_text(encoding="utf-8")
    )
    value["instance_id"] = "news-a07-three-sources"
    value["topics"]["include"] = ["central bank"]
    base = {
        "source_id": "source-a",
        "kind": "rss",
        "url": "https://feed-a.example.test/rss",
        "enabled": False,
        "collector": {"max_items_per_run": 10, "language_hint": "en", "full_text": False},
        "rights": {
            "status": "verified",
            "basis": "synthetic test grant",
            "evidence_hashes": ["b" * 64],
            "allowed_uses": ["summary"],
        },
        "publisher_group": "agency-a",
        "publisher_group_evidence_hash": "a" * 64,
    }
    value["sources"] = [
        base,
        {
            **base,
            "source_id": "source-b",
            "url": "https://feed-b.example.test/rss",
            "publisher_group": "agency-b",
            "publisher_group_evidence_hash": "c" * 64,
        },
        {
            **base,
            "source_id": "source-c",
            "url": "https://feed-c.example.test/rss",
            "publisher_group": "agency-c",
            "publisher_group_evidence_hash": "d" * 64,
        },
    ]
    return value


def _candidate(source_id: str = "source-a", url: str = "https://article.example.test/story", **updates) -> dict:
    """Build one synthetic English observation with a current timestamp."""
    value = {
        "source_id": source_id,
        "external_id": "fixture-1",
        "url": url,
        "title": "Central bank statement",
        "text": "Officials discuss current policy.",
        "language": "en",
        "published_at": time.time() - 60,
    }
    value.update(updates)
    return value


def run() -> dict:
    """Exercise A07 in one disposable DB transaction and leave no rows behind."""
    dsn = os.environ.get("EDITORIAL_NEWS_TEST_DSN", "")
    if not dsn:
        raise RuntimeError("TEST_DSN_REQUIRED")
    with psycopg.connect(dsn, connect_timeout=5) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            database = cursor.fetchone()[0].lower()
        if not database.endswith(("_test", "_fixture")):
            raise RuntimeError("DISPOSABLE_DATABASE_REQUIRED")

        receipt = None
        try:
            with connection.transaction():
                initialize(connection)
                config = _profile()
                first_candidate = _candidate()
                first = record_candidate(
                    connection, profile=config, candidate=first_candidate
                )
                replay = record_candidate(
                    connection, profile=config, candidate=first_candidate
                )
                second_item = _candidate(
                    "source-b", "https://agency-b.example.test/central-bank"
                )
                second_item["external_id"] = "fixture-b"
                second = record_candidate(
                    connection, profile=config, candidate=second_item
                )
                third_item = _candidate(
                    "source-c", "https://agency-c.example.test/central-bank"
                )
                third_item["external_id"] = "fixture-c"
                third = record_candidate(
                    connection, profile=config, candidate=third_item
                )

                changed = _candidate(
                    text="Officials published a revised central bank policy statement."
                )
                changed["updated_at"] = first["observation"]["published_at"] + 60
                update = record_candidate(
                    connection, profile=config, candidate=changed
                )

                stale = _candidate()
                stale["published_at"] = (
                    time.time() - config["freshness"]["max_publish_age_seconds"] - 1
                )
                expired = record_candidate(
                    connection, profile=config, candidate=stale
                )

                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT count(DISTINCT event_id), count(*) "
                        "FROM editorial_news.observations WHERE instance_id=%s",
                        (config["instance_id"],),
                    )
                    event_count, observation_count = cursor.fetchone()

                assert first["decision"] == "new_event" and first["persisted"] is True
                assert replay["decision"] == "duplicate" and replay["persisted"] is False
                assert second["decision"] == "independent_confirmation"
                assert third["decision"] == "independent_confirmation"
                assert {first["event_id"], second["event_id"], third["event_id"]} == {
                    first["event_id"]
                }
                assert third["independent_publisher_groups"] == [
                    "agency-a", "agency-b", "agency-c"
                ]
                assert update["decision"] == "possible_update"
                assert update["event_id"] == first["event_id"]
                assert first["observation"]["observation_id"] in update[
                    "related_observation_ids"
                ]
                assert expired["gate"]["accepted"] is False
                assert "CANDIDATE_STALE" in expired["gate"]["reason_codes"]
                assert expired["eligible_for_preparation"] is False
                assert expired["persisted"] is True
                assert (event_count, observation_count) == (1, 5)
                receipt = {
                    "schema": "e4-a07-postgres/v1",
                    "state": "passed",
                    "package_version": "0.15.28",
                    "database_disposable": True,
                    "observations": observation_count,
                    "event_clusters": event_count,
                    "duplicate_suppressed": True,
                    "independent_publishers": 3,
                    "update_review_linked": True,
                    "stale_candidate_persisted_but_blocked": True,
                    "preparation_eligible": False,
                    "external_actions": 0,
                }
                raise _RollbackFixture
        except _RollbackFixture:
            pass
        assert receipt is not None
        return receipt


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, separators=(",", ":")))
