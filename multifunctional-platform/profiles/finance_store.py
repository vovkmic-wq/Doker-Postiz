"""Append-only, per-instance PostgreSQL persistence for finance facts."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Any

from finance_facts import detect_conflicts, freshness_gate, validate_financial_fact


SCHEMA_VERSION = 1
_INSTANCE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
SCHEMA_META_DDL = """
CREATE SCHEMA IF NOT EXISTS editorial_finance;
CREATE TABLE IF NOT EXISTS editorial_finance.schema_meta (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    version integer NOT NULL,
    ddl_sha256 text NOT NULL,
    initialized_at timestamptz NOT NULL DEFAULT now()
);
"""
DDL = """
CREATE TABLE IF NOT EXISTS editorial_finance.facts (
    instance_id text NOT NULL,
    fact_id text NOT NULL,
    semantic_key_sha256 text NOT NULL,
    fingerprint_sha256 text NOT NULL,
    fact jsonb NOT NULL,
    freshness_state text NOT NULL CHECK (freshness_state IN
      ('fresh', 'fresh_delayed', 'stale', 'dated_close', 'stale_close', 'historical')),
    age_seconds bigint NOT NULL CHECK (age_seconds >= 0),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, fact_id),
    UNIQUE (instance_id, fingerprint_sha256)
);
CREATE INDEX IF NOT EXISTS finance_facts_semantic_recent
    ON editorial_finance.facts(instance_id, semantic_key_sha256, recorded_at DESC);
CREATE TABLE IF NOT EXISTS editorial_finance.conflicts (
    instance_id text NOT NULL,
    conflict_id text NOT NULL,
    semantic_key_sha256 text NOT NULL,
    fact_ids jsonb NOT NULL,
    source_ids jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, conflict_id)
);
CREATE OR REPLACE FUNCTION editorial_finance.reject_history_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'FINANCE_HISTORY_IMMUTABLE';
END;
$$;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'finance_facts_immutable'
                   AND tgrelid = 'editorial_finance.facts'::regclass) THEN
        CREATE TRIGGER finance_facts_immutable
        BEFORE UPDATE OR DELETE ON editorial_finance.facts
        FOR EACH ROW EXECUTE FUNCTION editorial_finance.reject_history_mutation();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'finance_conflicts_immutable'
                   AND tgrelid = 'editorial_finance.conflicts'::regclass) THEN
        CREATE TRIGGER finance_conflicts_immutable
        BEFORE UPDATE OR DELETE ON editorial_finance.conflicts
        FOR EACH ROW EXECUTE FUNCTION editorial_finance.reject_history_mutation();
    END IF;
END;
$$;
"""


class FinanceStoreError(ValueError):
    """Stable finance persistence error."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def ddl_sha256() -> str:
    return hashlib.sha256((SCHEMA_META_DDL + "\n" + DDL).encode("utf-8")).hexdigest()


def initialize(connection) -> None:
    """Initialize an exact schema or reject an unreviewed migration implicitly."""
    digest = ddl_sha256()
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended('editorial_finance_schema', 0))"
            )
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_finance.schema_meta WHERE singleton=true"
            )
            existing = cursor.fetchone()
            if existing and existing != (SCHEMA_VERSION, digest):
                raise FinanceStoreError("SCHEMA_MIGRATION_REQUIRED")
            if existing is None:
                cursor.execute("SELECT to_regclass('editorial_finance.facts')")
                if cursor.fetchone()[0] is not None:
                    raise FinanceStoreError("SCHEMA_MIGRATION_REQUIRED")
            cursor.execute(DDL)
            if existing is None:
                cursor.execute(
                    "INSERT INTO editorial_finance.schema_meta(singleton, version, ddl_sha256) "
                    "VALUES (true, %s, %s)",
                    (SCHEMA_VERSION, digest),
                )


def _semantic_key(fact: dict[str, Any]) -> tuple[str, ...]:
    return tuple(
        fact[field]
        for field in ("metric", "instrument", "unit", "currency", "venue", "period", "market_time")
    )


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _conflict_ids(semantic_digest: str, conflicts: list[dict[str, Any]]) -> list[str]:
    ids = []
    for entry in conflicts:
        conflict_basis = "\0".join([semantic_digest, *entry["fact_ids"]])
        ids.append(hashlib.sha256(conflict_basis.encode("utf-8")).hexdigest())
    return ids


