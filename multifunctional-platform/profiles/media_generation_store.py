"""PostgreSQL-журнал заданий ComfyUI с защитой от повторной генерации."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from media_asset_adapter import adapt_c05_media_asset


SCHEMA_VERSION = 1
# Exact private G2 identity shared with preview and the runtime hold. This does not change the DDL.
G2_VIDEO_INSTANCE_ID = "trend-synthetic-64bf71a32c09"
G2_VIDEO_SELECTION_ID = "selection-127771d0f26452da119f657b603effcded5b2a6a"
G2_VIDEO_REQUEST_ID = "trend-paper-moon-video-" + G2_VIDEO_SELECTION_ID.removeprefix("selection-")
G2_MEDIA_DATABASE = "e7_media_g2_64bf71a32c09_fixture"
G2_MEDIA_PREPARER_ROLE = "e7_media_g2_preparer"
G2_MEDIA_AUDIT_ROLE = "e7_media_g2_audit"
G2_HELD_BINDING_VERSION = "synthetic-trend-video-g2-held-v1"
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SHA = re.compile(r"^[a-f0-9]{64}$")
_STATES = {
    "prepared",
    "submitting",
    "submit_unknown",
    "submitted",
    "running",
    "completed",
    "failed",
    "rejected",
}
SCHEMA_META_DDL = """
CREATE SCHEMA IF NOT EXISTS editorial_media;
CREATE TABLE IF NOT EXISTS editorial_media.schema_meta (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    version integer NOT NULL,
    ddl_sha256 text NOT NULL,
    initialized_at timestamptz NOT NULL DEFAULT now()
);
"""
DDL = """
CREATE TABLE IF NOT EXISTS editorial_media.generation_jobs (
    instance_id text NOT NULL,
    request_id text NOT NULL,
    request_sha256 text NOT NULL,
    state text NOT NULL CHECK (state IN
        ('prepared','submitting','submit_unknown','submitted','running','completed','failed','rejected')),
    snapshot jsonb NOT NULL,
    remote_job_id text,
    result jsonb,
    revision integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, request_id),
    UNIQUE (instance_id, remote_job_id)
);
CREATE TABLE IF NOT EXISTS editorial_media.generation_events (
    instance_id text NOT NULL,
    request_id text NOT NULL,
    revision integer NOT NULL,
    event_id text NOT NULL,
    state text NOT NULL CHECK (state IN
        ('prepared','submitting','submit_unknown','submitted','running','completed','failed','rejected')),
    payload jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, request_id, revision),
    UNIQUE (instance_id, request_id, event_id),
    FOREIGN KEY (instance_id, request_id)
        REFERENCES editorial_media.generation_jobs(instance_id, request_id)
);
CREATE INDEX IF NOT EXISTS generation_jobs_state_time
    ON editorial_media.generation_jobs(instance_id, state, updated_at);
CREATE OR REPLACE FUNCTION editorial_media.reject_event_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'MEDIA_GENERATION_HISTORY_IMMUTABLE';
END;
$$;
CREATE OR REPLACE FUNCTION editorial_media.reject_snapshot_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.request_sha256 <> OLD.request_sha256 OR NEW.snapshot <> OLD.snapshot THEN
        RAISE EXCEPTION 'MEDIA_GENERATION_SNAPSHOT_IMMUTABLE';
    END IF;
    RETURN NEW;
END;
$$;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='generation_events_immutable'
                   AND tgrelid='editorial_media.generation_events'::regclass) THEN
        CREATE TRIGGER generation_events_immutable
        BEFORE UPDATE OR DELETE ON editorial_media.generation_events
        FOR EACH ROW EXECUTE FUNCTION editorial_media.reject_event_mutation();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='generation_snapshot_immutable'
                   AND tgrelid='editorial_media.generation_jobs'::regclass) THEN
        CREATE TRIGGER generation_snapshot_immutable
        BEFORE UPDATE OF request_sha256,snapshot ON editorial_media.generation_jobs
        FOR EACH ROW EXECUTE FUNCTION editorial_media.reject_snapshot_mutation();
    END IF;
END;
$$;
"""


class MediaGenerationStoreError(ValueError):
    """Стабильная ошибка хранилища без prompt, DSN и содержимого ответа."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _canonical(value: Any) -> str:
    try:
        return json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
    except (TypeError, ValueError):
        raise MediaGenerationStoreError("MEDIA_JOB_SNAPSHOT_INVALID") from None


