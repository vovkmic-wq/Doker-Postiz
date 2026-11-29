"""Apply only the explicit append-only NEWS prepare-claim schema migration."""

from __future__ import annotations

import os
from pathlib import Path

from news_store import (
    SCHEMA_V4_DDL_SHA256,
    SCHEMA_V5_DDL_SHA256,
    SCHEMA_V6_DDL_SHA256,
    SCHEMA_VERSION,
    NewsStoreError,
    ddl_sha256,
    initialize,
    migrate_v4_to_v5,
    migrate_v5_to_v6,
    migrate_v6_to_v7,
)

_RUNTIME_TABLE_PRIVILEGES = {
    "prepare_claims": frozenset({"SELECT"}),
    "prepare_claim_events": frozenset({"SELECT"}),
}


def _dsn_from_file(env_name: str) -> str:
    value = os.environ.get(env_name)
    path = Path(value) if value else None
    if path is None or path.is_symlink() or not path.is_file():
        raise NewsStoreError("NEWS_SCHEMA_DSN_FILE_INVALID")
    dsn = path.read_text(encoding="utf-8").strip()
    if not dsn or "\n" in dsn or "\r" in dsn:
        raise NewsStoreError("NEWS_SCHEMA_DSN_FILE_INVALID")
    return dsn


