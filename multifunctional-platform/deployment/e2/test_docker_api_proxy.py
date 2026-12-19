"""Identity and endpoint allowlist tests for the Docker socket proxy."""

import pytest

import docker_api_proxy as proxy
from docker_api_proxy import Policy, _validate_identity


WORKER = "a" * 64
GATEWAY = "b" * 64


@pytest.fixture
def policy():
    return Policy(allowed_ids=[WORKER, GATEWAY], project="fixture",
                  network_mode="none", restart_policy="no")


@pytest.mark.parametrize(("method", "target", "expected"), [
    ("GET", "/health", ("health", None, None)),
    ("GET", f"/containers/{WORKER}/json", ("inspect", WORKER, None)),
    ("POST", f"/containers/{GATEWAY}/stop?t=3", ("stop", GATEWAY, 3)),
    ("POST", f"/containers/{WORKER}/start", ("start", WORKER, None)),
    ("POST", f"/containers/{GATEWAY}/kill?signal=KILL", ("kill", GATEWAY, None)),
    ("POST", f"/containers/{WORKER}/wait?condition=not-running", ("wait", WORKER, None)),
])
def test_policy_accepts_only_expected_lifecycle_routes(policy, method, target, expected):
    assert policy.authorize(method, target) == expected


@pytest.mark.parametrize(("method", "target"), [
    ("GET", "/containers/json"),
    ("POST", f"/containers/{WORKER}/exec"),
    ("POST", f"/containers/{WORKER}/stop?t=4"),
    ("POST", f"/containers/{WORKER}/kill?signal=TERM"),
    ("POST", f"/containers/{WORKER}/start?detach=1"),
    ("GET", f"/containers/{'c' * 64}/json"),
])
def test_policy_rejects_unlisted_docker_operations(policy, method, target):
    with pytest.raises(PermissionError):
        policy.authorize(method, target)


def test_identity_rejects_changed_project_network_or_restart_policy(policy):
    spec = {
        "Id": WORKER,
        "Config": {"Labels": {"com.docker.compose.project": "fixture"}},
        "HostConfig": {"NetworkMode": "none", "RestartPolicy": {"Name": "no"}},
    }
    assert _validate_identity(spec, policy) is spec
    spec["HostConfig"]["NetworkMode"] = "bridge"
    with pytest.raises(PermissionError):
        _validate_identity(spec, policy)


def test_production_network_must_be_internal_and_attached(monkeypatch):
    policy = Policy(allowed_ids=[WORKER, GATEWAY], project="fixture",
                    network_mode="fixture_private", restart_policy="always",
                    network_name="fixture_private")
    spec = {
        "Id": WORKER,
        "Config": {"Labels": {"com.docker.compose.project": "fixture"}},
        "HostConfig": {"NetworkMode": "fixture_private", "RestartPolicy": {"Name": "always"}},
        "NetworkSettings": {"Networks": {"fixture_private": {}}},
    }
    assert _validate_identity(spec, policy) is spec
    monkeypatch.setattr(proxy, "_host_request", lambda *_args: (200, {}, b'{"Internal":true}'))
    proxy._require_internal_network(policy)
    monkeypatch.setattr(proxy, "_host_request", lambda *_args: (200, {}, b'{"Internal":false}'))
    with pytest.raises(PermissionError, match="not internal"):
        proxy._require_internal_network(policy)
