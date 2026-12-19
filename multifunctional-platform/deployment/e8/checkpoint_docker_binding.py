"""Fail-closed local Docker CLI binding for E8 checkpoint capture callbacks."""

from __future__ import annotations

import os
import subprocess
from typing import Callable


LOCAL_DOCKER_HOST = "unix:///var/run/docker.sock"
_LOCATOR_OVERRIDES = ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH")


class LocalDockerCLI:
    """Injectable Docker CLI runner pinned to the host's local Unix socket."""

    def __init__(self, *, run: Callable | None = None, environment: dict[str, str] | None = None):
        run = subprocess.run if run is None else run
        if not callable(run):
            raise ValueError("CHECKPOINT_DOCKER_RUNNER_INVALID")
        if (environment is not None and not isinstance(environment, dict)
                or environment is not None and any(
                    not isinstance(key, str) or not isinstance(value, str)
                    for key, value in environment.items()
                )):
            raise ValueError("CHECKPOINT_DOCKER_ENVIRONMENT_INVALID")
        process_environment = dict(os.environ if environment is None else environment)
        if any(process_environment.get(name) for name in _LOCATOR_OVERRIDES):
            raise ValueError("DOCKER_LOCATOR_OVERRIDE_FORBIDDEN")
        self._run = run
        self._environment = process_environment

    def __call__(self, argv: list[str], **kwargs):
        docker_option = argv[1] if isinstance(argv, list) and len(argv) > 1 else None
        if (not isinstance(argv, list) or len(argv) < 2 or argv[0] != "docker"
                or not isinstance(docker_option, str)
                or docker_option == "--host" or docker_option.startswith("--host=")
                or docker_option == "-H" or docker_option.startswith("-H")
                or docker_option == "--context" or docker_option.startswith("--context=")):
            raise ValueError("CHECKPOINT_DOCKER_COMMAND_INVALID")
        options = dict(kwargs)
        options["env"] = self._environment
        return self._run(["docker", f"--host={LOCAL_DOCKER_HOST}", *argv[1:]], **options)


def build_local_docker_cli(*, run: Callable | None = None,
                           environment: dict[str, str] | None = None) -> LocalDockerCLI:
    return LocalDockerCLI(run=run, environment=environment)
