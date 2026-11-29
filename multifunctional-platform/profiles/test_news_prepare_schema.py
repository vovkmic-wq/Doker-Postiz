"""Schema runner keeps fresh setup and explicit upgrades fail closed."""

from contextlib import nullcontext

import pytest

import news_prepare_schema as schema
from news_store import SCHEMA_V5_DDL_SHA256, SCHEMA_V6_DDL_SHA256, NewsStoreError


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
    schema.migrate(Connection(None), "synthetic-runtime-dsn", connect_factory=lambda *_a, **_k: None)
    assert calls == ["initialize", "least-privilege-grants"]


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
                       "synthetic-runtime-dsn", connect_factory=lambda *_a, **_k: None)


def test_expected_v5_revision_uses_pinned_v5_to_v6_to_v7_chain(monkeypatch):
    calls = []
    monkeypatch.setattr(schema, "ddl_sha256", lambda: "6" * 64)
    monkeypatch.setattr(schema, "migrate_v5_to_v6", lambda _connection: calls.append("v5-to-v6"))
    monkeypatch.setattr(schema, "migrate_v6_to_v7", lambda _connection: calls.append("v6-to-v7"))
    monkeypatch.setattr(schema, "initialize", lambda _connection: calls.append("verify-v7"))
    monkeypatch.setattr(schema, "_grant_runtime_access",
                        lambda *_args, **_kwargs: calls.append("least-privilege-grants"))
    schema.migrate(Connection("editorial_news.schema_meta", (5, SCHEMA_V5_DDL_SHA256)),
                   "synthetic-runtime-dsn", connect_factory=lambda *_a, **_k: None)
    assert calls == ["v5-to-v6", "v6-to-v7", "verify-v7", "least-privilege-grants"]


def test_expected_v6_revision_uses_only_pinned_v6_to_v7_migration(monkeypatch):
    calls = []
    monkeypatch.setattr(schema, "ddl_sha256", lambda: "7" * 64)
    monkeypatch.setattr(schema, "migrate_v6_to_v7", lambda _connection: calls.append("v6-to-v7"))
    monkeypatch.setattr(schema, "initialize", lambda _connection: calls.append("verify-v7"))
    monkeypatch.setattr(schema, "_grant_runtime_access",
                        lambda *_args, **_kwargs: calls.append("least-privilege-grants"))
    schema.migrate(Connection("editorial_news.schema_meta", (6, SCHEMA_V6_DDL_SHA256)),
                   "synthetic-runtime-dsn", connect_factory=lambda *_a, **_k: None)
    assert calls == ["v6-to-v7", "verify-v7", "least-privilege-grants"]
