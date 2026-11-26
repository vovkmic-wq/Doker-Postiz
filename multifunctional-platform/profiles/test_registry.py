from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path
from contextlib import nullcontext

import pytest

from registry import (DDL, SCHEMA_META_DDL, SCHEMA_VERSION, RegistryError, apply_profile_command, bind_target,
                      canonical_config, get_current_profile, get_source_polling_activation, initialize,
                      migrate_v1_to_v2, SCHEMA_V1_DDL_SHA256, set_source_polling_activation)


EXAMPLES = Path(__file__).parent / "examples"


def example(name="news.json"):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def test_revision_hash_is_canonical_and_tracks_content():
    config = example()
    original = canonical_config(config)[1]
    assert canonical_config(json.loads(json.dumps(config, ensure_ascii=False)))[1] == original
    config["topics"]["include"] = ["космос"]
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


class SchemaMetaCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, statement, params=None):
        self.connection.statements.append(statement)
        if statement.startswith("SELECT version, ddl_sha256"):
            self.result = self.connection.meta
        elif statement.startswith("SELECT to_regclass"):
            self.result = (("editorial_control.instances" if self.connection.existing_tables else None),)
        elif statement.startswith("INSERT INTO editorial_control.schema_meta"):
            self.connection.meta = (params[0], params[1])
        elif statement.startswith("UPDATE editorial_control.schema_meta"):
            self.connection.meta = (params[0], params[1])
            self.rowcount = 1

    def fetchone(self):
        return self.result


class SchemaMetaConnection:
    def __init__(self, meta=None, existing_tables=False):
        self.meta = meta
        self.existing_tables = existing_tables
        self.statements = []

    def transaction(self):
        return nullcontext()

    def cursor(self):
        return SchemaMetaCursor(self)


def test_schema_initializer_is_idempotent_and_refuses_implicit_upgrade():
    connection = SchemaMetaConnection()
    initialize(connection)
    expected_digest = hashlib.sha256((SCHEMA_META_DDL + "\n" + DDL).encode("utf-8")).hexdigest()
    assert connection.meta == (SCHEMA_VERSION, expected_digest)
    inserts = sum(statement.startswith("INSERT INTO editorial_control.schema_meta")
                  for statement in connection.statements)
    initialize(connection)
    assert sum(statement.startswith("INSERT INTO editorial_control.schema_meta")
               for statement in connection.statements) == inserts == 1
    assert sum(statement == DDL for statement in connection.statements) == 2

    incompatible = SchemaMetaConnection((SCHEMA_VERSION, "old-digest"))
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_REQUIRED"):
        initialize(incompatible)
    assert DDL not in incompatible.statements

    unversioned = SchemaMetaConnection(existing_tables=True)
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_REQUIRED"):
        initialize(unversioned)
    assert DDL not in unversioned.statements


def test_registry_v1_to_v2_migration_requires_pinned_source_and_updates_digest():
    connection = SchemaMetaConnection((1, SCHEMA_V1_DDL_SHA256), existing_tables=True)
    migrate_v1_to_v2(connection)
    expected_digest = hashlib.sha256((SCHEMA_META_DDL + "\n" + DDL).encode("utf-8")).hexdigest()
    assert connection.meta == (SCHEMA_VERSION, expected_digest)
    assert DDL in connection.statements

    incompatible = SchemaMetaConnection((1, "f" * 64), existing_tables=True)
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_SOURCE_MISMATCH"):
        migrate_v1_to_v2(incompatible)
    assert DDL not in incompatible.statements


@pytest.fixture
def pg_connection():
    dsn = os.environ.get("EDITORIAL_CONTROL_TEST_DSN")
    if not dsn:
        pytest.skip("EDITORIAL_CONTROL_TEST_DSN is not configured")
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
    revised["topics"]["include"] = ["космос"]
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


def test_pg_poll_activation_is_revision_bound_idempotent_and_append_only(pg_connection):
    import psycopg

    config = example()
    config["sources"] = [{
        "source_id": "source-one", "kind": "rss", "url": "https://example.org/feed.xml",
        "enabled": False,
        "collector": {"max_items_per_run": 20, "language_hint": "auto", "full_text": True},
        "rights": {"status": "verified", "basis": "synthetic test rights",
                   "evidence_hashes": ["a" * 64], "allowed_uses": ["summary"]},
    }]
    created = apply_profile_command(pg_connection, command_id=str(uuid.uuid4()), actor="test-owner",
                                    config=config, expected_revision=None)
    revision = created["revision"]
    command_id = str(uuid.uuid4())
    activated = set_source_polling_activation(
        pg_connection, command_id=command_id, actor="test-owner", instance_id=config["instance_id"],
        expected_profile_revision=revision, expected_activation_revision=0,
        state="polling", source_ids=["source-one"],
    )
    assert activated["result"] == "updated" and activated["activation_revision"] == 1
    assert activated["capabilities"] == ["fetch_sources"]
    assert get_source_polling_activation(pg_connection, config["instance_id"])["state"] == "polling"
    assert set_source_polling_activation(
        pg_connection, command_id=command_id, actor="test-owner", instance_id=config["instance_id"],
        expected_profile_revision=revision, expected_activation_revision=0,
        state="polling", source_ids=["source-one"],
    )["result"] == "idempotent"

    revised = json.loads(json.dumps(config, ensure_ascii=False))
    revised["topics"]["include"] = ["новая тема"]
    with pytest.raises(RegistryError, match="PROFILE_POLLING_ACTIVE"):
        apply_profile_command(pg_connection, command_id=str(uuid.uuid4()), actor="test-owner",
                              config=revised, expected_revision=revision)
    with pytest.raises(RegistryError, match="ACTIVATION_REVISION_CONFLICT"):
        set_source_polling_activation(
            pg_connection, command_id=str(uuid.uuid4()), actor="test-owner",
            instance_id=config["instance_id"], expected_profile_revision=revision,
            expected_activation_revision=0, state="paused", source_ids=[],
        )

    paused = set_source_polling_activation(
        pg_connection, command_id=str(uuid.uuid4()), actor="test-owner", instance_id=config["instance_id"],
        expected_profile_revision=revision, expected_activation_revision=1,
        state="paused", source_ids=[],
    )
    assert paused["activation_revision"] == 2 and paused["capabilities"] == []
    updated = apply_profile_command(pg_connection, command_id=str(uuid.uuid4()), actor="test-owner",
                                    config=revised, expected_revision=revision)
    assert updated["result"] == "updated"
    with pg_connection.transaction():
        with pytest.raises(psycopg.errors.RaiseException):
            with pg_connection.transaction():
                with pg_connection.cursor() as cursor:
                    cursor.execute("DELETE FROM editorial_control.profile_activation_events")
