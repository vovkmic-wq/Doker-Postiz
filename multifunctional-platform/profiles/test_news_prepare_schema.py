"""Schema runner keeps fresh setup and explicit upgrades fail closed."""

from contextlib import nullcontext
import json
from types import SimpleNamespace

import pytest

import news_prepare_schema as schema
from news_store import (
    SCHEMA_V5_DDL_SHA256,
    SCHEMA_V6_DDL_SHA256,
    SCHEMA_V7_DDL_SHA256,
    NewsStoreError,
    SCHEMA_VERSION,
)


def test_schema_command_reports_the_version_it_migrates(monkeypatch, capsys):
    import psycopg

    connection = object()
    observed = []
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "news-fixture")
    monkeypatch.setattr(schema, "_dsn_from_file", lambda name: name)
    monkeypatch.setattr(psycopg, "connect", lambda *_args, **_kwargs: nullcontext(connection))
    monkeypatch.setattr(schema, "migrate", lambda conn, *_args, **_kwargs: observed.append(conn))

    assert schema.main() == 0
    assert observed == [connection]
    assert json.loads(capsys.readouterr().out) == {"state": "schema_ready", "version": SCHEMA_VERSION}


class Cursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, _params=None):
        if "to_regclass" in query:
            self.result = (self.connection.exists,)
        elif "SELECT version, ddl_sha256" in query:
            self.result = self.connection.versioned_schema
        else:
            raise AssertionError("unexpected query in schema version check")

    def fetchone(self):
        return self.result


class Connection:
    def __init__(self, exists, versioned_schema=None):
        self.exists = exists
        self.versioned_schema = versioned_schema

    def cursor(self):
        return Cursor(self)

    def transaction(self):
        return nullcontext()


def test_fresh_schema_still_installs_runtime_role_permissions(monkeypatch):
    calls = []
    monkeypatch.setattr(schema, "initialize", lambda _connection: calls.append("initialize"))
    monkeypatch.setattr(schema, "_grant_runtime_access",
                        lambda *_args, **_kwargs: calls.append("least-privilege-grants"))
    monkeypatch.setattr(schema, "_grant_metrics_access",
                        lambda *_args, **_kwargs: calls.append("metrics-read-grants"))
    schema.migrate(Connection(None), "synthetic-runtime-dsn", "synthetic-metrics-dsn",
                   instance_id="news-fixture", connect_factory=lambda *_a, **_k: None)
    assert calls == ["initialize", "least-privilege-grants", "metrics-read-grants"]


def test_runtime_role_can_read_only_its_per_instance_claim_journal():
    assert schema._RUNTIME_TABLE_PRIVILEGES == {
        "prepare_claims": frozenset({"SELECT"}),
        "prepare_claim_events": frozenset({"SELECT"}),
    }


