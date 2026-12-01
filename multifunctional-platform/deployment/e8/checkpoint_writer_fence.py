"""Drain explicitly bound Docker writers and verify their generations during capture."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import re
from pathlib import Path
from urllib.parse import urlencode


_CONTAINER = re.compile(r"[a-f0-9]{64}")
_IMAGE = re.compile(r"sha256:[a-f0-9]{64}")
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")
_FIELDS = {"service", "container_id", "image_id", "network_mode"}


def _read_boot_id() -> str:
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def _inspect_writer(supervisor, project: str, writer: dict) -> dict:
    [container] = json.loads(supervisor.docker("inspect", writer["container_id"]))
    labels = container["Config"]["Labels"] or {}
    host = container["HostConfig"]
    if (container["Id"] != writer["container_id"] or container["Image"] != writer["image_id"]
            or labels.get("com.docker.compose.project") != project
            or labels.get("com.docker.compose.service") != writer["service"]
            or host["NetworkMode"] != writer["network_mode"]
            or host["RestartPolicy"]["Name"] not in {"no", "unless-stopped"}):
        raise ValueError("STORAGE_FENCE_WRITER_IDENTITY_MISMATCH")
    return container


def _verify_roster(supervisor, project: str, expected: dict[str, str]) -> None:
    query = urlencode({"all": "1", "filters": json.dumps({"label": [f"com.docker.compose.project={project}"]})})
    _, raw = supervisor._engine("GET", "/containers/json?" + query)
    observed = {}
    for row in json.loads(raw):
        service = (row["Labels"] or {}).get("com.docker.compose.service")
        if service in expected:
            if service in observed:
                raise ValueError("STORAGE_FENCE_WRITER_ROSTER_CHANGED")
            observed[service] = row["Id"]
    if observed != expected:
        raise ValueError("STORAGE_FENCE_WRITER_ROSTER_CHANGED")


def _offline_generation(supervisor, container: dict, group: Path | None) -> tuple:
    state = container["State"]
    if (state["Status"] != "exited" or state["Pid"] != 0
            or any(state[key] for key in ("Running", "Restarting", "Paused", "Dead", "OOMKilled"))
            or state["ExitCode"] not in {0, 143} or state["Error"]):
        raise ValueError("STORAGE_FENCE_WRITER_NOT_DRAINED")
    if group is not None:
        supervisor.check_drained(container, group)
    return (state["StartedAt"], state["FinishedAt"], state["ExitCode"], container["RestartCount"])


@contextmanager
def hold_checkpoint_writers(*, supervisor, project: str, writers: list[dict],
                            expected_services: set[str], read_boot_id=_read_boot_id):
    """Leave drained writers offline and check all exact bindings before every capture.

    The administrative caller must hold the per-instance maintenance lock and
    prohibit other lifecycle controllers while this context is open.
    """
    if (not isinstance(project, str) or not _NAME.fullmatch(project)
            or not isinstance(writers, list) or not 1 <= len(writers) <= 64
            or any(not isinstance(row, dict) or set(row) != _FIELDS
                   or any(not isinstance(value, str) for value in row.values())
                   or not _NAME.fullmatch(row["service"]) or not _CONTAINER.fullmatch(row["container_id"])
                   or not _IMAGE.fullmatch(row["image_id"]) or not row["network_mode"] for row in writers)):
        raise ValueError("STORAGE_FENCE_WRITER_PLAN_INVALID")
    roster = {writer["service"]: writer["container_id"] for writer in writers}
    if (len(roster) != len(writers) or len(set(roster.values())) != len(writers)
            or set(roster) != expected_services):
        raise ValueError("STORAGE_FENCE_WRITER_PLAN_INVALID")

    boot_id = read_boot_id()
    _verify_roster(supervisor, project, roster)
    inspected = {row["service"]: _inspect_writer(supervisor, project, row) for row in writers}

    # Validate all identities and states before making the first lifecycle change.
    groups = {}
    for role, container in inspected.items():
        state = container["State"]
        if state["Status"] == "running" and state["Running"] and not any(
                state[key] for key in ("Restarting", "Paused", "Dead", "OOMKilled")):
            groups[role] = supervisor.cgroup(container)
        else:
            _offline_generation(supervisor, container, None)

    generations = {}
    for row in writers:
        role = row["service"]
        current = _inspect_writer(supervisor, project, row)
        if (current["State"], current["RestartCount"]) != (inspected[role]["State"], inspected[role]["RestartCount"]):
            raise ValueError("STORAGE_FENCE_WRITER_CHANGED")
        if role in groups:
            supervisor.docker("stop", "--time", "10", row["container_id"])
        state = _inspect_writer(supervisor, project, row)
        generations[role] = _offline_generation(supervisor, state, groups.get(role))
        if generations[role][0] != current["State"]["StartedAt"]:
            raise ValueError("STORAGE_FENCE_WRITER_CHANGED")

    def check():
        if read_boot_id() != boot_id:
            raise ValueError("STORAGE_FENCE_HOST_GENERATION_CHANGED")
        _verify_roster(supervisor, project, roster)
        for row in writers:
            role = row["service"]
            current = _inspect_writer(supervisor, project, row)
            if _offline_generation(supervisor, current, groups.get(role)) != generations[role]:
                raise ValueError("STORAGE_FENCE_WRITER_CHANGED")
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    check()
    yield check
    check()
