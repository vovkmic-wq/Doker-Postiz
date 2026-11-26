"""PostgreSQL registry for immutable profiles and audited poll-only activation.

This module is deliberately independent of the legacy science API. Profile
revisions remain paused/manual; a separate CAS journal can authorize source
polling only. It never provisions or sends work. The caller owns the connection
and must use the dedicated control database.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any
import uuid

from validate_profiles import validate_profile


DDL = """
CREATE TABLE IF NOT EXISTS editorial_control.instances (
    instance_id text PRIMARY KEY,
    profile_id text NOT NULL,
    current_revision text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS editorial_control.profile_revisions (
    instance_id text NOT NULL REFERENCES editorial_control.instances(instance_id),
    revision text NOT NULL,
    config jsonb NOT NULL,
    actor text NOT NULL,
    command_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, revision),
    UNIQUE (command_id)
);
CREATE TABLE IF NOT EXISTS editorial_control.commands (
    command_id uuid PRIMARY KEY,
    instance_id text NOT NULL,
    expected_revision text,
    resulting_revision text NOT NULL,
    actor text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS editorial_control.target_bindings (
    platform text NOT NULL CHECK (platform IN ('max', 'telegram')),
    target_id text NOT NULL,
    instance_id text NOT NULL REFERENCES editorial_control.instances(instance_id),
    command_id uuid NOT NULL,
    bound_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (platform, target_id),
    UNIQUE (command_id)
);
CREATE TABLE IF NOT EXISTS editorial_control.target_binding_commands (
    command_id uuid PRIMARY KEY,
    platform text NOT NULL,
    target_id text NOT NULL,
    instance_id text NOT NULL REFERENCES editorial_control.instances(instance_id),
    actor text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS editorial_control.profile_activation_state (
    instance_id text PRIMARY KEY REFERENCES editorial_control.instances(instance_id),
    activation_revision bigint NOT NULL CHECK (activation_revision >= 1),
    profile_revision text NOT NULL CHECK (profile_revision ~ '^sha256:[a-f0-9]{64}$'),
    state text NOT NULL CHECK (state IN ('paused', 'polling')),
    source_ids jsonb NOT NULL CHECK (
      CASE WHEN jsonb_typeof(source_ids)='array' THEN
        (state='paused' AND source_ids='[]'::jsonb)
        OR (state='polling' AND jsonb_array_length(source_ids)>0)
      ELSE false END
    ),
    plan_sha256 text NOT NULL CHECK (plan_sha256 ~ '^[a-f0-9]{64}$'),
    actor text NOT NULL,
    command_id uuid NOT NULL UNIQUE,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS editorial_control.profile_activation_events (
    command_id uuid PRIMARY KEY,
    instance_id text NOT NULL REFERENCES editorial_control.instances(instance_id),
    expected_activation_revision bigint NOT NULL CHECK (expected_activation_revision >= 0),
    resulting_activation_revision bigint NOT NULL CHECK (resulting_activation_revision >= 1),
    profile_revision text NOT NULL CHECK (profile_revision ~ '^sha256:[a-f0-9]{64}$'),
    state text NOT NULL CHECK (state IN ('paused', 'polling')),
    plan_sha256 text NOT NULL CHECK (plan_sha256 ~ '^[a-f0-9]{64}$'),
    plan jsonb NOT NULL,
    actor text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (instance_id, resulting_activation_revision),
    CHECK (jsonb_typeof(plan)='object' AND plan->>'state'=state
           AND plan->>'plan_sha256'=plan_sha256)
);
CREATE OR REPLACE FUNCTION editorial_control.reject_activation_event_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'PROFILE_ACTIVATION_HISTORY_IMMUTABLE';
END;
$$;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'profile_activation_events_immutable'
                   AND tgrelid = 'editorial_control.profile_activation_events'::regclass) THEN
        CREATE TRIGGER profile_activation_events_immutable
        BEFORE UPDATE OR DELETE ON editorial_control.profile_activation_events
        FOR EACH ROW EXECUTE FUNCTION editorial_control.reject_activation_event_mutation();
    END IF;
END;
$$;
"""
SCHEMA_VERSION = 2
SCHEMA_V1_DDL_SHA256 = "aab68fee9018c137d77ca1c7eaf6bd32938673308d420074b1a78ae86d637fd2"
SCHEMA_META_DDL = """
CREATE SCHEMA IF NOT EXISTS editorial_control;
CREATE TABLE IF NOT EXISTS editorial_control.schema_meta (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    version integer NOT NULL,
    ddl_sha256 text NOT NULL,
    initialized_at timestamptz NOT NULL DEFAULT now()
);
"""


class RegistryError(ValueError):
    """A rejected registry command with a stable machine-readable code."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def canonical_config(config: dict[str, Any]) -> tuple[bytes, str]:
    validate_profile(config)
    raw = json.dumps(config, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), allow_nan=False).encode("utf-8")
    return raw, "sha256:" + hashlib.sha256(raw).hexdigest()


def initialize(connection) -> None:
    """Initialize or verify the pinned control schema; never upgrade implicitly."""
    ddl_digest = hashlib.sha256((SCHEMA_META_DDL + "\n" + DDL).encode("utf-8")).hexdigest()
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('editorial_control_schema', 0))")
            cursor.execute("SELECT version, ddl_sha256 FROM editorial_control.schema_meta WHERE singleton=true")
            existing = cursor.fetchone()
            if existing and existing != (SCHEMA_VERSION, ddl_digest):
                raise RegistryError("SCHEMA_MIGRATION_REQUIRED")
            if existing is None:
                cursor.execute("SELECT to_regclass('editorial_control.instances')")
                if cursor.fetchone()[0] is not None:
                    raise RegistryError("SCHEMA_MIGRATION_REQUIRED")
            cursor.execute(DDL)
            if existing is None:
                cursor.execute("INSERT INTO editorial_control.schema_meta(singleton, version, ddl_sha256) "
                               "VALUES (true, %s, %s)", (SCHEMA_VERSION, ddl_digest))


