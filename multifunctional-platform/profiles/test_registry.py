from __future__ import annotations

import hashlib
import json
import os
import secrets
from threading import Event, Thread
import time
import uuid
from pathlib import Path
from contextlib import ExitStack, contextmanager, nullcontext

import pytest

from registry import (DDL, SCHEMA_META_DDL, SCHEMA_VERSION, RegistryError, apply_profile_command, bind_target,
                      canonical_config, get_current_profile, get_source_polling_activation, initialize,
                      migrate_v1_to_v2, migrate_v2_to_v3, SCHEMA_V1_DDL_SHA256,
                      SCHEMA_V2_DDL_SHA256, api_role_name, poll_worker_role_name,
                      metrics_role_name, provision_instance_metrics_role,
                      provision_instance_api_role, provision_instance_poll_worker_role,
                      provision_instance_poll_admission_issuer_role,
                      poll_admission_issuer_role_name,
                      INSTANCE_RLS_DDL, POLL_LEASE_DDL, POLL_LEASE_RLS_DDL,
                      POLL_METRICS_ROLE_DDL, POLL_ADMISSION_RECEIPT_DDL,
                      POLL_ADMISSION_ASSERTION_DDL, POLL_ADMISSION_ASSERTION_DDL_V9, POLL_ADMISSION_RECEIPT_DDL_V8,
                      POLL_ADMISSION_ASSERTION_DDL_V8,
                      _schema_v8_digest,
                      SCHEMA_V7_DDL_SHA256,
                      SCHEMA_V3_DDL_SHA256, begin_source_poll_lease, finish_source_poll_lease,
                      migrate_v3_to_v4, migrate_v4_to_v5, migrate_v5_to_v6, migrate_v6_to_v7,
                      migrate_v7_to_v8,
                      issue_source_poll_admission_assertion,
                      set_source_polling_activation,
                      source_polling_commit_fence,
                      validate_disposable_test_database)


EXAMPLES = Path(__file__).parent / "examples"


def example(name="news.json"):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def admission_receipt(instance_id: str) -> dict:
    return {
        "allowed": True, "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED",
        "policy_id": "test-news-policy", "policy_revision": 1,
        "policy_sha256": "a" * 64, "snapshot_sha256": "b" * 64,
        "operation": "new_collection", "profile": "news", "instance_id": instance_id,
    }


def test_revision_hash_is_canonical_and_tracks_content():
    config = example()
    original = canonical_config(config)[1]
    assert canonical_config(json.loads(json.dumps(config, ensure_ascii=False)))[1] == original
    config["topics"]["include"] = ["РєРѕСЃРјРѕСЃ"]
    assert canonical_config(config)[1] != original


def test_activation_or_external_targets_are_rejected():
    config = example()
    config["state"] = "active"
    with pytest.raises(ValueError):
        canonical_config(config)
    config = example()
    config["publication"]["targets"] = [{"platform": "max", "target_id": "channel"}]
    with pytest.raises(ValueError):
        canonical_config(config)


def test_malformed_command_id_is_rejected_before_database_access():
    with pytest.raises(RegistryError, match="COMMAND_ID_INVALID"):
        apply_profile_command(None, command_id="not-a-uuid", actor="test", config=example(),
                              expected_revision=None)


def test_malformed_activation_is_rejected_before_database_access():
    with pytest.raises(RegistryError, match="ACTIVATION_REQUEST_INVALID"):
        set_source_polling_activation(
            None, command_id=str(uuid.uuid4()), actor="owner", instance_id="news-template",
            expected_profile_revision="sha256:" + "a" * 64, expected_activation_revision=0,
            state=[], source_ids=[],
        )


def test_poll_lease_requires_a_well_formed_assertion_id_before_database_access():
    activation = {"activation_revision": 1, "profile_revision": "sha256:" + "a" * 64}
    with pytest.raises(RegistryError, match="POLL_LEASE_ID_INVALID"):
        begin_source_poll_lease(
            None, instance_id="news-template", activation=activation,
            source_id="feed-one", poll_id=str(uuid.uuid4()),
            assertion_id="not-a-uuid",
        )
    with pytest.raises(RegistryError, match="POLL_ADMISSION_REQUEST_ID_INVALID"):
        issue_source_poll_admission_assertion(
            None, request_id="not-a-uuid", poll_id=str(uuid.uuid4()), source_id="feed-one",
            activation=activation, admission_receipt=admission_receipt("news-template"),
        )


class SchemaMetaCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None
        self.rows = []
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, statement, params=None):
        self.connection.statements.append(statement)
        statement_text = str(statement)
        self.rows = []
        if statement_text == "SELECT role_name FROM editorial_control.poll_role_instances":
            self.rows = list(self.connection.poll_roles)
        if statement_text == "SELECT role_name FROM editorial_control.poll_admission_issuer_role_instances":
            self.rows = list(getattr(self.connection, "issuer_roles", ()))
        if statement_text.startswith("SELECT version, ddl_sha256"):
            self.result = self.connection.meta
        elif statement_text.startswith("SELECT to_regclass"):
            self.result = (("editorial_control.instances" if self.connection.existing_tables else None),)
        elif statement_text.startswith("INSERT INTO editorial_control.schema_meta"):
            self.connection.meta = (params[0], params[1])
        elif statement_text.startswith("UPDATE editorial_control.schema_meta"):
            target_version = (2 if "SET version=2" in statement_text else
                              3 if "SET version=3" in statement_text else
                              4 if "SET version=4" in statement_text else
                              5 if "SET version=5" in statement_text else
                              6 if "SET version=6" in statement_text else
                              7 if "SET version=7" in statement_text else 8)
            self.connection.meta = (target_version, params[0])
            self.rowcount = 1

    def fetchone(self):
        return self.result

    def fetchall(self):
        return self.rows


class SchemaMetaConnection:
    def __init__(self, meta=None, existing_tables=False, poll_roles=(), issuer_roles=()):
        self.meta = meta
        self.existing_tables = existing_tables
        self.poll_roles = poll_roles
        self.issuer_roles = issuer_roles
        self.statements = []

    def transaction(self):
        return nullcontext()

    def cursor(self):
        return SchemaMetaCursor(self)


def test_schema_initializer_is_idempotent_and_refuses_implicit_upgrade():
    connection = SchemaMetaConnection()
    initialize(connection)
    expected_digest = hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL + "\n"
         + POLL_LEASE_DDL + "\n" + POLL_LEASE_RLS_DDL + "\n"
         + POLL_METRICS_ROLE_DDL + "\n" + POLL_ADMISSION_RECEIPT_DDL_V8 + "\n"
         + POLL_ADMISSION_ASSERTION_DDL_V9).encode("utf-8")
    ).hexdigest()
    assert connection.meta == (SCHEMA_VERSION, expected_digest)
    inserts = sum(statement.startswith("INSERT INTO editorial_control.schema_meta")
                  for statement in connection.statements)
    initialize(connection)
    assert sum(statement.startswith("INSERT INTO editorial_control.schema_meta")
               for statement in connection.statements) == inserts == 1
    assert sum(statement == DDL for statement in connection.statements) == 2
    assert sum(statement == INSTANCE_RLS_DDL for statement in connection.statements) == 2
    assert sum(statement == POLL_METRICS_ROLE_DDL for statement in connection.statements) == 2
    assert sum(statement == POLL_ADMISSION_RECEIPT_DDL_V8 for statement in connection.statements) == 2
    assert sum(statement == POLL_ADMISSION_ASSERTION_DDL_V9 for statement in connection.statements) == 2

    incompatible = SchemaMetaConnection((SCHEMA_VERSION, "old-digest"))
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_REQUIRED"):
        initialize(incompatible)
    assert DDL not in incompatible.statements

    unversioned = SchemaMetaConnection(existing_tables=True)
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_REQUIRED"):
        initialize(unversioned)
    assert DDL not in unversioned.statements