def _grant_runtime_access(migration_connection, runtime_dsn: str, *, connect_factory) -> None:
    """Grant only NEWS claim DML and observation reads to a distinct runtime role."""
    from psycopg import sql

    with connect_factory(runtime_dsn, connect_timeout=5) as runtime_connection:
        runtime_user = runtime_connection.info.user
        runtime_database = runtime_connection.info.dbname
    with migration_connection.transaction(), migration_connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_user")
        database_name, migration_user = cursor.fetchone()
        if (not isinstance(runtime_user, str) or not runtime_user or runtime_user == migration_user
                or runtime_database != database_name):
            raise NewsStoreError("NEWS_SCHEMA_RUNTIME_ROLE_INVALID")
        cursor.execute(
            "WITH RECURSIVE inherited(oid) AS ("
            "SELECT oid FROM pg_roles WHERE rolname=%s UNION "
            "SELECT m.roleid FROM pg_auth_members m JOIN inherited i ON m.member=i.oid) "
            "SELECT COALESCE(bool_or(r.rolsuper OR r.rolcreaterole OR r.rolcreatedb OR "
            "r.rolreplication OR r.rolbypassrls), true), "
            "COALESCE(bool_or(r.rolname=%s), true) FROM inherited i JOIN pg_roles r ON r.oid=i.oid",
            (runtime_user, migration_user),
        )
        unsafe, inherits_migrator = cursor.fetchone()
        if unsafe or inherits_migrator:
            raise NewsStoreError("NEWS_SCHEMA_RUNTIME_ROLE_PRIVILEGE_INVALID")
        cursor.execute(
            "WITH RECURSIVE inherited(oid) AS (SELECT oid FROM pg_roles WHERE rolname=%s UNION "
            "SELECT m.roleid FROM pg_auth_members m JOIN inherited i ON m.member=i.oid) "
            "SELECT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='editorial_news' AND c.relowner IN (SELECT oid FROM inherited)) OR "
            "EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='editorial_news' AND p.proowner IN (SELECT oid FROM inherited)) OR "
            "EXISTS (SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace "
            "WHERE n.nspname='editorial_news' AND t.typowner IN (SELECT oid FROM inherited)) OR "
            "EXISTS (SELECT 1 FROM pg_database d WHERE d.datname=current_database() "
            "AND d.datdba IN (SELECT oid FROM inherited)) OR "
            "EXISTS (SELECT 1 FROM pg_namespace n WHERE n.nspname='editorial_news' "
            "AND n.nspowner IN (SELECT oid FROM inherited))", (runtime_user,))
        if cursor.fetchone() != (False,):
            raise NewsStoreError("NEWS_SCHEMA_RUNTIME_ROLE_OWNS_OBJECTS")

        role = sql.Identifier(runtime_user)
        cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA editorial_news TO {} ").format(role))
        cursor.execute(sql.SQL(
            "GRANT SELECT ON editorial_news.events, editorial_news.observations, "
            "editorial_news.source_cursors, editorial_news.source_observations, "
            "editorial_news.source_poll_state, editorial_news.source_poll_events TO {}"
        ).format(role))
        for table_name, allowed_privileges in _RUNTIME_TABLE_PRIVILEGES.items():
            if "SELECT" in allowed_privileges:
                cursor.execute(sql.SQL("GRANT SELECT ON editorial_news.{} TO {}").format(
                    sql.Identifier(table_name), role))
        cursor.execute(sql.SQL(
            "GRANT INSERT (instance_id,observation_id,claim_id,profile_revision,evidence_sha256,state) "
            "ON editorial_news.prepare_claims TO {}"
        ).format(role))
        cursor.execute(sql.SQL(
            "GRANT UPDATE (state,hub_job_id,material_id,story_id,draft_id,draft_revision,draft_sha256,"
            "result,error_code,updated_at) ON editorial_news.prepare_claims TO {}"
        ).format(role))
        cursor.execute(sql.SQL(
            "GRANT INSERT (instance_id,observation_id,claim_id,event_type,payload) "
            "ON editorial_news.prepare_claim_events TO {}"
        ).format(role))
        cursor.execute(sql.SQL(
            "GRANT USAGE, SELECT ON SEQUENCE editorial_news.prepare_claim_events_event_id_seq TO {}"
        ).format(role))

        cursor.execute("SELECT has_database_privilege(%s,current_database(),'CREATE'), "
                       "has_schema_privilege(%s,'editorial_news','CREATE')", (runtime_user, runtime_user))
        if cursor.fetchone() != (False, False):
            raise NewsStoreError("NEWS_SCHEMA_RUNTIME_ROLE_PRIVILEGE_INVALID")
        read_tables = ("events", "observations", "source_cursors", "source_observations",
                       "source_poll_state", "source_poll_events")
        privilege_names = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
        for table_name in read_tables:
            for privilege in privilege_names:
                cursor.execute("SELECT has_table_privilege(%s,%s,%s)",
                               (runtime_user, f"editorial_news.{table_name}", privilege))
                allowed = privilege == "SELECT"
                if cursor.fetchone() != (allowed,):
                    raise NewsStoreError("NEWS_SCHEMA_RUNTIME_ROLE_PRIVILEGE_INVALID")
                if privilege in {"INSERT", "UPDATE", "REFERENCES"}:
                    cursor.execute("SELECT has_any_column_privilege(%s,%s,%s)",
                                   (runtime_user, f"editorial_news.{table_name}", privilege))
                    if cursor.fetchone() != (False,):
                        raise NewsStoreError("NEWS_SCHEMA_RUNTIME_ROLE_PRIVILEGE_INVALID")
        for privilege in privilege_names:
            cursor.execute("SELECT has_table_privilege(%s,%s,%s)",
                           (runtime_user, "editorial_news.schema_meta", privilege))
            if cursor.fetchone() != (False,):
                raise NewsStoreError("NEWS_SCHEMA_RUNTIME_ROLE_PRIVILEGE_INVALID")
            if privilege in {"SELECT", "INSERT", "UPDATE", "REFERENCES"}:
                cursor.execute("SELECT has_any_column_privilege(%s,%s,%s)",
                               (runtime_user, "editorial_news.schema_meta", privilege))
                if cursor.fetchone() != (False,):
                    raise NewsStoreError("NEWS_SCHEMA_RUNTIME_ROLE_PRIVILEGE_INVALID")
        cursor.execute("SELECT sequence_name FROM information_schema.sequences "
                       "WHERE sequence_schema='editorial_news'")
        sequences = {row[0] for row in cursor.fetchall()}
        if "prepare_claim_events_event_id_seq" not in sequences:
            raise NewsStoreError("NEWS_SCHEMA_RUNTIME_ROLE_PRIVILEGE_INVALID")
        for sequence_name in sequences:
            expected = {"USAGE", "SELECT"} if sequence_name == "prepare_claim_events_event_id_seq" else set()
            for privilege in ("USAGE", "SELECT", "UPDATE"):
                cursor.execute("SELECT has_sequence_privilege(%s,%s,%s)",
                               (runtime_user, f"editorial_news.{sequence_name}", privilege))
                if cursor.fetchone() != (privilege in expected,):
                    raise NewsStoreError("NEWS_SCHEMA_RUNTIME_ROLE_PRIVILEGE_INVALID")
        for table_name, allowed_privileges in _RUNTIME_TABLE_PRIVILEGES.items():
            for privilege in privilege_names:
                cursor.execute("SELECT has_table_privilege(%s,%s,%s)",
                               (runtime_user, f"editorial_news.{table_name}", privilege))
                if cursor.fetchone() != (privilege in allowed_privileges,):
                    raise NewsStoreError("NEWS_SCHEMA_RUNTIME_ROLE_PRIVILEGE_INVALID")
        claim_column_permissions = {
            "instance_id": {"INSERT"}, "observation_id": {"INSERT"}, "claim_id": {"INSERT"},
            "profile_revision": {"INSERT"}, "evidence_sha256": {"INSERT"}, "state": {"INSERT", "UPDATE"},
            "hub_job_id": {"UPDATE"}, "material_id": {"UPDATE"}, "story_id": {"UPDATE"},
            "draft_id": {"UPDATE"}, "draft_revision": {"UPDATE"}, "draft_sha256": {"UPDATE"},
            "result": {"UPDATE"}, "error_code": {"UPDATE"}, "created_at": set(),
            "updated_at": {"UPDATE"},
        }
        for column_name, allowed in claim_column_permissions.items():
            for privilege in ("INSERT", "UPDATE", "REFERENCES"):
                cursor.execute("SELECT has_column_privilege(%s,%s,%s,%s)",
                               (runtime_user, "editorial_news.prepare_claims", column_name, privilege))
                if cursor.fetchone() != (privilege in allowed,):
                    raise NewsStoreError("NEWS_SCHEMA_RUNTIME_ROLE_PRIVILEGE_INVALID")
        event_columns = {"instance_id", "observation_id", "claim_id", "event_type", "payload"}
        cursor.execute("SELECT column_name FROM information_schema.columns "
                       "WHERE table_schema='editorial_news' AND table_name='prepare_claim_events'")
        for (column_name,) in cursor.fetchall():
            for privilege in ("INSERT", "UPDATE", "REFERENCES"):
                cursor.execute("SELECT has_column_privilege(%s,%s,%s,%s)",
                               (runtime_user, "editorial_news.prepare_claim_events", column_name, privilege))
                if cursor.fetchone() != (privilege == "INSERT" and column_name in event_columns,):
                    raise NewsStoreError("NEWS_SCHEMA_RUNTIME_ROLE_PRIVILEGE_INVALID")


