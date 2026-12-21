"""Append-only per-instance PostgreSQL persistence for NEWS event observations."""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

from news_events import MAX_HISTORY, canonical_news_url
from news_pipeline import _plan_validated_candidate
from source_observation import validate_source_observation
from validate_profiles import validate_profile


SCHEMA_VERSION = 10
SCHEMA_V4_DDL_SHA256 = "185870fa08ab6b9a6a8d56cf4513c60eb3ba8c1b44a84e3732dc188253840d4f"
SCHEMA_V5_DDL_SHA256 = "111479b2f4cbb7b23b373fb404dcc9f5c190cce1ec5a915e179586ea68681a68"
SCHEMA_V6_DDL_SHA256 = "6ca71145d3d8d04df4ba72eab6c8c57d008718e9c4effb049170a6b60db82924"
SCHEMA_V7_DDL_SHA256 = "2e617a1bf8e5933bdcf9170e62d105d665cd2b5ab217da66b2fb3669d16deaf8"
SCHEMA_V8_DDL_SHA256 = "14a6b0976bb6dc47d0e69226a431acdf3fa9c9db4c2a38e33dca8b073cbddb0e"
SCHEMA_V9_DDL_SHA256 = "77a4402e8d3a54c5107ac2a8f1797caeaa65ca95d93526cd4f7363d50b9399df"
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
    gate_requested_use text,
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
CREATE TABLE IF NOT EXISTS editorial_news.source_cursors (
    instance_id text NOT NULL,
    source_id text NOT NULL,
    cursor_state jsonb NOT NULL,
    cursor_revision bigint NOT NULL CHECK (cursor_revision >= 1),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, source_id)
);
CREATE TABLE IF NOT EXISTS editorial_news.source_observations (
    instance_id text NOT NULL,
    observation_hash text NOT NULL,
    source_id text NOT NULL,
    raw_asset_id text NOT NULL,
    raw_sha256 text NOT NULL,
    raw_size_bytes bigint NOT NULL CHECK (raw_size_bytes >= 0),
    observation jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, observation_hash)
);
CREATE INDEX IF NOT EXISTS source_observations_recent
    ON editorial_news.source_observations(instance_id, source_id, created_at DESC);
CREATE TABLE IF NOT EXISTS editorial_news.source_poll_state (
    instance_id text NOT NULL,
    source_id text NOT NULL,
    state jsonb NOT NULL,
    revision bigint NOT NULL CHECK (revision >= 1),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, source_id)
);
CREATE TABLE IF NOT EXISTS editorial_news.source_poll_events (
    instance_id text NOT NULL,
    source_id text NOT NULL,
    poll_id text NOT NULL,
    state_revision bigint NOT NULL CHECK (state_revision >= 1),
    activation_revision bigint CHECK (activation_revision IS NULL OR activation_revision >= 1),
    profile_revision text CHECK (profile_revision IS NULL OR profile_revision ~ '^sha256:[a-f0-9]{64}$'),
    outcome text NOT NULL CHECK (outcome IN ('success', 'not_modified', 'failure')),
    outcome_at double precision NOT NULL,
    next_poll_at double precision NOT NULL,
    error_code text,
    state_hash text NOT NULL,
    state jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, source_id, poll_id),
    UNIQUE (instance_id, source_id, state_revision)
);
CREATE INDEX IF NOT EXISTS source_poll_events_recent
    ON editorial_news.source_poll_events(instance_id, source_id, outcome_at DESC);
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
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'news_source_poll_events_immutable'
                   AND tgrelid = 'editorial_news.source_poll_events'::regclass) THEN
        CREATE TRIGGER news_source_poll_events_immutable
        BEFORE UPDATE OR DELETE ON editorial_news.source_poll_events
        FOR EACH ROW EXECUTE FUNCTION editorial_news.reject_history_mutation();
    END IF;
END;
$$;
"""
PREPARE_CLAIMS_DDL_V6 = """
CREATE TABLE IF NOT EXISTS editorial_news.prepare_claims (
    instance_id text NOT NULL,
    observation_id text NOT NULL,
    claim_id uuid NOT NULL UNIQUE,
    profile_revision bigint NOT NULL CHECK (profile_revision >= 1),
    evidence_sha256 text NOT NULL CHECK (evidence_sha256 ~ '^[a-f0-9]{64}$'),
    state text NOT NULL CHECK (state IN ('claimed','bound','model_started','completed',
                                       'review_required','duplicate','blocked_unknown')),
    hub_job_id text,
    material_id text,
    story_id text,
    draft_id text,
    draft_revision integer,
    draft_sha256 text,
    result jsonb NOT NULL DEFAULT '{}'::jsonb,
    error_code text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, observation_id)
);
CREATE TABLE IF NOT EXISTS editorial_news.prepare_claim_events (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    instance_id text NOT NULL,
    observation_id text NOT NULL,
    claim_id uuid NOT NULL,
    event_type text NOT NULL CHECK (event_type IN ('claimed','bound','model_started',
        'completed','review_required','duplicate','blocked_unknown')),
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (instance_id, observation_id)
      REFERENCES editorial_news.prepare_claims(instance_id, observation_id)
);
CREATE INDEX IF NOT EXISTS news_prepare_claim_events_recent
    ON editorial_news.prepare_claim_events(instance_id, observation_id, event_id DESC);