def test_registry_v3_to_v4_migration_adds_durable_poll_leases_and_pending_pause():
    connection = SchemaMetaConnection((3, SCHEMA_V3_DDL_SHA256), existing_tables=True)
    migrate_v3_to_v4(connection)
    expected_digest = hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL + "\n"
         + POLL_LEASE_DDL + "\n" + POLL_LEASE_RLS_DDL).encode("utf-8")
    ).hexdigest()
    assert connection.meta == (4, expected_digest)
    assert POLL_LEASE_DDL in connection.statements
    assert POLL_LEASE_RLS_DDL in connection.statements

    incompatible = SchemaMetaConnection((3, "f" * 64), existing_tables=True)
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_SOURCE_MISMATCH"):
        migrate_v3_to_v4(incompatible)
    assert POLL_LEASE_DDL not in incompatible.statements


def test_registry_v4_to_v5_migration_adds_metrics_identity_mapping():
    previous = hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL + "\n"
         + POLL_LEASE_DDL + "\n" + POLL_LEASE_RLS_DDL).encode("utf-8")
    ).hexdigest()
    connection = SchemaMetaConnection((4, previous), existing_tables=True)
    migrate_v4_to_v5(connection)
    migrate_v4_to_v5(connection)
    current = hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL + "\n"
         + POLL_LEASE_DDL + "\n" + POLL_LEASE_RLS_DDL + "\n"
         + POLL_METRICS_ROLE_DDL).encode("utf-8")
    ).hexdigest()
    assert connection.meta == (5, current)
    assert connection.statements.count(POLL_METRICS_ROLE_DDL) == 1

    incompatible = SchemaMetaConnection((4, "f" * 64), existing_tables=True)
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_SOURCE_MISMATCH"):
        migrate_v4_to_v5(incompatible)
    assert POLL_METRICS_ROLE_DDL not in incompatible.statements


def test_registry_v5_to_v6_migration_adds_receipt_bound_poll_events():
    previous_digest = hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL + "\n"
         + POLL_LEASE_DDL + "\n" + POLL_LEASE_RLS_DDL + "\n"
         + POLL_METRICS_ROLE_DDL).encode("utf-8")
    ).hexdigest()
    connection = SchemaMetaConnection((5, previous_digest), existing_tables=True,
                                      poll_roles=(("poll_news",),))
    migrate_v5_to_v6(connection)
    migrate_v5_to_v6(connection)
    current_digest = hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL + "\n"
         + POLL_LEASE_DDL + "\n" + POLL_LEASE_RLS_DDL + "\n"
         + POLL_METRICS_ROLE_DDL + "\n" + POLL_ADMISSION_RECEIPT_DDL).encode("utf-8")
    ).hexdigest()
    assert connection.meta == (6, current_digest)
    assert connection.statements.count(POLL_ADMISSION_RECEIPT_DDL) == 1
    assert "admission_receipt jsonb" in POLL_ADMISSION_RECEIPT_DDL
    assert "POLL_ADMISSION_RECEIPT_INVALID" in POLL_ADMISSION_RECEIPT_DDL
    assert "uuid,text,uuid,text,bigint,text,jsonb" in POLL_ADMISSION_RECEIPT_DDL
    migration_sql = [repr(statement) for statement in connection.statements]
    assert any("REVOKE ALL ON FUNCTION" in statement
               and "create_source_poll_lease(uuid,text,uuid,text,bigint,text)" in statement
               and "poll_news" in statement for statement in migration_sql)
    assert any("GRANT EXECUTE ON FUNCTION" in statement
               and "create_source_poll_lease(uuid,text,uuid,text,bigint,text,jsonb)" in statement
               and "poll_news" in statement for statement in migration_sql)

    incompatible = SchemaMetaConnection((5, "f" * 64), existing_tables=True)
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_SOURCE_MISMATCH"):
        migrate_v5_to_v6(incompatible)
    assert POLL_ADMISSION_RECEIPT_DDL not in incompatible.statements


def test_registry_v6_to_v7_migration_adds_assertion_trust_boundary():
    previous_digest = hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL + "\n"
         + POLL_LEASE_DDL + "\n" + POLL_LEASE_RLS_DDL + "\n"
         + POLL_METRICS_ROLE_DDL + "\n" + POLL_ADMISSION_RECEIPT_DDL).encode("utf-8")
    ).hexdigest()
    connection = SchemaMetaConnection((6, previous_digest), existing_tables=True,
                                      poll_roles=(("poll_news",),))
    migrate_v6_to_v7(connection)
    migrate_v6_to_v7(connection)
    current_digest = hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL + "\n"
         + POLL_LEASE_DDL + "\n" + POLL_LEASE_RLS_DDL + "\n"
         + POLL_METRICS_ROLE_DDL + "\n" + POLL_ADMISSION_RECEIPT_DDL + "\n"
         + POLL_ADMISSION_ASSERTION_DDL).encode("utf-8")
    ).hexdigest()
    assert connection.meta == (7, current_digest)
    assert connection.statements.count(POLL_ADMISSION_ASSERTION_DDL) == 1
    migration_sql = [repr(statement) for statement in connection.statements]
    assert any("create_source_poll_lease(uuid,text,uuid,text,bigint,text,jsonb)" in statement
               and "poll_news" in statement and "REVOKE ALL" in statement
               for statement in migration_sql)
    assert any("create_source_poll_lease(uuid,text,uuid,text,bigint,text,uuid)" in statement
               and "poll_news" in statement and "GRANT EXECUTE" in statement
               for statement in migration_sql)
    incompatible = SchemaMetaConnection((6, "f" * 64), existing_tables=True)
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_SOURCE_MISMATCH"):
        migrate_v6_to_v7(incompatible)
    assert POLL_ADMISSION_ASSERTION_DDL not in incompatible.statements


def test_registry_v8_replaces_invalid_postgres16_jsonb_contract_operations():
    assert "jsonb_object_length" not in POLL_ADMISSION_RECEIPT_DDL_V8
    assert "jsonb_object_length" not in POLL_ADMISSION_ASSERTION_DDL_V8
    assert "SELECT count(*) INTO receipt_keys FROM jsonb_object_keys(p_admission_receipt)" in (
        POLL_ADMISSION_ASSERTION_DDL_V8
    )
    assert "IS DISTINCT FROM (CASE" in POLL_ADMISSION_ASSERTION_DDL_V8


def test_pg_v7_to_v8_migration_preserves_exact_function_execute_scope(pg_connection, scoped_login):
    instance_id = "news-v8-migrate-" + uuid.uuid4().hex[:8]
    apply_profile_command(
        pg_connection, command_id=str(uuid.uuid4()), actor="test-owner",
        config={**example(), "instance_id": instance_id}, expected_revision=None,
    )
    worker_dsn = scoped_login(instance_id, worker=True)
    issuer_dsn = scoped_login(instance_id, issuer=True)
    assert worker_dsn and issuer_dsn
    with pg_connection.transaction(), pg_connection.cursor() as cursor:
        cursor.execute(
            "UPDATE editorial_control.schema_meta SET version=7,ddl_sha256=%s WHERE singleton=true",
            (SCHEMA_V7_DDL_SHA256,),
        )
    migrate_v7_to_v8(pg_connection)
    with pg_connection.transaction(), pg_connection.cursor() as cursor:
        cursor.execute("SELECT version FROM editorial_control.schema_meta WHERE singleton=true")
        assert cursor.fetchone() == (8,)

    extra_role = "codex_registry_extra_" + uuid.uuid4().hex[:10]
    from psycopg import sql
    with pg_connection.transaction(), pg_connection.cursor() as cursor:
        cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(extra_role)))
        cursor.execute(sql.SQL(
            "GRANT EXECUTE ON FUNCTION editorial_control.create_source_poll_lease "
            "(uuid,text,uuid,text,bigint,text,uuid) TO {}"
        ).format(sql.Identifier(extra_role)))
        cursor.execute(
            "SELECT proacl::text, prosrc FROM pg_proc "
            "WHERE oid=to_regprocedure('editorial_control.create_source_poll_lease(uuid,text,uuid,text,bigint,text,uuid)')"
        )
        before = cursor.fetchone()
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_SOURCE_MISMATCH"):
        migrate_v7_to_v8(pg_connection)
    with pg_connection.transaction(), pg_connection.cursor() as cursor:
        cursor.execute("SELECT version,ddl_sha256 FROM editorial_control.schema_meta WHERE singleton=true")
        assert cursor.fetchone() == (8, _schema_v8_digest())
        cursor.execute(
            "SELECT proacl::text, prosrc FROM pg_proc "
            "WHERE oid=to_regprocedure('editorial_control.create_source_poll_lease(uuid,text,uuid,text,bigint,text,uuid)')"
        )
        assert cursor.fetchone() == before
        cursor.execute(
            "SELECT has_function_privilege(%s, "
            "'editorial_control.create_source_poll_lease(uuid,text,uuid,text,bigint,text,uuid)', 'EXECUTE')",
            (extra_role,),
        )
        assert cursor.fetchone() == (True,)
        cursor.execute(
            "UPDATE editorial_control.schema_meta SET version=7,ddl_sha256=%s WHERE singleton=true",
            (SCHEMA_V7_DDL_SHA256,),
        )
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_SOURCE_MISMATCH"):
        migrate_v7_to_v8(pg_connection)
    with pg_connection.transaction(), pg_connection.cursor() as cursor:
        cursor.execute("SELECT version FROM editorial_control.schema_meta WHERE singleton=true")
        assert cursor.fetchone() == (7,)
        cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(extra_role)))
        cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(extra_role)))

