"""Provision separate NEWS collection and preparation logins."""

import argparse
import os
import re
import sys

import psycopg
from psycopg import sql

from news_metrics_role_provision import _read_dsn
from news_store import SCHEMA_VERSION, ddl_sha256
from registry import RegistryError, validate_database_conninfo


_INSERT_TABLES = (
    "events", "observations", "source_observations", "source_poll_events",
    "source_cursors", "source_poll_state",
)
_MUTABLE_COLUMNS = {
    "source_cursors": "cursor_state, cursor_revision, updated_at",
    "source_poll_state": "state, revision, updated_at",
}


def poll_database_role_name(instance_id: str) -> str:
    if not isinstance(instance_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise ValueError("NEWS_POLL_DATABASE_INSTANCE_INVALID")
    return "npoll_" + instance_id.replace("-", "_")


def _create_login(cursor, *, database, role_name, password):
    if not isinstance(password, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", password):
        raise ValueError("NEWS_POLL_DATABASE_PASSWORD_INVALID")
    role = sql.Identifier(role_name)
    cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (role_name,))
    cursor.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role_name,))
    if cursor.fetchone() is not None:
        raise ValueError("NEWS_POLL_DATABASE_ROLE_ALREADY_PRESENT")
    cursor.execute(sql.SQL(
        "CREATE ROLE {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER NOCREATEDB "
        "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
    ).format(role, sql.Literal(password)))
    cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(database), role))
    return role


def provision_prepare_login(connection, *, instance_id: str, password: str) -> str:
    """Create the preparation login; the schema migration assigns its table grants."""
    role_name = poll_database_role_name(instance_id).replace("npoll_", "nrt_", 1)
    database = instance_id.replace("-", "_") + "_editorial"
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT current_database()")
        if cursor.fetchone() != (database,):
            raise ValueError("NEWS_POLL_DATABASE_SCOPE_INVALID")
        _create_login(cursor, database=database, role_name=role_name, password=password)
    return role_name


def provision(connection, *, instance_id: str, password: str) -> str:
    """Create one fresh login; refuse to change existing role credentials or grants."""
    role_name = poll_database_role_name(instance_id)
    expected_database = instance_id.replace("-", "_") + "_editorial"
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT current_database()")
        if cursor.fetchone() != (expected_database,):
            raise ValueError("NEWS_POLL_DATABASE_SCOPE_INVALID")
        cursor.execute("SELECT version, ddl_sha256 FROM editorial_news.schema_meta WHERE singleton")
        if cursor.fetchone() != (SCHEMA_VERSION, ddl_sha256()):
            raise ValueError("NEWS_POLL_DATABASE_SCHEMA_INVALID")
        role = _create_login(cursor, database=expected_database, role_name=role_name, password=password)
        cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA editorial_news TO {}").format(role))
        tables = sql.SQL(", ").join(sql.Identifier("editorial_news", table) for table in _INSERT_TABLES)
        cursor.execute(sql.SQL("GRANT SELECT, INSERT ON {} TO {}").format(tables, role))
        for table, columns in _MUTABLE_COLUMNS.items():
            cursor.execute(sql.SQL("GRANT UPDATE ({}) ON {} TO {}").format(
                sql.SQL(columns), sql.Identifier("editorial_news", table), role,
            ))
        cursor.execute(
            "SELECT has_schema_privilege(%s,'editorial_news','CREATE'), "
            "has_table_privilege(%s,'editorial_news.prepare_claims','INSERT,UPDATE,DELETE')",
            (role_name, role_name),
        )
        if cursor.fetchone() != (False, False):
            raise ValueError("NEWS_POLL_DATABASE_ROLE_PRIVILEGES_INVALID")
    return role_name


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-login", action="store_true")
    args = parser.parse_args(argv)
    try:
        instance_id = os.environ["EDITORIAL_INSTANCE_ID"]
        role_name = poll_database_role_name(instance_id)
        database = instance_id.replace("-", "_") + "_editorial"
        admin = _read_dsn(os.environ["EDITORIAL_NEWS_MIGRATION_DSN_FILE"])
        dsn_variable = "EDITORIAL_NEWS_DSN_FILE"
        create = provision
        if args.prepare_login:
            role_name = role_name.replace("npoll_", "nrt_", 1)
            dsn_variable = "EDITORIAL_NEWS_RUNTIME_DSN_FILE"
            create = provision_prepare_login
        role_dsn = _read_dsn(os.environ[dsn_variable])
        admin_fields = validate_database_conninfo(
            admin, expected_db=database, expected_host="postgres", expected_user="editorial",
        )
        role_fields = validate_database_conninfo(
            role_dsn, expected_db=database, expected_host="postgres", expected_user=role_name,
        )
        password = role_fields.get("password", "")
        if not admin_fields.get("password") or admin_fields["password"] == password:
            raise ValueError("NEWS_POLL_DATABASE_CREDENTIALS_NOT_DISTINCT")
        with psycopg.connect(admin, connect_timeout=5) as connection:
            create(connection, instance_id=instance_id, password=password)
    except (KeyError, OSError, ValueError, RegistryError, psycopg.Error):
        print("NEWS_POLL_DATABASE_PROVISION_FAILED", file=sys.stderr)
        return 2
    print("NEWS_PREPARE_DATABASE_LOGIN_READY" if args.prepare_login else "NEWS_POLL_DATABASE_ROLE_READY")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
