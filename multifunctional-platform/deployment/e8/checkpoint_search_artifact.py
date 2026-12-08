"""Bind a native Temporal search snapshot to a coordinator archive callback."""

import json
from pathlib import Path
import re
import subprocess

from checkpoint_docker_binding import build_local_docker_cli
from check_e3_search_restore import REPO, api, capture_visibility_in_repository


def search_capture_callback(
    *, container_id: str, repository: str, snapshot: str,
    repository_source: Path, archive_repository, run=None,
    environment: dict[str, str] | None = None,
):
    """Snapshot exactly the reviewed repository and archive its mounted files."""
    if (re.fullmatch(r"[a-f0-9]{64}", container_id) is None
            or any(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", name) is None
                   for name in (repository, snapshot))
            or not repository_source.is_absolute() or not callable(archive_repository)):
        raise ValueError("STORAGE_CAPTURE_SEARCH_PLAN_INVALID")
    docker_cli = build_local_docker_cli(run=subprocess.run if run is None else run, environment=environment)

    def check_mount():
        result = docker_cli(
            ["docker", "inspect", "--type", "container", container_id],
            capture_output=True, check=True, timeout=10,
        )
        containers = json.loads(result.stdout)
        if len(containers) != 1 or containers[0]["Id"] != container_id:
            raise ValueError("STORAGE_CAPTURE_SEARCH_CONTAINER_INVALID")
        mounts = [row for row in containers[0]["Mounts"] if row["Destination"] == REPO]
        if (len(mounts) != 1 or not mounts[0]["RW"]
                or Path(mounts[0]["Source"]) != repository_source):
            raise ValueError("STORAGE_CAPTURE_SEARCH_MOUNT_INVALID")
        settings = api(container_id, f"_snapshot/{repository}", docker_cli=docker_cli).get(repository, {})
        if settings.get("type") != "fs" or settings.get("settings", {}).get("location") != REPO:
            raise ValueError("STORAGE_CAPTURE_SEARCH_REPOSITORY_INVALID")

    def capture() -> dict:
        check_mount()
        info = capture_visibility_in_repository(
            container_id, repository=repository, snapshot=snapshot, docker_cli=docker_cli,
        )
        check_mount()
        return {
            **archive_repository(),
            "repository": repository,
            "snapshot": snapshot,
            "snapshot_uuid": info["uuid"],
            "index": info["indices"][0],
            "successful_shards": info["shards"]["successful"],
        }

    return capture