def test_registry_v1_to_v2_migration_requires_pinned_source_and_updates_digest():
    connection = SchemaMetaConnection((1, SCHEMA_V1_DDL_SHA256), existing_tables=True)
    migrate_v1_to_v2(connection)
    assert connection.meta == (2, SCHEMA_V2_DDL_SHA256)
    assert DDL in connection.statements

    incompatible = SchemaMetaConnection((1, "f" * 64), existing_tables=True)
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_SOURCE_MISMATCH"):
        migrate_v1_to_v2(incompatible)
    assert DDL not in incompatible.statements


def test_registry_v2_to_v3_migration_requires_pinned_source_and_enables_rls():
    connection = SchemaMetaConnection((2, SCHEMA_V2_DDL_SHA256), existing_tables=True)
    migrate_v2_to_v3(connection)
    expected_digest = hashlib.sha256(
        (SCHEMA_META_DDL + "\n" + DDL + "\n" + INSTANCE_RLS_DDL).encode("utf-8")
    ).hexdigest()
    assert connection.meta == (3, expected_digest)
    assert INSTANCE_RLS_DDL in connection.statements

    incompatible = SchemaMetaConnection((2, "f" * 64), existing_tables=True)
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_SOURCE_MISMATCH"):
        migrate_v2_to_v3(incompatible)
    assert INSTANCE_RLS_DDL not in incompatible.statements


def test_api_database_roles_are_deterministic_and_instance_scoped():
    assert api_role_name("news-template") == "api_news_template"
    assert poll_worker_role_name("news-template") == "poll_news_template"
    assert metrics_role_name("news-template") == "metrics_news_template"
    for invalid in ("News-template", "ab", "contains_underscore", "bad/name"):
        with pytest.raises(RegistryError, match="INSTANCE_ID_INVALID"):
            api_role_name(invalid)
        with pytest.raises(RegistryError, match="INSTANCE_ID_INVALID"):
            poll_worker_role_name(invalid)
        with pytest.raises(RegistryError, match="INSTANCE_ID_INVALID"):
            metrics_role_name(invalid)
    with pytest.raises(RegistryError, match="API_ROLE_PASSWORD_INVALID"):
        provision_instance_api_role(
            None, instance_id="news-template", password="short",  # noqa: S106 - synthetic invalid test input
        )
    assert "session_user" in INSTANCE_RLS_DDL
    assert "FORCE ROW LEVEL SECURITY" in INSTANCE_RLS_DDL
    assert "BYPASSRLS" not in INSTANCE_RLS_DDL
    assert "poll_role_instances" in POLL_LEASE_DDL


def test_metrics_role_password_requires_entropy():
    with pytest.raises(RegistryError, match="METRICS_ROLE_PASSWORD_INVALID"):
        provision_instance_metrics_role(None, instance_id="news-template", password="short")  # noqa: S106
    with pytest.raises(RegistryError, match="METRICS_ROLE_CREATION_MARKER_INVALID"):
        provision_instance_metrics_role(
            None, instance_id="news-template", password="m" * 40,
            require_new=True, creation_marker="not-a-test-marker",
        )
    assert "UNION ALL" in POLL_LEASE_DDL
    assert '"create_source_poll_lease(uuid,text,uuid,text,bigint,text)"' not in (
        __import__("inspect").getsource(provision_instance_api_role)
    )


def test_destructive_postgres_checks_require_disposable_marker_and_database_name():
    with pytest.raises(RegistryError, match="TEST_DATABASE_DISPOSABLE_MARKER_REQUIRED"):
        validate_disposable_test_database(
            "host=localhost dbname=editorial_control user=test",
            disposable_marker="",
        )
    with pytest.raises(RegistryError, match="TEST_DATABASE_NAME_NOT_DISPOSABLE"):
        validate_disposable_test_database(
            "host=localhost dbname=editorial_control user=test",
            disposable_marker="1",
        )
    accepted = validate_disposable_test_database(
        "host=localhost dbname=editorial_control_test user=test",
        disposable_marker="1",
    )
    assert accepted["dbname"] == "editorial_control_test"


@pytest.fixture
def pg_connection():
    dsn = os.environ.get("EDITORIAL_CONTROL_TEST_DSN")
    if not dsn:
        pytest.skip("EDITORIAL_CONTROL_TEST_DSN is not configured")
    marker = os.environ.get("EDITORIAL_CONTROL_TEST_DISPOSABLE")
    if marker != "1":
        pytest.skip("EDITORIAL_CONTROL_TEST_DISPOSABLE=1 is required for destructive schema tests")
    validate_disposable_test_database(dsn, disposable_marker=marker)
    psycopg = pytest.importorskip("psycopg")
    connection = psycopg.connect(dsn)
    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute("DROP SCHEMA IF EXISTS editorial_control CASCADE")
        initialize(connection)
        yield connection
    finally:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute("DROP SCHEMA IF EXISTS editorial_control CASCADE")
        connection.close()


@contextmanager
def temporary_scoped_login(admin, dsn, instance_id, *, worker=False, issuer=False):
    """Provision a fresh scoped login in the already validated disposable database."""
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    role = (poll_admission_issuer_role_name if issuer else
            poll_worker_role_name if worker else api_role_name)(instance_id)
    provision = (provision_instance_poll_admission_issuer_role if issuer else
                 provision_instance_poll_worker_role if worker else provision_instance_api_role)
    mapping = ("poll_admission_issuer_role_instances" if issuer else
               "poll_role_instances" if worker else "api_role_instances")
    password = secrets.token_hex(32)
    with admin.transaction(), admin.cursor() as cursor:
        cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=%s)", (role,))
        assert cursor.fetchone() == (False,), "test role must not already exist"
        assert provision(admin, instance_id=instance_id, password=password) == role
    try:
        yield make_conninfo(dsn, user=role, password=password)
    finally:
        with admin.transaction(), admin.cursor() as cursor:
            cursor.execute(sql.SQL("DELETE FROM editorial_control.{} WHERE role_name=%s AND instance_id=%s")
                           .format(sql.Identifier(mapping)), (role, instance_id))
            assert cursor.rowcount == 1
            cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
            cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


@pytest.fixture
def scoped_login(pg_connection):
    import psycopg

    dsn = os.environ["EDITORIAL_CONTROL_TEST_DSN"]
    with ExitStack() as cleanup:
        def login(instance_id, *, worker=False, issuer=False):
            admin = cleanup.enter_context(psycopg.connect(dsn))
            return cleanup.enter_context(temporary_scoped_login(
                admin, dsn, instance_id, worker=worker, issuer=issuer))

        yield login