CREATE OR REPLACE FUNCTION editorial_news.guard_prepare_claim_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'NEWS_PREPARE_CLAIM_IDENTITY_IMMUTABLE';
    END IF;
    IF (OLD.instance_id, OLD.observation_id, OLD.claim_id, OLD.profile_revision,
        OLD.evidence_sha256, OLD.created_at) IS DISTINCT FROM
       (NEW.instance_id, NEW.observation_id, NEW.claim_id, NEW.profile_revision,
        NEW.evidence_sha256, NEW.created_at) THEN
        RAISE EXCEPTION 'NEWS_PREPARE_CLAIM_IDENTITY_IMMUTABLE';
    END IF;
    RETURN NEW;
END;
$$;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'news_prepare_claim_identity_immutable'
                   AND tgrelid = 'editorial_news.prepare_claims'::regclass) THEN
        CREATE TRIGGER news_prepare_claim_identity_immutable
        BEFORE UPDATE OR DELETE ON editorial_news.prepare_claims
        FOR EACH ROW EXECUTE FUNCTION editorial_news.guard_prepare_claim_mutation();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'news_prepare_claim_events_immutable'
                   AND tgrelid = 'editorial_news.prepare_claim_events'::regclass) THEN
        CREATE TRIGGER news_prepare_claim_events_immutable
        BEFORE UPDATE OR DELETE ON editorial_news.prepare_claim_events
        FOR EACH ROW EXECUTE FUNCTION editorial_news.reject_history_mutation();
    END IF;
