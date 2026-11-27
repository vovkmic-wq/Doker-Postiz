"""PostgreSQL-backed recovery loop using real synthetic Docker containers via proxy."""

import io
import json
import os
import threading
from functools import partial
from pathlib import Path

import docker_recovery
import docker_recovery_daemon
import docker_supervisor
from max_postiz_agent import oom_recovery
from max_postiz_agent.hub_models import Dispatch
from test_docker_quarantine import postgres_reserve, reserve_controller  # noqa: F401,F811
from test_oom_quarantine import database_snapshot, unknown_pair


pytest_plugins = ["test_automatic_policy"]


def test_persistent_loop_applies_stock_postgres_recovery_via_docker_proxy(
        postgres_reserve, monkeypatch):  # noqa: F811 - fixture imported for pytest registration
    value = postgres_reserve
    adapter, calls, _primary, _companion = unknown_pair(value, monkeypatch)
    # The stock fixture advances dispatch and quarantine to its synthetic due date.
    # Use that same clock for receipt timestamps; Docker stop/health evidence stays live.
    monkeypatch.setattr(docker_recovery, "run_once",
                        partial(docker_recovery.run_once, clock=lambda: value.stamp[0]))
    worker_id = os.environ["E2_RECOVERY_WORKER_ID"]
    gateway_id = os.environ["E2_RECOVERY_GATEWAY_ID"]
    receipt_dir = Path(os.environ["E2_RECOVERY_RECEIPT_ROOT"]) / "docker-recovery"
    receipt_dir.mkdir()
    before = database_snapshot(value.core)[Dispatch.__tablename__]
    initial_bindings = docker_recovery.capture_bindings(worker_id, gateway_id)
    started_at = {role: binding["started_at"] for role, binding in initial_bindings.items()}
    stop = threading.Event()
    output = io.StringIO()
    def finish_after_one_pass(_interval):
        stop.set()

    try:
        passes = docker_recovery_daemon.run_loop(
            value.core, worker_id=worker_id, gateway_id=gateway_id,
            receipt_dir=receipt_dir, stop_event=stop, interval=1, max_backoff=1,
            sleeper=finish_after_one_pass, stream=output,
        )

        marker, paused = oom_recovery._marker(value.core)
        assert passes == 1, output.getvalue()
        assert not paused and marker["phase"] == "completed"
        assert database_snapshot(value.core)[Dispatch.__tablename__] == before
        assert len(calls) == 1  # The only transport was a synthetic timeout.
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        assert events[0]["status"] == "recovered"
        assert events[0]["external_outcome"] == "unknown"
        assert events[-1]["event"] == "recovery_supervisor_stopped"
        bindings = docker_recovery.capture_bindings(worker_id, gateway_id)
        for role in ("gateway", "worker"):
            spec = docker_supervisor.inspect(bindings[role]["id"])
            assert spec["State"]["Running"] is True
            assert spec["State"]["Health"]["Status"] == "healthy"
            assert spec["State"]["StartedAt"] != started_at[role]
        proof = json.loads(next(receipt_dir.glob("*.docker.json")).read_text())
        assert proof["backend"] == "docker-pair-v1"
        assert proof["external_outcome"] == "unknown"
        assert proof["publication_performed"] is False
    finally:
        adapter.close()
