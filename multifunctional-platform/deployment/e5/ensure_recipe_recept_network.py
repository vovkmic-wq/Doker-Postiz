"""Ensure a private per-instance Recept network and optionally verify its API peers."""

import argparse
import json
import os
import re
import subprocess
import sys


INSTANCE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
NETWORK_LABEL = "io.maxpostiz.instance"
NETWORK_PURPOSE_LABEL = "io.maxpostiz.purpose"
API_SERVICES = {"state-store", "artifact-store", "job-api"}


def _docker(args):
    try:
        result = subprocess.run(
            ["docker", *args], capture_output=True, text=True, check=False, timeout=15
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("DOCKER_NETWORK_COMMAND_FAILED") from exc
    if result.returncode:
        raise RuntimeError("DOCKER_NETWORK_COMMAND_FAILED")
    return result.stdout.strip()


def network_name(instance_id):
    if not isinstance(instance_id, str) or not INSTANCE_ID.fullmatch(instance_id):
        raise ValueError("RECIPE_INSTANCE_ID_INVALID")
    return f"recipe-{instance_id}-recept"


def _inspect_network(name, instance_id):
    raw = _docker(["network", "inspect", "--format", "{{json .}}", name])
    try:
        item = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("DOCKER_NETWORK_INSPECT_INVALID") from exc
    labels = item.get("Labels") or {}
    if (
        item.get("Name") != name
        or item.get("Driver") != "bridge"
        or item.get("Internal") is not True
        or labels.get(NETWORK_LABEL) != instance_id
        or labels.get(NETWORK_PURPOSE_LABEL) != "recipe-recept"
    ):
        raise RuntimeError("RECIPE_RECEPT_NETWORK_SCOPE_INVALID")
    return item


def ensure_network(instance_id):
    name = network_name(instance_id)
    networks = _docker(["network", "ls", "--format", "{{.Name}}"]).splitlines()
    if name not in networks:
        try:
            _docker([
                "network", "create", "--driver", "bridge", "--internal",
                "--label", f"{NETWORK_LABEL}={instance_id}",
                "--label", f"{NETWORK_PURPOSE_LABEL}=recipe-recept", name,
            ])
        except RuntimeError:
            # A concurrent creator is acceptable only if the resulting network
            # independently passes every identity and isolation check.
            if name not in _docker(["network", "ls", "--format", "{{.Name}}"]).splitlines():
                raise
    return _inspect_network(name, instance_id)


def verify_api_peers(instance_id, network):
    expected_network = network_name(instance_id)
    if os.environ.get("RECEPT_NETWORK") != expected_network:
        raise RuntimeError("RECEPT_NETWORK_INSTANCE_MISMATCH")
    containers = network.get("Containers") or {}
    found = {service: [] for service in API_SERVICES}
    for container_id in containers:
        raw = _docker(["inspect", "--format", "{{json .}}", container_id])
        try:
            container = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("DOCKER_CONTAINER_INSPECT_INVALID") from exc
        service = (container.get("Config", {}).get("Labels") or {}).get("com.docker.compose.service")
        labels = container.get("Config", {}).get("Labels") or {}
        attached = container.get("NetworkSettings", {}).get("Networks", {}).get(expected_network, {})
        aliases = set(attached.get("Aliases") or [])
        for api in API_SERVICES:
            if api in aliases:
                if service != api or labels.get(NETWORK_LABEL) != instance_id:
                    raise RuntimeError("RECIPE_RECEPT_API_ALIAS_INVALID")
                found[api].append((service, container))
    for api, matches in found.items():
        if len(matches) != 1 or matches[0][0] != api:
            raise RuntimeError("RECIPE_RECEPT_API_ALIAS_INVALID")
        state = matches[0][1].get("State", {})
        health = state.get("Health", {}).get("Status")
        if state.get("Status") != "running" or health != "healthy":
            raise RuntimeError("RECIPE_RECEPT_API_NOT_HEALTHY")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance_id")
    parser.add_argument("--require-api-peers", action="store_true")
    args = parser.parse_args(argv)
    try:
        network = ensure_network(args.instance_id)
        if args.require_api_peers:
            verify_api_peers(args.instance_id, network)
    except (RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"RECIPE_RECEPT_NETWORK_READY={network['Name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
