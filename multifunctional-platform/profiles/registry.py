"""PostgreSQL registry for immutable, paused profile revisions.

This module is deliberately independent of the legacy science API. It stores
only validated inactive profile configs and never provisions or sends work.
The caller owns the connection and must use the dedicated control database.
"""

from __future__ import annotations

import hashlib
import json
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
"""
SCHEMA_VERSION = 1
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
