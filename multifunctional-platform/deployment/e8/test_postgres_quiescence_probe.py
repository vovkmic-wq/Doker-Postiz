from __future__ import annotations

import json
import subprocess

import pytest

from postgres_quiescence_probe import (
    DockerPostgreSQLTargetPin,
    build_docker_exec_psql_quiescence_probe,
)


def _pin(index):
    return DockerPostgreSQLTargetPin(
        container_alias=f"postgres-{index}", container_id=f"{index:064x}",
        role=f"observer_{index}", database="postgres",
        system_identifier=str(7715743077061898278 + index),
    )


def _row(pin, *, sessions=0, prepared=0, role=None, stats_visible=True,
         readonly="on", system_identifier=None):
    return {
        "role": role or pin.role,
        "database": pin.database,
        "backend_pid": 1000,
        "system_identifier": system_identifier or pin.system_identifier,
        "stats_visible": stats_visible,
        "transaction_read_only": readonly,
        "client_session_count": sessions,
        "prepared_transaction_count": prepared,
    }


class DockerPsqlRunner:
    def __init__(self, pins, rows=None, inspect_overrides=None, returncode=0):
        self.pins = {pin.container_alias: pin for pin in pins}
        self.rows = rows or {pin.container_id: _row(pin) for pin in pins}
        self.inspect_overrides = inspect_overrides or {}
        self.returncode = returncode
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert kwargs["stderr"] == subprocess.DEVNULL
        assert kwargs["check"] is False
        assert not any(kwargs["env"].get(name) for name in (
            "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH",
        ))
        assert argv[0:2] == ["docker", "--host=unix:///var/run/docker.sock"]
        if argv[:3] == ["docker", "--host=unix:///var/run/docker.sock", "inspect"]:
            alias = argv[-1]
            pin = self.pins[alias]
            value = self.inspect_overrides.get(alias, pin.container_id)
            return subprocess.CompletedProcess(argv, 0, stdout=value + "\n", stderr="")
        assert argv[:3] == ["docker", "--host=unix:///var/run/docker.sock", "exec"]
        pin = next(item for item in self.pins.values() if item.container_id == argv[3])
        assert argv[4:7] == ["psql", "--host=/var/run/postgresql", "--no-password"]
        assert "--no-psqlrc" in argv
        assert f"--username={pin.role}" in argv
        assert f"--dbname={pin.database}" in argv
        sql = next(value.removeprefix("--command=") for value in argv if value.startswith("--command="))
        assert sql.startswith("BEGIN READ ONLY;") and sql.rstrip().endswith("COMMIT;")
        assert "pg_catalog.pg_stat_activity" in sql and "pg_catalog.pg_prepared_xacts" in sql
        return subprocess.CompletedProcess(
            argv, self.returncode, stdout=json.dumps(self.rows[pin.container_id]) + "\n", stderr="",
        )


def test_docker_exec_psql_callback_checks_each_exact_cluster_read_only():
    pins = (_pin(1), _pin(2), _pin(3))
    runner = DockerPsqlRunner(pins)
    probe = build_docker_exec_psql_quiescence_probe(targets=pins, run=runner, environment={})

    assert probe() is True
    assert probe.last_summary == {
        "status": "quiescent", "target_count": 3, "client_session_count": 0,
        "prepared_transaction_count": 0, "reason_code": "QUIESCENT",
    }
    assert len(probe.observations) == 1
    assert len(runner.calls) == 9  # identity read-back before and after each psql call
    psql_calls = [argv for argv, _ in runner.calls if argv[2] == "exec"]
    assert [argv[3] for argv in psql_calls] == [pin.container_id for pin in pins]
    assert all("--command=" in " ".join(argv) for argv in psql_calls)


