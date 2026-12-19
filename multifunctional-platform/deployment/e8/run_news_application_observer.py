"""Launch one NEWS application observer after checking its VM-local Docker bindings."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys


_NAME = re.compile(r"[a-z0-9][a-z0-9_.-]{0,62}")
_ID = re.compile(r"[a-f0-9]{64}")
_PREFIX = "NEWS_OBSERVER_"
_COMPOSE = Path(__file__).with_name("compose.news-application-observer.yaml")


def verify_database_network(network: dict, container: dict, *, name: str,
                            network_id: str, container_id: str) -> None:
    """Require the observed internal network and designated running database endpoint."""
    peers = network.get("Containers")
    attachments = container.get("NetworkSettings", {}).get("Networks", {})
    attachment = attachments.get(name, {})
    if (network.get("Name") != name or network.get("Id") != network_id
            or network.get("Internal") is not True or network.get("Driver") != "bridge"
            or not isinstance(peers, dict) or container_id not in peers
            or container.get("Id") != container_id or container.get("State", {}).get("Running") is not True
            or container.get("HostConfig", {}).get("PortBindings")
            or attachment.get("NetworkID") != network_id
            or not attachment.get("EndpointID")
            or attachment["EndpointID"] != peers[container_id].get("EndpointID")):
        raise ValueError("NEWS_OBSERVER_DATABASE_BINDING_INVALID")


def main() -> int:
    env = {key: value for key, value in os.environ.items() if key.startswith(_PREFIX)}
    env.update(PATH="/usr/bin:/bin", HOME="/nonexistent", DOCKER_HOST="unix:///var/run/docker.sock",
               COMPOSE_DISABLE_ENV_FILE="1")
    docker = "/usr/bin/docker"

    def inspect(kind, value):
        response = subprocess.run([docker, kind, "inspect", value], env=env, capture_output=True,
                                  check=True, timeout=10)
        document, = json.loads(response.stdout)
        return document

    try:
        if not sys.platform.startswith("linux"):
            raise ValueError("NEWS_OBSERVER_LINUX_REQUIRED")
        image = env[_PREFIX + "IMAGE"]
        project = env[_PREFIX + "PROJECT"]
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", image) or not _NAME.fullmatch(project):
            raise ValueError("NEWS_OBSERVER_LAUNCH_SCOPE_INVALID")
        if inspect("image", image).get("Id") != image:
            raise ValueError("NEWS_OBSERVER_IMAGE_MISMATCH")
        network_ids, container_ids = set(), set()
        for role in ("CONTROL", "NEWS"):
            name, network_id, container_id = (
                env[f"{_PREFIX}{role}_{field}"] for field in ("NETWORK", "NETWORK_ID", "CONTAINER_ID")
            )
            if not _NAME.fullmatch(name) or not _ID.fullmatch(network_id) or not _ID.fullmatch(container_id):
                raise ValueError("NEWS_OBSERVER_DATABASE_SCOPE_INVALID")
            verify_database_network(inspect("network", name), inspect("container", container_id),
                                    name=name, network_id=network_id, container_id=container_id)
            network_ids.add(network_id)
            container_ids.add(container_id)
        if len(network_ids) != 2 or len(container_ids) != 2:
            raise ValueError("NEWS_OBSERVER_DATABASE_SCOPE_INVALID")
        return subprocess.run(
            [docker, "compose", "--env-file", "/dev/null", "-p", project, "-f", str(_COMPOSE),
             "run", "--rm", "--no-deps", "--pull", "never", "-T", "news-application-observer"],
            env=env, check=False,
        ).returncode
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
        code = str(error) if isinstance(error, ValueError) and str(error).startswith("NEWS_OBSERVER_") else (
            "NEWS_OBSERVER_PREFLIGHT_FAILED"
        )
        print(code, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