def _identifier(value: Any, code: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise MediaGenerationStoreError(code)
    return value


def _sha(value: Any, code: str) -> str:
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise MediaGenerationStoreError(code)
    return value


def _timestamp(value: Any) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise MediaGenerationStoreError("MEDIA_JOB_TIME_INVALID")
    return value.astimezone(timezone.utc)


def _money(value: Any, code: str) -> tuple[Decimal, str]:
    if (
        not isinstance(value, dict)
        or set(value) != {"amount", "currency"}
        or not isinstance(value.get("amount"), str)
        or len(value["amount"]) > 64
        or not isinstance(value.get("currency"), str)
        or not re.fullmatch(r"[A-Z]{3}", value["currency"])
    ):
        raise MediaGenerationStoreError(code)
    try:
        amount = Decimal(value["amount"])
        exponent = amount.as_tuple().exponent
        if (
            not amount.is_finite()
            or amount < 0
            or len(amount.as_tuple().digits) > 24
            or not isinstance(exponent, int)
            or exponent < -12
            or exponent > 12
            or amount.adjusted() > 12
        ):
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        raise MediaGenerationStoreError(code) from None
    return amount, value["currency"]


def ddl_sha256() -> str:
    """Вернуть точный хеш DDL схемы журнала generation jobs."""
    return hashlib.sha256((SCHEMA_META_DDL + "\n" + DDL).encode("utf-8")).hexdigest()


def provider_request_id(instance_id: str, request_id: str) -> str:
    """Return one stable Comfy correlation ID scoped across platform instances."""
    instance_id = _identifier(instance_id, "MEDIA_INSTANCE_ID_INVALID")
    request_id = _identifier(request_id, "MEDIA_REQUEST_ID_INVALID")
    identity = _canonical(["editorial-media-v1", instance_id, request_id]).encode("utf-8")
    digest = hashlib.sha256(identity).hexdigest()
    return "mp-" + digest


def initialize(connection) -> None:
    """Создать только точную версию схемы; не выполнять скрытую миграцию."""
    digest = ddl_sha256()
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended('editorial_media_schema', 0))"
            )
            cursor.execute(
                "SELECT version, ddl_sha256 FROM editorial_media.schema_meta WHERE singleton=true"
            )
            existing = cursor.fetchone()
            if existing and existing != (SCHEMA_VERSION, digest):
                raise MediaGenerationStoreError("SCHEMA_MIGRATION_REQUIRED")
            if existing is None:
                cursor.execute("SELECT to_regclass('editorial_media.generation_jobs')")
                if cursor.fetchone()[0] is not None:
                    raise MediaGenerationStoreError("SCHEMA_MIGRATION_REQUIRED")
            cursor.execute(DDL)
            if existing is None:
                cursor.execute(
                    "INSERT INTO editorial_media.schema_meta(singleton,version,ddl_sha256) "
                    "VALUES(true,%s,%s)",
                    (SCHEMA_VERSION, digest),
                )


def _append_event(
    cursor,
    *,
    instance_id: str,
    request_id: str,
    revision: int,
    event_id: str,
    state: str,
    payload: dict[str, Any],
) -> None:
    cursor.execute(
        "INSERT INTO editorial_media.generation_events "
        "(instance_id,request_id,revision,event_id,state,payload) "
        "VALUES(%s,%s,%s,%s,%s,%s::jsonb)",
        (instance_id, request_id, revision, event_id, state, _canonical(payload)),
    )


def prepare_job(
    connection, *, instance_id: str, request_id: str, snapshot: dict[str, Any], now: datetime
) -> dict[str, Any]:
    """Записать immutable input snapshot до любого внешнего вызова ComfyUI."""
    if (instance_id, request_id) == (G2_VIDEO_INSTANCE_ID, G2_VIDEO_REQUEST_ID):
        raise MediaGenerationStoreError("MEDIA_G2_EXPLICIT_PREPARATION_REQUIRED")
    return _prepare_job(connection, instance_id=instance_id, request_id=request_id, snapshot=snapshot, now=now)


_G2_MEDIA_OWNER = "postgres"
_G2_MEDIA_ROLES = {G2_MEDIA_PREPARER_ROLE, G2_MEDIA_AUDIT_ROLE}
_G2_INSERT_COLUMNS = {
    "generation_jobs": set("instance_id request_id request_sha256 state snapshot".split()),
    "generation_events": set("instance_id request_id revision event_id state payload".split()),
    "schema_meta": set(),
}
_G2_ALL_COLUMNS = {
    "generation_jobs": _G2_INSERT_COLUMNS["generation_jobs"] | {
        "revision", "remote_job_id", "result", "created_at", "updated_at",
    },
    "generation_events": _G2_INSERT_COLUMNS["generation_events"] | {"recorded_at"},
    "schema_meta": {"singleton", "version", "ddl_sha256", "initialized_at"},
}


def _g2_policy_approval(cursor) -> str:
    """Derive approval from the exact policy set installed by the independent DB owner."""
    cursor.execute(
        "SELECT tablename, policyname, permissive, roles, cmd, qual, with_check "
        "FROM pg_catalog.pg_policies WHERE schemaname='editorial_media'"
    )
    policies = {(table, policy): (kind, set(roles), command, condition, check)
                for table, policy, kind, roles, command, condition, check in cursor.fetchall()}
    scope = (f"(instance_id = '{G2_VIDEO_INSTANCE_ID}'::text) "
             f"AND (request_id = '{G2_VIDEO_REQUEST_ID}'::text)")
    jobs = ("generation_jobs", "g2_insert_job")
    events = ("generation_events", "g2_insert_event")
    readers = {(table, table + "_select_exact"): ("PERMISSIVE", _G2_MEDIA_ROLES, "SELECT", f"({scope})", None)
               for table in ("generation_jobs", "generation_events")}
    if set(policies) != {*readers, jobs, events} or any(policies[key] != value for key, value in readers.items()):
        raise MediaGenerationStoreError("MEDIA_G2_POLICY_DEFINITION_MISMATCH")
    insertion = ("PERMISSIVE", {G2_MEDIA_PREPARER_ROLE}, "INSERT", None)
    if policies[jobs][:4] != insertion or policies[events][:4] != insertion:
        raise MediaGenerationStoreError("MEDIA_G2_POLICY_DEFINITION_MISMATCH")
    jobs_prefix = f"({scope} AND (request_sha256 = '"
    jobs_suffix = "'::text) AND (state = 'prepared'::text) AND (revision = 1) AND (remote_job_id IS NULL) AND (result IS NULL))"
    check = policies[jobs][4]
    match = re.fullmatch(re.escape(jobs_prefix) + r"([a-f0-9]{64})" + re.escape(jobs_suffix), check or "")
    if match is None:
        raise MediaGenerationStoreError("MEDIA_G2_POLICY_DEFINITION_MISMATCH")
    approved_sha = match.group(1)
    event_check = (f"({scope} AND (revision = 1) AND (event_id = 'prepared'::text) AND (state = 'prepared'::text) "
                   f"AND ((payload ->> 'request_sha256'::text) = '{approved_sha}'::text))")
    if policies[events][4] != event_check:
        raise MediaGenerationStoreError("MEDIA_G2_POLICY_DEFINITION_MISMATCH")
    return approved_sha


