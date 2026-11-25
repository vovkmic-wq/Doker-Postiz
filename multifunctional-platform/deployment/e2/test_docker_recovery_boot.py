"""Reject Docker recovery receipts captured on a previous host boot."""

import pytest

import docker_recovery
from max_postiz_agent.config import AgentError


def test_recovery_rejects_stale_boot_before_lifecycle_change(monkeypatch):
    ident = "1" * 64
    binding = {
        "id": ident,
        "image": "sha256:" + "2" * 64,
        "group": f"/sys/fs/cgroup/docker-{ident}.scope",
        "boot_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        "started_at": "captured-generation",
    }
    inspected = {"Image": binding["image"], "State": {"StartedAt": "captured-generation"}}
    monkeypatch.setattr(docker_recovery.docker, "inspect", lambda _ident: inspected)
    monkeypatch.setattr(docker_recovery, "boot_id", lambda: "ffffffff-bbbb-cccc-dddd-eeeeeeeeeeee")

    with pytest.raises(AgentError, match="OOM_DRAIN_TRANSPORT_CHANGED"):
        docker_recovery._bound(binding)
