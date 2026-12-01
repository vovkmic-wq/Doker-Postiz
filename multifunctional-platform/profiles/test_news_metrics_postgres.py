"""Disposable PostgreSQL acceptance for the NEWS D12 metrics login."""

from __future__ import annotations

import os
import secrets
import uuid

import pytest

from news_metrics_role_provision import _read_dsn, provision
from news_prepare_schema import migrate
from news_store import NewsStoreError
from registry import validate_database_conninfo


INSTANCE_ID = "news-metrics-fixture"
DATABASE_NAME = "news_metrics_fixture_editorial"


def _checked_role_oid(row, *, marker: str, expected_oid: int | None) -> int | None:
    if row is None:
        return None
    role_oid, comment = row
    if comment != marker or (expected_oid is not None and role_oid != expected_oid):
        raise RuntimeError("NEWS_METRICS_TEST_ROLE_IDENTITY_CHANGED")
    return role_oid


def _drop_owned_test_role(connection, psycopg, role: str, marker: str,
                          expected_oid: int | None) -> bool:
    """Drop only a role whose unique test marker and OID still match."""
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            "SELECT oid,shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname=%s",
            (role,),
        )
        role_oid = _checked_role_oid(
            cursor.fetchone(), marker=marker, expected_oid=expected_oid,
        )
        if role_oid is None:
            return False
        cursor.execute(psycopg.sql.SQL("DROP OWNED BY {}").format(
            psycopg.sql.Identifier(role)))
        cursor.execute(
            "SELECT oid,shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname=%s",
            (role,),
        )
        if _checked_role_oid(
            cursor.fetchone(), marker=marker, expected_oid=role_oid,
        ) is None:
            raise RuntimeError("NEWS_METRICS_TEST_ROLE_DISAPPEARED")
        cursor.execute(psycopg.sql.SQL("DROP ROLE {}").format(
            psycopg.sql.Identifier(role)))
    return True


def _role_snapshot(cursor, role: str):
    cursor.execute(
        "SELECT r.oid,r.rolpassword,r.rolsuper,r.rolcreatedb,r.rolcreaterole,"
        "r.rolreplication,r.rolbypassrls,r.rolinherit,r.rolcanlogin,"
        "shobj_description(r.oid,'pg_authid'),"
        "COALESCE((SELECT array_agg(a.privilege_type::text ORDER BY a.privilege_type) "
        "FROM pg_database d CROSS JOIN LATERAL "
        "aclexplode(COALESCE(d.datacl,acldefault('d',d.datdba))) a "
        "WHERE d.datname=current_database() AND a.grantee=r.oid "
        "AND a.privilege_type='CONNECT'),ARRAY[]::text[]) "
        "FROM pg_authid r WHERE r.rolname=%s",
        (role,),
    )
    return cursor.fetchone()


def test_disposable_cleanup_requires_exact_role_marker_and_oid():
    marker = "news-metrics-test:" + "a" * 32
    assert _checked_role_oid((1201, marker), marker=marker, expected_oid=1201) == 1201
    assert _checked_role_oid(None, marker=marker, expected_oid=1201) is None
    # An unset OID models cleanup when the create result was not recorded; the
    # random marker is still required before removing the candidate test role.
    assert _checked_role_oid((1202, marker), marker=marker, expected_oid=None) == 1202
    with pytest.raises(RuntimeError, match="NEWS_METRICS_TEST_ROLE_IDENTITY_CHANGED"):
        _checked_role_oid((1202, marker), marker=marker, expected_oid=1201)
    with pytest.raises(RuntimeError, match="NEWS_METRICS_TEST_ROLE_IDENTITY_CHANGED"):
        _checked_role_oid((1201, marker + "x"), marker=marker, expected_oid=None)