def _require_g2_column_acl(cursor) -> None:
    cursor.execute(
        "SELECT r.rolname, c.relname, a.attname, has_column_privilege(r.oid,c.oid,a.attnum,'SELECT'), "
        "has_column_privilege(r.oid,c.oid,a.attnum,'INSERT'), "
        "has_column_privilege(r.oid,c.oid,a.attnum,'UPDATE'), "
        "has_column_privilege(r.oid,c.oid,a.attnum,'REFERENCES'), "
        "has_table_privilege(r.oid,c.oid,'DELETE') OR has_table_privilege(r.oid,c.oid,'TRUNCATE') "
        "OR has_table_privilege(r.oid,c.oid,'TRIGGER') "
        "FROM pg_catalog.pg_roles r CROSS JOIN pg_catalog.pg_class c "
        "JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace "
        "JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid "
        "WHERE r.rolname::text=ANY(%s) AND n.nspname='editorial_media' "
        "AND c.relname::text=ANY(%s) AND a.attnum>0 AND NOT a.attisdropped",
        (sorted(_G2_MEDIA_ROLES), sorted(_G2_ALL_COLUMNS)),
    )
    expected = {(role, table, column, True,
                 role == G2_MEDIA_PREPARER_ROLE and column in _G2_INSERT_COLUMNS[table], False, False, False)
                for role in _G2_MEDIA_ROLES for table, columns in _G2_ALL_COLUMNS.items() for column in columns}
    if set(cursor.fetchall()) != expected:
        raise MediaGenerationStoreError("MEDIA_G2_COLUMN_ACL_MISMATCH")


def _require_g2_insert_only_scope(connection) -> str:
    if (connection.info.dbname != G2_MEDIA_DATABASE or connection.info.user != G2_MEDIA_PREPARER_ROLE):
        raise MediaGenerationStoreError("MEDIA_G2_PREPARER_SCOPE_INVALID")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT r.rolname, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls, "
            "EXISTS (SELECT FROM pg_catalog.pg_auth_members WHERE member=r.oid), "
            "has_database_privilege(r.oid,current_database(),'CREATE'), "
            "has_database_privilege(r.oid,current_database(),'TEMP'), "
            "EXISTS (SELECT FROM pg_catalog.pg_namespace n WHERE has_schema_privilege(r.oid,n.oid,'CREATE')) "
            "FROM pg_catalog.pg_roles r WHERE r.rolname::text=ANY(%s) "
            "AND current_user=session_user AND current_user=%s",
            (sorted(_G2_MEDIA_ROLES), G2_MEDIA_PREPARER_ROLE),
        )
        if set(cursor.fetchall()) != {(role, *(False,) * 9) for role in _G2_MEDIA_ROLES}:
            raise MediaGenerationStoreError("MEDIA_G2_PREPARER_SCOPE_INVALID")
        cursor.execute(
            "LOCK TABLE editorial_media.schema_meta, editorial_media.generation_jobs, "
            "editorial_media.generation_events IN ACCESS SHARE MODE"
        )
        cursor.execute(
            "SELECT d.datdba::regrole::text, n.nspowner::regrole::text "
            "FROM pg_catalog.pg_database d CROSS JOIN pg_catalog.pg_namespace n "
            "WHERE d.datname=current_database() AND n.nspname='editorial_media'"
        )
        if cursor.fetchone() != (_G2_MEDIA_OWNER, _G2_MEDIA_OWNER):
            raise MediaGenerationStoreError("MEDIA_G2_OWNER_MISMATCH")
        cursor.execute(
            "SELECT c.relname, c.relowner::regrole::text, "
            "c.relrowsecurity AND c.relforcerowsecurity AND row_security_active(c.oid) "
            "FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON c.relnamespace=n.oid "
            "WHERE n.nspname='editorial_media' AND c.relkind IN ('r','p','v','m','f')"
        )
        if set(cursor.fetchall()) != {(table, _G2_MEDIA_OWNER, table != "schema_meta")
                                      for table in _G2_ALL_COLUMNS}:
            raise MediaGenerationStoreError("MEDIA_G2_INSERT_ONLY_RLS_REQUIRED")
        _require_g2_column_acl(cursor)
        approval = _g2_policy_approval(cursor)
        cursor.execute("SELECT version, ddl_sha256 FROM editorial_media.schema_meta WHERE singleton=true")
        if cursor.fetchone() != (SCHEMA_VERSION, ddl_sha256()):
            raise MediaGenerationStoreError("MEDIA_G2_SCHEMA_PIN_MISMATCH")
        return approval


