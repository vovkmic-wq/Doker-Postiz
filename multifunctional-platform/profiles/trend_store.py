"""Append-only, per-instance PostgreSQL store for evidence-backed trend observations."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from trend_scoring import score_trend, validate_trend_observation
from trend_selection import TrendSelectionError, select_trends


SCHEMA_VERSION = 3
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
CREATE TABLE IF NOT EXISTS editorial_trend.score_snapshots (
    instance_id text NOT NULL,
    snapshot_id text NOT NULL,
    topic_id text NOT NULL,
    score_version text NOT NULL,
    policy_sha256 text NOT NULL,
    score_at timestamptz NOT NULL,
    input_observation_ids jsonb NOT NULL,
    fingerprint_sha256 text NOT NULL,
    payload jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, snapshot_id),
    UNIQUE (instance_id, fingerprint_sha256)
);
CREATE INDEX IF NOT EXISTS trend_score_snapshots_recent
    ON editorial_trend.score_snapshots(instance_id, topic_id, score_at DESC);
CREATE TABLE IF NOT EXISTS editorial_trend.selection_runs (
    instance_id text NOT NULL,
    selection_id text NOT NULL,
    operation_id text NOT NULL,
    request_sha256 text NOT NULL,
    fingerprint_sha256 text NOT NULL,
    selected_at timestamptz NOT NULL,
    payload jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, selection_id),
    UNIQUE (instance_id, operation_id)
);
CREATE TABLE IF NOT EXISTS editorial_trend.selected_topics (
    instance_id text NOT NULL,
    selection_id text NOT NULL,
    topic_id text NOT NULL,
    score_snapshot_id text NOT NULL,
    category text NOT NULL,
    selected_at timestamptz NOT NULL,
    PRIMARY KEY (instance_id, selection_id, topic_id),
    FOREIGN KEY (instance_id, selection_id)
      REFERENCES editorial_trend.selection_runs(instance_id, selection_id)
);
CREATE INDEX IF NOT EXISTS trend_selected_topics_recent
    ON editorial_trend.selected_topics(instance_id, topic_id, selected_at DESC);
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
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trend_scores_immutable'
                   AND tgrelid = 'editorial_trend.score_snapshots'::regclass) THEN
        CREATE TRIGGER trend_scores_immutable
        BEFORE UPDATE OR DELETE ON editorial_trend.score_snapshots
        FOR EACH ROW EXECUTE FUNCTION editorial_trend.reject_history_mutation();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trend_selection_runs_immutable'
                   AND tgrelid = 'editorial_trend.selection_runs'::regclass) THEN
        CREATE TRIGGER trend_selection_runs_immutable
        BEFORE UPDATE OR DELETE ON editorial_trend.selection_runs
        FOR EACH ROW EXECUTE FUNCTION editorial_trend.reject_history_mutation();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trend_selected_topics_immutable'
                   AND tgrelid = 'editorial_trend.selected_topics'::regclass) THEN
        CREATE TRIGGER trend_selected_topics_immutable
        BEFORE UPDATE OR DELETE ON editorial_trend.selected_topics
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
    window_start: str | None = None,
    window_end: str | None = None,
    require_complete: bool = False,
) -> list[dict[str, Any]]:
    """Read a bounded deterministic topic history for score replay."""
    if not isinstance(instance_id, str) or not _INSTANCE_ID.fullmatch(instance_id):
        raise TrendStoreError("TREND_INSTANCE_ID_INVALID")
    if not isinstance(topic_id, str) or not topic_id.strip() or len(topic_id) > 256:
        raise TrendStoreError("TREND_TOPIC_ID_INVALID")
    if type(limit) is not int or not 1 <= limit <= 10000:
        raise TrendStoreError("TREND_HISTORY_LIMIT_INVALID")
    if (window_start is None) != (window_end is None):
        raise TrendStoreError("TREND_WINDOW_FILTER_INVALID")
    if window_start is not None:
        try:
            start = datetime.fromisoformat(window_start.replace("Z", "+00:00"))
            end = datetime.fromisoformat(window_end.replace("Z", "+00:00"))
            if start.tzinfo is None or end.tzinfo is None or end <= start:
                raise ValueError
        except (AttributeError, TypeError, ValueError):
            raise TrendStoreError("TREND_WINDOW_FILTER_INVALID") from None
    try:
        with connection.cursor() as cursor:
            query = (
                "SELECT fingerprint_sha256, payload FROM editorial_trend.observations "
                "WHERE instance_id=%s AND topic_id=%s"
            )
            params: tuple[Any, ...] = (instance_id, topic_id)
            if window_start is not None:
                query += (" AND (payload->>'window_start')::timestamptz=%s"
                          " AND (payload->>'window_end')::timestamptz=%s")
                params += (start, end)
            query += " ORDER BY observed_at DESC, observation_id LIMIT %s"
            cursor.execute(query, (*params, limit + 1 if require_complete else limit))
            rows = cursor.fetchall()
            if require_complete and len(rows) > limit:
                raise TrendStoreError("TREND_HISTORY_LIMIT_EXCEEDED")
        result = []
        for fingerprint, payload in rows:
            value = payload
            if isinstance(value, str):
                value = json.loads(value)
            if not isinstance(value, dict):
                raise TrendStoreError("TREND_HISTORY_RECORD_INVALID")
            identity = dict(value)
            identity.pop("observation_id", None)
            actual = hashlib.sha256(_canonical(identity).encode("utf-8")).hexdigest()
            if actual != fingerprint:
                raise TrendStoreError("TREND_HISTORY_RECORD_INVALID")
            result.append(value)
        return result
    except TrendStoreError:
        raise
    except Exception as exc:
        raise TrendStoreError("TREND_HISTORY_READ_FAILED") from exc


def record_score(
    connection,
    *,
    instance_id: str,
    observations: list[dict[str, Any]],
    policy: dict[str, Any],
    now: datetime,
) -> dict[str, Any]:
    """Score exact durable inputs and append the immutable policy/result snapshot."""
    if not isinstance(instance_id, str) or not _INSTANCE_ID.fullmatch(instance_id):
        raise TrendStoreError("TREND_INSTANCE_ID_INVALID")
    try:
        if not isinstance(observations, list) or not observations or len(observations) > 10000:
            raise ValueError("TREND_OBSERVATIONS_INVALID")
        if any(
            not isinstance(item, dict)
            or not isinstance(item.get("observation_id"), str)
            or not item["observation_id"]
            for item in observations
        ):
            raise ValueError("TREND_OBSERVATION_ID_INVALID")
        ordered_observations = sorted(observations, key=lambda item: item["observation_id"])
        if len({item["observation_id"] for item in ordered_observations}) != len(
            ordered_observations
        ):
            raise ValueError("TREND_OBSERVATION_ID_DUPLICATE")
        result = score_trend(ordered_observations, now=now, policy=policy)
        policy_json = _canonical(policy)
        policy_hash = hashlib.sha256(policy_json.encode("utf-8")).hexdigest()
        input_rows = []
        for observation in ordered_observations:
            identity = dict(observation)
            identity.pop("observation_id")
            fingerprint = hashlib.sha256(_canonical(identity).encode("utf-8")).hexdigest()
            input_rows.append((observation["observation_id"], fingerprint))
        input_rows.sort()
        score_time = now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        score_payload = {
            "score": result,
            "policy": json.loads(policy_json),
            "policy_sha256": policy_hash,
            "score_at": score_time,
            "input_observation_ids": [row[0] for row in input_rows],
            "input_fingerprints": [row[1] for row in input_rows],
        }
        payload_json = _canonical(score_payload)
        fingerprint_basis = _canonical(
            {
                "score_at": score_time,
                "policy_sha256": policy_hash,
                "input_observation_ids": score_payload["input_observation_ids"],
                "input_fingerprints": [row[1] for row in input_rows],
                "score": result,
            }
        )
        fingerprint = hashlib.sha256(fingerprint_basis.encode("utf-8")).hexdigest()
        snapshot_id = "score-" + fingerprint[:40]
    except (KeyError, TypeError, ValueError, AttributeError):
        raise TrendStoreError("TREND_SCORE_INPUT_INVALID") from None

    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"editorial_trend:{instance_id}",),
                )
                for observation_id, expected_fingerprint in input_rows:
                    cursor.execute(
                        "SELECT fingerprint_sha256 FROM editorial_trend.observations "
                        "WHERE instance_id=%s AND observation_id=%s FOR SHARE",
                        (instance_id, observation_id),
                    )
                    stored = cursor.fetchone()
                    if not stored or stored[0] != expected_fingerprint:
                        raise TrendStoreError("TREND_SCORE_INPUT_NOT_DURABLE")
                cursor.execute(
                    "INSERT INTO editorial_trend.score_snapshots "
                    "(instance_id, snapshot_id, topic_id, score_version, policy_sha256, "
                    "score_at, input_observation_ids, fingerprint_sha256, payload) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s::jsonb) "
                    "ON CONFLICT (instance_id, fingerprint_sha256) DO NOTHING "
                    "RETURNING snapshot_id",
                    (
                        instance_id,
                        snapshot_id,
                        policy["topic_id"],
                        result["score_version"],
                        policy_hash,
                        now,
                        _canonical(score_payload["input_observation_ids"]),
                        fingerprint,
                        payload_json,
                    ),
                )
                inserted = cursor.fetchone()
                if inserted:
                    return {
                        "instance_id": instance_id,
                        "snapshot_id": snapshot_id,
                        "state": result["state"],
                        "persisted": True,
                        "policy_sha256": policy_hash,
                        "input_observation_ids": score_payload["input_observation_ids"],
                    }
                cursor.execute(
                    "SELECT snapshot_id FROM editorial_trend.score_snapshots "
                    "WHERE instance_id=%s AND fingerprint_sha256=%s FOR SHARE",
                    (instance_id, fingerprint),
                )
                existing = cursor.fetchone()
                if not existing:
                    raise TrendStoreError("TREND_SCORE_COMMIT_UNKNOWN")
                return {
                    "instance_id": instance_id,
                    "snapshot_id": existing[0],
                    "state": result["state"],
                    "persisted": False,
                    "policy_sha256": policy_hash,
                    "input_observation_ids": score_payload["input_observation_ids"],
                }
    except TrendStoreError:
        raise
    except Exception as exc:
        raise TrendStoreError("TREND_SCORE_COMMIT_UNKNOWN") from exc


def load_score_snapshot(connection, *, instance_id: str, snapshot_id: str) -> dict[str, Any]:
    """Read one immutable scoring receipt by exact per-instance snapshot ID."""
    if not isinstance(instance_id, str) or not _INSTANCE_ID.fullmatch(instance_id):
        raise TrendStoreError("TREND_INSTANCE_ID_INVALID")
    if not isinstance(snapshot_id, str) or not re.fullmatch(r"score-[a-f0-9]{40}", snapshot_id):
        raise TrendStoreError("TREND_SCORE_ID_INVALID")
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT fingerprint_sha256, payload FROM editorial_trend.score_snapshots "
                "WHERE instance_id=%s AND snapshot_id=%s",
                (instance_id, snapshot_id),
            )
            row = cursor.fetchone()
        if not row:
            raise TrendStoreError("TREND_SCORE_NOT_FOUND")
        fingerprint, payload = row
        value = json.loads(payload) if isinstance(payload, str) else payload
        if not isinstance(value, dict):
            raise TrendStoreError("TREND_SCORE_RECORD_INVALID")
        basis = _canonical(
            {
                "score_at": value.get("score_at"),
                "policy_sha256": value.get("policy_sha256"),
                "input_observation_ids": value.get("input_observation_ids"),
                "input_fingerprints": value.get("input_fingerprints"),
                "score": value.get("score"),
            }
        )
        actual = hashlib.sha256(basis.encode("utf-8")).hexdigest()
        if actual != fingerprint or snapshot_id != "score-" + actual[:40]:
            raise TrendStoreError("TREND_SCORE_RECORD_INVALID")
        return {"snapshot_id": snapshot_id, **value}
    except TrendStoreError:
        raise
    except Exception as exc:
        raise TrendStoreError("TREND_SCORE_READ_FAILED") from exc


def replay_score_snapshot(connection, *, instance_id: str, snapshot_id: str) -> dict[str, Any]:
    """Recompute one receipt from its exact stored input IDs and policy snapshot."""
    snapshot = load_score_snapshot(connection, instance_id=instance_id, snapshot_id=snapshot_id)
    input_ids = snapshot.get("input_observation_ids")
    fingerprints = snapshot.get("input_fingerprints")
    policy = snapshot.get("policy")
    if (
        not isinstance(input_ids, list)
        or not input_ids
        or len(input_ids) > 10000
        or not isinstance(fingerprints, list)
        or len(fingerprints) != len(input_ids)
        or not isinstance(policy, dict)
        or any(not isinstance(item, str) or not item for item in input_ids)
        or len(set(input_ids)) != len(input_ids)
        or any(
            not isinstance(item, str) or not re.fullmatch(r"[a-f0-9]{64}", item)
            for item in fingerprints
        )
    ):
        raise TrendStoreError("TREND_SCORE_RECORD_INVALID")
    policy_hash = hashlib.sha256(_canonical(policy).encode("utf-8")).hexdigest()
    if policy_hash != snapshot.get("policy_sha256"):
        raise TrendStoreError("TREND_SCORE_RECORD_INVALID")
    observations = []
    try:
        with connection.cursor() as cursor:
            for observation_id, expected_fingerprint in zip(input_ids, fingerprints, strict=True):
                cursor.execute(
                    "SELECT fingerprint_sha256, payload FROM editorial_trend.observations "
                    "WHERE instance_id=%s AND observation_id=%s",
                    (instance_id, observation_id),
                )
                row = cursor.fetchone()
                if not row or row[0] != expected_fingerprint:
                    raise TrendStoreError("TREND_SCORE_INPUT_NOT_DURABLE")
                value = json.loads(row[1]) if isinstance(row[1], str) else row[1]
                if not isinstance(value, dict):
                    raise TrendStoreError("TREND_HISTORY_RECORD_INVALID")
                observations.append(value)
        score_at = datetime.fromisoformat(snapshot["score_at"].replace("Z", "+00:00"))
        result = score_trend(observations, now=score_at, policy=policy)
    except TrendStoreError:
        raise
    except Exception as exc:
        raise TrendStoreError("TREND_SCORE_REPLAY_FAILED") from exc
    matches = _canonical(result) == _canonical(snapshot.get("score"))
    return {"snapshot_id": snapshot_id, "score": result, "matches_recorded": matches}


def _timestamp_text(value: Any) -> str:
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    elif isinstance(value, datetime):
        parsed = value
    else:
        raise TrendStoreError("TREND_SELECTION_HISTORY_INVALID")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise TrendStoreError("TREND_SELECTION_HISTORY_INVALID")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def record_selection(
    connection,
    *,
    instance_id: str,
    operation_id: str,
    score_snapshot_ids: list[str],
    policy: dict[str, Any],
    now: datetime,
) -> dict[str, Any]:
    """Select from durable score receipts and atomically record topic cooldown history."""
    if not isinstance(instance_id, str) or not _INSTANCE_ID.fullmatch(instance_id):
        raise TrendStoreError("TREND_INSTANCE_ID_INVALID")
    if not isinstance(operation_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", operation_id
    ):
        raise TrendStoreError("TREND_SELECTION_OPERATION_ID_INVALID")
    if (
        not isinstance(score_snapshot_ids, list)
        or not score_snapshot_ids
        or len(score_snapshot_ids) > 10000
        or any(
            not isinstance(item, str) or not re.fullmatch(r"score-[a-f0-9]{40}", item)
            for item in score_snapshot_ids
        )
        or len(set(score_snapshot_ids)) != len(score_snapshot_ids)
    ):
        raise TrendStoreError("TREND_SCORE_RECEIPTS_INVALID")
    try:
        # Validate policy and caller time before reading/locking mutable history.
        select_trends([], now=now, policy=policy, recent_selections=[])
        ordered_ids = sorted(score_snapshot_ids)
        request_payload = {
            "instance_id": instance_id,
            "operation_id": operation_id,
            "score_snapshot_ids": ordered_ids,
            "policy": policy,
            "now": now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        request_hash = hashlib.sha256(_canonical(request_payload).encode("utf-8")).hexdigest()
    except TrendStoreError:
        raise
    except ValueError:
        raise TrendStoreError("TREND_SELECTION_INPUT_INVALID") from None
    except Exception as exc:
        raise TrendStoreError("TREND_SELECTION_INPUT_INVALID") from exc

    def prior_attempt(cursor):
        cursor.execute(
            "SELECT request_sha256, selection_id FROM editorial_trend.selection_runs "
            "WHERE instance_id=%s AND operation_id=%s FOR SHARE",
            (instance_id, operation_id),
        )
        existing = cursor.fetchone()
        if not existing:
            return None
        if existing[0] != request_hash:
            raise TrendStoreError("TREND_SELECTION_OPERATION_CONFLICT")
        prior = load_selection_receipt(
            connection, instance_id=instance_id, selection_id=existing[1]
        )
        return {
            "instance_id": instance_id,
            "selection_id": existing[1],
            "selection": prior["selection"],
            "persisted": False,
        }

    try:
        with connection.cursor() as cursor:
            prior = prior_attempt(cursor)
        if prior:
            return prior
        receipts = [
            load_score_snapshot(connection, instance_id=instance_id, snapshot_id=item)
            for item in ordered_ids
        ]
    except TrendStoreError:
        raise
    except Exception as exc:
        raise TrendStoreError("TREND_SELECTION_INPUT_INVALID") from exc

    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"editorial_trend:{instance_id}",),
                )
                prior = prior_attempt(cursor)
                if prior:
                    return prior
                cutoff = now.astimezone(timezone.utc) - timedelta(
                    seconds=policy["cooldown_seconds"]
                )
                cursor.execute(
                    "SELECT topic_id, selected_at FROM editorial_trend.selected_topics "
                    "WHERE instance_id=%s AND selected_at >= %s "
                    "ORDER BY selected_at DESC, topic_id",
                    (instance_id, cutoff),
                )
                recent = [
                    {"topic_id": row[0], "selected_at": _timestamp_text(row[1])}
                    for row in cursor.fetchall()
                ]
                try:
                    selection = select_trends(
                        receipts, now=now, policy=policy, recent_selections=recent
                    )
                except TrendSelectionError as exc:
                    raise TrendStoreError(exc.code) from None
                payload = {
                    "selection": selection,
                    "policy": policy,
                    "instance_id": instance_id,
                    "operation_id": operation_id,
                    "request_sha256": request_hash,
                    "score_snapshot_ids": ordered_ids,
                    "recent_selections": recent,
                }
                payload_json = _canonical(payload)
                fingerprint = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
                selection_id = "selection-" + fingerprint[:40]
                cursor.execute(
                    "INSERT INTO editorial_trend.selection_runs "
                    "(instance_id, selection_id, operation_id, request_sha256, "
                    "fingerprint_sha256, selected_at, payload) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb) "
                    "ON CONFLICT (instance_id, operation_id) DO NOTHING "
                    "RETURNING selection_id",
                    (
                        instance_id,
                        selection_id,
                        operation_id,
                        request_hash,
                        fingerprint,
                        now,
                        payload_json,
                    ),
                )
                inserted = cursor.fetchone()
                if not inserted:
                    prior = prior_attempt(cursor)
                    if not prior:
                        raise TrendStoreError("TREND_SELECTION_COMMIT_UNKNOWN")
                    return prior
                for item in selection["selected"]:
                    cursor.execute(
                        "INSERT INTO editorial_trend.selected_topics "
                        "(instance_id, selection_id, topic_id, score_snapshot_id, category, selected_at) "
                        "VALUES (%s, %s, %s, %s, %s, %s)",
                        (
                            instance_id,
                            selection_id,
                            item["topic_id"],
                            item["snapshot_id"],
                            item["category"],
                            now,
                        ),
                    )
                return {
                    "instance_id": instance_id,
                    "selection_id": selection_id,
                    "selection": selection,
                    "persisted": True,
                }
    except TrendStoreError:
        raise
    except Exception as exc:
        raise TrendStoreError("TREND_SELECTION_COMMIT_UNKNOWN") from exc


def load_selection_receipt(connection, *, instance_id: str, selection_id: str) -> dict[str, Any]:
    """Load one immutable selection receipt and verify its stored payload digest."""
    if not isinstance(instance_id, str) or not _INSTANCE_ID.fullmatch(instance_id):
        raise TrendStoreError("TREND_INSTANCE_ID_INVALID")
    if not isinstance(selection_id, str) or not re.fullmatch(
        r"selection-[a-f0-9]{40}", selection_id
    ):
        raise TrendStoreError("TREND_SELECTION_ID_INVALID")
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT request_sha256, fingerprint_sha256, payload "
                "FROM editorial_trend.selection_runs "
                "WHERE instance_id=%s AND selection_id=%s",
                (instance_id, selection_id),
            )
            row = cursor.fetchone()
        if not row:
            raise TrendStoreError("TREND_SELECTION_NOT_FOUND")
        request_hash, fingerprint, raw = row
        payload = json.loads(raw) if isinstance(raw, str) else raw
        if (
            not isinstance(payload, dict)
            or hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest() != fingerprint
            or selection_id != "selection-" + fingerprint[:40]
        ):
            raise TrendStoreError("TREND_SELECTION_RECEIPT_INVALID")
        request_payload = {
            "instance_id": instance_id,
            "operation_id": payload.get("operation_id"),
            "score_snapshot_ids": payload.get("score_snapshot_ids"),
            "policy": payload.get("policy"),
            "now": payload.get("selection", {}).get("selected_at"),
        }
        expected_request = hashlib.sha256(_canonical(request_payload).encode("utf-8")).hexdigest()
        if (
            payload.get("instance_id") != instance_id
            or payload.get("request_sha256") != request_hash
            or request_hash != expected_request
        ):
            raise TrendStoreError("TREND_SELECTION_RECEIPT_INVALID")
        return {"selection_id": selection_id, **payload}
    except TrendStoreError:
        raise
    except Exception as exc:
        raise TrendStoreError("TREND_SELECTION_READ_FAILED") from exc


def replay_selection(connection, *, instance_id: str, selection_id: str) -> dict[str, Any]:
    """Recompute the exact stored selection using its frozen score IDs and history."""
    receipt = load_selection_receipt(connection, instance_id=instance_id, selection_id=selection_id)
    try:
        score_ids = receipt["score_snapshot_ids"]
        policy = receipt["policy"]
        history = receipt["recent_selections"]
        if (
            not isinstance(score_ids, list)
            or not isinstance(policy, dict)
            or not isinstance(history, list)
        ):
            raise ValueError
        scores = [
            load_score_snapshot(connection, instance_id=instance_id, snapshot_id=item)
            for item in score_ids
        ]
        result = select_trends(
            scores,
            now=datetime.fromisoformat(receipt["selection"]["selected_at"].replace("Z", "+00:00")),
            policy=policy,
            recent_selections=history,
        )
    except TrendStoreError:
        raise
    except Exception as exc:
        raise TrendStoreError("TREND_SELECTION_REPLAY_FAILED") from exc
    return {
        "selection_id": selection_id,
        "selection": result,
        "matches_recorded": _canonical(result) == _canonical(receipt.get("selection")),
    }
