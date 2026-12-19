from __future__ import annotations

import json
from urllib.parse import urlencode

import pytest

from checkpoint_capture_supervisor import PinnedCaptureSupervisor


class Backend:
    DOCKER_HOST = "unix:///var/run/docker.sock"

    def __init__(self):
        self.calls = []

    def docker(self, *args):
        self.calls.append(("docker", args))
        return "ok"

    def _engine(self, method, path):
        self.calls.append(("engine", method, path))
        return 200, "[]"

    def cgroup(self, spec):
        self.calls.append(("cgroup", spec["Id"]))
        return "/sys/fs/cgroup/fixture"

    def check_drained(self, spec, group):
        self.calls.append(("drained", spec["Id"], group))


def _projects():
    return [{"project": "news", "expected_services": ["api", "postiz"], "writers": [
        {"service": "api", "container_id": "a" * 64, "image_id": "sha256:" + "b" * 64,
         "network_mode": "news_internal"},
        {"service": "postiz", "container_id": "c" * 64, "image_id": "sha256:" + "d" * 64,
         "network_mode": "news_internal"},
    ]}]


def test_backend_is_reused_but_mutation_scope_is_exactly_approved_ids():
    backend = Backend()
    supervisor = PinnedCaptureSupervisor(approved_projects=_projects(), backend=backend)
    ident = "a" * 64
    assert supervisor.docker("inspect", ident) == "ok"
    assert supervisor.docker("stop", "--time", "10", ident) == "ok"
    assert supervisor.docker("start", ident) == "ok"
    assert len(backend.calls) == 3
    for operation in (
        ("kill", "--signal", "KILL", ident), ("wait", ident),
        ("inspect", "0" * 64), ("stop", "--time", "10", "0" * 64),
        ("stop", "--time", "5", ident),
    ):
        with pytest.raises(ValueError, match="CHECKPOINT_SUPERVISOR_DOCKER_OPERATION_FORBIDDEN"):
            supervisor.docker(*operation)
    assert len(backend.calls) == 3


def test_engine_allows_only_get_of_exact_compose_roster_filter():
    backend = Backend()
    supervisor = PinnedCaptureSupervisor(approved_projects=_projects(), backend=backend)
    query = urlencode({"all": "1", "filters": json.dumps({"label": ["com.docker.compose.project=news"]})})
    path = "/containers/json?" + query
    assert supervisor._engine("GET", path) == (200, "[]")
    with pytest.raises(ValueError, match="CHECKPOINT_SUPERVISOR_ENGINE_OPERATION_FORBIDDEN"):
        supervisor._engine("POST", path)
    with pytest.raises(ValueError, match="CHECKPOINT_SUPERVISOR_ENGINE_PROJECT_FORBIDDEN"):
        other = urlencode({"all": "1", "filters": json.dumps({"label": ["com.docker.compose.project=other"]})})
        supervisor._engine("GET", "/containers/json?" + other)
    assert len(backend.calls) == 1


def test_plan_roster_must_match_independent_approved_roster():
    supervisor = PinnedCaptureSupervisor(approved_projects=_projects(), backend=Backend())
    changed = _projects()
    changed[0]["writers"][1]["image_id"] = "sha256:" + "e" * 64
    with pytest.raises(ValueError, match="CHECKPOINT_SUPERVISOR_PLAN_ROSTER_MISMATCH"):
        supervisor.assert_projects(changed)


def test_backend_must_use_local_docker_socket_and_all_cgroup_helpers():
    backend = Backend()
    backend.DOCKER_HOST = "tcp://127.0.0.1:2375"
    with pytest.raises(ValueError, match="CHECKPOINT_SUPERVISOR_BACKEND_INVALID"):
        PinnedCaptureSupervisor(approved_projects=_projects(), backend=backend)