def migrate_v1_to_v2(connection) -> None:
    """Explicitly add the activation journal to a verified v1 control schema."""
    ddl_digest = hashlib.sha256((SCHEMA_META_DDL + "\n" + DDL).encode("utf-8")).hexdigest()
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('editorial_control_schema', 0))")
            cursor.execute("SELECT version, ddl_sha256 FROM editorial_control.schema_meta WHERE singleton=true FOR UPDATE")
            existing = cursor.fetchone()
            if existing == (SCHEMA_VERSION, ddl_digest):
                return
            if existing != (1, SCHEMA_V1_DDL_SHA256):
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute("SELECT to_regclass('editorial_control.instances')")
            if cursor.fetchone()[0] is None:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")
            cursor.execute(DDL)
            cursor.execute(
                "UPDATE editorial_control.schema_meta SET version=%s, ddl_sha256=%s "
                "WHERE singleton=true AND version=1 AND ddl_sha256=%s",
                (SCHEMA_VERSION, ddl_digest, SCHEMA_V1_DDL_SHA256),
            )
            if cursor.rowcount != 1:
                raise RegistryError("SCHEMA_MIGRATION_SOURCE_MISMATCH")


def apply_profile_command(connection, *, command_id: str, actor: str,
                          config: dict[str, Any], expected_revision: str | None) -> dict[str, str]:
    """Create/update a paused config using command idempotency and revision CAS.

    Exact retries return the original result. Reusing a command ID for a
    different payload, or applying against a stale revision, is rejected.
    This function does not activate profiles or create Docker resources.
    """
    try:
        command_id = str(uuid.UUID(command_id))
    except (AttributeError, TypeError, ValueError):
        raise RegistryError("COMMAND_ID_INVALID") from None
    if not isinstance(actor, str) or not actor.strip() or len(actor) > 128:
        raise RegistryError("ACTOR_INVALID")
    try:
        raw, revision = canonical_config(config)
    except (TypeError, ValueError):
        raise RegistryError("PROFILE_INVALID") from None
    instance_id = config["instance_id"]

    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (instance_id,))
            cursor.execute(
                "SELECT instance_id, expected_revision, resulting_revision, actor "
                "FROM editorial_control.commands WHERE command_id = %s FOR UPDATE",
                (command_id,),
            )
            prior = cursor.fetchone()
            if prior:
                if (prior[0] != instance_id or prior[1] != expected_revision
                        or prior[2] != revision or prior[3] != actor):
                    raise RegistryError("COMMAND_ID_REUSED")
                return {"instance_id": instance_id, "revision": revision, "result": "idempotent"}

            cursor.execute(
                "SELECT current_revision FROM editorial_control.instances "
                "WHERE instance_id = %s FOR UPDATE", (instance_id,),
            )
            current = cursor.fetchone()
            if current is None:
                if expected_revision is not None:
                    raise RegistryError("REVISION_CONFLICT")
                cursor.execute(
                    "INSERT INTO editorial_control.instances(instance_id, profile_id, current_revision) "
                    "VALUES (%s, %s, %s)", (instance_id, config["profile"], revision),
                )
                result = "created"
            else:
                if expected_revision != current[0]:
                    raise RegistryError("REVISION_CONFLICT")
                cursor.execute(
                    "SELECT state FROM editorial_control.profile_activation_state "
                    "WHERE instance_id=%s FOR UPDATE", (instance_id,),
                )
                activation = cursor.fetchone()
                if activation and activation[0] == "polling" and current[0] != revision:
                    raise RegistryError("PROFILE_POLLING_ACTIVE")
                cursor.execute("SELECT profile_id FROM editorial_control.instances WHERE instance_id=%s",
                               (instance_id,))
                if cursor.fetchone()[0] != config["profile"]:
                    raise RegistryError("PROFILE_IMMUTABLE")
                if current[0] == revision:
                    result = "unchanged"
                    cursor.execute(
                        "INSERT INTO editorial_control.commands "
                        "(command_id, instance_id, expected_revision, resulting_revision, actor) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (command_id, instance_id, expected_revision, revision, actor),
                    )
                    return {"instance_id": instance_id, "revision": revision, "result": result}
                cursor.execute(
                    "UPDATE editorial_control.instances SET profile_id=%s, current_revision=%s, updated_at=now() "
                    "WHERE instance_id=%s", (config["profile"], revision, instance_id),
                )
                result = "updated"

            cursor.execute(
                "INSERT INTO editorial_control.profile_revisions "
                "(instance_id, revision, config, actor, command_id) VALUES (%s, %s, %s::jsonb, %s, %s)",
                (instance_id, revision, raw.decode("utf-8"), actor, command_id),
            )
            cursor.execute(
                "INSERT INTO editorial_control.commands "
                "(command_id, instance_id, expected_revision, resulting_revision, actor) "
                "VALUES (%s, %s, %s, %s, %s)",
                (command_id, instance_id, expected_revision, revision, actor),
            )
    return {"instance_id": instance_id, "revision": revision, "result": result}