@pytest.mark.parametrize(
    ("sessions", "prepared", "reason"),
    [(1, 0, "CLIENT_SESSIONS_PRESENT"), (0, 1, "PREPARED_TRANSACTIONS_PRESENT"),
     (2, 1, "CLIENT_SESSIONS_PRESENT")],
)
def test_foreign_sessions_or_prepared_transactions_block(sessions, prepared, reason):
    pin = _pin(4)
    runner = DockerPsqlRunner((pin,), rows={pin.container_id: _row(pin, sessions=sessions, prepared=prepared)})
    probe = build_docker_exec_psql_quiescence_probe(targets=(pin,), run=runner, environment={})

    assert probe() is False
    assert probe.last_summary["reason_code"] == reason
    assert probe.last_summary["client_session_count"] == sessions
    assert probe.last_summary["prepared_transaction_count"] == prepared


@pytest.mark.parametrize("mutation", ["role", "stats", "readonly", "system_identifier"])
def test_wrong_role_visibility_or_database_identity_fails_closed(mutation):
    pin = _pin(5)
    changes = {
        "role": {"role": "wrong_role"},
        "stats": {"stats_visible": False},
        "readonly": {"readonly": "off"},
        "system_identifier": {"system_identifier": "999999999999"},
    }[mutation]
    row = _row(pin, **changes)
    probe = build_docker_exec_psql_quiescence_probe(
        targets=(pin,), run=DockerPsqlRunner((pin,), rows={pin.container_id: row}), environment={},
    )

    assert probe() is False
    assert probe.last_summary["reason_code"] == "DATABASE_PROBE_IDENTITY_INVALID"


def test_container_replacement_before_query_blocks_without_psql():
    pin = _pin(6)
    runner = DockerPsqlRunner((pin,), inspect_overrides={pin.container_alias: "f" * 64})
    probe = build_docker_exec_psql_quiescence_probe(targets=(pin,), run=runner, environment={})

    assert probe() is False
    assert probe.last_summary["reason_code"] == "DATABASE_CONTAINER_ID_MISMATCH"
    assert len(runner.calls) == 1


def test_psql_error_is_redacted_and_fail_closed():
    pin = _pin(7)
    runner = DockerPsqlRunner((pin,), returncode=1)
    probe = build_docker_exec_psql_quiescence_probe(targets=(pin,), run=runner, environment={})

    assert probe() is False
    assert probe.last_summary["reason_code"] == "DATABASE_PROBE_UNAVAILABLE"
    assert "secret" not in repr(probe.last_summary)


@pytest.mark.parametrize("bad", ["bad alias", "-role", "db;drop", "not-a-container"])
def test_invalid_external_pin_rejected_before_runner(bad):
    good = _pin(8)
    if bad == "bad alias":
        pin = DockerPostgreSQLTargetPin(bad, good.container_id, good.role, good.database, good.system_identifier)
    elif bad == "-role":
        pin = DockerPostgreSQLTargetPin(good.container_alias, good.container_id, bad, good.database, good.system_identifier)
    elif bad == "db;drop":
        pin = DockerPostgreSQLTargetPin(good.container_alias, good.container_id, good.role, bad, good.system_identifier)
    else:
        pin = DockerPostgreSQLTargetPin(good.container_alias, bad, good.role, good.database, good.system_identifier)
    runner = DockerPsqlRunner((good,))

    with pytest.raises(ValueError, match="POSTGRES_QUIESCENCE_TARGETS_INVALID"):
        build_docker_exec_psql_quiescence_probe(targets=(pin,), run=runner, environment={})
    assert runner.calls == []


@pytest.mark.parametrize("name", ["DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"])
def test_rejects_docker_locator_environment_override(name):
    pin = _pin(9)
    runner = DockerPsqlRunner((pin,))

    with pytest.raises(ValueError, match="DOCKER_LOCATOR_OVERRIDE_FORBIDDEN"):
        build_docker_exec_psql_quiescence_probe(
            targets=(pin,), run=runner, environment={name: "remote-locator"},
        )
    assert runner.calls == []