END;
$$;
"""
PREPARE_CLAIMS_DDL_V8 = PREPARE_CLAIMS_DDL_V6.replace(
    "'completed','review_required','duplicate','blocked_unknown'))",
    "'completed','review_required','duplicate','blocked_unknown','language_check'))",
)
_CLAIM_REVISION_CONSTRAINT = (
    "CONSTRAINT news_prepare_claim_revision_kind "
    "CHECK ((profile_revision IS NULL) <> (legacy_profile_revision IS NULL))"
)
PREPARE_CLAIMS_DDL = PREPARE_CLAIMS_DDL_V8.replace(
    "profile_revision bigint NOT NULL CHECK (profile_revision >= 1),",
    "legacy_profile_revision bigint CHECK (legacy_profile_revision >= 1),\n"
    "    profile_revision text CHECK (profile_revision ~ '^sha256:[a-f0-9]{64}$'),\n"
    f"    {_CLAIM_REVISION_CONSTRAINT},",
).replace(
    ".claim_id, OLD.profile_revision,", ".claim_id, OLD.profile_revision, OLD.legacy_profile_revision,"
).replace(
    ".claim_id, NEW.profile_revision,", ".claim_id, NEW.profile_revision, NEW.legacy_profile_revision,"
)
DDL_V9 = DDL + "\n" + PREPARE_CLAIMS_DDL
_RAW_RECEIPT_CONSTRAINT = (
    "CONSTRAINT news_raw_receipt_identity CHECK ("
    "(raw_asset_revision IS NULL AND raw_receipt_id IS NULL) OR "
    "(raw_asset_revision IS NOT NULL AND raw_receipt_id IS NOT NULL "
    "AND raw_asset_revision >= 1 AND raw_receipt_id ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$'))"
)
_RAW_ASSET_REFERENCE_INDEX = (
    "CREATE INDEX IF NOT EXISTS news_source_observations_raw_asset "
    "ON editorial_news.source_observations(instance_id,raw_asset_id,raw_sha256,raw_asset_revision);"
)
DDL = DDL_V9.replace(
    "    PRIMARY KEY (instance_id, observation_hash)",
    "    raw_asset_revision bigint,\n"
    "    raw_receipt_id text,\n"
    f"    {_RAW_RECEIPT_CONSTRAINT},\n"
    "    PRIMARY KEY (instance_id, observation_hash)",
) + "\n" + _RAW_ASSET_REFERENCE_INDEX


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


def migrate_v4_to_v5(connection) -> None:
    """Explicitly retain the requested-use verdict; old rows remain unknown (NULL)."""
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended('editorial_news_schema', 0))"
            )
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_news.schema_meta WHERE singleton=true"
            )
            existing = cursor.fetchone()
            if existing != (4, SCHEMA_V4_DDL_SHA256):
                raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")
            cursor.execute(
                "ALTER TABLE editorial_news.observations ADD COLUMN gate_requested_use text"
            )
            cursor.execute(
                "UPDATE editorial_news.schema_meta SET version=%s, ddl_sha256=%s "
                "WHERE singleton=true AND version=4 AND ddl_sha256=%s RETURNING version",
                (5, SCHEMA_V5_DDL_SHA256, SCHEMA_V4_DDL_SHA256),
            )
            if cursor.fetchone() != (5,):
                raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")


def migrate_v5_to_v6(connection) -> None:
    """Add the exact v6 claim schema without rewriting existing NEWS history."""
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended('editorial_news_schema', 0))"
            )
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_news.schema_meta WHERE singleton=true"
            )
            if cursor.fetchone() != (5, SCHEMA_V5_DDL_SHA256):
                raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")
            cursor.execute(PREPARE_CLAIMS_DDL_V6)
            cursor.execute(
                "UPDATE editorial_news.schema_meta SET version=%s, ddl_sha256=%s "
                "WHERE singleton=true AND version=5 AND ddl_sha256=%s RETURNING version",
                (6, SCHEMA_V6_DDL_SHA256, SCHEMA_V5_DDL_SHA256),
            )
            if cursor.fetchone() != (6,):
                raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")


def migrate_v6_to_v7(connection) -> None:
    """Allow one append-only language receipt event type without changing claim state."""
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended('editorial_news_schema', 0))"
            )
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_news.schema_meta WHERE singleton=true"
            )
            if cursor.fetchone() != (6, SCHEMA_V6_DDL_SHA256):
                raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")
            cursor.execute(
                "ALTER TABLE editorial_news.prepare_claim_events "
                "DROP CONSTRAINT prepare_claim_events_event_type_check, "
                "ADD CONSTRAINT prepare_claim_events_event_type_check CHECK "
                "(event_type IN ('claimed','bound','model_started','completed','review_required',"
                "'duplicate','blocked_unknown','language_check'))"
            )
            cursor.execute(
                "UPDATE editorial_news.schema_meta SET version=%s, ddl_sha256=%s "
                "WHERE singleton=true AND version=6 AND ddl_sha256=%s RETURNING version",
                (7, SCHEMA_V7_DDL_SHA256, SCHEMA_V6_DDL_SHA256),
            )
            if cursor.fetchone() != (7,):
                raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")


def migrate_v7_to_v8(connection) -> None:
    """Bind poll outcomes to their activation/profile revisions without backfill."""
    digest = SCHEMA_V8_DDL_SHA256
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended('editorial_news_schema', 0))"
            )
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_news.schema_meta WHERE singleton=true"
            )
            existing = cursor.fetchone()
            if existing == (8, digest):
                cursor.execute(
                    "SELECT column_name, data_type, is_nullable "
                    "FROM information_schema.columns "
                    "WHERE table_schema='editorial_news' AND table_name='source_poll_events' "
                    "AND column_name IN ('activation_revision','profile_revision') "
                    "ORDER BY column_name"
                )
                if cursor.fetchall() != [
                    ("activation_revision", "bigint", "YES"),
                    ("profile_revision", "text", "YES"),
                ]:
                    raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")
                return
            if existing != (7, SCHEMA_V7_DDL_SHA256):
                raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")
            cursor.execute(
                "ALTER TABLE editorial_news.source_poll_events "
                "ADD COLUMN activation_revision bigint "
                "CHECK (activation_revision IS NULL OR activation_revision >= 1), "
                "ADD COLUMN profile_revision text "
                "CHECK (profile_revision IS NULL OR profile_revision ~ '^sha256:[a-f0-9]{64}$')"
            )
            cursor.execute(
                "UPDATE editorial_news.schema_meta SET version=%s, ddl_sha256=%s "
                "WHERE singleton=true AND version=7 AND ddl_sha256=%s RETURNING version",
                (8, digest, SCHEMA_V7_DDL_SHA256),
            )
            if cursor.fetchone() != (8,):
                raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")


def migrate_v8_to_v9(connection) -> None:
    """Keep numeric history intact and bind future prepare claims to a registry SHA."""
    digest = SCHEMA_V9_DDL_SHA256
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('editorial_news_schema', 0))")
        cursor.execute("SELECT version, ddl_sha256 FROM editorial_news.schema_meta WHERE singleton=true")
        source = cursor.fetchone()
        if source == (9, digest):
            cursor.execute(
                "SELECT column_name,data_type,is_nullable FROM information_schema.columns "
                "WHERE table_schema='editorial_news' AND table_name='prepare_claims' "
                "AND column_name IN ('legacy_profile_revision','profile_revision') ORDER BY column_name"
            )
            if cursor.fetchall() != [
                ("legacy_profile_revision", "bigint", "YES"), ("profile_revision", "text", "YES"),
            ]:
                raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")
            return
        if source != (8, SCHEMA_V8_DDL_SHA256):
            raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")
        cursor.execute(
            "ALTER TABLE editorial_news.prepare_claims "
            "RENAME COLUMN profile_revision TO legacy_profile_revision"
        )
        cursor.execute(
            "ALTER TABLE editorial_news.prepare_claims RENAME CONSTRAINT "
            "prepare_claims_profile_revision_check TO prepare_claims_legacy_profile_revision_check"
        )
        cursor.execute(
            "ALTER TABLE editorial_news.prepare_claims ALTER COLUMN legacy_profile_revision DROP NOT NULL, "
            "ADD COLUMN profile_revision text CHECK (profile_revision ~ '^sha256:[a-f0-9]{64}$'), "
            f"ADD {_CLAIM_REVISION_CONSTRAINT}"
        )
        trigger_function = PREPARE_CLAIMS_DDL.split(
            "CREATE OR REPLACE FUNCTION editorial_news.guard_prepare_claim_mutation()", 1
        )[1].split("DO $$", 1)[0]
        cursor.execute("CREATE OR REPLACE FUNCTION editorial_news.guard_prepare_claim_mutation()"
                       + trigger_function)
        cursor.execute(
            "UPDATE editorial_news.schema_meta SET version=%s, ddl_sha256=%s "
            "WHERE singleton=true AND version=8 AND ddl_sha256=%s RETURNING version",
            (9, digest, SCHEMA_V8_DDL_SHA256),
        )
        if cursor.fetchone() != (9,):
            raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")


def migrate_v9_to_v10(connection) -> None:
    """Keep old raw observations intact and store exact new C05 receipt identities."""
    digest = ddl_sha256()
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('editorial_news_schema', 0))")
        cursor.execute("SELECT version, ddl_sha256 FROM editorial_news.schema_meta WHERE singleton=true")
        source = cursor.fetchone()
        if source == (10, digest):
            return
        if source != (9, SCHEMA_V9_DDL_SHA256):
            raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")
        cursor.execute(
            "ALTER TABLE editorial_news.source_observations ADD COLUMN raw_asset_revision bigint, "
            f"ADD COLUMN raw_receipt_id text, ADD {_RAW_RECEIPT_CONSTRAINT}"
        )
        cursor.execute(_RAW_ASSET_REFERENCE_INDEX)
        cursor.execute(
            "UPDATE editorial_news.schema_meta SET version=10,ddl_sha256=%s "
            "WHERE singleton=true AND version=9 AND ddl_sha256=%s RETURNING version",
            (digest, SCHEMA_V9_DDL_SHA256),
        )
        if cursor.fetchone() != (10,):
            raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")


def _raw_receipt_identity(receipt: dict[str, Any]) -> tuple[int | None, str | None]:
    if "revision" not in receipt and "receipt_id" not in receipt:
        return None, None
    revision, receipt_id = receipt.get("revision"), receipt.get("receipt_id")
    if (type(revision) is not int or not 1 <= revision <= 2**63 - 1
            or not isinstance(receipt_id, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", receipt_id)):
        raise ValueError("NEWS_RAW_RECEIPT_IDENTITY_INVALID")
    return revision, receipt_id


def _require_terms_receipt_identity(receipt: dict[str, Any]) -> None:
    revision, receipt_id = _raw_receipt_identity(receipt)
    asset_id, size = receipt.get("asset_id"), receipt.get("size_bytes")
    if (revision is None or receipt_id is None or type(size) is not int or not 1 <= size <= 2**63 - 1
            or not isinstance(asset_id, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", asset_id)):
        raise ValueError("NEWS_LICENSE_TERMS_RECEIPT_INVALID")


def _check_bound_terms_receipt(observation, rights, receipt):
    proof = observation.get("license_terms")
    if proof is not None:
        if proof != {"format": rights.get("license_terms_format"), "sha256": rights.get("license_terms_sha256")}:
            raise ValueError("NEWS_LICENSE_TERMS_RECEIPT_INVALID")
        _require_terms_receipt_identity(receipt)


def _row_to_history(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "event_id": row[0], "observation_id": row[1], "source_id": row[2],
        "external_id": row[3], "url": row[4], "title": row[5], "text": row[6],
        "text_hash": row[7], "published_at": row[8], "updated_at": row[9],
        "publisher_group": row[10], "publisher_group_evidence_hash": row[11],
        "gate_accepted": row[12], "decision": row[13],
    }


def _history(cursor, instance_id: str, candidate: dict[str, Any]) -> list[dict[str, Any]]:
    url = canonical_news_url(candidate.get("url", ""))
    published_at = float(candidate["published_at"])
    cursor.execute(
        "SELECT event_id, observation_id, source_id, external_id, canonical_url, title, body, "
        "text_hash, published_at, updated_at, publisher_group, publisher_group_evidence_hash, gate_accepted, decision "
        "FROM editorial_news.observations "
        "WHERE instance_id=%s AND (canonical_url=%s OR (source_id=%s AND external_id=%s)) "
        "ORDER BY received_at DESC LIMIT %s",
        (instance_id, url, candidate["source_id"], candidate["external_id"], MAX_HISTORY // 2),
    )
    direct = [_row_to_history(row) for row in cursor.fetchall()]
    cursor.execute(
        "SELECT event_id, observation_id, source_id, external_id, canonical_url, title, body, "
        "text_hash, published_at, updated_at, publisher_group, publisher_group_evidence_hash, gate_accepted, decision "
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
    return _record_validated_candidate(connection, profile=profile, candidate=candidate)


def _record_validated_candidate(connection, *, profile: dict[str, Any],
                                candidate: dict[str, Any]) -> dict[str, Any]:
    instance_id = profile["instance_id"]
    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"editorial_news:{instance_id}",),
                )
                history = _history(cursor, instance_id, candidate)
                plan = _plan_validated_candidate(profile, history, candidate)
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
                    "gate_reason_codes, gate_requested_use) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
                    "%s::jsonb, %s, %s::jsonb, %s) "
                    "ON CONFLICT (instance_id, observation_id) DO NOTHING "
                    "RETURNING observation_id",
                    (instance_id, observation["observation_id"], event_id, observation["source_id"],
                     observation["external_id"], observation["url"], observation["title"],
                     observation["text"], observation["text_hash"], observation["published_at"],
                     observation["updated_at"], observation["publisher_group"],
                     observation["publisher_group_evidence_hash"], plan["decision"],
                     json.dumps(plan["reason_codes"], ensure_ascii=False),
                     plan["gate"]["accepted"],
                     json.dumps(plan["gate"]["reason_codes"] + plan["gate"].get("language_diagnostics", []), ensure_ascii=False),
                     plan["gate"]["requested_use"]),
                )
                inserted = cursor.fetchone() is not None
                if not inserted and plan["decision"] != "duplicate":
                    plan = {**plan, "decision": "duplicate",
                            "reason_codes": ["OBSERVATION_ALREADY_RECORDED"]}
                return {**plan,
                        "persisted": inserted, "instance_id": instance_id}
    except NewsStoreError:
        raise
    except (KeyError, TypeError, ValueError):
        raise NewsStoreError("NEWS_CANDIDATE_INVALID") from None


def commit_source_page(
    connection,
    *,
    profile: dict[str, Any],
    observation: dict[str, Any],
    raw_receipt: dict[str, Any],
    next_cursor: Any,
    expected_cursor_revision: int,
) -> dict[str, Any]:
    """Atomically append a source observation and CAS the per-source cursor.

    The raw asset must already be durable. This transaction never fetches a
    source or enables a profile; it only records an externally supplied capture.
    """
    try:
        validate_profile(profile)
        validate_source_observation(observation)
        instance_id = profile["instance_id"]
        source_id = observation["source_id"]
        source = next((row for row in profile["sources"] if row["source_id"] == source_id), None)
        if (
            source is None
            or observation.get("contract") != "SourceObservation/v1"
            or observation.get("instance_id") != instance_id
        ):
            raise ValueError
        raw_hash = observation["raw_hash"]
        digest = raw_hash.removeprefix("sha256:")
        if (
            len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)
            or raw_receipt.get("sha256") != digest
            or not isinstance(raw_receipt.get("asset_id"), str)
            or not raw_receipt["asset_id"]
            or type(raw_receipt.get("size_bytes")) is not int
            or raw_receipt["size_bytes"] < 0
        ):
            raise ValueError
        asset_revision, receipt_id = _raw_receipt_identity(raw_receipt)
        _check_bound_terms_receipt(observation, source["rights"], raw_receipt)
        if type(expected_cursor_revision) is not int or expected_cursor_revision < 0:
            raise ValueError
        cursor_json = json.dumps(
            next_cursor, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        if len(cursor_json.encode("utf-8")) > 8192:
            raise ValueError
        observation_json = json.dumps(
            observation, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        observation_hash = hashlib.sha256(observation_json.encode("utf-8")).hexdigest()
        observation_cursor = observation.get("cursor")
        if observation_cursor is not None and (
            not isinstance(observation_cursor, str) or len(observation_cursor) > 2048
        ):
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError):
        raise NewsStoreError("SOURCE_OBSERVATION_INVALID") from None

    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"editorial_news:cursor:{instance_id}:{source_id}",),
                )
                cursor.execute(
                    "SELECT cursor_revision FROM editorial_news.source_cursors "
                    "WHERE instance_id=%s AND source_id=%s FOR UPDATE",
                    (instance_id, source_id),
                )
                existing = cursor.fetchone()
                actual_revision = existing[0] if existing else 0
                if actual_revision != expected_cursor_revision:
                    raise NewsStoreError("SOURCE_CURSOR_REVISION_CONFLICT")
                cursor.execute(
                    "INSERT INTO editorial_news.source_observations "
                    "(instance_id, observation_hash, source_id, raw_asset_id, raw_sha256, "
                    "raw_size_bytes, observation, raw_asset_revision, raw_receipt_id) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s) "
                    "ON CONFLICT (instance_id, observation_hash) DO NOTHING",
                    (
                        instance_id,
                        observation_hash,
                        source_id,
                        raw_receipt["asset_id"],
                        digest,
                        raw_receipt["size_bytes"],
                        observation_json,
                        asset_revision,
                        receipt_id,
                    ),
                )
                new_revision = expected_cursor_revision + 1
                cursor.execute(
                    "INSERT INTO editorial_news.source_cursors "
                    "(instance_id, source_id, cursor_state, cursor_revision) "
                    "VALUES (%s, %s, %s::jsonb, %s) "
                    "ON CONFLICT (instance_id, source_id) DO UPDATE "
                    "SET cursor_state=EXCLUDED.cursor_state, cursor_revision=EXCLUDED.cursor_revision, "
                    "updated_at=now() WHERE editorial_news.source_cursors.cursor_revision=%s "
                    "RETURNING cursor_revision",
                    (instance_id, source_id, cursor_json, new_revision, expected_cursor_revision),
                )
                updated = cursor.fetchone()
                if not updated or updated[0] != new_revision:
                    raise NewsStoreError("SOURCE_CURSOR_REVISION_CONFLICT")
        return {
            "instance_id": instance_id,
            "source_id": source_id,
            "cursor": next_cursor,
            "cursor_revision": new_revision,
            "observation_hash": observation_hash,
        }
    except NewsStoreError:
        raise
    except Exception as exc:
        # Preserve database errors for conservative reconciliation; never retry here.
        raise NewsStoreError("SOURCE_PAGE_COMMIT_UNKNOWN") from exc


def commit_source_poll_outcome(connection, *, profile: dict[str, Any], source_id: str,
                               poll_id: str, state: dict[str, Any],
                               expected_revision: int,
                               activation_revision: int,
                               profile_revision: str,
                               raw_pages: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Persist poll outcome and attach any captured raw pages atomically.

    Failure observations are stored without changing the source cursor. The raw
    bytes must already have durable C05 receipts, and receipts plus poll event
    commit atomically. A successful batch may pass all pagination pages here.
    """
    try:
        validate_profile(profile)
        source = next((row for row in profile["sources"] if row["source_id"] == source_id), None)
        if source is None:
            raise ValueError
        if (not isinstance(poll_id, str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", poll_id)):
            raise ValueError
        if (type(expected_revision) is not int or expected_revision < 0
                or type(activation_revision) is not int or activation_revision < 1
                or not isinstance(profile_revision, str)
                or not re.fullmatch(r"sha256:[a-f0-9]{64}", profile_revision)):
            raise ValueError
        outcome = state["last_outcome"]
        outcome_at = state["last_attempt_at"]
        next_poll_at = state["next_poll_at"]
        failures = state["consecutive_failures"]
        required_state_keys = {"consecutive_failures", "last_attempt_at", "last_success_at",
                               "next_poll_at", "last_error_code", "last_outcome"}
        if outcome not in {"success", "not_modified", "failure"}:
            raise ValueError
        allowed_state_keys = required_state_keys | ({"backoff_seconds"} if outcome == "failure" else set())
        if "item_rejected" in state:
            from legacy_collector_adapter import valid_item_rejections

            rejected = state["item_rejected"]
            if (outcome != "success" or profile["profile"] != "news"
                    or profile["pipeline"].get("translation") != "none"
                    or profile["topics"]["languages"] != ["ru"]
                    or source["kind"] != "rss"
                    or not raw_pages or not valid_item_rejections(rejected)):
                raise ValueError
            allowed_state_keys.add("item_rejected")
        if frozenset(state) not in {frozenset(allowed_state_keys),
                                    frozenset(allowed_state_keys | {"storage_admission"})}:
            raise ValueError
        if "storage_admission" in state:
            from storage_admission import valid_durable_admission_receipt

            if not valid_durable_admission_receipt(
                    state["storage_admission"], operation="new_collection",
                    instance_id=profile["instance_id"], profile=profile["profile"]):
                raise ValueError
        if (not isinstance(outcome_at, (int, float)) or isinstance(outcome_at, bool)
                or not math.isfinite(outcome_at)
                or not isinstance(next_poll_at, (int, float)) or isinstance(next_poll_at, bool)
                or not math.isfinite(next_poll_at)
                or type(failures) is not int or not 0 <= failures <= 32):
            raise ValueError
        if outcome == "failure" and failures < 1:
            raise ValueError
        error_code = state.get("last_error_code")
        if outcome == "failure" and (
            not isinstance(error_code, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", error_code)
        ):
            raise ValueError
        if outcome != "failure" and (error_code is not None or failures != 0):
            raise ValueError
        last_success = state["last_success_at"]
        if last_success is not None and (
            not isinstance(last_success, (int, float)) or isinstance(last_success, bool)
            or not math.isfinite(last_success)
        ):
            raise ValueError
        if outcome == "failure" and (
            type(state["backoff_seconds"]) is not int
            or not 1 <= state["backoff_seconds"] <= 86400
        ):
            raise ValueError
        state_json = json.dumps(state, ensure_ascii=False, sort_keys=True,
                                separators=(",", ":"))
        state_hash = hashlib.sha256(state_json.encode("utf-8")).hexdigest()
        if len(state_json.encode("utf-8")) > 8192:
            raise ValueError
        if raw_pages is None:
            raw_pages = []
        if not isinstance(raw_pages, list) or len(raw_pages) > 20:
            raise ValueError
        stored_raw_pages = []
        rights = source["rights"]
        require_terms = rights.get("license_terms_format") is not None and outcome in {"success", "not_modified"}
        complete_terms = 0
        for raw_page in raw_pages:
            if not isinstance(raw_page, dict) or set(raw_page) != {"observation", "receipt"}:
                raise ValueError
            source_observation, raw_receipt = raw_page["observation"], raw_page["receipt"]
            validate_source_observation(source_observation)
            digest = source_observation["raw_hash"].removeprefix("sha256:")
            if (source_observation["instance_id"] != profile["instance_id"]
                    or source_observation["source_id"] != source_id
                    or not isinstance(raw_receipt, dict)
                    or raw_receipt.get("sha256") != digest
                    or not isinstance(raw_receipt.get("asset_id"), str)
                    or not raw_receipt["asset_id"]
                    or type(raw_receipt.get("size_bytes")) is not int
                    or raw_receipt["size_bytes"] < 0):
                raise ValueError
            _check_bound_terms_receipt(source_observation, rights, raw_receipt)
            if require_terms and source_observation["url"] == rights["license_url"]:
                if source_observation.get("license_terms") is None or source_observation["completeness"] != "complete":
                    raise ValueError
                complete_terms += 1
            observation_json = json.dumps(source_observation, ensure_ascii=False,
                                          sort_keys=True, separators=(",", ":"))
            observation_hash = hashlib.sha256(observation_json.encode("utf-8")).hexdigest()
            stored_raw_pages.append((observation_hash, raw_receipt["asset_id"], digest,
                                     raw_receipt["size_bytes"], observation_json,
                                     *_raw_receipt_identity(raw_receipt)))
        if require_terms and complete_terms != 1:
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError):
        raise NewsStoreError("SOURCE_POLL_STATE_INVALID") from None

    instance_id = profile["instance_id"]
    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                for observation_hash, asset_id, digest, size_bytes, observation_json, revision, receipt_id in stored_raw_pages:
                    cursor.execute(
                        "INSERT INTO editorial_news.source_observations "
                        "(instance_id, observation_hash, source_id, raw_asset_id, raw_sha256, "
                        "raw_size_bytes, observation, raw_asset_revision, raw_receipt_id) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s) "
                        "ON CONFLICT (instance_id, observation_hash) DO NOTHING",
                        (instance_id, observation_hash, source_id, asset_id, digest,
                         size_bytes, observation_json, revision, receipt_id),
                    )
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"editorial_news:poll:{instance_id}:{source_id}",),
                )
                cursor.execute(
                    "SELECT revision FROM editorial_news.source_poll_state "
                    "WHERE instance_id=%s AND source_id=%s FOR UPDATE",
                    (instance_id, source_id),
                )
                existing = cursor.fetchone()
                actual_revision = existing[0] if existing else 0
                if actual_revision != expected_revision:
                    raise NewsStoreError("SOURCE_POLL_REVISION_CONFLICT")
                new_revision = expected_revision + 1
                cursor.execute(
                    "INSERT INTO editorial_news.source_poll_events "
                    "(instance_id, source_id, poll_id, state_revision, activation_revision, "
                    "profile_revision, outcome, outcome_at, "
                    "next_poll_at, error_code, state_hash, state) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb) "
                    "ON CONFLICT DO NOTHING "
                    "RETURNING poll_id",
                    (instance_id, source_id, poll_id, new_revision, activation_revision,
                     profile_revision, outcome, outcome_at, next_poll_at,
                     state.get("last_error_code"), state_hash, state_json),
                )
                if cursor.fetchone() is None:
                    raise NewsStoreError("SOURCE_POLL_ID_CONFLICT")
                cursor.execute(
                    "INSERT INTO editorial_news.source_poll_state "
                    "(instance_id, source_id, state, revision) VALUES (%s, %s, %s::jsonb, %s) "
                    "ON CONFLICT (instance_id, source_id) DO UPDATE "
                    "SET state=EXCLUDED.state, revision=EXCLUDED.revision, updated_at=now() "
                    "WHERE editorial_news.source_poll_state.revision=%s RETURNING revision",
                    (instance_id, source_id, state_json, new_revision, expected_revision),
                )
                updated = cursor.fetchone()
                if not updated or updated[0] != new_revision:
                    raise NewsStoreError("SOURCE_POLL_REVISION_CONFLICT")
        return {"instance_id": instance_id, "source_id": source_id, "poll_id": poll_id,
                "state": state, "revision": new_revision, "state_hash": state_hash}
    except NewsStoreError:
        raise
    except Exception as exc:
        raise NewsStoreError("SOURCE_POLL_COMMIT_UNKNOWN") from exc


