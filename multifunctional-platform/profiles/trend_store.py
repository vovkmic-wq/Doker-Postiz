"""Append-only, per-instance PostgreSQL store for evidence-backed trend observations."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Any

from trend_scoring import validate_trend_observation


SCHEMA_VERSION = 1
_INSTANCE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
SCHEMA_META_DDL = """
CREATE SCHEMA IF NOT EXISTS editorial_trend;
CREATE TABLE IF NOT EXISTS editorial_trend.schema_meta (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    version integer NOT NULL,
    ddl_sha256 text NOT NULL,
    initialized_at timestamptz NOT NULL DEFAULT now()
);
"""
DDL = """
CREATE TABLE IF NOT EXISTS editorial_trend.observations (
    instance_id text NOT NULL,
    observation_id text NOT NULL,
    topic_id text NOT NULL,
    source_id text NOT NULL,
    publisher_group text NOT NULL,
    observed_at timestamptz NOT NULL,
    fingerprint_sha256 text NOT NULL,
    payload jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, observation_id),
    UNIQUE (instance_id, fingerprint_sha256)
);
CREATE INDEX IF NOT EXISTS trend_observations_window
    ON editorial_trend.observations(instance_id, topic_id, observed_at DESC);
CREATE OR REPLACE FUNCTION editorial_trend.reject_history_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'TREND_HISTORY_IMMUTABLE';
END;
$$;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trend_observations_immutable'
                   AND tgrelid = 'editorial_trend.observations'::regclass) THEN
        CREATE TRIGGER trend_observations_immutable
        BEFORE UPDATE OR DELETE ON editorial_trend.observations
        FOR EACH ROW EXECUTE FUNCTION editorial_trend.reject_history_mutation();
    END IF;
END;
$$;
"""


class TrendStoreError(ValueError):
    """Stable persistence error that never embeds source content."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def ddl_sha256() -> str:
    return hashlib.sha256((SCHEMA_META_DDL + "\n" + DDL).encode("utf-8")).hexdigest()


def initialize(connection) -> None:
    """Initialize only this exact schema version; never perform implicit migrations."""
    digest = ddl_sha256()
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended('editorial_trend_schema', 0))"
            )
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_trend.schema_meta WHERE singleton=true"
            )
            existing = cursor.fetchone()
            if existing and existing != (SCHEMA_VERSION, digest):
                raise TrendStoreError("SCHEMA_MIGRATION_REQUIRED")
            if existing is None:
                cursor.execute("SELECT to_regclass('editorial_trend.observations')")
                if cursor.fetchone()[0] is not None:
                    raise TrendStoreError("SCHEMA_MIGRATION_REQUIRED")
            cursor.execute(DDL)
            if existing is None:
                cursor.execute(
                    "INSERT INTO editorial_trend.schema_meta(singleton, version, ddl_sha256) "
                    "VALUES (true, %s, %s)",
                    (SCHEMA_VERSION, digest),
                )


def record_observation(
    connection,
    *,
    instance_id: str,
    observation: dict[str, Any],
    now: datetime,
    window_seconds: int,
    ttl_seconds: int,
) -> dict[str, Any]:
    """Validate and append one provenance-bearing observation without overwrites."""
    if not isinstance(instance_id, str) or not _INSTANCE_ID.fullmatch(instance_id):
        raise TrendStoreError("TREND_INSTANCE_ID_INVALID")
    try:
        validate_trend_observation(
            observation,
            now=now,
            window_seconds=window_seconds,
            ttl_seconds=ttl_seconds,
        )
        payload = _canonical(observation)
        identity = dict(observation)
        identity.pop("observation_id")
        fingerprint = hashlib.sha256(_canonical(identity).encode("utf-8")).hexdigest()
        observed_at = datetime.fromisoformat(observation["observed_at"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError, AttributeError):
        raise TrendStoreError("TREND_OBSERVATION_INVALID") from None

    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"editorial_trend:{instance_id}",),
                )
                cursor.execute(
                    "SELECT fingerprint_sha256 FROM editorial_trend.observations "
                    "WHERE instance_id=%s AND observation_id=%s FOR UPDATE",
                    (instance_id, observation["observation_id"]),
                )
                existing = cursor.fetchone()
                if existing:
                    if existing[0] != fingerprint:
                        raise TrendStoreError("TREND_OBSERVATION_ID_CONFLICT")
                    return {
                        "instance_id": instance_id,
                        "observation_id": observation["observation_id"],
                        "state": "duplicate",
                        "persisted": False,
                        "fingerprint_sha256": fingerprint,
                    }
                cursor.execute(
                    "INSERT INTO editorial_trend.observations "
                    "(instance_id, observation_id, topic_id, source_id, publisher_group, "
                    "observed_at, fingerprint_sha256, payload) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb) "
                    "ON CONFLICT (instance_id, fingerprint_sha256) DO NOTHING "
                    "RETURNING observation_id",
                    (
                        instance_id,
                        observation["observation_id"],
                        observation["topic_id"],
                        observation["source_id"],
                        observation["publisher_group"],
                        observed_at,
                        fingerprint,
                        payload,
                    ),
                )
                inserted = cursor.fetchone()
                if not inserted:
                    cursor.execute(
                        "SELECT observation_id FROM editorial_trend.observations "
                        "WHERE instance_id=%s AND fingerprint_sha256=%s FOR UPDATE",
                        (instance_id, fingerprint),
                    )
                    duplicate = cursor.fetchone()
                    if duplicate:
                        return {
                            "instance_id": instance_id,
                            "observation_id": duplicate[0],
                            "state": "duplicate",
                            "persisted": False,
                            "fingerprint_sha256": fingerprint,
                        }
                    raise TrendStoreError("TREND_OBSERVATION_COMMIT_UNKNOWN")
                return {
                    "instance_id": instance_id,
                    "observation_id": observation["observation_id"],
                    "state": "recorded",
                    "persisted": True,
                    "fingerprint_sha256": fingerprint,
                }
    except TrendStoreError:
        raise
    except Exception as exc:
        raise TrendStoreError("TREND_OBSERVATION_COMMIT_UNKNOWN") from exc


def load_observations(
    connection,
    *,
    instance_id: str,
    topic_id: str,
    limit: int = 1000,
) -> list[dict[str, Any]]:
    """Read a bounded deterministic topic history for score replay."""
    if not isinstance(instance_id, str) or not _INSTANCE_ID.fullmatch(instance_id):
        raise TrendStoreError("TREND_INSTANCE_ID_INVALID")
    if not isinstance(topic_id, str) or not topic_id.strip() or len(topic_id) > 256:
        raise TrendStoreError("TREND_TOPIC_ID_INVALID")
    if type(limit) is not int or not 1 <= limit <= 10000:
        raise TrendStoreError("TREND_HISTORY_LIMIT_INVALID")
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT payload FROM editorial_trend.observations "
                "WHERE instance_id=%s AND topic_id=%s "
                "ORDER BY observed_at DESC, observation_id LIMIT %s",
                (instance_id, topic_id, limit),
            )
            rows = cursor.fetchall()
        result = []
        for row in rows:
            value = row[0]
            if isinstance(value, str):
                value = json.loads(value)
            if not isinstance(value, dict):
                raise TrendStoreError("TREND_HISTORY_RECORD_INVALID")
            result.append(value)
        return result
    except TrendStoreError:
        raise
    except Exception as exc:
        raise TrendStoreError("TREND_HISTORY_READ_FAILED") from exc
