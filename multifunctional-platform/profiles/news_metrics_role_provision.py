"""Provision one isolated, noninheriting NEWS metrics database login."""

from __future__ import annotations

import os
from pathlib import Path
import re

from news_prepare_schema import news_metrics_role_name
from registry import RegistryError, validate_database_conninfo


def _read_dsn(path_value: str) -> str:
    path = Path(path_value)
    if path.is_symlink() or not path.is_file():
        raise ValueError("NEWS_METRICS_SECRET_INVALID")
    dsn = path.read_text(encoding="utf-8").strip()
    if not dsn or "\n" in dsn or "\r" in dsn:
        raise ValueError("NEWS_METRICS_SECRET_INVALID")
    return dsn


def provision(connection, *, instance_id: str, password: str) -> str:
    """Create or reset only the exact nonprivileged metrics login for this DB."""
    from psycopg import sql

    role_name = news_metrics_role_name(instance_id)
    if not isinstance(password, str) or len(password) < 32 or "\n" in password or "\r" in password:
        raise ValueError("NEWS_METRICS_PASSWORD_INVALID")
    expected_database = instance_id.replace("-", "_") + "_editorial"
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT current_database(),current_user")
        database_name, admin_name = cursor.fetchone()
        if database_name != expected_database:
            raise ValueError("NEWS_METRICS_DATABASE_SCOPE_INVALID")
        cursor.execute("SELECT rolsuper,rolcreaterole FROM pg_roles WHERE rolname=%s", (admin_name,))
        admin_flags = cursor.fetchone()
        if admin_flags not in {(True, False), (False, True), (True, True)}:
            raise ValueError("NEWS_METRICS_PROVISIONER_PRIVILEGE_REQUIRED")
        cursor.execute(
            "SELECT rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls "
            "FROM pg_roles WHERE rolname=%s", (role_name,),
        )
        existing = cursor.fetchone()
        if existing is not None:
            cursor.execute(
                "SELECT EXISTS (SELECT 1 FROM pg_shdepend WHERE refclassid='pg_authid'::regclass "
                "AND refobjid=(SELECT oid FROM pg_roles WHERE rolname=%s) AND deptype='o')",
                (role_name,),
            )
            if cursor.fetchone()[0]:
                raise ValueError("NEWS_METRICS_ROLE_OWNS_OBJECTS")
            cursor.execute(
                "SELECT EXISTS (SELECT 1 FROM pg_shdepend WHERE refclassid='pg_authid'::regclass "
                "AND refobjid=(SELECT oid FROM pg_roles WHERE rolname=%s) "
                "AND dbid<>0 AND dbid<>(SELECT oid FROM pg_database WHERE datname=current_database()))",
                (role_name,),
            )
            if cursor.fetchone()[0]:
                raise ValueError("NEWS_METRICS_ROLE_CROSS_DATABASE_PRIVILEGES")
            cursor.execute(
                "SELECT granted.rolname,member.rolname FROM pg_auth_members m "
                "JOIN pg_roles granted ON granted.oid=m.roleid "
                "JOIN pg_roles member ON member.oid=m.member "
                "WHERE member.rolname=%s OR granted.rolname=%s", (role_name, role_name),
            )
            for granted, member in cursor.fetchall():
                if member == role_name:
                    cursor.execute(sql.SQL("REVOKE {} FROM {}").format(
                        sql.Identifier(granted), sql.Identifier(role_name)))
                else:
                    cursor.execute(sql.SQL("REVOKE {} FROM {}").format(
                        sql.Identifier(role_name), sql.Identifier(member)))
        statement = "ALTER ROLE" if existing is not None else "CREATE ROLE"
        cursor.execute(sql.SQL(
            "{} {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE "
            "NOREPLICATION NOBYPASSRLS"
        ).format(sql.SQL(statement), sql.Identifier(role_name), sql.Literal(password)))
        cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role_name)))
        cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(database_name), sql.Identifier(role_name)))
    return role_name


def main() -> int:
    import psycopg

    instance_id = os.environ["EDITORIAL_INSTANCE_ID"]
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise ValueError("NEWS_METRICS_INSTANCE_INVALID")
    database_name = instance_id.replace("-", "_") + "_editorial"
    if os.environ.get("EDITORIAL_DATABASE_NAME") != database_name:
        raise ValueError("NEWS_METRICS_DATABASE_SCOPE_INVALID")
    database_host = os.environ["EDITORIAL_DATABASE_HOST"]
    admin_dsn = _read_dsn(os.environ["EDITORIAL_NEWS_METRICS_ADMIN_DSN_FILE"])
    metrics_dsn = _read_dsn(os.environ["EDITORIAL_NEWS_METRICS_DSN_FILE"])
    role_name = news_metrics_role_name(instance_id)
    try:
        admin = validate_database_conninfo(
            admin_dsn, expected_db=database_name, expected_host=database_host,
            expected_user=os.environ["EDITORIAL_DATABASE_ADMIN_USER"],
        )
        metrics = validate_database_conninfo(
            metrics_dsn, expected_db=database_name, expected_host=database_host,
            expected_user=role_name,
        )
    except RegistryError as error:
        raise ValueError("NEWS_METRICS_" + error.code) from None
    password = metrics.get("password", "")
    admin_password = admin.get("password", "")
    if not password or not admin_password or password == admin_password:
        raise ValueError("NEWS_METRICS_CREDENTIALS_NOT_DISTINCT")
    with psycopg.connect(admin_dsn, connect_timeout=5) as connection:
        provision(connection, instance_id=instance_id, password=password)
    print("NEWS_METRICS_ROLE_READY:" + role_name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
