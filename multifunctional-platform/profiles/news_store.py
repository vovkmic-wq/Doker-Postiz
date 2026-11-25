"""Append-only per-instance PostgreSQL persistence for NEWS event observations."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from news_events import MAX_HISTORY, canonical_news_url, plan_news_observation
from news_filter import evaluate_news_candidate
from validate_profiles import validate_profile


SCHEMA_VERSION = 2
SCHEMA_META_DDL = """
CREATE SCHEMA IF NOT EXISTS editorial_news;
CREATE TABLE IF NOT EXISTS editorial_news.schema_meta (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    version integer NOT NULL,
    ddl_sha256 text NOT NULL,
    initialized_at timestamptz NOT NULL DEFAULT now()
);
"""
DDL = """
CREATE TABLE IF NOT EXISTS editorial_news.events (
    instance_id text NOT NULL,
    event_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, event_id)
);
CREATE TABLE IF NOT EXISTS editorial_news.observations (
    instance_id text NOT NULL,
    observation_id text NOT NULL,
    event_id text,
    source_id text NOT NULL,
    external_id text NOT NULL,
    canonical_url text NOT NULL,
    title text NOT NULL,
    body text NOT NULL,
    text_hash text NOT NULL,
    published_at double precision NOT NULL,
    updated_at double precision,
    publisher_group text,
    publisher_group_evidence_hash text,
    decision text NOT NULL,
    reason_codes jsonb NOT NULL,
    gate_accepted boolean NOT NULL,
    gate_reason_codes jsonb NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, observation_id),
    FOREIGN KEY (instance_id, event_id)
      REFERENCES editorial_news.events(instance_id, event_id)
);
CREATE INDEX IF NOT EXISTS news_observations_recent
    ON editorial_news.observations(instance_id, published_at DESC);
CREATE INDEX IF NOT EXISTS news_observations_url
    ON editorial_news.observations(instance_id, canonical_url, received_at DESC);
CREATE INDEX IF NOT EXISTS news_observations_source_external
    ON editorial_news.observations(instance_id, source_id, external_id, received_at DESC);
CREATE OR REPLACE FUNCTION editorial_news.reject_history_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'NEWS_HISTORY_IMMUTABLE';
END;
$$;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'news_events_immutable'
                   AND tgrelid = 'editorial_news.events'::regclass) THEN
        CREATE TRIGGER news_events_immutable
        BEFORE UPDATE OR DELETE ON editorial_news.events
        FOR EACH ROW EXECUTE FUNCTION editorial_news.reject_history_mutation();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'news_observations_immutable'
                   AND tgrelid = 'editorial_news.observations'::regclass) THEN
        CREATE TRIGGER news_observations_immutable
        BEFORE UPDATE OR DELETE ON editorial_news.observations
        FOR EACH ROW EXECUTE FUNCTION editorial_news.reject_history_mutation();
    END IF;
END;
$$;
"""


class NewsStoreError(ValueError):
    """Stable error from the per-instance NEWS observation store."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def ddl_sha256() -> str:
    return hashlib.sha256((SCHEMA_META_DDL + "\n" + DDL).encode("utf-8")).hexdigest()


def initialize(connection) -> None:
    """Create or verify the exact NEWS schema; changes require an explicit migration."""
    digest = ddl_sha256()
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended('editorial_news_schema', 0))"
            )
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_news.schema_meta WHERE singleton=true"
            )
            existing = cursor.fetchone()
            if existing and existing != (SCHEMA_VERSION, digest):
                raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")
            if existing is None:
                cursor.execute("SELECT to_regclass('editorial_news.events')")
                if cursor.fetchone()[0] is not None:
                    raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")
            cursor.execute(DDL)
            if existing is None:
                cursor.execute(
                    "INSERT INTO editorial_news.schema_meta(singleton, version, ddl_sha256) "
                    "VALUES (true, %s, %s)",
                    (SCHEMA_VERSION, digest),
                )


def _row_to_history(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "event_id": row[0], "observation_id": row[1], "source_id": row[2],
        "external_id": row[3], "url": row[4], "title": row[5], "text": row[6],
        "text_hash": row[7], "published_at": row[8], "updated_at": row[9],
        "publisher_group": row[10], "publisher_group_evidence_hash": row[11],
    }