def _drop_exact_metrics_test_role(connection, psycopg, role_name: str, marker: str,
                                  expected_oid: int | None,
                                  cleanup_mappings: tuple[tuple[str, str], ...] = ()) -> bool:
    """Drop only this fixture's role after matching its random marker and OID."""
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            "SELECT oid,shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname=%s",
            (role_name,),
        )
        row = cursor.fetchone()
        if row is None:
            return False
        role_oid, comment = row
        if comment != marker or (expected_oid is not None and role_oid != expected_oid):
            raise RuntimeError("METRICS_ROLE_TEST_IDENTITY_CHANGED")
        for table_name, instance_id in cleanup_mappings:
            if table_name not in {"api_role_instances", "metrics_role_instances"}:
                raise RuntimeError("METRICS_ROLE_TEST_MAPPING_TABLE_INVALID")
            cursor.execute(psycopg.sql.SQL(
                "DELETE FROM editorial_control.{} WHERE role_name=%s AND instance_id=%s"
            ).format(psycopg.sql.Identifier(table_name)), (role_name, instance_id))
        cursor.execute(psycopg.sql.SQL("DROP OWNED BY {}").format(
            psycopg.sql.Identifier(role_name)))
        cursor.execute(
            "SELECT oid,shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname=%s",
            (role_name,),
        )
        if cursor.fetchone() != (role_oid, marker):
            raise RuntimeError("METRICS_ROLE_TEST_IDENTITY_CHANGED")
        cursor.execute(psycopg.sql.SQL("DROP ROLE {}").format(
            psycopg.sql.Identifier(role_name)))
    return True


def _metrics_catalog_snapshot(cursor, role_name: str):
    cursor.execute(
        "SELECT r.oid,r.rolpassword,r.rolsuper,r.rolcreatedb,r.rolcreaterole,"
        "r.rolreplication,r.rolbypassrls,r.rolinherit,r.rolcanlogin,"
        "shobj_description(r.oid,'pg_authid'),"
        "COALESCE((SELECT array_agg(a.privilege_type::text ORDER BY a.privilege_type) "
        "FROM pg_database d CROSS JOIN LATERAL "
        "aclexplode(COALESCE(d.datacl,acldefault('d',d.datdba))) a "
        "WHERE d.datname=current_database() AND a.grantee=r.oid),ARRAY[]::text[]) "
        "FROM pg_authid r WHERE r.rolname=%s",
        (role_name,),
    )
    return cursor.fetchone()


def _require_metrics_catalog_superuser(connection) -> None:
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT rolsuper FROM pg_roles WHERE rolname=current_user")
        if cursor.fetchone() != (True,):
            pytest.skip("NEWS/control metrics catalog acceptance requires a disposable superuser DSN")


def test_pg_metrics_role_require_new_refuses_existing_role(pg_connection):
    import psycopg
    from psycopg import sql

    _require_metrics_catalog_superuser(pg_connection)
    instance_id = "news-existing-" + uuid.uuid4().hex[:16]
    role_name = metrics_role_name(instance_id)
    marker = "metrics-role-test:" + uuid.uuid4().hex
    password = "p" * 40
    role_oid = None
    role_creation_attempted = False
    try:
        with pg_connection.transaction(), pg_connection.cursor() as cursor:
            cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=%s)", (role_name,))
            if cursor.fetchone() != (False,):
                pytest.fail("randomized pre-existing-role test name collided; refusing mutation")
            role_creation_attempted = True
            cursor.execute(sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER NOCREATEDB "
                "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
            ).format(sql.Identifier(role_name), sql.Literal(password)))
            cursor.execute(sql.SQL("COMMENT ON ROLE {} IS {}").format(
                sql.Identifier(role_name), sql.Literal(marker)))
            cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(pg_connection.info.dbname), sql.Identifier(role_name)))
            before = _metrics_catalog_snapshot(cursor, role_name)
            assert before is not None
            role_oid = before[0]

        with pytest.raises(RegistryError) as rejected:
            provision_instance_metrics_role(
                pg_connection, instance_id=instance_id, password="x" * 40,
                require_new=True, creation_marker=marker,
            )
        assert rejected.value.code == "METRICS_ROLE_ALREADY_EXISTS"
        with pg_connection.transaction(), pg_connection.cursor() as cursor:
            assert _metrics_catalog_snapshot(cursor, role_name) == before
            cursor.execute(
                "SELECT EXISTS (SELECT 1 FROM editorial_control.metrics_role_instances "
                "WHERE role_name=%s)", (role_name,),
            )
            assert cursor.fetchone() == (False,)
    finally:
        pg_connection.commit()
        if role_creation_attempted:
            _drop_exact_metrics_test_role(
                pg_connection, psycopg, role_name, marker, role_oid,
                cleanup_mappings=(("metrics_role_instances", instance_id),),
            )


def test_pg_cas_idempotency_and_history(pg_connection):
    config = example()
    cmd1 = str(uuid.uuid4())
    created = apply_profile_command(pg_connection, command_id=cmd1, actor="test", config=config,
                                    expected_revision=None)
    assert created["result"] == "created"
    assert apply_profile_command(pg_connection, command_id=cmd1, actor="test", config=config,
                                 expected_revision=None)["result"] == "idempotent"
    with pytest.raises(RegistryError, match="COMMAND_ID_REUSED"):
        apply_profile_command(pg_connection, command_id=cmd1, actor="different-actor", config=config,
                              expected_revision=None)

    revised = json.loads(json.dumps(config, ensure_ascii=False))
    revised["topics"]["include"] = ["РєРѕСЃРјРѕСЃ"]
    second = apply_profile_command(pg_connection, command_id=str(uuid.uuid4()), actor="test",
                                   config=revised, expected_revision=created["revision"])
    assert second["result"] == "updated"
    assert get_current_profile(pg_connection, config["instance_id"]) == {
        "config": revised, "revision": second["revision"]}

    with pytest.raises(RegistryError, match="REVISION_CONFLICT"):
        apply_profile_command(pg_connection, command_id=str(uuid.uuid4()), actor="test",
                              config=config, expected_revision=created["revision"])
    with pg_connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM editorial_control.profile_revisions")
        assert cursor.fetchone()[0] == 2


def test_pg_profile_reuses_verified_history(pg_connection):
    a = example()
    b = json.loads(json.dumps(a))
    b["topics"]["include"] = ["транспорт"]
    a_id, b_id = canonical_config(a)[1], canonical_config(b)[1]
    commands = [str(uuid.uuid4()) for _ in range(5)]

    def apply(index, config, expected):
        return apply_profile_command(pg_connection, command_id=commands[index],
                                     actor=f"test-{index}", config=config,
                                     expected_revision=expected)

    assert apply(0, a, None)["revision"] == a_id
    assert apply(1, b, a_id)["revision"] == b_id
    assert apply(2, a, b_id)["result"] == "updated"
    assert apply(2, a, b_id)["result"] == "idempotent"
    assert get_current_profile(pg_connection, a["instance_id"]) == {"config": a, "revision": a_id}
    with pytest.raises(RegistryError, match="REVISION_CONFLICT"):
        apply(3, b, b_id)
    assert apply(3, b, a_id)["result"] == "updated"
    assert apply(2, a, b_id)["result"] == "idempotent"
    assert get_current_profile(pg_connection, a["instance_id"]) == {"config": b, "revision": b_id}
    with pg_connection.cursor() as cursor:
        cursor.execute("SELECT command_id::text, actor FROM editorial_control.profile_revisions ORDER BY actor")
        assert cursor.fetchall() == [(commands[i], f"test-{i}") for i in range(2)]
        cursor.execute("SELECT actor, expected_revision, resulting_revision "
                       "FROM editorial_control.commands ORDER BY actor")
        assert cursor.fetchall() == [("test-0", None, a_id), ("test-1", a_id, b_id),
                                     ("test-2", b_id, a_id), ("test-3", a_id, b_id)]
        c = json.loads(json.dumps(a))
        c["topics"]["include"] = ["культура"]
        cursor.execute("INSERT INTO editorial_control.profile_revisions "
                       "(instance_id, revision, config, actor, command_id) "
                       "VALUES (%s, %s, %s::jsonb, 'fixture', %s)",
                       (a["instance_id"], canonical_config(c)[1], json.dumps(a), uuid.uuid4()))
    with pytest.raises(RegistryError, match="PROFILE_REVISION_CONTENT_MISMATCH"):
        apply(4, c, b_id)
    assert get_current_profile(pg_connection, a["instance_id"])["revision"] == b_id