def test_unknown_schema_digest_is_never_upgraded_implicitly(monkeypatch):
    monkeypatch.setattr(schema, "ddl_sha256", lambda: "6" * 64)
    monkeypatch.setattr(schema, "initialize", lambda _connection: None)
    with pytest.raises(NewsStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        schema.migrate(Connection("editorial_news.schema_meta", (5, "0" * 64)),
                       "synthetic-runtime-dsn", "synthetic-metrics-dsn",
                       instance_id="news-fixture", connect_factory=lambda *_a, **_k: None)


def test_expected_v5_revision_uses_pinned_v5_to_v10_chain(monkeypatch):
    calls = []
    monkeypatch.setattr(schema, "ddl_sha256", lambda: "6" * 64)
    monkeypatch.setattr(schema, "migrate_v5_to_v6", lambda _connection: calls.append("v5-to-v6"))
    monkeypatch.setattr(schema, "migrate_v6_to_v7", lambda _connection: calls.append("v6-to-v7"))
    monkeypatch.setattr(schema, "migrate_v7_to_v8", lambda _connection: calls.append("v7-to-v8"))
    monkeypatch.setattr(schema, "migrate_v8_to_v9", lambda _connection: calls.append("v8-to-v9"))
    monkeypatch.setattr(schema, "migrate_v9_to_v10", lambda _connection: calls.append("v9-to-v10"))
    monkeypatch.setattr(schema, "initialize", lambda _connection: calls.append("verify-v10"))
    monkeypatch.setattr(schema, "_grant_runtime_access",
                        lambda *_args, **_kwargs: calls.append("least-privilege-grants"))
    monkeypatch.setattr(schema, "_grant_metrics_access",
                        lambda *_args, **_kwargs: calls.append("metrics-read-grants"))
    schema.migrate(Connection("editorial_news.schema_meta", (5, SCHEMA_V5_DDL_SHA256)),
                   "synthetic-runtime-dsn", "synthetic-metrics-dsn", instance_id="news-fixture",
                   connect_factory=lambda *_a, **_k: None)
    assert calls == ["v5-to-v6", "v6-to-v7", "v7-to-v8", "v8-to-v9", "v9-to-v10", "verify-v10",
                     "least-privilege-grants", "metrics-read-grants"]


def test_expected_v6_revision_uses_pinned_v6_to_v10_migrations(monkeypatch):
    calls = []
    monkeypatch.setattr(schema, "ddl_sha256", lambda: "7" * 64)
    monkeypatch.setattr(schema, "migrate_v6_to_v7", lambda _connection: calls.append("v6-to-v7"))
    monkeypatch.setattr(schema, "migrate_v7_to_v8", lambda _connection: calls.append("v7-to-v8"))
    monkeypatch.setattr(schema, "migrate_v8_to_v9", lambda _connection: calls.append("v8-to-v9"))
    monkeypatch.setattr(schema, "migrate_v9_to_v10", lambda _connection: calls.append("v9-to-v10"))
    monkeypatch.setattr(schema, "initialize", lambda _connection: calls.append("verify-v10"))
    monkeypatch.setattr(schema, "_grant_runtime_access",
                        lambda *_args, **_kwargs: calls.append("least-privilege-grants"))
    monkeypatch.setattr(schema, "_grant_metrics_access",
                        lambda *_args, **_kwargs: calls.append("metrics-read-grants"))
    schema.migrate(Connection("editorial_news.schema_meta", (6, SCHEMA_V6_DDL_SHA256)),
                   "synthetic-runtime-dsn", "synthetic-metrics-dsn", instance_id="news-fixture",
                   connect_factory=lambda *_a, **_k: None)
    assert calls == ["v6-to-v7", "v7-to-v8", "v8-to-v9", "v9-to-v10", "verify-v10",
                     "least-privilege-grants", "metrics-read-grants"]


def test_expected_v7_revision_uses_pinned_v7_to_v10_migration(monkeypatch):
    calls = []
    monkeypatch.setattr(schema, "ddl_sha256", lambda: "8" * 64)
    monkeypatch.setattr(schema, "migrate_v7_to_v8", lambda _connection: calls.append("v7-to-v8"))
    monkeypatch.setattr(schema, "migrate_v8_to_v9", lambda _connection: calls.append("v8-to-v9"))
    monkeypatch.setattr(schema, "migrate_v9_to_v10", lambda _connection: calls.append("v9-to-v10"))
    monkeypatch.setattr(schema, "initialize", lambda _connection: calls.append("verify-v10"))
    monkeypatch.setattr(schema, "_grant_runtime_access",
                        lambda *_args, **_kwargs: calls.append("least-privilege-grants"))
    monkeypatch.setattr(schema, "_grant_metrics_access",
                        lambda *_args, **_kwargs: calls.append("metrics-read-grants"))
    schema.migrate(Connection("editorial_news.schema_meta", (7, SCHEMA_V7_DDL_SHA256)),
                   "synthetic-runtime-dsn", "synthetic-metrics-dsn", instance_id="news-fixture",
                   connect_factory=lambda *_a, **_k: None)
    assert calls == ["v7-to-v8", "v8-to-v9", "v9-to-v10", "verify-v10", "least-privilege-grants", "metrics-read-grants"]


class MetricsCursor:
    def __init__(self, *, column_leak=False, create_leak=None):
        self.query = ""
        self.params = None
        self.column_leak = column_leak
        self.create_leak = create_leak
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params=None):
        self.query, self.params = str(query), params
        self.statements.append((self.query, params))

    def fetchone(self):
        if "rolsuper,rolcreatedb" in self.query:
            return (False, False, False, False, False, False, True)
        if self.query.startswith("SELECT has_schema_privilege"):
            return (self.create_leak == "schema", self.create_leak == "database")
        if self.query.startswith("SELECT EXISTS"):
            return (False,)
        if self.query == "SELECT has_table_privilege(%s,%s,%s)":
            role, relation, privilege = self.params
            allowed = relation.endswith(("prepare_claims", "source_poll_state"))
            return (allowed and privilege == "SELECT",)
        if self.query == "SELECT has_any_column_privilege(%s,%s,%s)":
            role, relation, privilege = self.params
            allowed = relation.endswith(("prepare_claims", "source_poll_state"))
            leak = self.column_leak and relation.endswith("observations") and privilege == "SELECT"
            return (leak or allowed and privilege == "SELECT",)
        if self.query == "SELECT has_sequence_privilege(%s,%s::oid,%s)":
            return (False,)
        raise AssertionError("unexpected metrics ACL query")

    def fetchall(self):
        if "SELECT c.relname,c.relkind" in self.query:
            return [("prepare_claims", "r"), ("source_poll_state", "r"), ("observations", "r")]
        if "c.relkind='S'" in self.query:
            return [(1234, "prepare_claim_events_event_id_seq")]
        raise AssertionError("unexpected metrics ACL rows query")