def _dsn_from_test_file() -> tuple[str, dict[str, str]]:
    if os.environ.get("EDITORIAL_NEWS_METRICS_TEST_DISPOSABLE") != "1":
        pytest.skip("explicit disposable NEWS metrics PostgreSQL marker is required")
    path_value = os.environ.get("EDITORIAL_NEWS_METRICS_TEST_SUPERUSER_DSN_FILE")
    if not path_value:
        pytest.skip("NEWS metrics PostgreSQL disposable superuser DSN file is not configured")
    dsn = _read_dsn(path_value)
    expected_host = os.environ.get("EDITORIAL_NEWS_METRICS_TEST_DATABASE_HOST", "127.0.0.1")
    expected_user = os.environ.get("EDITORIAL_NEWS_METRICS_TEST_SUPERUSER_USER", "editorial")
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
    createrole_user = "ncreate_" + uuid.uuid4().hex[:16]
    runtime_password = secrets.token_urlsafe(32)
    createrole_password = secrets.token_urlsafe(32)
    metrics_password = secrets.token_urlsafe(32)
    metrics_role = "nmetrics_news_metrics_fixture"
    runtime_marker = "news-metrics-test:" + secrets.token_hex(16)
    createrole_marker = "news-metrics-test:" + secrets.token_hex(16)
    metrics_marker = "news-metrics-test:" + secrets.token_hex(16)
    created_roles: dict[str, tuple[str, int | None]] = {}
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
                cursor.execute("SELECT rolsuper FROM pg_roles WHERE rolname=%s", (admin_user,))
                assert cursor.fetchone() == (True,)
                cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=%s)", (metrics_role,))
                assert cursor.fetchone() == (False,), "fixed metrics test role must not preexist"
                created_roles[metrics_role] = (metrics_marker, None)
                created_roles[runtime_role] = (runtime_marker, None)
                created_roles[createrole_user] = (createrole_marker, None)
                cursor.execute(
                    psycopg.sql.SQL(
                        "CREATE ROLE {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER NOCREATEDB "
                        "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                    ).format(psycopg.sql.Identifier(runtime_role), psycopg.sql.Literal(runtime_password))
                )
                cursor.execute(psycopg.sql.SQL("COMMENT ON ROLE {} IS {}").format(
                    psycopg.sql.Identifier(runtime_role), psycopg.sql.Literal(runtime_marker)))
                cursor.execute(psycopg.sql.SQL(
                    "CREATE ROLE {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER NOCREATEDB "
                    "CREATEROLE NOREPLICATION NOBYPASSRLS"
                ).format(psycopg.sql.Identifier(createrole_user),
                         psycopg.sql.Literal(createrole_password)))
                cursor.execute(psycopg.sql.SQL("COMMENT ON ROLE {} IS {}").format(
                    psycopg.sql.Identifier(createrole_user), psycopg.sql.Literal(createrole_marker)))
                cursor.execute(
                    "SELECT oid,shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname=%s",
                    (runtime_role,),
                )
                runtime_oid = _checked_role_oid(
                    cursor.fetchone(), marker=runtime_marker, expected_oid=None,
                )
                assert runtime_oid is not None
                created_roles[runtime_role] = (runtime_marker, runtime_oid)
                cursor.execute(
                    "SELECT oid,shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname=%s",
                    (createrole_user,),
                )
                createrole_oid = _checked_role_oid(
                    cursor.fetchone(), marker=createrole_marker, expected_oid=None,
                )
                assert createrole_oid is not None
                created_roles[createrole_user] = (createrole_marker, createrole_oid)

        createrole_dsn = psycopg.conninfo.make_conninfo(
            admin_dsn, user=createrole_user, password=createrole_password,
        )
        with psycopg.connect(createrole_dsn, connect_timeout=5) as createrole_connection:
            with pytest.raises(ValueError, match="NEWS_METRICS_SUPERUSER_REQUIRED"):
                provision(
                    createrole_connection, instance_id=INSTANCE_ID,
                    password=metrics_password, require_new=True,
                    creation_marker=metrics_marker,
                )
        with psycopg.connect(admin_dsn, connect_timeout=5) as admin:
            with admin.cursor() as cursor:
                cursor.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=%s)", (metrics_role,)
                )
                assert cursor.fetchone() == (False,)

        # A collision at the fixed role name must fail before changing an
        # existing role's identity, password, attributes, memberships or ACLs.
        with psycopg.connect(admin_dsn, connect_timeout=5) as admin:
            with admin.cursor() as cursor:
                cursor.execute(psycopg.sql.SQL(
                    "CREATE ROLE {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER NOCREATEDB "
                    "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                ).format(psycopg.sql.Identifier(metrics_role),
                         psycopg.sql.Literal(metrics_password)))
                cursor.execute(psycopg.sql.SQL("COMMENT ON ROLE {} IS {}").format(
                    psycopg.sql.Identifier(metrics_role), psycopg.sql.Literal(metrics_marker)))
                cursor.execute(psycopg.sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    psycopg.sql.Identifier(DATABASE_NAME), psycopg.sql.Identifier(metrics_role)))
                preexisting_state = _role_snapshot(cursor, metrics_role)
                preexisting_oid = _checked_role_oid(
                    (preexisting_state[0], preexisting_state[-2]),
                    marker=metrics_marker, expected_oid=None,
                )
                assert preexisting_oid is not None
                created_roles[metrics_role] = (metrics_marker, preexisting_oid)
        with psycopg.connect(admin_dsn, connect_timeout=5) as admin:
            with pytest.raises(ValueError, match="NEWS_METRICS_ROLE_ALREADY_EXISTS"):
                provision(
                    admin, instance_id=INSTANCE_ID, password=secrets.token_urlsafe(32),
                    require_new=True, creation_marker=metrics_marker,
                )
        with psycopg.connect(admin_dsn, connect_timeout=5) as admin:
            with admin.cursor() as cursor:
                assert _role_snapshot(cursor, metrics_role) == preexisting_state
                cursor.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_auth_members "
                    "WHERE roleid=%s::regrole OR member=%s::regrole)",
                    (metrics_role, metrics_role),
                )
                assert cursor.fetchone() == (False,)
            _drop_owned_test_role(admin, psycopg, metrics_role, metrics_marker, preexisting_oid)
            created_roles.pop(metrics_role)

        with psycopg.connect(admin_dsn, connect_timeout=5) as admin:
            provision(
                admin, instance_id=INSTANCE_ID, password=metrics_password,
                require_new=True, creation_marker=metrics_marker,
            )
            with admin.cursor() as cursor:
                cursor.execute(
                    "SELECT oid,shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname=%s",
                    (metrics_role,),
                )
                metrics_oid = _checked_role_oid(
                    cursor.fetchone(), marker=metrics_marker, expected_oid=None,
                )
                assert metrics_oid is not None
                created_roles[metrics_role] = (metrics_marker, metrics_oid)

        # A caller may not know whether the prior connection reported COMMIT
        # success. Re-running the normal idempotent initializer must converge
        # the fixed role back to the same least-privilege contract.
        with psycopg.connect(admin_dsn, connect_timeout=5) as replay:
            assert provision(
                replay, instance_id=INSTANCE_ID, password=metrics_password,
            ) == metrics_role
        with psycopg.connect(admin_dsn, connect_timeout=5) as admin:
            with admin.cursor() as cursor:
                replay_state = _role_snapshot(cursor, metrics_role)
                assert replay_state[0] == metrics_oid
                assert replay_state[1] is not None
                assert replay_state[2:9] == (False, False, False, False, False, False, True)
                assert replay_state[-2:] == (metrics_marker, ["CONNECT"])
                cursor.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_auth_members "
                    "WHERE roleid=%s::regrole OR member=%s::regrole)",
                    (metrics_role, metrics_role),
                )
                assert cursor.fetchone() == (False,)

        with psycopg.connect(admin_dsn, connect_timeout=5) as migration:
            migrate(migration, runtime_dsn, metrics_dsn, instance_id=INSTANCE_ID,
                    connect_factory=psycopg.connect)

        with psycopg.connect(admin_dsn, connect_timeout=5) as migration:
            migration.execute(psycopg.sql.SQL(
                "GRANT USAGE ON SEQUENCE editorial_news.prepare_claim_events_event_id_seq TO {}"
            ).format(psycopg.sql.Identifier(metrics_role)))
        with psycopg.connect(admin_dsn, connect_timeout=5) as migration:
            with pytest.raises(NewsStoreError, match="NEWS_METRICS_ROLE_PRIVILEGE_INVALID"):
                migrate(migration, runtime_dsn, metrics_dsn, instance_id=INSTANCE_ID,
                        connect_factory=psycopg.connect)
        with psycopg.connect(admin_dsn, connect_timeout=5) as migration:
            migration.execute(psycopg.sql.SQL(
                "REVOKE USAGE ON SEQUENCE editorial_news.prepare_claim_events_event_id_seq FROM {}"
            ).format(psycopg.sql.Identifier(metrics_role)))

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

        with psycopg.connect(admin_dsn, connect_timeout=5) as admin:
            with admin.cursor() as cursor:
                cursor.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_auth_members "
                    "WHERE roleid=%s::regrole OR member=%s::regrole)",
                    (metrics_role, metrics_role),
                )
                assert cursor.fetchone() == (False,)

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
        # Exercise marker-only teardown against the live disposable fixture when
        # the test did not retain the role OID returned after creation.
        created_roles[metrics_role] = (metrics_marker, None)
    finally:
        if created_roles:
            try:
                with psycopg.connect(admin_dsn, connect_timeout=5) as cleanup:
                    for role, (marker, expected_oid) in reversed(list(created_roles.items())):
                        _drop_owned_test_role(cleanup, psycopg, role, marker, expected_oid)
            except psycopg.Error:
                raise RuntimeError("NEWS_METRICS_TEST_CLEANUP_OUTCOME_UNKNOWN") from None