def record_fact(
    connection,
    *,
    instance_id: str,
    fact: dict[str, Any],
    now: datetime,
    ttl_seconds: int,
) -> dict[str, Any]:
    """Atomically append one fact and any conflict snapshot; never fetch or publish."""
    if not isinstance(instance_id, str) or not _INSTANCE_ID.fullmatch(instance_id):
        raise FinanceStoreError("FINANCE_INSTANCE_ID_INVALID")
    try:
        checked = validate_financial_fact(fact)
        gate = freshness_gate(checked, now=now, ttl_seconds=ttl_seconds)
        fact_json = _canonical(checked)
        fingerprint = hashlib.sha256(fact_json.encode("utf-8")).hexdigest()
        semantic_key = _semantic_key(checked)
        semantic_digest = hashlib.sha256("\0".join(semantic_key).encode("utf-8")).hexdigest()
    except (TypeError, ValueError):
        raise FinanceStoreError("FINANCE_FACT_INVALID") from None

    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"editorial_finance:{instance_id}",),
                )
                cursor.execute(
                    "SELECT fact FROM editorial_finance.facts "
                    "WHERE instance_id=%s AND semantic_key_sha256=%s FOR UPDATE",
                    (instance_id, semantic_digest),
                )
                prior_facts = [row[0] for row in cursor.fetchall()]
                prior_conflicts = detect_conflicts(prior_facts)
                cursor.execute(
                    "SELECT fingerprint_sha256, freshness_state, age_seconds "
                    "FROM editorial_finance.facts WHERE instance_id=%s AND fact_id=%s FOR UPDATE",
                    (instance_id, checked["fact_id"]),
                )
                prior_id = cursor.fetchone()
                if prior_id:
                    if prior_id[0] != fingerprint:
                        raise FinanceStoreError("FINANCE_FACT_ID_CONFLICT")
                    return {
                        "instance_id": instance_id,
                        "fact_id": checked["fact_id"],
                        "state": "conflict" if prior_conflicts else "duplicate",
                        "persisted": False,
                        "freshness": (
                            {**gate, "supports_current_claim": False} if prior_conflicts else gate
                        ),
                        "conflicts": _conflict_ids(semantic_digest, prior_conflicts),
                    }

                cursor.execute(
                    "SELECT fact_id FROM editorial_finance.facts "
                    "WHERE instance_id=%s AND fingerprint_sha256=%s FOR UPDATE",
                    (instance_id, fingerprint),
                )
                duplicate = cursor.fetchone()
                if duplicate:
                    return {
                        "instance_id": instance_id,
                        "fact_id": duplicate[0],
                        "state": "conflict" if prior_conflicts else "duplicate",
                        "persisted": False,
                        "freshness": (
                            {**gate, "supports_current_claim": False} if prior_conflicts else gate
                        ),
                        "conflicts": _conflict_ids(semantic_digest, prior_conflicts),
                    }
                conflict = detect_conflicts([*prior_facts, checked])
                cursor.execute(
                    "INSERT INTO editorial_finance.facts "
                    "(instance_id, fact_id, semantic_key_sha256, fingerprint_sha256, fact, "
                    "freshness_state, age_seconds) VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s) "
                    "ON CONFLICT (instance_id, fact_id) DO NOTHING RETURNING fact_id",
                    (
                        instance_id,
                        checked["fact_id"],
                        semantic_digest,
                        fingerprint,
                        fact_json,
                        gate["state"],
                        gate["age_seconds"],
                    ),
                )
                inserted = cursor.fetchone() is not None
                if not inserted:
                    raise FinanceStoreError("FINANCE_FACT_ID_CONFLICT")
                conflict_ids = _conflict_ids(semantic_digest, conflict)
                for entry in conflict:
                    conflict_id = _conflict_ids(semantic_digest, [entry])[0]
                    cursor.execute(
                        "INSERT INTO editorial_finance.conflicts "
                        "(instance_id, conflict_id, semantic_key_sha256, fact_ids, source_ids) "
                        "VALUES (%s, %s, %s, %s::jsonb, %s::jsonb) "
                        "ON CONFLICT (instance_id, conflict_id) DO NOTHING",
                        (
                            instance_id,
                            conflict_id,
                            semantic_digest,
                            _canonical(entry["fact_ids"]),
                            _canonical(entry["source_ids"]),
                        ),
                    )
                result_gate = {**gate, "supports_current_claim": False} if conflict else gate
                return {
                    "instance_id": instance_id,
                    "fact_id": checked["fact_id"],
                    "state": "conflict" if conflict else gate["state"],
                    "persisted": True,
                    "freshness": result_gate,
                    "conflicts": conflict_ids,
                }
    except FinanceStoreError:
        raise
    except Exception as exc:
        # Treat uncertain commit outcomes as unresolved; callers must inspect DB state.
        raise FinanceStoreError("FINANCE_COMMIT_UNKNOWN") from exc