def migrate(connection, runtime_dsn: str, *, connect_factory=None) -> None:
    """Upgrade exact v4/v5/v6 NEWS schemas or verify current v7, without shortcuts."""
    if connect_factory is None:
        import psycopg

        connect_factory = psycopg.connect
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('editorial_news.schema_meta')")
        exists = cursor.fetchone()[0]
        current = None
        if exists is not None:
            cursor.execute("SELECT version, ddl_sha256 FROM editorial_news.schema_meta WHERE singleton=true")
            current = cursor.fetchone()
    initialized = False
    if exists is None:
        initialize(connection)
        current = (SCHEMA_VERSION, ddl_sha256())
        initialized = True
    elif current == (4, SCHEMA_V4_DDL_SHA256):
        migrate_v4_to_v5(connection)
        current = (5, SCHEMA_V5_DDL_SHA256)
    if exists is not None and current == (5, SCHEMA_V5_DDL_SHA256):
        migrate_v5_to_v6(connection)
        current = (6, SCHEMA_V6_DDL_SHA256)
    if exists is not None and current == (6, SCHEMA_V6_DDL_SHA256):
        migrate_v6_to_v7(connection)
        current = (SCHEMA_VERSION, ddl_sha256())
    if exists is not None and current != (SCHEMA_VERSION, ddl_sha256()):
        raise NewsStoreError("SCHEMA_MIGRATION_REQUIRED")
    if not initialized:
        initialize(connection)
    _grant_runtime_access(connection, runtime_dsn, connect_factory=connect_factory)


def main() -> int:
    import psycopg

    dsn = _dsn_from_file("EDITORIAL_NEWS_MIGRATION_DSN_FILE")
    runtime_dsn = _dsn_from_file("EDITORIAL_NEWS_RUNTIME_DSN_FILE")
    with psycopg.connect(dsn, connect_timeout=5) as connection:
        migrate(connection, runtime_dsn, connect_factory=psycopg.connect)
    print('{"state":"schema_ready","version":7}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
