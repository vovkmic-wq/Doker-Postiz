"""Disposable PostgreSQL acceptance check for the paused profile registry."""

from __future__ import annotations

import json
import os
from pathlib import Path
import uuid

import psycopg

from registry import (SCHEMA_VERSION, RegistryError, apply_profile_command, bind_target, get_current_profile,
                      initialize, validate_disposable_test_database)


def main() -> None:
    dsn = os.environ["EDITORIAL_CONTROL_TEST_DSN"]
    validate_disposable_test_database(
        dsn, disposable_marker=os.environ.get("EDITORIAL_CONTROL_TEST_DISPOSABLE", ""),
    )
    config = json.loads((Path(__file__).parent / "examples" / "news.json").read_text(encoding="utf-8"))
    with psycopg.connect(dsn) as connection:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute("DROP SCHEMA IF EXISTS editorial_control CASCADE")
        initialize(connection)
        initialize(connection)
        with connection.cursor() as cursor:
            cursor.execute("SELECT version FROM editorial_control.schema_meta WHERE singleton=true")
            assert cursor.fetchone() == (SCHEMA_VERSION,)
        command = str(uuid.uuid4())
        created = apply_profile_command(connection, command_id=command, actor="e3-synthetic-test",
                                        config=config, expected_revision=None)
        assert created["result"] == "created"
        assert apply_profile_command(connection, command_id=command, actor="e3-synthetic-test",
                                     config=config, expected_revision=None)["result"] == "idempotent"
        try:
            apply_profile_command(connection, command_id=command, actor="different-actor",
                                  config=config, expected_revision=None)
        except RegistryError as error:
            assert error.code == "COMMAND_ID_REUSED"
        else:
            raise AssertionError("command ID reuse with a different actor was accepted")

        revised = json.loads(json.dumps(config, ensure_ascii=False))
        revised["topics"]["include"] = ["космос"]
        updated = apply_profile_command(connection, command_id=str(uuid.uuid4()), actor="e3-synthetic-test",
                                        config=revised, expected_revision=created["revision"])
        assert updated["result"] == "updated" and updated["revision"] != created["revision"]
        assert get_current_profile(connection, config["instance_id"]) == {
            "config": revised, "revision": updated["revision"]}
        try:
            apply_profile_command(connection, command_id=str(uuid.uuid4()), actor="e3-synthetic-test",
                                  config=config, expected_revision=created["revision"])
        except RegistryError as error:
            assert error.code == "REVISION_CONFLICT"
        else:
            raise AssertionError("stale revision was accepted")
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM editorial_control.profile_revisions")
            assert cursor.fetchone()[0] == 2
            cursor.execute("SELECT count(*) FROM editorial_control.commands")
            assert cursor.fetchone()[0] == 2
            cursor.execute("SELECT config->>'state' FROM editorial_control.profile_revisions "
                           "WHERE instance_id=%s ORDER BY created_at DESC LIMIT 1",
                           (config["instance_id"],))
            assert cursor.fetchone()[0] == "paused"
        binding_command = str(uuid.uuid4())
        assert bind_target(connection, command_id=binding_command, actor="e3-synthetic-test",
                           platform="max", target_id="synthetic-channel",
                           instance_id=config["instance_id"])["result"] == "bound"
        assert bind_target(connection, command_id=binding_command, actor="e3-synthetic-test",
                           platform="max", target_id="synthetic-channel",
                           instance_id=config["instance_id"])["result"] == "idempotent"
        finance = json.loads((Path(__file__).parent / "examples" / "finance.json").read_text(encoding="utf-8"))
        apply_profile_command(connection, command_id=str(uuid.uuid4()), actor="e3-synthetic-test",
                              config=finance, expected_revision=None)
        try:
            bind_target(connection, command_id=str(uuid.uuid4()), actor="e3-synthetic-test",
                        platform="max", target_id="synthetic-channel", instance_id=finance["instance_id"])
        except RegistryError as error:
            assert error.code == "TARGET_ALREADY_OWNED"
        else:
            raise AssertionError("target was bound to two instances")
        with connection.cursor() as cursor:
            cursor.execute("SELECT instance_id FROM editorial_control.target_bindings "
                           "WHERE platform='max' AND target_id='synthetic-channel'")
            assert cursor.fetchone()[0] == config["instance_id"]
            cursor.execute("DROP SCHEMA editorial_control CASCADE")
    print("E3_REGISTRY_POSTGRES_OK: CAS, idempotency, history, paused state, unique target owner")


if __name__ == "__main__":
    main()
