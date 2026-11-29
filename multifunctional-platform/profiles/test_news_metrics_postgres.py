"""Disposable PostgreSQL acceptance for the NEWS D12 metrics login."""

from __future__ import annotations

import os
import secrets
import uuid

import pytest

from news_metrics_role_provision import _read_dsn, provision
from news_prepare_schema import migrate
from registry import validate_database_conninfo


INSTANCE_ID = "news-metrics-fixture"
DATABASE_NAME = "news_metrics_fixture_editorial"


def _dsn_from_test_file() -> tuple[str, dict[str, str]]:
    if os.environ.get("EDITORIAL_NEWS_METRICS_TEST_DISPOSABLE") != "1":
        pytest.skip("explicit disposable NEWS metrics PostgreSQL marker is required")
    path_value = os.environ.get("EDITORIAL_NEWS_METRICS_TEST_ADMIN_DSN_FILE")
    if not path_value:
        pytest.skip("NEWS metrics PostgreSQL admin DSN file is not configured")
    dsn = _read_dsn(path_value)
    expected_host = os.environ.get("EDITORIAL_NEWS_METRICS_TEST_DATABASE_HOST", "127.0.0.1")
    expected_user = os.environ.get("EDITORIAL_NEWS_METRICS_TEST_ADMIN_USER", "editorial")
    parsed = validate_database_conninfo(
        dsn, expected_db=DATABASE_NAME, expected_host=expected_host, expected_user=expected_user,
    )
    if expected_host not in {"127.0.0.1", "localhost", "::1"}:
        pytest.fail("NEWS metrics disposable PostgreSQL must be loopback only")
    return dsn, parsed


def test_news_metrics_login_is_persistent_data_read_only_on_disposable_postgres():
    psycopg = pytest.importorskip("psycopg")
    admin_dsn, admin_info = _dsn_from_test_file()
    admin_user = admin_info["user"]
    runtime_role = "nrun_" + uuid.uuid4().hex[:16]
    runtime_password = secrets.token_urlsafe(32)
    metrics_password = secrets.token_urlsafe(32)
    metrics_role = "nmetrics_news_metrics_fixture"
    metrics_dsn = psycopg.conninfo.make_conninfo(
        admin_dsn, user=metrics_role, password=metrics_password,
    )
    runtime_dsn = psycopg.conninfo.make_conninfo(
        admin_dsn, user=runtime_role, password=runtime_password,
    )
    try:
        with psycopg.connect(admin_dsn, connect_timeout=5) as admin:
            with admin.cursor() as cursor:
                cursor.execute("SELECT current_database(),current_user")
                assert cursor.fetchone() == (DATABASE_NAME, admin_user)
                cursor.execute("SELECT rolsuper,rolcreaterole FROM pg_roles WHERE rolname=%s", (admin_user,))
                assert cursor.fetchone() in {(True, False), (False, True), (True, True)}
                cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=%s)", (metrics_role,))
                assert cursor.fetchone() == (False,), "fixed metrics test role must not preexist"
                cursor.execute(
                    psycopg.sql.SQL(
                        "CREATE ROLE {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER NOCREATEDB "
                        "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                    ).format(psycopg.sql.Identifier(runtime_role), psycopg.sql.Literal(runtime_password))
                )

        with psycopg.connect(admin_dsn, connect_timeout=5) as admin:
            provision(admin, instance_id=INSTANCE_ID, password=metrics_password)
        with psycopg.connect(admin_dsn, connect_timeout=5) as migration:
            migrate(migration, runtime_dsn, metrics_dsn, instance_id=INSTANCE_ID,
                    connect_factory=psycopg.connect)

        with psycopg.connect(metrics_dsn, connect_timeout=5) as metrics:
            with metrics.transaction(), metrics.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                cursor.execute("SELECT session_user,current_database(),current_setting('transaction_read_only')")
                assert cursor.fetchone() == (metrics_role, DATABASE_NAME, "on")
                cursor.execute(
                    "SELECT r.rolsuper,r.rolcreatedb,r.rolcreaterole,r.rolreplication,"
                    "r.rolbypassrls,r.rolinherit,r.rolcanlogin,"
                    "has_database_privilege(session_user,current_database(),'CREATE'),"
                    "has_schema_privilege(session_user,'editorial_news','CREATE'),"
                    "has_table_privilege(session_user,'editorial_news.prepare_claims','SELECT'),"
                    "has_table_privilege(session_user,'editorial_news.prepare_claims','INSERT'),"
                    "has_table_privilege(session_user,'editorial_news.prepare_claims','UPDATE'),"
                    "has_table_privilege(session_user,'editorial_news.prepare_claims','DELETE'),"
                    "has_table_privilege(session_user,'editorial_news.prepare_claims','TRUNCATE'),"
                    "has_table_privilege(session_user,'editorial_news.source_poll_state','SELECT') "
                    "FROM pg_roles r WHERE r.rolname=session_user"
                )
                assert cursor.fetchone() == (
                    False, False, False, False, False, False, True,
                    False, False, True, False, False, False, False, True,
                )
                cursor.execute("SELECT count(*) FROM editorial_news.prepare_claims WHERE instance_id=%s",
                               (INSTANCE_ID,))
                assert type(cursor.fetchone()[0]) is int
                cursor.execute("SELECT count(*) FROM editorial_news.source_poll_state WHERE instance_id=%s",
                               (INSTANCE_ID,))
                assert type(cursor.fetchone()[0]) is int

        denied = (
            "INSERT INTO editorial_news.prepare_claims "
            "(instance_id,observation_id,claim_id,profile_revision,evidence_sha256,state) "
            "VALUES ('news-metrics-fixture','synthetic',%s,1,%s,'claimed')",
            "UPDATE editorial_news.prepare_claims SET state='completed' WHERE false",
            "DELETE FROM editorial_news.prepare_claims WHERE false",
            "TRUNCATE editorial_news.prepare_claims",
            "CREATE TABLE editorial_news.metrics_probe_forbidden(id integer)",
        )
        for statement in denied:
            with psycopg.connect(metrics_dsn, connect_timeout=5, autocommit=True) as metrics:
                with metrics.cursor() as cursor:
                    if statement.startswith("INSERT"):
                        with pytest.raises(psycopg.errors.InsufficientPrivilege):
                            cursor.execute(statement, (str(uuid.uuid4()), "a" * 64))
                    else:
                        with pytest.raises(psycopg.errors.InsufficientPrivilege):
                            cursor.execute(statement)
    finally:
        with psycopg.connect(admin_dsn, connect_timeout=5, autocommit=True) as cleanup:
            for role in (metrics_role, runtime_role):
                try:
                    cleanup.execute(psycopg.sql.SQL("DROP OWNED BY {}").format(
                        psycopg.sql.Identifier(role)))
                except psycopg.Error:
                    cleanup.rollback()
                cleanup.execute(psycopg.sql.SQL("DROP ROLE IF EXISTS {}").format(
                    psycopg.sql.Identifier(role)))
