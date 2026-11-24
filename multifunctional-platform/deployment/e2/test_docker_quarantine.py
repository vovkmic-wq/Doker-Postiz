"""Reuse the stock uncertain-pair fixture and write an actual Docker receipt."""

import json
import os
from pathlib import Path

import pytest

import docker_quarantine
from max_postiz_agent.config import AgentError
from max_postiz_agent.hub_models import Dispatch
from test_hourly_reserve_controller import postgres_reserve, reserve_controller  # noqa: F401
from test_oom_quarantine import database_snapshot, plan_for, unknown_pair


pytest_plugins = ["test_automatic_policy"]


def test_docker_receipt_uses_stock_quarantine(postgres_reserve, monkeypatch, tmp_path):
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