def prepare_held_g2_job(connection, *, snapshot: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Insert under the already provisioned exact G2 RLS policy, with no transition authority."""
    parameters = snapshot.get("parameters") if isinstance(snapshot, dict) else None
    if (not isinstance(parameters, dict) or parameters.get("binding_version") != G2_HELD_BINDING_VERSION
            or parameters.get("runtime_authorized") is not False):
        raise MediaGenerationStoreError("MEDIA_G2_HELD_SNAPSHOT_REQUIRED")
    with connection.transaction():
        approved_request_sha256 = _require_g2_insert_only_scope(connection)
        return _prepare_job(
            connection, instance_id=G2_VIDEO_INSTANCE_ID, request_id=G2_VIDEO_REQUEST_ID,
            snapshot=snapshot, now=now, approved_g2_hash=approved_request_sha256,
        )


def _prepare_job(connection, *, instance_id: str, request_id: str, snapshot: dict[str, Any],
                 now: datetime, approved_g2_hash: str | None = None) -> dict[str, Any]:
    instance_id = _identifier(instance_id, "MEDIA_INSTANCE_ID_INVALID")
    request_id = _identifier(request_id, "MEDIA_REQUEST_ID_INVALID")
    now = _timestamp(now)
    if not isinstance(snapshot, dict) or set(snapshot) != {
        "prompt",
        "negative_prompt",
        "workflow_sha256",
        "backend_binding_sha256",
        "model_id",
        "model_sha256",
        "media_kind",
        "seed",
        "parameters",
        "deadline",
        "budget_limit",
        "estimated_cost",
    }:
        raise MediaGenerationStoreError("MEDIA_JOB_SNAPSHOT_INVALID")
    if (
        not isinstance(snapshot["prompt"], str)
        or not snapshot["prompt"]
        or len(snapshot["prompt"]) > 16_000
        or not isinstance(snapshot["negative_prompt"], str)
        or len(snapshot["negative_prompt"]) > 16_000
    ):
        raise MediaGenerationStoreError("MEDIA_JOB_PROMPT_INVALID")
    _sha(snapshot["workflow_sha256"], "MEDIA_WORKFLOW_HASH_INVALID")
    _sha(snapshot["backend_binding_sha256"], "MEDIA_BACKEND_HASH_INVALID")
    _identifier(snapshot["model_id"], "MEDIA_MODEL_ID_INVALID")
    _sha(snapshot["model_sha256"], "MEDIA_MODEL_HASH_INVALID")
    if not isinstance(snapshot["media_kind"], str) or snapshot["media_kind"] not in {
        "image",
        "video",
    }:
        raise MediaGenerationStoreError("MEDIA_KIND_INVALID")
    if type(snapshot["seed"]) is not int or not 0 <= snapshot["seed"] <= 2**63 - 1:
        raise MediaGenerationStoreError("MEDIA_SEED_INVALID")
    if not isinstance(snapshot["parameters"], dict) or not snapshot["parameters"]:
        raise MediaGenerationStoreError("MEDIA_PARAMETERS_INVALID")
    deadline = _timestamp(snapshot["deadline"])
    if deadline <= now:
        raise MediaGenerationStoreError("MEDIA_DEADLINE_EXPIRED")
    budget, currency = _money(snapshot["budget_limit"], "MEDIA_BUDGET_INVALID")
    estimated, estimated_currency = _money(snapshot["estimated_cost"], "MEDIA_ESTIMATE_INVALID")
    if currency != estimated_currency:
        raise MediaGenerationStoreError("MEDIA_COST_CURRENCY_MISMATCH")
    normalized = {
        **snapshot,
        "deadline": deadline.isoformat(),
        "budget_limit": {"amount": format(budget, "f"), "currency": currency},
        "estimated_cost": {"amount": format(estimated, "f"), "currency": estimated_currency},
    }
    encoded = _canonical(normalized)
    request_sha = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    if approved_g2_hash is not None and request_sha != approved_g2_hash:
        raise MediaGenerationStoreError("MEDIA_G2_SNAPSHOT_APPROVAL_MISMATCH")
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                (f"editorial_media:{instance_id}:{request_id}",),
            )
            query = ("SELECT request_sha256,state,revision FROM editorial_media.generation_jobs "
                     "WHERE instance_id=%s AND request_id=%s")
            # The exact G2 writer has INSERT and SELECT only; the advisory key serializes prepares.
            if approved_g2_hash is None:
                query += " FOR UPDATE"
            cursor.execute(query, (instance_id, request_id))
            existing = cursor.fetchone()
            if existing:
                if approved_g2_hash is not None:
                    raise MediaGenerationStoreError("MEDIA_G2_EXISTING_REQUEST_RECONCILE_REQUIRED")
                if existing[0] != request_sha:
                    raise MediaGenerationStoreError("MEDIA_REQUEST_ID_CONFLICT")
                return {
                    "instance_id": instance_id,
                    "request_id": request_id,
                    "state": existing[1],
                    "revision": existing[2],
                    "result": "duplicate",
                }
            cursor.execute(
                "INSERT INTO editorial_media.generation_jobs "
                "(instance_id,request_id,request_sha256,state,snapshot) "
                "VALUES(%s,%s,%s,'prepared',%s::jsonb)",
                (instance_id, request_id, request_sha, encoded),
            )
            _append_event(
                cursor,
                instance_id=instance_id,
                request_id=request_id,
                revision=1,
                event_id="prepared",
                state="prepared",
                payload={"request_sha256": request_sha, "prepared_at": now.isoformat()},
            )
    return {
        "instance_id": instance_id,
        "request_id": request_id,
        "state": "prepared",
        "revision": 1,
        "request_sha256": request_sha,
        "result": "created",
    }


def _transition(
    connection,
    *,
    instance_id: str,
    request_id: str,
    event_id: str,
    expected: set[str],
    state: str,
    payload: dict[str, Any],
    remote_job_id: str | None = None,
    result: dict[str, Any] | None = None,
    unique_event_payload_key: str | None = None,
    now: datetime,
) -> dict[str, Any]:
    instance_id = _identifier(instance_id, "MEDIA_INSTANCE_ID_INVALID")
    request_id = _identifier(request_id, "MEDIA_REQUEST_ID_INVALID")
    event_id = _identifier(event_id, "MEDIA_EVENT_ID_INVALID")
    now = _timestamp(now)
    if not isinstance(state, str) or state not in _STATES or not isinstance(payload, dict):
        raise MediaGenerationStoreError("MEDIA_EVENT_INVALID")
    if remote_job_id is not None:
        remote_job_id = _identifier(remote_job_id, "MEDIA_REMOTE_JOB_ID_INVALID")
    _canonical(payload)
    encoded_result = _canonical(result) if result is not None else None
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT state,revision,remote_job_id,snapshot FROM editorial_media.generation_jobs "
                "WHERE instance_id=%s AND request_id=%s FOR UPDATE",
                (instance_id, request_id),
            )
            row = cursor.fetchone()
            if not row:
                raise MediaGenerationStoreError("MEDIA_JOB_NOT_FOUND")
            old_state, revision, old_remote_id, snapshot = row
            cursor.execute(
                "SELECT revision,state,payload FROM editorial_media.generation_events "
                "WHERE instance_id=%s AND request_id=%s AND event_id=%s",
                (instance_id, request_id, event_id),
            )
            prior_event = cursor.fetchone()
            if prior_event:
                prior_payload = prior_event[2]
                semantic_payload = {
                    key: value
                    for key, value in prior_payload.items()
                    if key not in {"from", "to", "recorded_at"}
                }
                expected_payload = dict(payload)
                if remote_job_id is not None:
                    expected_payload["remote_job_id"] = remote_job_id
                if encoded_result is not None:
                    expected_payload["result_sha256"] = hashlib.sha256(
                        encoded_result.encode("utf-8")
                    ).hexdigest()
                same_claim_block = (
                    event_id == "submit-claim"
                    and state == "submitting"
                    and not payload
                    and prior_event[1] == "rejected"
                    and semantic_payload.get("block_code")
                    in {"MEDIA_DEADLINE_EXPIRED", "MEDIA_BUDGET_EXCEEDED"}
                )
                if same_claim_block or (
                    prior_event[1] == state
                    and _canonical(semantic_payload) == _canonical(expected_payload)
                ):
                    return {
                        "instance_id": instance_id,
                        "request_id": request_id,
                        "state": prior_event[1],
                        "revision": prior_event[0],
                        "remote_job_id": old_remote_id,
                        "result": "duplicate",
                    }
                raise MediaGenerationStoreError("MEDIA_EVENT_ID_CONFLICT")
            if unique_event_payload_key is not None:
                if unique_event_payload_key not in payload:
                    raise MediaGenerationStoreError("MEDIA_EVENT_INVALID")
                cursor.execute(
                    "SELECT revision,state,payload FROM editorial_media.generation_events "
                    "WHERE instance_id=%s AND request_id=%s AND payload ? %s "
                    "ORDER BY revision LIMIT 1",
                    (instance_id, request_id, unique_event_payload_key),
                )
                existing_evidence = cursor.fetchone()
                if existing_evidence:
                    existing_payload = existing_evidence[2].get(unique_event_payload_key)
                    if _canonical(existing_payload) == _canonical(payload[unique_event_payload_key]):
                        return {
                            "instance_id": instance_id,
                            "request_id": request_id,
                            "state": existing_evidence[1],
                            "revision": existing_evidence[0],
                            "remote_job_id": old_remote_id,
                            "result": "duplicate",
                        }
                    raise MediaGenerationStoreError("MEDIA_QA_EVIDENCE_CONFLICT")
            if state == "submitting":
                deadline = datetime.fromisoformat(snapshot["deadline"])
                block_code = None
                if deadline <= now:
                    block_code = "MEDIA_DEADLINE_EXPIRED"
                budget, currency = _money(snapshot["budget_limit"], "MEDIA_BUDGET_INVALID")
                estimated, estimate_currency = _money(
                    snapshot["estimated_cost"], "MEDIA_ESTIMATE_INVALID"
                )
                if currency != estimate_currency:
                    raise MediaGenerationStoreError("MEDIA_COST_CURRENCY_MISMATCH")
                if estimated > budget:
                    block_code = "MEDIA_BUDGET_EXCEEDED"
                if block_code:
                    state = "rejected"
                    payload = {**payload, "block_code": block_code}
            if old_state not in expected:
                raise MediaGenerationStoreError("MEDIA_JOB_STATE_CONFLICT")
            if old_remote_id and remote_job_id and old_remote_id != remote_job_id:
                raise MediaGenerationStoreError("MEDIA_REMOTE_JOB_CONFLICT")
            if result is not None:
                allowed_media = (
                    {"image/png", "image/jpeg", "image/webp"}
                    if snapshot["media_kind"] == "image"
                    else {"video/mp4"}
                )
                if result.get("media_type") not in allowed_media:
                    raise MediaGenerationStoreError("MEDIA_RESULT_TYPE_CONFLICT")
                actual_cost, actual_currency = _money(
                    result["actual_usage"]["cost"], "MEDIA_USAGE_INVALID"
                )
                _, budget_currency = _money(snapshot["budget_limit"], "MEDIA_BUDGET_INVALID")
                if actual_currency != budget_currency or actual_cost < 0:
                    raise MediaGenerationStoreError("MEDIA_USAGE_INVALID")
            new_revision = revision + 1
            cursor.execute(
                "UPDATE editorial_media.generation_jobs SET state=%s,remote_job_id=COALESCE(remote_job_id,%s),"
                "result=COALESCE(%s::jsonb,result),revision=%s,updated_at=%s "
                "WHERE instance_id=%s AND request_id=%s",
                (state, remote_job_id, encoded_result, new_revision, now, instance_id, request_id),
            )
            event_payload = {
                **payload,
                "from": old_state,
                "to": state,
                "recorded_at": now.isoformat(),
            }
            if remote_job_id is not None:
                event_payload["remote_job_id"] = remote_job_id
            if encoded_result is not None:
                event_payload["result_sha256"] = hashlib.sha256(
                    encoded_result.encode("utf-8")
                ).hexdigest()
            _append_event(
                cursor,
                instance_id=instance_id,
                request_id=request_id,
                revision=new_revision,
                event_id=event_id,
                state=state,
                payload=event_payload,
            )
    return {
        "instance_id": instance_id,
        "request_id": request_id,
        "state": state,
        "revision": new_revision,
        "remote_job_id": remote_job_id or old_remote_id,
        "result": "transitioned",
    }


def claim_submission(
    connection, *, instance_id: str, request_id: str, now: datetime,
    admission_receipt: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Durably claim the sole submit call; any repeated claim cannot authorize another call."""
    payload = {}
    warning_limited = False
    if admission_receipt is not None:
        from storage_admission import valid_durable_admission_receipt

        if not valid_durable_admission_receipt(
                admission_receipt, operation="new_generation", instance_id=instance_id,
                profile="trend_media"):
            raise MediaGenerationStoreError("STORAGE_ADMISSION_RECEIPT_INVALID")
        payload["storage_admission"] = admission_receipt
        warning_limited = admission_receipt["state"] == "warning"

    def transition():
        return _transition(
            connection,
            instance_id=instance_id,
            request_id=request_id,
            event_id="submit-claim",
            expected={"prepared"},
            state="submitting",
            payload=payload,
            now=now,
        )

    if admission_receipt is None:
        return transition()

    # Serialize all admitted claims per instance so a warning snapshot can
    # enforce a single active generation without racing an allowed snapshot.
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"trend-media-generation:{instance_id}",),
            )
            if warning_limited:
                cursor.execute(
                    "SELECT count(*) FROM editorial_media.generation_jobs "
                    "WHERE instance_id=%s AND request_id<>%s "
                    "AND state IN ('submitting','submit_unknown','submitted','running')",
                    (instance_id, request_id),
                )
                active_count = cursor.fetchone()[0]
                if active_count:
                    return {
                        "instance_id": instance_id,
                        "request_id": request_id,
                        "state": "prepared",
                        "result": "storage_admission_warning_limit",
                        "reason_code": "STORAGE_ADMISSION_WARNING_CONCURRENCY_LIMIT",
                    }
        return transition()