class MetricsConnection:
    def __init__(self, *, column_leak=False, create_leak=None):
        self._cursor = MetricsCursor(column_leak=column_leak, create_leak=create_leak)

    def transaction(self):
        return nullcontext()

    def cursor(self):
        return self._cursor


def test_metrics_acl_audit_rejects_column_level_select_on_unsupported_relation():
    from news_store import NewsStoreError

    connection = MetricsConnection(column_leak=True)
    metrics_login = SimpleNamespace(info=SimpleNamespace(
        user="nmetrics_news_fixture", dbname="news_fixture_editorial",
    ))
    runtime_login = SimpleNamespace(info=SimpleNamespace(
        user="news_runtime", dbname="news_fixture_editorial",
    ))
    with pytest.raises(NewsStoreError, match="NEWS_METRICS_ROLE_PRIVILEGE_INVALID"):
        schema._grant_metrics_access(
            connection, "metrics-dsn", instance_id="news-fixture", runtime_dsn="runtime-dsn",
                connect_factory=lambda dsn, **_kwargs: nullcontext(
                    runtime_login if dsn == "runtime-dsn" else metrics_login),
        )


@pytest.mark.parametrize("create_leak", ["schema", "database"])
def test_metrics_acl_audit_rejects_effective_schema_or_database_create(create_leak):
    from news_store import NewsStoreError

    connection = MetricsConnection(create_leak=create_leak)
    metrics_login = SimpleNamespace(info=SimpleNamespace(
        user="nmetrics_news_fixture", dbname="news_fixture_editorial",
    ))
    runtime_login = SimpleNamespace(info=SimpleNamespace(
        user="news_runtime", dbname="news_fixture_editorial",
    ))
    with pytest.raises(NewsStoreError, match="NEWS_METRICS_ROLE_CREATE_PRIVILEGE_INVALID"):
        schema._grant_metrics_access(
            connection, "metrics-dsn", instance_id="news-fixture", runtime_dsn="runtime-dsn",
            connect_factory=lambda dsn, **_kwargs: nullcontext(
                runtime_login if dsn == "runtime-dsn" else metrics_login),
        )


def test_metrics_acl_audit_checks_all_relations_and_column_privileges():
    connection = MetricsConnection()
    metrics_login = SimpleNamespace(info=SimpleNamespace(
        user="nmetrics_news_fixture", dbname="news_fixture_editorial",
    ))
    runtime_login = SimpleNamespace(info=SimpleNamespace(
        user="news_runtime", dbname="news_fixture_editorial",
    ))
    schema._grant_metrics_access(
        connection, "metrics-dsn", instance_id="news-fixture", runtime_dsn="runtime-dsn",
        connect_factory=lambda dsn, **_kwargs: nullcontext(
            runtime_login if dsn == "runtime-dsn" else metrics_login),
    )
    statements = [query for query, _params in connection._cursor.statements]
    assert any("pg_class" in query and "relkind" in query for query in statements)
    assert "SELECT has_any_column_privilege(%s,%s,%s)" in statements