def get_current_profile(connection, instance_id: str) -> dict[str, Any] | None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT r.config, i.current_revision FROM editorial_control.instances i "
            "JOIN editorial_control.profile_revisions r USING(instance_id) "
            "WHERE i.instance_id=%s AND r.revision=i.current_revision", (instance_id,),
        )
        row = cursor.fetchone()
    if row is None:
        return None
    config = row[0]
    if isinstance(config, str):
        config = json.loads(config)
    return {"config": config, "revision": row[1]}


def set_source_polling_activation(connection, *, command_id: str, actor: str,
                                  instance_id: str, expected_profile_revision: str,
                                  expected_activation_revision: int, state: str,
                                  source_ids: list[str]) -> dict[str, Any]:
    """Persist an idempotent polling-only activation with immutable history and CAS."""
    from profile_activation import compile_source_activation

    try:
        command_id = str(uuid.UUID(command_id))
    except (AttributeError, TypeError, ValueError):
        raise RegistryError("ACTIVATION_COMMAND_ID_INVALID") from None
    if (not isinstance(instance_id, str) or not instance_id.strip()
            or type(expected_activation_revision) is not int or expected_activation_revision < 0):
        raise RegistryError("ACTIVATION_REQUEST_INVALID")
    if (not isinstance(actor, str) or not actor.strip() or len(actor) > 128
            or not isinstance(expected_profile_revision, str)
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", expected_profile_revision)
            or not isinstance(state, str) or state not in {"paused", "polling"}
            or not isinstance(source_ids, list) or len(source_ids) > 100
            or any(not isinstance(source_id, str)
                   or not re.fullmatch(r"[a-z][a-z0-9-]{1,47}", source_id)
                   for source_id in source_ids)
            or len(set(source_ids)) != len(source_ids)
            or (state == "paused" and source_ids)
            or (state == "polling" and not source_ids)):
        raise RegistryError("ACTIVATION_REQUEST_INVALID")

    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (instance_id,))
                cursor.execute(
                    "SELECT instance_id, expected_activation_revision, profile_revision, state, "
                    "plan_sha256, plan, actor, resulting_activation_revision "
                    "FROM editorial_control.profile_activation_events WHERE command_id=%s FOR UPDATE",
                    (command_id,),
                )
                prior = cursor.fetchone()
                if prior:
                    prior_plan = prior[5]
                    if isinstance(prior_plan, str):
                        prior_plan = json.loads(prior_plan)
                    requested_sources = sorted(source_ids) if isinstance(source_ids, list) else None
                    if (prior[0] != instance_id or prior[1] != expected_activation_revision
                            or prior[2] != expected_profile_revision or prior[3] != state
                            or prior[6] != str(actor).strip()
                            or [item.get("source_id") for item in prior_plan.get("sources", [])]
                            != requested_sources):
                        raise RegistryError("ACTIVATION_COMMAND_ID_REUSED")
                    if prior_plan.get("plan_sha256") != prior[4]:
                        raise RegistryError("ACTIVATION_EVENT_CORRUPT")
                    return {**prior_plan, "activation_revision": prior[7], "result": "idempotent"}
                cursor.execute(
                    "SELECT r.config, i.current_revision FROM editorial_control.instances i "
                    "JOIN editorial_control.profile_revisions r USING(instance_id) "
                    "WHERE i.instance_id=%s AND r.revision=i.current_revision FOR UPDATE OF i",
                    (instance_id,),
                )
                profile_row = cursor.fetchone()
                if profile_row is None:
                    raise RegistryError("INSTANCE_UNKNOWN")
                config, profile_revision = profile_row
                if isinstance(config, str):
                    config = json.loads(config)
                try:
                    plan = compile_source_activation(
                        config, profile_revision=profile_revision,
                        expected_profile_revision=expected_profile_revision,
                        command_id=command_id, actor=actor, state=state, source_ids=source_ids,
                    )
                except (TypeError, ValueError) as exc:
                    raise RegistryError(str(exc) or "ACTIVATION_REQUEST_INVALID") from None

                cursor.execute(
                    "SELECT activation_revision FROM editorial_control.profile_activation_state "
                    "WHERE instance_id=%s FOR UPDATE", (instance_id,),
                )
                current = cursor.fetchone()
                actual_revision = current[0] if current else 0
                if actual_revision != expected_activation_revision:
                    raise RegistryError("ACTIVATION_REVISION_CONFLICT")
                new_revision = actual_revision + 1
                plan_json = json.dumps(plan, ensure_ascii=False, sort_keys=True,
                                       separators=(",", ":"), allow_nan=False)
                cursor.execute(
                    "INSERT INTO editorial_control.profile_activation_events "
                    "(command_id, instance_id, expected_activation_revision, "
                    "resulting_activation_revision, profile_revision, state, plan_sha256, plan, actor) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s)",
                    (command_id, instance_id, actual_revision, new_revision, profile_revision,
                     state, plan["plan_sha256"], plan_json, actor.strip()),
                )
                cursor.execute(
                    "INSERT INTO editorial_control.profile_activation_state "
                    "(instance_id, activation_revision, profile_revision, state, source_ids, "
                    "plan_sha256, actor, command_id) VALUES (%s,%s,%s,%s,%s::jsonb,%s,%s,%s) "
                    "ON CONFLICT (instance_id) DO UPDATE SET "
                    "activation_revision=EXCLUDED.activation_revision, "
                    "profile_revision=EXCLUDED.profile_revision, state=EXCLUDED.state, "
                    "source_ids=EXCLUDED.source_ids, plan_sha256=EXCLUDED.plan_sha256, "
                    "actor=EXCLUDED.actor, command_id=EXCLUDED.command_id, updated_at=now() "
                    "WHERE editorial_control.profile_activation_state.activation_revision=%s",
                    (instance_id, new_revision, profile_revision, state,
                     json.dumps([item["source_id"] for item in plan["sources"]]),
                     plan["plan_sha256"], actor.strip(), command_id, actual_revision),
                )
                if current and cursor.rowcount != 1:
                    raise RegistryError("ACTIVATION_REVISION_CONFLICT")
        return {**plan, "activation_revision": new_revision, "result": "updated"}
    except RegistryError:
        raise
    except Exception as exc:
        raise RegistryError("ACTIVATION_COMMIT_UNKNOWN") from exc


