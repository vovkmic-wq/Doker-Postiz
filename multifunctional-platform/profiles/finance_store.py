"""Append-only, per-instance PostgreSQL persistence for finance facts."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Any

from finance_facts import detect_conflicts, freshness_gate, validate_financial_fact
from finance_cbr_daily import METRIC as CBR_METRIC
from finance_cbr_daily import PUBLISHER as CBR_PUBLISHER
from finance_cbr_daily import SOURCE_ID as CBR_SOURCE_ID
from finance_cbr_daily import SOURCE_URL as CBR_SOURCE_URL
from storage_admission import valid_durable_admission_receipt


SCHEMA_VERSION = 4
_INSTANCE_ID = re.compile(r"^[a-z][a-z0-9-]{2,47}$")
_SCHEMA_V3_SHA256 = "5d964449e5b7985da553d454a492ee251946561c7a1fc86835f81f0a0519745c"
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
CREATE TABLE IF NOT EXISTS editorial_finance.instance_binding (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    instance_id text NOT NULL UNIQUE
);
CREATE OR REPLACE FUNCTION editorial_finance.bound_instance_id()
RETURNS text LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, editorial_finance AS $$
    SELECT instance_id FROM editorial_finance.instance_binding WHERE singleton=true
$$;
REVOKE ALL ON FUNCTION editorial_finance.bound_instance_id() FROM PUBLIC;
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
CREATE TABLE IF NOT EXISTS editorial_finance.ingest_batches (
    instance_id text NOT NULL,
    batch_sha256 text NOT NULL CHECK (batch_sha256 ~ '^[a-f0-9]{64}$'),
    admission_receipt jsonb NOT NULL,
    fact_count integer NOT NULL CHECK (fact_count > 0),
    result_counts jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (instance_id, batch_sha256)
);
CREATE OR REPLACE FUNCTION editorial_finance.reject_history_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'FINANCE_HISTORY_IMMUTABLE';
END;
$$;
REVOKE ALL ON FUNCTION editorial_finance.reject_history_mutation() FROM PUBLIC;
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
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'finance_ingest_batches_immutable'
                   AND tgrelid = 'editorial_finance.ingest_batches'::regclass) THEN
        CREATE TRIGGER finance_ingest_batches_immutable
        BEFORE UPDATE OR DELETE ON editorial_finance.ingest_batches
        FOR EACH ROW EXECUTE FUNCTION editorial_finance.reject_history_mutation();
    END IF;
END;
$$;
ALTER TABLE editorial_finance.facts ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_finance.facts FORCE ROW LEVEL SECURITY;
ALTER TABLE editorial_finance.conflicts ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_finance.conflicts FORCE ROW LEVEL SECURITY;
ALTER TABLE editorial_finance.ingest_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE editorial_finance.ingest_batches FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS finance_facts_instance_permissive ON editorial_finance.facts;
CREATE POLICY finance_facts_instance_permissive ON editorial_finance.facts
    AS PERMISSIVE FOR ALL TO PUBLIC
    USING (instance_id = editorial_finance.bound_instance_id())
    WITH CHECK (instance_id = editorial_finance.bound_instance_id());
DROP POLICY IF EXISTS finance_facts_instance_restrictive ON editorial_finance.facts;
CREATE POLICY finance_facts_instance_restrictive ON editorial_finance.facts
    AS RESTRICTIVE FOR ALL TO PUBLIC
    USING (instance_id = editorial_finance.bound_instance_id())
    WITH CHECK (instance_id = editorial_finance.bound_instance_id());
DROP POLICY IF EXISTS finance_conflicts_instance_permissive ON editorial_finance.conflicts;
CREATE POLICY finance_conflicts_instance_permissive ON editorial_finance.conflicts
    AS PERMISSIVE FOR ALL TO PUBLIC
    USING (instance_id = editorial_finance.bound_instance_id())
    WITH CHECK (instance_id = editorial_finance.bound_instance_id());
DROP POLICY IF EXISTS finance_conflicts_instance_restrictive ON editorial_finance.conflicts;
CREATE POLICY finance_conflicts_instance_restrictive ON editorial_finance.conflicts
    AS RESTRICTIVE FOR ALL TO PUBLIC
    USING (instance_id = editorial_finance.bound_instance_id())
    WITH CHECK (instance_id = editorial_finance.bound_instance_id());
DROP POLICY IF EXISTS finance_ingest_batches_instance_permissive ON editorial_finance.ingest_batches;
CREATE POLICY finance_ingest_batches_instance_permissive ON editorial_finance.ingest_batches
    AS PERMISSIVE FOR ALL TO PUBLIC
    USING (instance_id = editorial_finance.bound_instance_id())
    WITH CHECK (instance_id = editorial_finance.bound_instance_id());
DROP POLICY IF EXISTS finance_ingest_batches_instance_restrictive ON editorial_finance.ingest_batches;
CREATE POLICY finance_ingest_batches_instance_restrictive ON editorial_finance.ingest_batches
    AS RESTRICTIVE FOR ALL TO PUBLIC
    USING (instance_id = editorial_finance.bound_instance_id())
    WITH CHECK (instance_id = editorial_finance.bound_instance_id());
"""