def test_pg_api_role_cannot_read_or_write_another_instance(pg_connection):
    import psycopg
    from psycopg import sql

    suffix = uuid.uuid4().hex[:12]
    first = example("news.json")
    first["instance_id"] = "news-test-" + suffix
    second = json.loads(json.dumps(first, ensure_ascii=False))
    second["instance_id"] = "recipes-test-" + suffix
    apply_profile_command(
        pg_connection, command_id=str(uuid.uuid4()), actor="admin", config=second,
        expected_revision=None,
    )
    bind_target(pg_connection, command_id=str(uuid.uuid4()), actor="admin", platform="max",
                target_id="sibling-target", instance_id=second["instance_id"])
    role_name = api_role_name(first["instance_id"])
    with pg_connection.transaction():
        with pg_connection.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(role_name)))
            # Simulate a stale deterministic login with a dangerous direct grant.
            cursor.execute(sql.SQL(
                "GRANT TRUNCATE ON editorial_control.instances TO {}"
            ).format(sql.Identifier(role_name)))
        provision_instance_api_role(
            pg_connection, instance_id=first["instance_id"], password="x" * 40,
        )
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "SELECT has_table_privilege(%s, 'editorial_control.instances', 'TRUNCATE')",
            (role_name,),
        )
        assert cursor.fetchone()[0] is False
        cursor.execute(
            "SELECT has_function_privilege(%s, "
            "'editorial_control.finish_source_poll_lease(uuid,text,uuid,text)', 'EXECUTE')",
            (role_name,),
        )
        assert cursor.fetchone()[0] is False
    admin = pg_connection.info
    api_dsn = (
        f"host={admin.host} port={admin.port} dbname={admin.dbname} "
        f"user={role_name} password={'x' * 40}"
    )
    try:
        with psycopg.connect(api_dsn, autocommit=True) as scoped:
            command = dict(command_id=str(uuid.uuid4()), actor="fixture", config=first, expected_revision=None)
            first_result = apply_profile_command(scoped, **command)
            assert first_result["result"] == "created"
            assert apply_profile_command(scoped, **command)["result"] == "idempotent"
            activation = dict(command_id=str(uuid.uuid4()), actor="fixture", instance_id=first["instance_id"],
                              expected_profile_revision=first_result["revision"], expected_activation_revision=0,
                              state="paused", source_ids=[])
            assert set_source_polling_activation(scoped, **activation)["result"] == "updated"
            assert set_source_polling_activation(scoped, **activation)["result"] == "idempotent"
            binding = dict(command_id=str(uuid.uuid4()), actor="fixture", platform="max",
                           target_id="own-target", instance_id=first["instance_id"])
            assert bind_target(scoped, **binding)["result"] == "bound"
            assert bind_target(scoped, **binding)["result"] == "idempotent"
            binding.update(command_id=str(uuid.uuid4()), target_id="sibling-target")
            with pytest.raises(RegistryError, match="TARGET_ALREADY_OWNED"):
                bind_target(scoped, **binding)
            assert get_current_profile(scoped, first["instance_id"])["revision"] == first_result["revision"]
            assert get_current_profile(scoped, second["instance_id"]) is None
            with scoped.cursor() as cursor:
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    cursor.execute("SELECT * FROM editorial_control.api_role_instances")
            for history_table in (
                "profile_revisions", "commands", "target_bindings",
                "target_binding_commands", "profile_activation_events",
            ):
                with scoped.cursor() as cursor:
                    with pytest.raises(psycopg.errors.InsufficientPrivilege):
                        cursor.execute(
                            sql.SQL("UPDATE editorial_control.{} SET instance_id=instance_id "
                                    "WHERE instance_id=%s").format(sql.Identifier(history_table)),
                            (first["instance_id"],),
                        )
            with scoped.cursor() as cursor:
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    cursor.execute(
                        "INSERT INTO editorial_control.instances(instance_id, profile_id, current_revision) "
                        "VALUES (%s, 'news', 'sha256:' || repeat('a', 64))",
                        (second["instance_id"],),
                    )
    finally:
        from psycopg import sql

        with pg_connection.cursor() as cursor:
            cursor.execute("DELETE FROM editorial_control.api_role_instances WHERE role_name=%s", (role_name,))
            cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role_name)))
            cursor.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role_name)))


def test_pg_poll_worker_role_is_read_and_lease_scoped(pg_connection):
    import psycopg
    from psycopg import sql

    suffix = uuid.uuid4().hex[:12]
    own = example("news.json")
    own["instance_id"] = "news-poll-" + suffix
    sibling = json.loads(json.dumps(own, ensure_ascii=False))
    sibling["instance_id"] = "recipe-poll-" + suffix
    own_revision = apply_profile_command(
        pg_connection, command_id=str(uuid.uuid4()), actor="fixture", config=own,
        expected_revision=None,
    )["revision"]
    apply_profile_command(
        pg_connection, command_id=str(uuid.uuid4()), actor="fixture", config=sibling,
        expected_revision=None,
    )
    role_name = poll_worker_role_name(own["instance_id"])
    password = "w" * 40
    with pg_connection.transaction():
        with pg_connection.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(role_name)))
        provision_instance_poll_worker_role(
            pg_connection, instance_id=own["instance_id"], password=password,
        )
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "SELECT has_table_privilege(%s, 'editorial_control.profile_activation_state', 'UPDATE'), "
            "has_table_privilege(%s, 'editorial_control.source_poll_leases', 'UPDATE'), "
            "has_function_privilege(%s, "
            "'editorial_control.create_source_poll_lease(uuid,text,uuid,text,bigint,text)', 'EXECUTE'), "
            "has_function_privilege(%s, "
            "'editorial_control.create_source_poll_lease(uuid,text,uuid,text,bigint,text,jsonb)', 'EXECUTE'), "
            "has_function_privilege(%s, "
            "'editorial_control.create_source_poll_lease(uuid,text,uuid,text,bigint,text,uuid)', 'EXECUTE'), "
            "has_function_privilege(%s, "
            "'editorial_control.issue_source_poll_admission_assertion(uuid,uuid,text,bigint,text,jsonb,uuid)', 'EXECUTE'), "
            "has_table_privilege(%s, 'editorial_control.poll_admission_assertions', 'INSERT'), "
            "has_table_privilege(%s, 'editorial_control.poll_admission_assertions', 'UPDATE'), "
            "has_table_privilege(%s, 'editorial_control.poll_admission_assertions', 'DELETE'), "
            "has_function_privilege(%s, "
            "'editorial_control.finish_source_poll_lease(uuid,text,uuid,text)', 'EXECUTE'), "
            "has_function_privilege(%s, "
            "'editorial_control.request_source_poll_pause(uuid,uuid,text,text,bigint,text)', 'EXECUTE')",
            (role_name, role_name, role_name, role_name, role_name, role_name,
             role_name, role_name, role_name, role_name, role_name),
        )
        assert cursor.fetchone() == (False, False, False, False, True, False,
                                     False, False, False, True, False)
    admin = pg_connection.info
    dsn = (f"host={admin.host} port={admin.port} dbname={admin.dbname} "
           f"user={role_name} password={password}")
    try:
        with psycopg.connect(dsn, autocommit=True) as scoped:
            assert get_current_profile(scoped, own["instance_id"])["revision"] == own_revision
            assert get_current_profile(scoped, sibling["instance_id"]) is None
            with scoped.cursor() as cursor:
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    cursor.execute(
                        "SELECT editorial_control.request_source_poll_pause(%s,%s,%s,%s,%s,%s)",
                        (str(uuid.uuid4()), str(uuid.uuid4()), own["instance_id"], own_revision, 0, "worker"),
                    )
    finally:
        with pg_connection.cursor() as cursor:
            cursor.execute("DELETE FROM editorial_control.poll_role_instances WHERE role_name=%s", (role_name,))
            cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role_name)))
            cursor.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role_name)))


