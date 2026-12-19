"""Reuse the stock uncertain-pair fixture and write an actual Docker receipt."""

import json
import os
from pathlib import Path
import time

import pytest

import docker_quarantine
import docker_recovery
from max_postiz_agent import oom_recovery
from max_postiz_agent.config import AgentError
from max_postiz_agent.hub_models import Dispatch
from test_hourly_reserve_controller import postgres_reserve, reserve_controller  # noqa: F401,F811
from test_oom_quarantine import database_snapshot, plan_for, unknown_pair


pytest_plugins = ["test_automatic_policy"]


def fixture_relay(bindings):
    directory = Path(os.environ["E2_DOCKER_CONTROL_DIR"])
    roles = {binding["id"]: role for role, binding in bindings.items()}
    index = 0

    def request(action, ident):
        nonlocal index
        index += 1
        path = directory / f"request-{index}.tmp"
        path.write_text(json.dumps({"action": action, "role": roles[ident]}))
        path.replace(directory / f"request-{index}.json")
        reply = directory / f"reply-{index}.json"
        deadline = time.monotonic() + 15
        while not reply.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("fixture relay did not reply")
            time.sleep(0.03)
        result = json.loads(reply.read_text())
        assert "error" not in result, result
        return result

    return request


def test_automatic_docker_recovery_resumes_after_partial_start(
        postgres_reserve, monkeypatch, tmp_path):  # noqa: F811 - fixture imported for pytest registration
    value = postgres_reserve
    adapter, calls, primary, _ = unknown_pair(value, monkeypatch)
    try:
        original = database_snapshot(value.core)[Dispatch.__tablename__]
        directory = tmp_path / "automatic-receipts"
        directory.mkdir()
        bindings = {}
        states = {}
        for role, ident in (("worker", "1" * 64), ("gateway", "2" * 64)):
            bindings[role] = {
                "id": ident, "image": "sha256:" + "3" * 64,
                "group": f"/sys/fs/cgroup/docker-{ident}.scope",
                "boot_id": docker_recovery.boot_id(), "started_at": "old-generation",
            }
            states[ident] = {"Image": bindings[role]["image"], "State": {
                "Status": "exited", "Pid": 0, "Running": False, "Restarting": False,
                "Paused": False, "StartedAt": "old-generation", "FinishedAt": "after-crash",
            }}
        if observed := os.environ.get("E2_DOCKER_STOPPED_FIXTURE"):
            real = json.loads(observed)
            bindings, states = real["bindings"], real["states"]
        worker = bindings["worker"]["id"]
        gateway = bindings["gateway"]["id"]
        started = []
        relay = fixture_relay(bindings) if os.environ.get("E2_DOCKER_CONTROL_DIR") else None

        def start(command, ident):
            assert command == "start"
            marker, paused = oom_recovery._marker(value.core)
            assert not paused and marker["phase"] == "resuming"
            assert oom_recovery._applied(value.core, marker["plan"]) is not None
            started.append(ident)
            if ident == worker and started.count(worker) == 1:
                raise RuntimeError("simulated supervisor interruption")
            if relay is not None:
                relay("start", ident)
                return
            states[ident]["State"].update(
                Running=True, Status="running", StartedAt="new-generation",
                Health={"Status": "healthy"},
            )

        monkeypatch.setattr(docker_quarantine.oom_supervisor, "_require_root", lambda: None)
        monkeypatch.setattr(docker_quarantine.oom_supervisor, "_trusted", lambda *_args, **_kwargs: None)
        monkeypatch.setattr(docker_quarantine.oom_quarantine, "now", lambda: value.stamp[0])
        inspect = (lambda ident: relay("inspect", ident)) if relay else states.__getitem__
        monkeypatch.setattr(docker_quarantine.docker, "inspect", inspect)
        monkeypatch.setattr(docker_quarantine.docker, "docker", start)

        def run():
            return docker_recovery.run_once(value.core, bindings=bindings, receipt_dir=directory,
                                            clock=lambda: value.stamp[0])

        with pytest.raises(RuntimeError, match="simulated supervisor interruption"):
            run()
        assert oom_recovery._marker(value.core)[0]["phase"] == "resuming"
        assert run() == {"status": "recovered", "external_outcome": "unknown", "permanent_no_retry": True}
        assert oom_recovery._marker(value.core)[0]["phase"] == "completed"
        assert started == [gateway, worker, worker]
        assert database_snapshot(value.core)[Dispatch.__tablename__] == original
        assert len(calls) == 1
        assert run() == {"status": "idle"}
    finally:
        adapter.close()


def test_docker_receipt_uses_stock_quarantine(
        postgres_reserve, monkeypatch, tmp_path):  # noqa: F811 - fixture imported for pytest registration
    value = postgres_reserve
    core = value.core
    adapter, calls, primary, companion = unknown_pair(value, monkeypatch)
    try:
        plan = plan_for(value, primary, companion)
        directory = tmp_path / "receipts"
        directory.mkdir()
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        bindings = {}
        states = {}
        for role, ident in (("worker", "1" * 64), ("gateway", "2" * 64)):
            bindings[role] = {"id": ident, "image": "sha256:" + "3" * 64,
                              "group": f"/sys/fs/cgroup/docker-{ident}.scope",
                              "boot_id": boot, "started_at": "2026-11-25T00:00:00Z"}
            states[ident] = {"Image": bindings[role]["image"], "State": {
                "Status": "exited", "Pid": 0, "Running": False, "Restarting": False,
                "Paused": False, "StartedAt": bindings[role]["started_at"],
                "FinishedAt": "2026-11-25T00:01:00Z",
            }}
        if observed := os.environ.get("E2_DOCKER_STOPPED_FIXTURE"):
            data = json.loads(observed)
            bindings, states = data["bindings"], data["states"]
        monkeypatch.setattr(docker_quarantine.oom_supervisor, "_require_root", lambda: None)
        monkeypatch.setattr(docker_quarantine.oom_supervisor, "_trusted", lambda *_args, **_kwargs: None)
        monkeypatch.setattr(docker_quarantine.oom_quarantine, "now", lambda: value.stamp[0])
        monkeypatch.setattr(docker_quarantine.docker, "inspect", states.__getitem__)

        def apply():
            return docker_quarantine.quarantine_stopped_pair(
                core, plan, bindings, directory, clock=lambda: value.stamp[0])

        before = database_snapshot(core)
        result = apply()
        assert result["proof"]["receipt"]["backend"] == "docker-pair-v1"
        assert result["verified_delivery"] is False
        assert before[Dispatch.__tablename__] == database_snapshot(core)[Dispatch.__tablename__]
        assert apply() == result
        states[bindings["worker"]["id"]]["State"]["StartedAt"] = "changed-generation"
        with pytest.raises(AgentError, match="OOM_DRAIN_TRANSPORT_CHANGED"):
            apply()
        assert len(calls) == 1
    finally:
        adapter.close()