def _history(cursor, instance_id: str, candidate: dict[str, Any]) -> list[dict[str, Any]]:
    url = canonical_news_url(candidate.get("url", ""))
    published_at = float(candidate["published_at"])
    cursor.execute(
        "SELECT event_id, observation_id, source_id, external_id, canonical_url, title, body, "
        "text_hash, published_at, updated_at, publisher_group, publisher_group_evidence_hash "
        "FROM editorial_news.observations "
        "WHERE instance_id=%s AND (canonical_url=%s OR (source_id=%s AND external_id=%s)) "
        "ORDER BY received_at DESC LIMIT %s",
        (instance_id, url, candidate["source_id"], candidate["external_id"], MAX_HISTORY // 2),
    )
    direct = [_row_to_history(row) for row in cursor.fetchall()]
    cursor.execute(
        "SELECT event_id, observation_id, source_id, external_id, canonical_url, title, body, "
        "text_hash, published_at, updated_at, publisher_group, publisher_group_evidence_hash "
        "FROM editorial_news.observations "
        "WHERE instance_id=%s AND published_at BETWEEN %s AND %s "
        "ORDER BY received_at DESC LIMIT %s",
        (instance_id, published_at - 48 * 60 * 60, published_at + 48 * 60 * 60, MAX_HISTORY),
    )
    recent = [_row_to_history(row) for row in cursor.fetchall()]
    result, seen = [], set()
    for row in (*direct, *recent):
        if row["observation_id"] not in seen:
            seen.add(row["observation_id"])
            result.append(row)
            if len(result) == MAX_HISTORY:
                break
    return result


def record_candidate(connection, *, profile: dict[str, Any],
                     candidate: dict[str, Any]) -> dict[str, Any]:
    """Serialize per-instance planning and append the resulting observation.

    This function only records candidate data. It does not fetch sources, enable
    a profile, create drafts, approve content, or invoke a publisher.
    """
    try:
        validate_profile(profile)
    except (TypeError, ValueError):
        raise NewsStoreError("PROFILE_INVALID") from None
    instance_id = profile["instance_id"]
    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"editorial_news:{instance_id}",),
                )
                history = _history(cursor, instance_id, candidate)
                gate = evaluate_news_candidate(profile, candidate)
                plan = plan_news_observation(profile, history, candidate)
                event_id = plan["event_id"]
                observation = plan["observation"]
                if event_id is not None:
                    cursor.execute(
                        "INSERT INTO editorial_news.events(instance_id, event_id) VALUES (%s, %s) "
                        "ON CONFLICT (instance_id, event_id) DO NOTHING",
                        (instance_id, event_id),
                    )
                cursor.execute(
                    "INSERT INTO editorial_news.observations "
                    "(instance_id, observation_id, event_id, source_id, external_id, canonical_url, "
                    "title, body, text_hash, published_at, updated_at, publisher_group, "
                    "publisher_group_evidence_hash, decision, reason_codes, gate_accepted, "
                    "gate_reason_codes) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
                    "%s::jsonb, %s, %s::jsonb) "
                    "ON CONFLICT (instance_id, observation_id) DO NOTHING "
                    "RETURNING observation_id",
                    (instance_id, observation["observation_id"], event_id, observation["source_id"],
                     observation["external_id"], observation["url"], observation["title"],
                     observation["text"], observation["text_hash"], observation["published_at"],
                     observation["updated_at"], observation["publisher_group"],
                     observation["publisher_group_evidence_hash"], plan["decision"],
                     json.dumps(plan["reason_codes"], ensure_ascii=False), gate["accepted"],
                     json.dumps(gate["reason_codes"], ensure_ascii=False)),
                )
                inserted = cursor.fetchone() is not None
                if not inserted and plan["decision"] != "duplicate":
                    plan = {**plan, "decision": "duplicate",
                            "reason_codes": ["OBSERVATION_ALREADY_RECORDED"]}
                configured_source = next(
                    (row for row in profile["sources"]
                     if row["source_id"] == observation["source_id"]), None,
                )
                blockers = []
                if profile["state"] != "active":
                    blockers.append("PROFILE_NOT_ACTIVE")
                if configured_source is None or configured_source["enabled"] is not True:
                    blockers.append("SOURCE_NOT_ENABLED")
                if not gate["accepted"]:
                    blockers.extend(gate["reason_codes"])
                if plan["decision"] != "new_event":
                    blockers.append("EVENT_REQUIRES_REVIEW")
                return {**plan, "gate": gate, "preparation_blockers": blockers,
                        "eligible_for_preparation": not blockers,
                        "persisted": inserted, "instance_id": instance_id}
    except NewsStoreError:
        raise
    except (KeyError, TypeError, ValueError):
        raise NewsStoreError("NEWS_CANDIDATE_INVALID") from None