def test_pg_metrics_role_is_select_only_and_instance_scoped(pg_connection):
    import psycopg
    from psycopg.pq import TransactionStatus
    from news_prepare_runner import _require_scoped_control_reader

    _require_metrics_catalog_superuser(pg_connection)
    suffix = uuid.uuid4().hex[:12]
    own = example("news.json")
    own["instance_id"] = "news-metrics-" + suffix
    sibling = json.loads(json.dumps(own, ensure_ascii=False))
    sibling["instance_id"] = "recipe-metrics-" + suffix
    own_revision = apply_profile_command(
        pg_connection, command_id=str(uuid.uuid4()), actor="fixture", config=own,
        expected_revision=None,
    )["revision"]
    apply_profile_command(
        pg_connection, command_id=str(uuid.uuid4()), actor="fixture", config=sibling,
        expected_revision=None,
    )
    role_name = metrics_role_name(own["instance_id"])
    password = "m" * 40
    role_marker = "metrics-role-test:" + uuid.uuid4().hex
    role_oid = None
    role_creation_attempted = False
    admin = pg_connection.info
    dsn = (f"host={admin.host} port={admin.port} dbname={admin.dbname} "
           f"user={role_name} password={password}")
    with pg_connection.transaction(), pg_connection.cursor() as cursor:
        cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=%s)", (role_name,))
        if cursor.fetchone() != (False,):
            pytest.fail("randomized metrics test role unexpectedly pre-exists; refusing mutation")
    try:
        role_creation_attempted = True
        provision_instance_metrics_role(
            pg_connection, instance_id=own["instance_id"], password=password,
            require_new=True, creation_marker=role_marker,
        )
        with pg_connection.transaction(), pg_connection.cursor() as cursor:
            cursor.execute(
                "SELECT oid,shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname=%s",
                (role_name,),
            )
            role_oid, marker = cursor.fetchone()
            if marker != role_marker:
                raise RuntimeError("METRICS_ROLE_TEST_IDENTITY_CHANGED")
        # Simulate an inconsistent catalogue: the metrics login is also mapped
        # to another instance in the API mapping table. RLS must return no scope,
        # and provisioning must reject the collision before changing the role.
        with pg_connection.transaction():
            with pg_connection.cursor() as cursor:
                cursor.execute(
                    "SELECT oid,rolpassword FROM pg_authid WHERE rolname=%s", (role_name,),
                )
                role_identity_before_conflict = cursor.fetchone()
                cursor.execute(
                    "INSERT INTO editorial_control.api_role_instances(role_name,instance_id) "
                    "VALUES (%s,%s)", (role_name, sibling["instance_id"]),
                )
        try:
            with pytest.raises(RegistryError) as collision:
                provision_instance_metrics_role(
                    pg_connection, instance_id=own["instance_id"], password="x" * 40,
                )
            assert collision.value.code == "METRICS_ROLE_MAPPING_CONFLICT"
            with psycopg.connect(dsn, autocommit=True) as scoped:
                with scoped.cursor() as cursor:
                    cursor.execute("SELECT editorial_control.current_instance_id()")
                    assert cursor.fetchone() == (None,)
                assert get_current_profile(scoped, own["instance_id"]) is None
                assert get_current_profile(scoped, sibling["instance_id"]) is None
        finally:
            with pg_connection.transaction():
                with pg_connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT oid,rolpassword FROM pg_authid WHERE rolname=%s", (role_name,),
                    )
                    role_identity_after_conflict = cursor.fetchone()
                    cursor.execute(
                        "DELETE FROM editorial_control.api_role_instances WHERE role_name=%s",
                        (role_name,),
                    )
            assert role_identity_after_conflict == role_identity_before_conflict

        with pg_connection.cursor() as cursor:
            cursor.execute(
                "SELECT rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls,rolinherit "
                "FROM pg_roles WHERE rolname=%s", (role_name,),
            )
            assert cursor.fetchone() == (False, False, False, False, False, False)
            cursor.execute(
                "SELECT has_table_privilege(%s,'editorial_control.instances','SELECT'), "
                "has_table_privilege(%s,'editorial_control.instances','INSERT'), "
                "has_table_privilege(%s,'editorial_control.profile_activation_state','UPDATE'), "
                "has_schema_privilege(%s,'editorial_control','CREATE'), "
                "has_database_privilege(%s,current_database(),'CREATE'), "
                "has_function_privilege(%s,'editorial_control.create_source_poll_lease("
                "uuid,text,uuid,text,bigint,text)','EXECUTE'), "
                "has_function_privilege(%s,'editorial_control.create_source_poll_lease("
                "uuid,text,uuid,text,bigint,text,jsonb)','EXECUTE'), "
                "has_function_privilege(%s,'editorial_control.finish_source_poll_lease("
                "uuid,text,uuid,text)','EXECUTE')",
                (role_name, role_name, role_name, role_name, role_name, role_name,
                 role_name, role_name),
            )
            assert cursor.fetchone() == (True, False, False, False, False, False, False, False)
            cursor.execute("SELECT count(*) FROM pg_auth_members WHERE member=%s::regrole "
                           "OR roleid=%s::regrole", (role_name, role_name))
            assert cursor.fetchone() == (0,)
        with psycopg.connect(dsn, autocommit=True) as scoped:
            with scoped.cursor() as cursor:
                cursor.execute("SELECT session_user")
                assert cursor.fetchone() == (role_name,)
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    cursor.execute(
                        "INSERT INTO editorial_control.instances(instance_id,profile_id,current_revision) "
                        "VALUES (%s,'news','sha256:' || repeat('a',64))", (own["instance_id"],),
                    )
            assert get_current_profile(scoped, own["instance_id"])["revision"] == own_revision
            assert get_current_profile(scoped, sibling["instance_id"]) is None
            assert get_source_polling_activation(scoped, own["instance_id"])["state"] == "paused"
        with psycopg.connect(dsn, autocommit=True) as reader:
            _require_scoped_control_reader(reader, own["instance_id"])
            with reader.cursor() as cursor:
                cursor.execute("SHOW transaction_read_only")
                assert cursor.fetchone() == ("on",)
            assert get_current_profile(reader, own["instance_id"])["revision"] == own_revision
            assert get_source_polling_activation(reader, own["instance_id"])["state"] == "paused"
            assert reader.info.transaction_status == TransactionStatus.IDLE
        with psycopg.connect(dsn) as reader:
            with pytest.raises(RegistryError, match="NEWS_PREPARE_CONTROL_READER_INVALID"):
                _require_scoped_control_reader(reader, sibling["instance_id"])
        with psycopg.connect(os.environ["EDITORIAL_CONTROL_TEST_DSN"]) as privileged:
            with pytest.raises(RegistryError, match="NEWS_PREPARE_CONTROL_READER_INVALID"):
                _require_scoped_control_reader(privileged, own["instance_id"])
    finally:
        # End any implicit read transaction before the explicit cleanup commit;
        # otherwise a nested transaction context can roll back DROP ROLE on close.
        pg_connection.commit()
        if role_creation_attempted:
            _drop_exact_metrics_test_role(
                pg_connection, psycopg, role_name, role_marker, role_oid,
                cleanup_mappings=(
                    ("api_role_instances", sibling["instance_id"]),
                    ("metrics_role_instances", own["instance_id"]),
                ),
            )


