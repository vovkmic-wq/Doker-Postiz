from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path
from contextlib import nullcontext

import pytest

from registry import (DDL, SCHEMA_META_DDL, SCHEMA_VERSION, RegistryError, apply_profile_command, bind_target,
                      canonical_config, get_current_profile, initialize)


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


class SchemaMetaCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None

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