def commit_source_poll_batch(
    connection,
    *,
    profile: dict[str, Any],
    source_observation: dict[str, Any],
    raw_receipt: dict[str, Any],
    next_cursor: Any,
    expected_cursor_revision: int,
    poll_id: str,
    poll_state: dict[str, Any],
    expected_poll_revision: int,
    activation_revision: int,
    profile_revision: str,
    candidates: list[dict[str, Any]],
    raw_pages: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Commit a fetched page, its news candidates and poll state atomically.

    The raw bytes must already have a durable C05 receipt. Nested transaction
    contexts use savepoints under the outer transaction, so cursor, event
    clustering, observations and poll journal either commit together or roll
    back together. This function performs no network access or publication.
    """
    if not isinstance(candidates, list):
        raise NewsStoreError("NEWS_BATCH_INVALID")
    if raw_pages is None:
        raw_pages = [{"observation": source_observation, "receipt": raw_receipt}]
    if (not isinstance(raw_pages, list) or not 1 <= len(raw_pages) <= 20
            or raw_pages[-1] != {"observation": source_observation, "receipt": raw_receipt}):
        raise NewsStoreError("NEWS_RAW_PAGE_BATCH_INVALID")
    try:
        with connection.transaction():
            page = commit_source_page(
                connection,
                profile=profile,
                observation=source_observation,
                raw_receipt=raw_receipt,
                next_cursor=next_cursor,
                expected_cursor_revision=expected_cursor_revision,
            )
            # commit_source_page validated this same profile before updating its cursor.
            recorded = []
            rejected = dict(poll_state.get("item_rejected", {}))
            skipped = {pos for positions in rejected.values() for pos in positions}
            position = 0
            for candidate in candidates:
                position += 1
                while position in skipped:
                    position += 1
                try:
                    # Each nested transaction rolls back its own savepoint on failure.
                    recorded.append(_record_validated_candidate(
                        connection, profile=profile, candidate=candidate,
                    ))
                except Exception as exc:
                    # Only PostgreSQL character repertoire / conversion errors are
                    # local to the row. Never swallow a timeout, disk or CAS failure.
                    if getattr(exc, "sqlstate", None) not in {"22021", "22P05"}:
                        raise
                    rejected.setdefault("ITEM_ENCODING_INVALID", []).append(position)
            if rejected:
                if not recorded:
                    raise NewsStoreError("NEWS_NO_VALID_ITEMS")
                poll_state = {**poll_state, "item_rejected": rejected}
            poll = commit_source_poll_outcome(
                connection,
                profile=profile,
                source_id=source_observation["source_id"],
                poll_id=poll_id,
                state=poll_state,
                expected_revision=expected_poll_revision,
                activation_revision=activation_revision,
                profile_revision=profile_revision,
                raw_pages=raw_pages,
            )
        return {"page": page, "candidates": recorded, "poll": poll,
                **({"item_rejected": rejected} if rejected else {})}
    except NewsStoreError:
        raise
    except Exception as exc:
        # An outer transaction error may occur after commit was attempted; callers
        # must inspect the durable cursor and poll journal before any retry.
        raise NewsStoreError("NEWS_BATCH_COMMIT_UNKNOWN") from exc


TITLE_LANGUAGE_RECHECK_CONDITION_SQL = (
    "NOT gate_accepted AND gate_reason_codes='[\"LANGUAGE_NOT_ALLOWED_OR_UNKNOWN\","
    "\"NEWS_RU_TITLE_LANGUAGE_UNCERTAIN\"]'::jsonb AND event_id IS NOT NULL "
    "AND NOT EXISTS (SELECT 1 FROM editorial_news.observations sibling "
    "WHERE sibling.instance_id=o.instance_id AND sibling.event_id=o.event_id "
    "AND sibling.observation_id<>o.observation_id)"
)


def language_recheck_sql(config):
    from news_filter import INPUT_LANGUAGE_DIAGNOSTICS, input_language_diagnostic

    if not input_language_diagnostic(config):
        return TITLE_LANGUAGE_RECHECK_CONDITION_SQL, ()
    return (
        "NOT gate_accepted AND jsonb_typeof(gate_reason_codes)='array' "
        "AND gate_reason_codes <> '[]'::jsonb AND gate_reason_codes <@ %s::jsonb "
        "AND event_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM editorial_news.observations sibling "
        "WHERE sibling.instance_id=o.instance_id AND sibling.event_id=o.event_id "
        "AND sibling.observation_id<>o.observation_id)", (json.dumps(INPUT_LANGUAGE_DIAGNOSTICS),)
    )


def read_event_digest(connection, profile_record: dict[str, Any], *,
                      observation_id: str | None = None,
                      excluded_source_ids: frozenset[str] = frozenset(),
                      prepare_title_rechecks: bool = False) -> dict[str, Any]:
    """Read the recent list or replay one still-current, eligible observation."""
    config = profile_record["config"]
    if config["profile"] not in ("finance", "news"):
        raise NewsStoreError("EVENT_DIGEST_PROFILE_INVALID")
    sources = [source["source_id"] for source in config["sources"]
               if source["source_id"] not in excluded_source_ids
               and source["rights"]["status"] == "verified"
               and "summary" in source["rights"]["allowed_uses"]]
    projection = ""
    priority = ""
    recheck_condition, language_params = language_recheck_sql(config)
    gate = "gate_accepted"
    claim_filter = ""
    if prepare_title_rechecks:
        if (config["profile"] != "news" or config["topics"]["languages"] != ["ru"]
                or config["pipeline"]["translation"] != "none"):
            raise NewsStoreError("NEWS_RU_NO_TRANSLATION_PROFILE_REQUIRED")
        projection = ", NOT gate_accepted AS recheck_title"
        # Отбор до LIMIT оставляет место прошедшим фильтр новостям даже при
        # наплыве заголовков, которым нужна дополнительная языковая проверка.
        priority = "recheck_title ASC, "
        gate = (
            "gate_accepted OR (" + recheck_condition
            + " AND decision='new_event' AND published_at BETWEEN extract(epoch FROM now()) - %s "
            "AND extract(epoch FROM now()))"
        )
        claim_filter = (
            "AND NOT EXISTS (SELECT 1 FROM editorial_news.prepare_claims claim "
            "WHERE claim.instance_id=o.instance_id AND claim.observation_id=o.observation_id "
            "AND claim.state IN ('completed','review_required','duplicate','blocked_unknown')) "
        )
    max_age = config["freshness"]["max_publish_age_seconds"]
    recheck_params = (*language_params, max_age) if prepare_title_rechecks else ()
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        cursor.execute(
            "SELECT * FROM (SELECT DISTINCT ON (event_id) event_id, observation_id, source_id, "  # noqa: S608 - fixed SQL fragments, all values bound
            "canonical_url, title, COALESCE(updated_at,published_at) AS event_time, decision" + projection + " "
            "FROM editorial_news.observations AS o WHERE instance_id=%s AND source_id=ANY(%s) "
            "AND NOT EXISTS (SELECT 1 FROM editorial_news.source_poll_events AS p "
            "WHERE p.instance_id=o.instance_id AND p.source_id=o.source_id "
            "AND p.created_at >= o.received_at "
            "AND p.error_code IN ('SOURCE_LICENSE_TERMS_CHANGED','SOURCE_LICENSE_URL_CHANGED')) "
            "AND (%s::text IS NULL OR o.event_id=(SELECT pin.event_id FROM editorial_news.observations pin "
            "WHERE pin.instance_id=o.instance_id AND pin.observation_id=%s)) "
            "AND event_id IS NOT NULL AND (" + gate + ") " + claim_filter + "AND gate_requested_use='summary' "
            "AND COALESCE(updated_at,published_at) BETWEEN extract(epoch FROM now()) - %s "
            "AND extract(epoch FROM now()) ORDER BY event_id,event_time DESC,received_at DESC,observation_id) "
            "AS recent WHERE (%s::text IS NULL OR observation_id=%s) ORDER BY "
            + priority + "event_time DESC,event_id LIMIT 20",
            (config["instance_id"], sources, observation_id, observation_id,
             *recheck_params, max_age, observation_id, observation_id),
        )
        fields = ("event_id", "observation_id", "source_id", "url", "title", "event_time", "decision")
        if prepare_title_rechecks:
            fields += ("recheck_title",)
        events = [dict(zip(fields, row, strict=True)) for row in cursor.fetchall()]
    return {"version": "event-digest-review-v1", "instance_id": config["instance_id"],
            "profile_revision": profile_record["revision"], "events": events, "publishable": False}