def test_pg_v2_to_v3_migration_preserves_rows_and_enables_forced_rls(pg_connection):
    config = example()
    with pg_connection.transaction():
        with pg_connection.cursor() as cursor:
            cursor.execute("DROP SCHEMA editorial_control CASCADE")
            cursor.execute(SCHEMA_META_DDL)
            cursor.execute(DDL)
            cursor.execute(
                "INSERT INTO editorial_control.schema_meta(singleton, version, ddl_sha256) "
                "VALUES (true, 2, %s)", (SCHEMA_V2_DDL_SHA256,),
            )
    migrated = apply_profile_command(
        pg_connection, command_id=str(uuid.uuid4()), actor="migration-test",
        config=config, expected_revision=None,
    )
    assert migrated["result"] == "created"
    migrate_v2_to_v3(pg_connection)
    migrate_v2_to_v3(pg_connection)
    assert get_current_profile(pg_connection, config["instance_id"])["revision"] == migrated["revision"]
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid IN ("
            "'editorial_control.instances'::regclass, "
            "'editorial_control.profile_revisions'::regclass, "
            "'editorial_control.commands'::regclass, "
            "'editorial_control.target_bindings'::regclass, "
            "'editorial_control.target_binding_commands'::regclass, "
            "'editorial_control.profile_activation_state'::regclass, "
            "'editorial_control.profile_activation_events'::regclass)"
        )
        security_flags = cursor.fetchall()
        assert len(security_flags) == 7
        assert all(row == (True, True) for row in security_flags)
        cursor.execute(
            "SELECT version, ddl_sha256 FROM editorial_control.schema_meta WHERE singleton=true"
        )
        version, digest = cursor.fetchone()
        assert version == 3 and digest != SCHEMA_V2_DDL_SHA256


def test_pg_role_with_preexisting_object_ownership_is_rejected(pg_connection):
    from psycopg import sql

    instance_id = "owner-test-" + uuid.uuid4().hex[:12]
    role_name = api_role_name(instance_id)
    schema_name = "owned_" + uuid.uuid4().hex[:12]
    with pg_connection.cursor() as cursor:
        cursor.execute(sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(role_name)))
        cursor.execute(sql.SQL("CREATE SCHEMA {} AUTHORIZATION {}").format(
            sql.Identifier(schema_name), sql.Identifier(role_name),
        ))
    try:
        with pytest.raises(RegistryError, match="API_ROLE_OWNS_DATABASE_OBJECT"):
            provision_instance_api_role(pg_connection, instance_id=instance_id,
                                        password="p" * 40)
    finally:
        with pg_connection.cursor() as cursor:
            cursor.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema_name)))
            cursor.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role_name)))

    apply_profile_command(pg_connection, command_id=str(uuid.uuid4()), actor="test", config=example(),
                          expected_revision=None)
    binding_id = str(uuid.uuid4())
    assert bind_target(pg_connection, command_id=binding_id, actor="test", platform="max",
                       target_id="synthetic-channel", instance_id="news-template")["result"] == "bound"
    assert bind_target(pg_connection, command_id=binding_id, actor="test", platform="max",
                       target_id="synthetic-channel", instance_id="news-template")["result"] == "idempotent"
    finance = example("finance.json")
    finance["instance_id"] = "finance-registry-test"
    apply_profile_command(pg_connection, command_id=str(uuid.uuid4()), actor="test", config=finance,
                          expected_revision=None)
    with pytest.raises(RegistryError, match="TARGET_ALREADY_OWNED"):
        bind_target(pg_connection, command_id=str(uuid.uuid4()), actor="test", platform="max",
                    target_id="synthetic-channel", instance_id="finance-registry-test")
    with pg_connection.cursor() as cursor:
        cursor.execute("SELECT instance_id FROM editorial_control.target_bindings "
                       "WHERE platform='max' AND target_id='synthetic-channel'")
        assert cursor.fetchone()[0] == "news-template"


def test_pg_poll_activation_is_revision_bound_idempotent_and_append_only(pg_connection, scoped_login):
    import psycopg

    config = example()
    config["sources"] = [{
        "source_id": "source-one", "kind": "rss", "url": "https://example.org/feed.xml",
        "enabled": False,
        "article_url_policy": {"origin": "https://example.org", "path_prefixes": ["/news"]},
        "collector": {"max_items_per_run": 20, "language_hint": "auto", "full_text": True},
        "rights": {"status": "verified", "basis": "synthetic test rights",
                   "evidence_hashes": ["a" * 64], "allowed_uses": ["summary"]},
    }]
    api_dsn = scoped_login(config["instance_id"])
    with psycopg.connect(api_dsn, autocommit=True) as api:
        created = apply_profile_command(api, command_id=str(uuid.uuid4()), actor="test-owner",
                                        config=config, expected_revision=None)
        revision = created["revision"]
        command_id = str(uuid.uuid4())
        activated = set_source_polling_activation(
            api, command_id=command_id, actor="test-owner", instance_id=config["instance_id"],
            expected_profile_revision=revision, expected_activation_revision=0,
            state="polling", source_ids=["source-one"],
        )
        assert activated["result"] == "updated" and activated["activation_revision"] == 1
        assert activated["capabilities"] == ["fetch_sources"]
        assert get_source_polling_activation(api, config["instance_id"])["state"] == "polling"
        assert set_source_polling_activation(
            api, command_id=command_id, actor="test-owner", instance_id=config["instance_id"],
            expected_profile_revision=revision, expected_activation_revision=0,
            state="polling", source_ids=["source-one"],
        )["result"] == "idempotent"

        revised = json.loads(json.dumps(config, ensure_ascii=False))
        revised["topics"]["include"] = ["РЅРѕРІР°СЏ С‚РµРјР°"]
        with pytest.raises(RegistryError, match="PROFILE_POLLING_ACTIVE"):
            apply_profile_command(api, command_id=str(uuid.uuid4()), actor="test-owner",
                                  config=revised, expected_revision=revision)
        with pytest.raises(RegistryError, match="ACTIVATION_REVISION_CONFLICT"):
            set_source_polling_activation(
                api, command_id=str(uuid.uuid4()), actor="test-owner",
                instance_id=config["instance_id"], expected_profile_revision=revision,
                expected_activation_revision=0, state="paused", source_ids=[],
            )

        paused = set_source_polling_activation(
            api, command_id=str(uuid.uuid4()), actor="test-owner", instance_id=config["instance_id"],
            expected_profile_revision=revision, expected_activation_revision=1,
            state="paused", source_ids=[],
        )
        assert paused["activation_revision"] == 2 and paused["capabilities"] == []
        updated = apply_profile_command(api, command_id=str(uuid.uuid4()), actor="test-owner",
                                        config=revised, expected_revision=revision)
        assert updated["result"] == "updated"
    with pg_connection.transaction():
        with pytest.raises(psycopg.errors.RaiseException):
            with pg_connection.transaction():
                with pg_connection.cursor() as cursor:
                    cursor.execute("DELETE FROM editorial_control.profile_activation_events")