def record_submit_result(
    connection, *, instance_id: str, request_id: str, remote_job_id: str, now: datetime
) -> dict[str, Any]:
    """Bind the one returned provider job ID to a claimed generation request."""
    return _transition(
        connection,
        instance_id=instance_id,
        request_id=request_id,
        event_id="submit-result",
        expected={"submitting"},
        state="submitted",
        payload={"provider_acknowledged": True},
        remote_job_id=remote_job_id,
        now=now,
    )


def record_submit_unknown(
    connection, *, instance_id: str, request_id: str, error_code: str, now: datetime
) -> dict[str, Any]:
    """Persist lost submit acknowledgement as unknown; never reopen the submit claim."""
    if not isinstance(error_code, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{2,63}", error_code):
        raise MediaGenerationStoreError("MEDIA_ERROR_CODE_INVALID")
    return _transition(
        connection,
        instance_id=instance_id,
        request_id=request_id,
        event_id="submit-unknown",
        expected={"submitting"},
        state="submit_unknown",
        payload={"error_code": error_code},
        now=now,
    )


def record_submit_rejected(
    connection, *, instance_id: str, request_id: str, error_code: str, now: datetime
) -> dict[str, Any]:
    """Записать однозначный отказ провайдера без повторного submit."""
    if not isinstance(error_code, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{2,63}", error_code):
        raise MediaGenerationStoreError("MEDIA_ERROR_CODE_INVALID")
    return _transition(
        connection,
        instance_id=instance_id,
        request_id=request_id,
        event_id="submit-rejected",
        expected={"submitting"},
        state="rejected",
        payload={"error_code": error_code},
        now=now,
    )


def record_reconciliation(
    connection,
    *,
    instance_id: str,
    request_id: str,
    event_id: str,
    decision: str,
    remote_job_id: str | None,
    evidence: dict[str, Any],
    now: datetime,
) -> dict[str, Any]:
    """Resolve only an existing unknown job; absence/ambiguity stays unknown."""
    if (
        not isinstance(decision, str)
        or decision not in {"found", "absent", "ambiguous"}
        or not isinstance(evidence, dict)
    ):
        raise MediaGenerationStoreError("MEDIA_RECONCILIATION_INVALID")
    matches = evidence.get("matches")
    if (
        evidence.get("provider") != "comfy-history-and-queue"
        or evidence.get("request_id") != request_id
        or evidence.get("provider_request_id") != provider_request_id(instance_id, request_id)
        or type(matches) is not int
        or not isinstance(evidence.get("evidence_sha256"), str)
        or not _SHA.fullmatch(evidence["evidence_sha256"])
    ):
        raise MediaGenerationStoreError("MEDIA_RECONCILIATION_EVIDENCE_INVALID")
    if decision == "found":
        if remote_job_id is None:
            raise MediaGenerationStoreError("MEDIA_REMOTE_JOB_ID_REQUIRED")
        if evidence.get("remote_job_id") != remote_job_id or matches != 1:
            raise MediaGenerationStoreError("MEDIA_RECONCILIATION_EVIDENCE_INVALID")
        return _transition(
            connection,
            instance_id=instance_id,
            request_id=request_id,
            event_id="reconcile-found",
            expected={"submit_unknown"},
            state="submitted",
            payload={"decision": decision, "evidence": evidence},
            remote_job_id=remote_job_id,
            now=now,
        )
    if remote_job_id is not None:
        raise MediaGenerationStoreError("MEDIA_RECONCILIATION_INVALID")
    if "remote_job_id" in evidence:
        raise MediaGenerationStoreError("MEDIA_RECONCILIATION_EVIDENCE_INVALID")
    if (decision == "absent" and matches != 0) or (decision == "ambiguous" and matches <= 1):
        raise MediaGenerationStoreError("MEDIA_RECONCILIATION_EVIDENCE_INVALID")
    return _transition(
        connection,
        instance_id=instance_id,
        request_id=request_id,
        event_id=event_id,
        expected={"submit_unknown"},
        state="submit_unknown",
        payload={"decision": decision, "evidence": evidence},
        now=now,
    )


def record_job_state(
    connection,
    *,
    instance_id: str,
    request_id: str,
    state: str,
    event_id: str,
    evidence: dict[str, Any],
    result: dict[str, Any] | None,
    now: datetime,
) -> dict[str, Any]:
    """Append a provider readback; a completed output remains non-publishable."""
    if (
        not isinstance(state, str)
        or state not in {"running", "completed", "failed"}
        or not isinstance(evidence, dict)
    ):
        raise MediaGenerationStoreError("MEDIA_PROVIDER_STATE_INVALID")
    if state == "completed":
        if not isinstance(result, dict) or set(result) != {
            "asset_id",
            "sha256",
            "byte_length",
            "media_type",
            "rights_status",
            "qa_status",
            "publishable",
            "actual_usage",
        }:
            raise MediaGenerationStoreError("MEDIA_RESULT_INVALID")
        _identifier(result["asset_id"], "MEDIA_RESULT_INVALID")
        _sha(result["sha256"], "MEDIA_RESULT_INVALID")
        if (
            type(result["byte_length"]) is not int
            or not 1 <= result["byte_length"] <= 1_073_741_824
            or result["rights_status"] != "unknown"
            or result["qa_status"] != "pending"
            or result["publishable"] is not False
        ):
            raise MediaGenerationStoreError("MEDIA_RESULT_INVALID")
        usage = result["actual_usage"]
        if (
            not isinstance(usage, dict)
            or set(usage) != {"elapsed_ms", "cost", "resource_ref"}
            or type(usage["elapsed_ms"]) is not int
            or usage["elapsed_ms"] < 0
            or not isinstance(usage["resource_ref"], str)
            or not usage["resource_ref"]
            or len(usage["resource_ref"]) > 128
        ):
            raise MediaGenerationStoreError("MEDIA_USAGE_INVALID")
        _money(usage["cost"], "MEDIA_USAGE_INVALID")
    elif result is not None:
        raise MediaGenerationStoreError("MEDIA_RESULT_INVALID")
    return _transition(
        connection,
        instance_id=instance_id,
        request_id=request_id,
        event_id=event_id,
        expected={"submitted", "running"},
        state=state,
        payload={"evidence": evidence},
        result=result,
        now=now,
    )


def record_media_qa(
    connection,
    *,
    instance_id: str,
    request_id: str,
    c05_record: dict[str, Any],
    qa_result: dict[str, Any],
    validate_contract,
    now: datetime,
) -> dict[str, Any]:
    """Добавить C05 и byte-QA evidence к уже завершённой generation job.

    Исходное событие/result генерации сохраняется; evidence добавляется отдельным
    неизменяемым событием без смены ``completed``. Проверяются точная привязка C05,
    вид media и review-only результат, но доверие к исполнителю S06/Docker задаёт
    вызывающий код: journal проверяет структуру, а не удостоверяет источник QA.
    Запись не подтверждает права, не меняет ``publishable=False`` и не разрешает
    публикацию. Возвращает результат durable transition; незавершённая job или
    несоответствующее evidence отклоняются через ``MediaGenerationStoreError``.
    """
    instance_id = _identifier(instance_id, "MEDIA_INSTANCE_ID_INVALID")
    request_id = _identifier(request_id, "MEDIA_REQUEST_ID_INVALID")
    now = _timestamp(now)
    current = load_job(connection, instance_id=instance_id, request_id=request_id)
    if not current or current["state"] != "completed" or not isinstance(current["result"], dict):
        raise MediaGenerationStoreError("MEDIA_QA_JOB_NOT_COMPLETED")
    try:
        record = json.loads(_canonical(c05_record))
        qa = json.loads(_canonical(qa_result))
        asset = record["asset"]
        result = current["result"]
        expected_media_kind = "video" if result["media_type"] == "video/mp4" else "photo"
        if (record["integrity"] != "verified"
                or record["metadata"]["kind"] != expected_media_kind
                or record["metadata"]["scope"] != "preparation"
                or asset["sha256"] != result["sha256"]
                or record["byte_length"] != result["byte_length"]
                or record["media_type"] != result["media_type"]
                or result["rights_status"] != "unknown" or result["qa_status"] != "pending"
                or result["publishable"] is not False):
            raise ValueError
        adapted = adapt_c05_media_asset(record, qa, validate_contract=validate_contract)
        if (adapted["state"] != "review_only" or adapted["publishable"] is not False
                or adapted["media_asset"]["rights"]["status"] != "unknown"
                or adapted["media_asset"]["qa"] != "pending"):
            raise ValueError
        asset_ref = {key: asset[key] for key in ("asset_id", "revision", "sha256")}
        qa_evidence = {
            "asset_ref": asset_ref,
            "c05_record": record,
            "qa_result": qa,
            "adapted_evidence_sha256": adapted["evidence_sha256"],
            "state": "review_only",
            "publishable": False,
            "evidence_trust": "caller_asserted_structure_validated",
        }
        encoded = _canonical(qa_evidence)
        if len(encoded.encode("utf-8")) > 512 * 1024:
            raise ValueError
    except MediaGenerationStoreError:
        raise
    except Exception:
        raise MediaGenerationStoreError("MEDIA_QA_EVIDENCE_INVALID") from None
    event_id = "media-qa-" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:40]
    return _transition(
        connection,
        instance_id=instance_id,
        request_id=request_id,
        event_id=event_id,
        expected={"completed"},
        state="completed",
        payload={"media_qa": qa_evidence},
        unique_event_payload_key="media_qa",
        now=now,
    )


def measured_usage(connection, *, instance_id: str, request_id: str,
                   cost: str, resource_ref: str) -> dict[str, Any]:
    """Measure wall time from the durable submission claim through output retrieval."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT floor(extract(epoch FROM clock_timestamp() - e.recorded_at) * 1000)::bigint, "
            "j.snapshot->'budget_limit'->>'currency' FROM editorial_media.generation_events e "
            "JOIN editorial_media.generation_jobs j USING (instance_id,request_id) "
            "WHERE e.instance_id=%s AND e.request_id=%s AND e.event_id='submit-claim' "
            "AND e.state='submitting'",
            (instance_id, request_id),
        )
        row = cursor.fetchone()
    if row is None or row[0] < 0:
        raise MediaGenerationStoreError("MEDIA_USAGE_CLOCK_INVALID")
    money = {"amount": cost, "currency": row[1]}
    _money(money, "MEDIA_USAGE_INVALID")
    return {"elapsed_ms": row[0], "cost": money, "resource_ref": resource_ref}


def load_job(connection, *, instance_id: str, request_id: str) -> dict[str, Any] | None:
    """Read one exact instance/request job snapshot and current state."""
    instance_id = _identifier(instance_id, "MEDIA_INSTANCE_ID_INVALID")
    request_id = _identifier(request_id, "MEDIA_REQUEST_ID_INVALID")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT request_sha256,state,snapshot,remote_job_id,result,revision,created_at,updated_at "
            "FROM editorial_media.generation_jobs WHERE instance_id=%s AND request_id=%s",
            (instance_id, request_id),
        )
        row = cursor.fetchone()
    if row is None:
        return None
    return {
        "instance_id": instance_id,
        "request_id": request_id,
        "request_sha256": row[0],
        "state": row[1],
        "snapshot": row[2],
        "remote_job_id": row[3],
        "result": row[4],
        "revision": row[5],
        "created_at": row[6],
        "updated_at": row[7],
    }


def load_events(connection, *, instance_id: str, request_id: str) -> list[dict[str, Any]]:
    """Read an immutable ordered generation history for one scoped request."""
    instance_id = _identifier(instance_id, "MEDIA_INSTANCE_ID_INVALID")
    request_id = _identifier(request_id, "MEDIA_REQUEST_ID_INVALID")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT revision,event_id,state,payload,recorded_at FROM "
            "editorial_media.generation_events WHERE instance_id=%s AND request_id=%s "
            "ORDER BY revision LIMIT 1000",
            (instance_id, request_id),
        )
        rows = cursor.fetchall()
    return [
        {
            "revision": row[0],
            "event_id": row[1],
            "state": row[2],
            "payload": row[3],
            "recorded_at": row[4],
        }
        for row in rows
    ]