def get_source_polling_activation(connection, instance_id: str) -> dict[str, Any] | None:
    """Read the current poll-only activation; missing state is safely paused."""
    profile = get_current_profile(connection, instance_id)
    if profile is None:
        return None
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT activation_revision, profile_revision, state, source_ids, plan_sha256, "
            "actor, command_id FROM editorial_control.profile_activation_state "
            "WHERE instance_id=%s", (instance_id,),
        )
        row = cursor.fetchone()
    if row is None:
        return {"instance_id": instance_id, "profile_revision": profile["revision"],
                "activation_revision": 0, "state": "paused", "source_ids": [],
                "plan_sha256": None, "actor": None, "command_id": None}
    source_ids = row[3]
    if isinstance(source_ids, str):
        source_ids = json.loads(source_ids)
    if row[2] not in {"paused", "polling"} or not isinstance(source_ids, list):
        raise RegistryError("ACTIVATION_STATE_CORRUPT")
    if row[2] == "polling" and row[1] != profile["revision"]:
        raise RegistryError("ACTIVATION_PROFILE_REVISION_CONFLICT")
    return {"instance_id": instance_id, "activation_revision": row[0],
            "profile_revision": row[1], "state": row[2], "source_ids": source_ids,
            "plan_sha256": row[4], "actor": row[5],
            "command_id": str(row[6]) if row[6] else None}