def test_pg_pause_waits_for_short_news_commit_fence(pg_connection, scoped_login):
    import psycopg

    app_name = "news-pause-fence-test"
    config = example()
    config["instance_id"] = "news-fence-test"
    api_dsn = scoped_login(config["instance_id"])
    worker_dsn = scoped_login(config["instance_id"], worker=True)
    config["sources"] = [{
        "source_id": "source-one", "kind": "rss", "url": "https://example.org/feed.xml",
        "enabled": False,
        "article_url_policy": {"origin": "https://example.org", "path_prefixes": ["/news"]},
        "collector": {"max_items_per_run": 20, "language_hint": "auto", "full_text": True},
        "rights": {"status": "verified", "basis": "synthetic test rights",
                   "evidence_hashes": ["a" * 64], "allowed_uses": ["summary"]},
    }]
    created = apply_profile_command(pg_connection, command_id=str(uuid.uuid4()), actor="test-owner",
                                    config=config, expected_revision=None)
    revision = created["revision"]
    set_source_polling_activation(
        pg_connection, command_id=str(uuid.uuid4()), actor="test-owner",
        instance_id=config["instance_id"], expected_profile_revision=revision,
        expected_activation_revision=0, state="polling", source_ids=["source-one"],
    )

    fence_held, finish_commit, pause_started, pause_done = (Event() for _ in range(4))
    outcomes: list[str] = []
    errors: list[Exception] = []

    def poll_commit():
        try:
            with psycopg.connect(worker_dsn) as worker_connection:
                with source_polling_commit_fence(worker_connection, config["instance_id"]) as current:
                    assert current["state"] == "polling"
                    fence_held.set()
                    if not finish_commit.wait(5):
                        raise TimeoutError("synthetic commit gate timed out")
                    outcomes.append("news_commit")
        except Exception as exc:
            errors.append(exc)

    def pause():
        try:
            if not fence_held.wait(5):
                raise TimeoutError("synthetic poll fence was not acquired")
            with psycopg.connect(api_dsn, application_name=app_name) as pause_connection:
                pause_started.set()
                set_source_polling_activation(
                    pause_connection, command_id=str(uuid.uuid4()), actor="test-owner",
                    instance_id=config["instance_id"], expected_profile_revision=revision,
                    expected_activation_revision=1, state="paused", source_ids=[],
                )
            outcomes.append("pause_committed")
        except Exception as exc:
            errors.append(exc)
        finally:
            pause_done.set()

    poll_thread = Thread(target=poll_commit, daemon=True)
    pause_thread = Thread(target=pause, daemon=True)
    poll_thread.start()
    pause_thread.start()
    try:
        assert pause_started.wait(5)
        deadline = time.monotonic() + 5
        blocked = False
        while time.monotonic() < deadline:
            with pg_connection.cursor() as cursor:
                cursor.execute(
                    "SELECT wait_event_type FROM pg_stat_activity "
                    "WHERE application_name=%s AND state='active'",
                    (app_name,),
                )
                row = cursor.fetchone()
            pg_connection.commit()
            if row and row[0] == "Lock":
                blocked = True
                break
            time.sleep(0.02)
        assert blocked, "pause did not wait on the in-flight NEWS commit fence"
        assert not pause_done.is_set()
    finally:
        finish_commit.set()
        poll_thread.join(5)
        pause_thread.join(5)
    assert not poll_thread.is_alive() and not pause_thread.is_alive()
    assert errors == []
    assert outcomes == ["news_commit", "pause_committed"]
    assert get_source_polling_activation(pg_connection, config["instance_id"])["state"] == "paused"


def test_pg_pause_pending_blocks_new_leases_until_confirmed_poll_commit(pg_connection, scoped_login):
    import psycopg

    config = example()
    config["instance_id"] = "news-lease-test"
    api_dsn = scoped_login(config["instance_id"])
    config["sources"] = [{
        "source_id": "source-one", "kind": "rss", "url": "https://example.org/feed.xml",
        "enabled": False,
        "article_url_policy": {"origin": "https://example.org", "path_prefixes": ["/news"]},
        "collector": {"max_items_per_run": 20, "language_hint": "auto", "full_text": True},
        "rights": {"status": "verified", "basis": "synthetic test rights",
                   "evidence_hashes": ["a" * 64], "allowed_uses": ["summary"]},
    }]
    second_source = {**config["sources"][0], "source_id": "source-two",
                     "url": "https://example.org/second.xml"}
    config["sources"].append(second_source)
    with ExitStack() as stack:
        api = stack.enter_context(psycopg.connect(api_dsn, autocommit=True))
        created = apply_profile_command(api, command_id=str(uuid.uuid4()), actor="test-owner",
                                        config=config, expected_revision=None)
        revision = created["revision"]
        worker_dsn = scoped_login(config["instance_id"], worker=True)
        issuer_dsn = scoped_login(config["instance_id"], issuer=True)
        worker = stack.enter_context(psycopg.connect(worker_dsn, autocommit=True))
        issuer = stack.enter_context(psycopg.connect(issuer_dsn, autocommit=True))
        active = set_source_polling_activation(
            api, command_id=str(uuid.uuid4()), actor="test-owner",
            instance_id=config["instance_id"], expected_profile_revision=revision,
            expected_activation_revision=0, state="polling", source_ids=["source-one", "source-two"],
        )
        poll_id = str(uuid.uuid4())
        second_poll_id = str(uuid.uuid4())
        first_assertion = issue_source_poll_admission_assertion(
            issuer, request_id=poll_id, poll_id=poll_id, source_id="source-one",
            activation=active, admission_receipt=admission_receipt(config["instance_id"]),
        )
        pending_assertion = issue_source_poll_admission_assertion(
            issuer, request_id=second_poll_id, poll_id=second_poll_id, source_id="source-two",
            activation=active, admission_receipt=admission_receipt(config["instance_id"]),
        )
        assert first_assertion["status"] == pending_assertion["status"] == "issued"
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with worker.cursor() as cursor:
                cursor.execute(
                    "SELECT editorial_control.create_source_poll_lease(%s,%s,%s,%s,%s,%s,%s::jsonb)",
                    (str(uuid.uuid4()), config["instance_id"], poll_id, "source-one",
                     active["activation_revision"], active["profile_revision"], "{}"),
                )
        lease = begin_source_poll_lease(
            worker, instance_id=config["instance_id"], activation=active,
            source_id="source-one", poll_id=poll_id,
            assertion_id=first_assertion["assertion_id"],
        )
        assert lease["status"] == "leased"
        with worker.cursor() as cursor:
            cursor.execute(
                "SELECT admission_receipt FROM editorial_control.source_poll_lease_events "
                "WHERE instance_id=%s AND poll_id=%s AND state='active'",
                (config["instance_id"], poll_id),
            )
            assert cursor.fetchone()[0] == admission_receipt(config["instance_id"])
        duplicate_attempt = begin_source_poll_lease(
            worker, instance_id=config["instance_id"], activation=active,
            source_id="source-one", poll_id=poll_id,
            assertion_id=first_assertion["assertion_id"],
        )
        assert duplicate_attempt["status"] == "lease_unknown"

        pause_command_id = str(uuid.uuid4())
        pause = set_source_polling_activation(
            api, command_id=pause_command_id, actor="test-owner",
            instance_id=config["instance_id"], expected_profile_revision=revision,
            expected_activation_revision=1, state="paused", source_ids=[],
        )
        assert pause["result"] == "pause_pending"
        observed = get_source_polling_activation(api, config["instance_id"])
        assert observed["state"] == "polling" and observed["pause_pending"] is True
        assert observed["pending_pause"]["command_id"] == pause_command_id
        assert observed["pending_pause"]["expected_profile_revision"] == revision
        assert observed["pending_pause"]["expected_activation_revision"] == 1
        assert observed["in_flight_polls"] == 1
        assert observed["active_poll_leases"][0]["poll_id"] == poll_id
        assert observed["active_poll_leases"][0]["source_id"] == "source-one"
        assert begin_source_poll_lease(
            worker, instance_id=config["instance_id"], activation=active,
            source_id="source-two", poll_id=second_poll_id,
            assertion_id=pending_assertion["assertion_id"],
        )["status"] == "pause_pending"
        with pg_connection.transaction(), pg_connection.cursor() as cursor:
            cursor.execute(
                "SELECT consumed_at FROM editorial_control.poll_admission_assertions "
                "WHERE assertion_id=%s", (pending_assertion["assertion_id"],),
            )
            assert cursor.fetchone()[0] is None

        completed = finish_source_poll_lease(
            worker, instance_id=config["instance_id"], poll_id=poll_id, outcome="success",
        )
        assert completed["status"] == "committed"
        still_pending = get_source_polling_activation(api, config["instance_id"])
        assert still_pending["state"] == "polling" and still_pending["pause_pending"] is True
        pause_final = set_source_polling_activation(
            api, command_id=pause_command_id, actor="test-owner",
            instance_id=config["instance_id"], expected_profile_revision=revision,
            expected_activation_revision=1, state="paused", source_ids=[],
        )
        assert pause_final["result"] == "updated"
        final = get_source_polling_activation(api, config["instance_id"])
        assert final["state"] == "paused" and final["pause_pending"] is False
        assert final["activation_revision"] == 2
