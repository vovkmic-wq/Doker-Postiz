"""Synthetic fail-closed checks for the host-side Recept network guard."""

import json
import subprocess

import pytest

import ensure_recipe_recept_network as guard


INSTANCE = "recipe-test-a"
NAME = "recipe-recipe-test-a-recept"


def network(*, internal=True, instance=INSTANCE, containers=None, driver="bridge"):
    return {
        "Name": NAME,
        "Driver": driver,
        "Internal": internal,
        "Labels": {
            guard.NETWORK_LABEL: instance,
            guard.NETWORK_PURPOSE_LABEL: "recipe-recept",
        },
        "Containers": containers or {},
    }


def test_ensure_creates_only_internal_instance_labeled_bridge(monkeypatch):
    created = []
    current = None

    def run(command, **_):
        nonlocal current
        args = command[1:]
        if args[:2] == ["network", "ls"]:
            return subprocess.CompletedProcess(command, 0, f"{NAME}\n" if current else "", "")
        if args[:2] == ["network", "create"]:
            created.append(args)
            current = network()
            return subprocess.CompletedProcess(command, 0, "network-id", "")
        if args[:2] == ["network", "inspect"]:
            return subprocess.CompletedProcess(command, 0, json.dumps(current), "")
        raise AssertionError(command)

    monkeypatch.setattr(guard.subprocess, "run", run)
    assert guard.ensure_network(INSTANCE)["Internal"] is True
    assert created == [[
        "network", "create", "--driver", "bridge", "--internal",
        "--label", f"{guard.NETWORK_LABEL}={INSTANCE}",
        "--label", f"{guard.NETWORK_PURPOSE_LABEL}=recipe-recept", NAME,
    ]]


@pytest.mark.parametrize("bad", [network(internal=False), network(instance="other"), network(driver="overlay")])
def test_existing_network_with_wrong_isolation_or_instance_fails_without_replacement(monkeypatch, bad):
    calls = []

    def run(command, **_):
        calls.append(command[1:])
        args = command[1:]
        if args[:2] == ["network", "ls"]:
            return subprocess.CompletedProcess(command, 0, f"{NAME}\n", "")
        if args[:2] == ["network", "inspect"]:
            return subprocess.CompletedProcess(command, 0, json.dumps(bad), "")
        raise AssertionError(command)

    monkeypatch.setattr(guard.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="RECIPE_RECEPT_NETWORK_SCOPE_INVALID"):
        guard.ensure_network(INSTANCE)
    assert not any(call[:2] == ["network", "create"] for call in calls)


def _api_container(service, alias):
    return {
        "Config": {"Labels": {
            "com.docker.compose.service": service,
            guard.NETWORK_LABEL: INSTANCE,
        }},
        "NetworkSettings": {"Networks": {NAME: {"Aliases": [alias]}}},
        "State": {"Status": "running", "Health": {"Status": "healthy"}},
    }


def test_api_preflight_requires_matching_instance_network_unique_service_aliases_and_health(monkeypatch):
    monkeypatch.setenv("RECEPT_NETWORK", NAME)
    network_info = network(containers={name: {"Name": name} for name in guard.API_SERVICES})
    containers = {name: _api_container(name, name) for name in guard.API_SERVICES}

    def run(command, **_):
        args = command[1:]
        if args[:2] == ["inspect", "--format"]:
            return subprocess.CompletedProcess(command, 0, json.dumps(containers[args[-1]]), "")
        raise AssertionError(command)

    monkeypatch.setattr(guard.subprocess, "run", run)
    guard.verify_api_peers(INSTANCE, network_info)

    containers["job-api"]["State"]["Health"]["Status"] = "starting"
    with pytest.raises(RuntimeError, match="RECIPE_RECEPT_API_NOT_HEALTHY"):
        guard.verify_api_peers(INSTANCE, network_info)


def test_api_preflight_rejects_wrong_network_env_and_duplicate_alias(monkeypatch):
    monkeypatch.setenv("RECEPT_NETWORK", "shared-recept")
    with pytest.raises(RuntimeError, match="RECEPT_NETWORK_INSTANCE_MISMATCH"):
        guard.verify_api_peers(INSTANCE, network())

    monkeypatch.setenv("RECEPT_NETWORK", NAME)
    network_info = network(containers={"one": {}, "two": {}})
    aliases = {"one": _api_container("state-store", "state-store"),
               "two": _api_container("wrong-state", "state-store")}

    def run(command, **_):
        args = command[1:]
        if args[:2] == ["inspect", "--format"]:
            return subprocess.CompletedProcess(command, 0, json.dumps(aliases[args[-1]]), "")
        raise AssertionError(command)

    monkeypatch.setattr(guard.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="RECIPE_RECEPT_API_ALIAS_INVALID"):
        guard.verify_api_peers(INSTANCE, network_info)


def test_api_preflight_rejects_cross_instance_service_label(monkeypatch):
    monkeypatch.setenv("RECEPT_NETWORK", NAME)
    network_info = network(containers={name: {} for name in guard.API_SERVICES})
    containers = {name: _api_container(name, name) for name in guard.API_SERVICES}
    containers["artifact-store"]["Config"]["Labels"][guard.NETWORK_LABEL] = "another-instance"

    def run(command, **_):
        args = command[1:]
        if args[:2] == ["inspect", "--format"]:
            return subprocess.CompletedProcess(command, 0, json.dumps(containers[args[-1]]), "")
        raise AssertionError(command)

    monkeypatch.setattr(guard.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="RECIPE_RECEPT_API_ALIAS_INVALID"):
        guard.verify_api_peers(INSTANCE, network_info)


def test_instance_id_validation_happens_before_docker_access(monkeypatch):
    monkeypatch.setattr(guard.subprocess, "run", lambda *_args, **_kwargs: pytest.fail("docker called"))
    with pytest.raises(ValueError, match="RECIPE_INSTANCE_ID_INVALID"):
        guard.ensure_network("../shared")