def bind_target(connection, *, command_id: str, actor: str, platform: str,
                 target_id: str, instance_id: str) -> dict[str, str]:
    """Claim a physical target for one paused instance; bindings are not released here."""
    try:
        command_id = str(uuid.UUID(command_id))
    except (AttributeError, TypeError, ValueError):
        raise RegistryError("COMMAND_ID_INVALID") from None
    if platform not in {"max", "telegram"}:
        raise RegistryError("PLATFORM_INVALID")
    if not isinstance(target_id, str) or not target_id.strip() or len(target_id) > 256:
        raise RegistryError("TARGET_ID_INVALID")
    if not isinstance(actor, str) or not actor.strip() or len(actor) > 128:
        raise RegistryError("ACTOR_INVALID")
    if not isinstance(instance_id, str) or not instance_id.strip():
        raise RegistryError("INSTANCE_ID_INVALID")

    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                           (f"{platform}:{target_id}",))
            cursor.execute(
                "SELECT platform, target_id, instance_id, actor FROM editorial_control.target_binding_commands "
                "WHERE command_id=%s FOR UPDATE", (command_id,),
            )
            prior = cursor.fetchone()
            if prior:
                if prior != (platform, target_id, instance_id, actor):
                    raise RegistryError("COMMAND_ID_REUSED")
                return {"platform": platform, "target_id": target_id,
                        "instance_id": instance_id, "result": "idempotent"}

            cursor.execute("SELECT 1 FROM editorial_control.instances WHERE instance_id=%s FOR UPDATE",
                           (instance_id,))
            if cursor.fetchone() is None:
                raise RegistryError("INSTANCE_UNKNOWN")
            cursor.execute(
                "SELECT instance_id FROM editorial_control.target_bindings "
                "WHERE platform=%s AND target_id=%s FOR UPDATE", (platform, target_id),
            )
            owner = cursor.fetchone()
            if owner and owner[0] != instance_id:
                raise RegistryError("TARGET_ALREADY_OWNED")
            result = "already_owned" if owner else "bound"
            if not owner:
                cursor.execute(
                    "INSERT INTO editorial_control.target_bindings "
                    "(platform, target_id, instance_id, command_id) VALUES (%s, %s, %s, %s)",
                    (platform, target_id, instance_id, command_id),
                )
            cursor.execute(
                "INSERT INTO editorial_control.target_binding_commands "
                "(command_id, platform, target_id, instance_id, actor) VALUES (%s, %s, %s, %s, %s)",
                (command_id, platform, target_id, instance_id, actor),
            )
    return {"platform": platform, "target_id": target_id,
            "instance_id": instance_id, "result": result}