# OIDs below FirstNormalObjectId belong to the initialized PostgreSQL catalog.
_ROLE_ACL_AUDIT_SQL = """
WITH initdb_public AS (
    SELECT p.classoid, p.objoid, p.objsubid, a.grantor, a.privilege_type, a.is_grantable
    FROM pg_init_privs p CROSS JOIN LATERAL aclexplode(p.initprivs) a
    WHERE p.privtype='i' AND a.grantee=0
), explicit_acl AS (
    SELECT acl.grantee, 'schema'::text AS object_kind, n.nspname AS object_schema,
           n.nspname AS object_name, acl.privilege_type, acl.is_grantable
    FROM pg_namespace n CROSS JOIN LATERAL aclexplode(n.nspacl) acl
    WHERE n.nspacl IS NOT NULL
      AND NOT (n.nspname='information_schema' AND n.oid < 16384
        AND acl.grantee=0 AND acl.privilege_type='USAGE' AND NOT acl.is_grantable)
      AND NOT (acl.grantee=0 AND EXISTS(SELECT 1 FROM initdb_public i
        WHERE i.classoid='pg_namespace'::regclass AND i.objoid=n.oid AND i.objsubid=0
          AND (i.grantor,i.privilege_type,i.is_grantable)=(acl.grantor,acl.privilege_type,acl.is_grantable)))
    UNION ALL
    SELECT acl.grantee, 'relation', n.nspname, c.relname, acl.privilege_type, acl.is_grantable
    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    CROSS JOIN LATERAL aclexplode(c.relacl) acl
    WHERE c.relacl IS NOT NULL
      AND NOT (n.nspname='information_schema' AND n.oid < 16384 AND c.oid < 16384 AND c.relkind IN ('v','r')
        AND acl.grantee=0 AND acl.privilege_type='SELECT' AND NOT acl.is_grantable)
      AND NOT (acl.grantee=0 AND EXISTS(SELECT 1 FROM initdb_public i
        WHERE i.classoid='pg_class'::regclass AND i.objoid=c.oid AND i.objsubid=0
          AND (i.grantor,i.privilege_type,i.is_grantable)=(acl.grantor,acl.privilege_type,acl.is_grantable)))
    UNION ALL
    SELECT acl.grantee, 'column', n.nspname, c.relname || '.' || a.attname,
           acl.privilege_type, acl.is_grantable
    FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
    JOIN pg_namespace n ON n.oid=c.relnamespace
    CROSS JOIN LATERAL aclexplode(a.attacl) acl
    WHERE a.attacl IS NOT NULL
      AND NOT (acl.grantee=0 AND EXISTS(SELECT 1 FROM initdb_public i
        WHERE i.classoid='pg_class'::regclass AND i.objoid=c.oid AND i.objsubid=a.attnum
          AND (i.grantor,i.privilege_type,i.is_grantable)=(acl.grantor,acl.privilege_type,acl.is_grantable)))
    UNION ALL
    SELECT acl.grantee, 'function', n.nspname,
           p.proname || '(' || pg_get_function_identity_arguments(p.oid) || ')',
           acl.privilege_type, acl.is_grantable
    FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    CROSS JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
    WHERE n.nspname NOT IN ('pg_catalog','information_schema')
      AND NOT pg_catalog.starts_with(n.nspname::text, 'pg_toast')
    UNION ALL
    SELECT acl.grantee, 'type', n.nspname, t.typname, acl.privilege_type, acl.is_grantable
    FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
    CROSS JOIN LATERAL aclexplode(t.typacl) acl
    WHERE t.typacl IS NOT NULL
    UNION ALL
    SELECT acl.grantee, 'database', NULL::text, d.datname, acl.privilege_type, acl.is_grantable
    FROM pg_database d CROSS JOIN LATERAL aclexplode(d.datacl) acl
    WHERE d.datacl IS NOT NULL
      AND NOT (d.datistemplate AND d.datname IN ('template0','template1') AND d.oid < 16384
        AND acl.grantee=0 AND acl.privilege_type='CONNECT' AND NOT acl.is_grantable)
    UNION ALL
    SELECT acl.grantee, 'language', NULL::text, l.lanname, acl.privilege_type, acl.is_grantable
    FROM pg_language l CROSS JOIN LATERAL aclexplode(l.lanacl) acl
    WHERE l.lanacl IS NOT NULL
    UNION ALL
    SELECT acl.grantee, 'foreign_data_wrapper', NULL::text, f.fdwname,
           acl.privilege_type, acl.is_grantable
    FROM pg_foreign_data_wrapper f CROSS JOIN LATERAL aclexplode(f.fdwacl) acl
    WHERE f.fdwacl IS NOT NULL
    UNION ALL
    SELECT acl.grantee, 'foreign_server', NULL::text, s.srvname, acl.privilege_type, acl.is_grantable
    FROM pg_foreign_server s CROSS JOIN LATERAL aclexplode(s.srvacl) acl
    WHERE s.srvacl IS NOT NULL
    UNION ALL
    SELECT acl.grantee, 'tablespace', NULL::text, t.spcname, acl.privilege_type, acl.is_grantable
    FROM pg_tablespace t CROSS JOIN LATERAL aclexplode(t.spcacl) acl
    WHERE t.spcacl IS NOT NULL
    UNION ALL
    SELECT acl.grantee, 'large_object', NULL::text, lom.oid::text,
           acl.privilege_type, acl.is_grantable
    FROM pg_largeobject_metadata lom CROSS JOIN LATERAL aclexplode(lom.lomacl) acl
    WHERE lom.lomacl IS NOT NULL
    UNION ALL
    SELECT acl.grantee, 'parameter', NULL::text, pa.parname, acl.privilege_type, acl.is_grantable
    FROM pg_parameter_acl pa CROSS JOIN LATERAL aclexplode(pa.paracl) acl
    WHERE pa.paracl IS NOT NULL
    UNION ALL
    SELECT acl.grantee, 'default_acl', COALESCE(n.nspname, ''), d.defaclobjtype::text,
           acl.privilege_type, acl.is_grantable
    FROM pg_default_acl d LEFT JOIN pg_namespace n ON n.oid=d.defaclnamespace
    CROSS JOIN LATERAL aclexplode(d.defaclacl) acl
)
SELECT rolname,
       EXISTS(SELECT 1 FROM pg_shdepend sd
              WHERE sd.refclassid='pg_authid'::regclass AND sd.refobjid=pg_roles.oid
                AND sd.deptype='o'),
       EXISTS(SELECT 1 FROM explicit_acl a
              WHERE a.grantee=pg_roles.oid AND NOT (
                NOT a.is_grantable AND (
                  (a.object_kind='schema' AND a.object_schema='editorial_finance'
                   AND a.privilege_type='USAGE')
                  OR (a.object_kind='relation' AND a.object_schema='editorial_finance'
                      AND a.object_name IN ('facts','conflicts','ingest_batches')
                      AND (a.privilege_type='SELECT'
                           OR (pg_roles.rolname=%s AND a.privilege_type='INSERT')))
                  OR (a.object_kind='function' AND a.object_schema='editorial_finance'
                      AND a.object_name='bound_instance_id()'
                      AND a.privilege_type='EXECUTE')
                  OR (a.object_kind='database' AND a.object_name=current_database()
                      AND a.privilege_type='CONNECT')
                )
              )),
       EXISTS(SELECT 1 FROM explicit_acl a
              WHERE a.grantee=0 AND NOT (
                NOT a.is_grantable AND (
                  (a.object_kind='database' AND a.object_name=current_database()
                   AND a.privilege_type IN ('CONNECT','TEMPORARY'))
                  OR (a.object_kind='schema' AND a.object_name='public'
                      AND a.privilege_type='USAGE')
                )
              ))
FROM pg_roles WHERE rolname=ANY(%s)
"""


