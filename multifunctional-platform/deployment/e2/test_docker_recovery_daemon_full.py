"""PostgreSQL-backed recovery loop using real synthetic Docker containers via proxy."""

import io
import json
import os
import threading
import time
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
    a17_oom = os.environ.get("E2_A17_OOM_MODE") == "1"
    if a17_oom:
        _trigger_bound_oom(worker_id, initial_bindings, monkeypatch)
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
        if a17_oom:
            calls_before_repeat = len(calls)
            result = docker_recovery.run_once(
                value.core, bindings=docker_recovery.capture_bindings(worker_id, gateway_id),
                receipt_dir=receipt_dir, clock=lambda: value.stamp[0],
            )
            assert result["status"] == "idle"
            assert len(calls) == calls_before_repeat == 1
            assert database_snapshot(value.core)[Dispatch.__tablename__] == before
    finally:
        adapter.close()


def _trigger_bound_oom(worker_id, bindings, monkeypatch):
    """Consume the bind trigger after pinning both generations, before run_once."""
    trigger = Path(os.environ["E2_A17_OOM_TRIGGER"])
    consumed = trigger.with_name("consumed")
    child_exit = trigger.with_name("child-exit")
    ack = trigger.with_name("ack")
    memory = int(os.environ["E2_A17_OOM_MEMORY_BYTES"])
    assert memory == 64 * 1024 * 1024
    for _role, binding in bindings.items():
        spec = docker_supervisor.inspect(binding["id"])
        assert spec["HostConfig"]["Memory"] == memory
        assert spec["HostConfig"]["MemorySwap"] == memory
        assert spec["HostConfig"]["RestartPolicy"]["Name"] == "no"

    binding = bindings["worker"]
    group = Path(binding["group"])
    # Keep kernel cgroup files pinned open across the OOM event. Some systemd
    # drivers remove the directory as soon as the container exits. PID 1 waits
    # for the test to acknowledge the child OOM before it exits itself.
    with (group / "memory.events").open(encoding="ascii") as memory_stream, \
            (group / "cgroup.events").open(encoding="ascii") as cgroup_stream:
        trigger.touch(exist_ok=False)
        deadline = time.monotonic() + 15
        while not consumed.exists():
            assert time.monotonic() < deadline, "one-shot cgroup trigger was not consumed"
            time.sleep(0.05)

        while not child_exit.exists():
            assert time.monotonic() < deadline, "OOM child did not report its exit"
            time.sleep(0.05)
        assert child_exit.read_text(encoding="ascii") == "-9"

        while True:
            memory_stream.seek(0)
            memory_events = dict(row.split() for row in memory_stream.read().splitlines())
            spec = docker_supervisor.inspect(worker_id)
            if int(memory_events.get("oom_kill", "0")) >= 1:
                break
            assert time.monotonic() < deadline, "cgroup did not record the child OOM kill"
            time.sleep(0.05)
        cgroup_stream.seek(0)
        cgroup_events = dict(row.split() for row in cgroup_stream.read().splitlines())
        assert cgroup_events.get("populated") == "1"  # PID 1 holds the cgroup alive.
        assert int(memory_events.get("oom", "0")) >= 1
        docker_oom_killed_during_child = spec["State"]["OOMKilled"]
        assert spec["State"]["Running"] is True

        ack.touch(exist_ok=False)
        deadline = time.monotonic() + 10
        while True:
            spec = docker_supervisor.inspect(worker_id)
            if spec["State"]["Status"] == "exited":
                break
            assert time.monotonic() < deadline, "PID 1 did not exit after the one-shot ack"
            time.sleep(0.05)
        assert spec["State"]["ExitCode"] == 137
        docker_supervisor.check_drained(spec, group)
        assert type(docker_oom_killed_during_child) is bool
        assert type(spec["State"]["OOMKilled"]) is bool
        print(json.dumps({
            "a17_child_exit_code": -9,
            "a17_cgroup_oom_kill": int(memory_events["oom_kill"]),
            "a17_cgroup_empty": True,
            "a17_container_exit_code": 137,
            "a17_docker_oom_killed_during_child": docker_oom_killed_during_child,
            "a17_docker_oom_killed": spec["State"]["OOMKilled"],
        }, sort_keys=True))

    # The ordinary daemon obtains bindings itself. Keep this isolated test's
    # exact pre-OOM generation snapshot for the real run_once call below.
    monkeypatch.setattr(docker_recovery_daemon, "_bindings", lambda *_args: bindings)