class FinanceStoreError(ValueError):
    """Stable finance persistence error."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def ddl_sha256() -> str:
    return hashlib.sha256((SCHEMA_META_DDL + "\n" + DDL).encode("utf-8")).hexdigest()


def writer_role(instance_id: str) -> str:
    """Return the unique login role name reserved for this instance's importer."""
    if not isinstance(instance_id, str) or not _INSTANCE_ID.fullmatch(instance_id):
        raise FinanceStoreError("FINANCE_INSTANCE_ID_INVALID")
    return "finance_ingest_" + instance_id.replace("-", "_")


def reader_role(instance_id: str) -> str:
    """Return the unique login role name reserved for this instance's preview."""
    if not isinstance(instance_id, str) or not _INSTANCE_ID.fullmatch(instance_id):
        raise FinanceStoreError("FINANCE_INSTANCE_ID_INVALID")
    return "finance_view_" + instance_id.replace("-", "_")


def initialize(connection, *, instance_id: str) -> None:
    """Initialize a fresh bound schema; never run this with an application login."""
    if not isinstance(instance_id, str) or not _INSTANCE_ID.fullmatch(instance_id):
        raise FinanceStoreError("FINANCE_INSTANCE_ID_INVALID")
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
            migrate_v3 = existing == (3, _SCHEMA_V3_SHA256)
            if existing and existing != (SCHEMA_VERSION, digest) and not migrate_v3:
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
            elif migrate_v3:
                cursor.execute(
                    "UPDATE editorial_finance.schema_meta SET version=%s, ddl_sha256=%s "
                    "WHERE singleton=true AND version=3 AND ddl_sha256=%s",
                    (SCHEMA_VERSION, digest, _SCHEMA_V3_SHA256),
                )
                if cursor.rowcount != 1:
                    raise FinanceStoreError("SCHEMA_MIGRATION_REQUIRED")
            cursor.execute(
                "SELECT instance_id FROM editorial_finance.instance_binding WHERE singleton=true"
            )
            binding = cursor.fetchone()
            if binding is None:
                cursor.execute(
                    "INSERT INTO editorial_finance.instance_binding(singleton,instance_id) "
                    "VALUES (true,%s) ON CONFLICT (singleton) DO NOTHING RETURNING instance_id",
                    (instance_id,),
                )
                binding = cursor.fetchone()
            if binding != (instance_id,):
                raise FinanceStoreError("FINANCE_DATABASE_INSTANCE_MISMATCH")


def provision_runtime_roles(connection, *, instance_id: str) -> None:
    """Grant narrowly scoped writer/reader access after validating dedicated logins."""
    write_role, read_role = writer_role(instance_id), reader_role(instance_id)
    roles = (write_role, read_role)
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT current_user")
        owner = cursor.fetchone()[0]
        cursor.execute(
            "SELECT rolname,rolcanlogin,rolsuper,rolcreatedb,rolcreaterole,rolreplication,"
            "rolbypassrls,EXISTS(SELECT 1 FROM pg_auth_members m WHERE m.member=pg_roles.oid),"
            "EXISTS(SELECT 1 FROM pg_auth_members m WHERE m.roleid=pg_roles.oid),"
            "EXISTS(SELECT 1 FROM pg_database d WHERE d.datname=current_database() AND d.datdba=pg_roles.oid),"
            "EXISTS(SELECT 1 FROM pg_namespace n WHERE n.nspname='editorial_finance' AND n.nspowner=pg_roles.oid),"
            "EXISTS(SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='editorial_finance' AND c.relowner=pg_roles.oid),"
            "EXISTS(SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='editorial_finance' AND p.proowner=pg_roles.oid) "
            "FROM pg_roles WHERE rolname=ANY(%s)", (list(roles),))
        found = cursor.fetchall()
        if len(found) != 2 or any(
            row[1:] != (
                True, False, False, False, False, False, False, False, False, False, False, False
            )
            or row[0] == owner for row in found
        ):
            raise FinanceStoreError("FINANCE_RUNTIME_ROLE_NOT_ISOLATED")
        cursor.execute(_ROLE_ACL_AUDIT_SQL, (write_role, list(roles)))
        access_state = cursor.fetchall()
        if len(access_state) != 2 or any(
            row[1] or row[2] or row[3] for row in access_state
        ):
            raise FinanceStoreError("FINANCE_RUNTIME_ROLE_NOT_ISOLATED")
        try:
            from psycopg import sql
        except ImportError:
            raise FinanceStoreError("FINANCE_POSTGRES_DRIVER_REQUIRED") from None
        writer, reader = map(sql.Identifier, roles)
        schema = sql.Identifier("editorial_finance")
        facts = sql.Identifier("editorial_finance", "facts")
        conflicts = sql.Identifier("editorial_finance", "conflicts")
        batches = sql.Identifier("editorial_finance", "ingest_batches")
        function = sql.SQL("editorial_finance.bound_instance_id()")
        cursor.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM PUBLIC").format(schema))
        cursor.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM PUBLIC").format(schema))
        cursor.execute(sql.SQL("REVOKE ALL ON FUNCTION {} FROM PUBLIC").format(function))
        cursor.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(
            sql.Identifier(connection.info.dbname)))
        for role in (writer, reader):
            cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(connection.info.dbname), role))
            cursor.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM {}").format(schema, role))
            cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema, role))
            cursor.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM {}").format(schema, role))
            cursor.execute(sql.SQL("GRANT SELECT ON {}, {}, {} TO {}").format(
                facts, conflicts, batches, role))
            cursor.execute(sql.SQL("GRANT EXECUTE ON FUNCTION {} TO {}").format(function, role))
        cursor.execute(sql.SQL("GRANT INSERT ON {}, {}, {} TO {}").format(
            facts, conflicts, batches, writer))


def assert_instance_access(connection, *, instance_id: str, mode: str) -> None:
    """Bind a caller to the database singleton and the expected per-instance login."""
    expected_role = writer_role(instance_id) if mode == "write" else reader_role(instance_id)
    if mode not in {"write", "read"}:
        raise FinanceStoreError("FINANCE_ACCESS_MODE_INVALID")
    with connection.cursor() as cursor:
        cursor.execute("SELECT session_user, editorial_finance.bound_instance_id()")
        identity = cursor.fetchone()
    if identity != (expected_role, instance_id):
        raise FinanceStoreError("FINANCE_INSTANCE_ACCESS_DENIED")


def find_ingest_batch(connection, *, instance_id: str, batch_sha256: str):
    """Read one prior committed import receipt for exact idempotent replay."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT admission_receipt, fact_count, result_counts "
            "FROM editorial_finance.ingest_batches WHERE instance_id=%s AND batch_sha256=%s",
            (instance_id, batch_sha256),
        )
        return cursor.fetchone()


def record_ingest_batch(connection, *, instance_id: str, batch_sha256: str,
                        admission_receipt: dict[str, Any], fact_count: int,
                        result_counts: dict[str, int]) -> None:
    """Commit a bounded admission receipt with one batch's fact transaction."""
    if (not isinstance(instance_id, str) or not _INSTANCE_ID.fullmatch(instance_id)
            or not isinstance(batch_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", batch_sha256)
            or type(fact_count) is not int or fact_count < 1
            or not isinstance(result_counts, dict)
            or set(result_counts) != {"inserted", "duplicate", "conflict"}
            or any(type(value) is not int or value < 0 for value in result_counts.values())):
        raise FinanceStoreError("FINANCE_INGEST_BATCH_RECORD_INVALID")
    if not valid_durable_admission_receipt(
        admission_receipt, operation="new_collection", instance_id=instance_id, profile="finance"
    ):
        raise FinanceStoreError("FINANCE_INGEST_ADMISSION_RECORD_INVALID")
    payload = json.dumps(admission_receipt, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    counts = json.dumps(result_counts, sort_keys=True, separators=(",", ":"))
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO editorial_finance.ingest_batches "
            "(instance_id,batch_sha256,admission_receipt,fact_count,result_counts) "
            "VALUES (%s,%s,%s::jsonb,%s,%s::jsonb)",
            (instance_id, batch_sha256, payload, fact_count, counts),
        )


def _semantic_key(fact: dict[str, Any]) -> tuple[str, ...]:
    return tuple(
        fact[field]
        for field in ("metric", "instrument", "unit", "currency", "venue", "period", "market_time")
    )


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _same_cbr_capture(checked: dict, prior_facts: list[dict], prior_fingerprint: str) -> bool:
    source = checked["source"]
    if (
        checked["availability"] != "historical"
        or checked["metric"] != CBR_METRIC
        or checked["venue"] != CBR_SOURCE_ID
        or source["source_id"] != CBR_SOURCE_ID
        or source["publisher"] != CBR_PUBLISHER
        or source["url"] != CBR_SOURCE_URL
    ):
        return False
    for prior in prior_facts:
        if prior.get("fact_id") != checked["fact_id"]:
            continue
        if hashlib.sha256(_canonical(prior).encode("utf-8")).hexdigest() != prior_fingerprint:
            return False
        return prior == {**checked, "observed_at": prior.get("observed_at"),
                         "received_at": prior.get("received_at")}
    return False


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
    assert_instance_access(connection, instance_id=instance_id, mode="write")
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
                # This instance lock serializes append-only writers without
                # requiring UPDATE rights on the historical rows.
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"editorial_finance:{instance_id}",),
                )
                cursor.execute(
                    "SELECT fact FROM editorial_finance.facts "
                    "WHERE instance_id=%s AND semantic_key_sha256=%s",
                    (instance_id, semantic_digest),
                )
                prior_facts = [row[0] for row in cursor.fetchall()]
                prior_conflicts = detect_conflicts(prior_facts)
                cursor.execute(
                    "SELECT fingerprint_sha256, freshness_state, age_seconds "
                    "FROM editorial_finance.facts WHERE instance_id=%s AND fact_id=%s",
                    (instance_id, checked["fact_id"]),
                )
                prior_id = cursor.fetchone()
                if prior_id:
                    if prior_id[0] != fingerprint and not _same_cbr_capture(checked, prior_facts, prior_id[0]):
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
                    "WHERE instance_id=%s AND fingerprint_sha256=%s",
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
