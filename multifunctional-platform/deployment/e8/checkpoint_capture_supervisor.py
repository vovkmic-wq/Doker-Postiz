"""Narrow Docker lifecycle adapter for an independently approved writer roster."""

from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, urlsplit


_PROJECT = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
_SERVICE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
_CONTAINER = re.compile(r"^[0-9a-f]{64}$")
_IMAGE = re.compile(r"^sha256:[0-9a-f]{64}$")
_DOCKER_SOCKET = "unix:///var/run/docker.sock"


def read_linux_boot_id() -> str:
    """Read the host's Linux boot ID used to detect a host restart mid-fence."""
    from pathlib import Path

    try:
        value = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        raise ValueError("CHECKPOINT_SUPERVISOR_BOOT_ID_UNAVAILABLE") from None
    if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", value):
        raise ValueError("CHECKPOINT_SUPERVISOR_BOOT_ID_INVALID")
    return value


def _normalize_projects(projects: list[dict]) -> tuple[dict, ...]:
    if not isinstance(projects, list) or not projects:
        raise ValueError("CHECKPOINT_SUPERVISOR_ROSTER_INVALID")
    normalized = []
    seen_projects = set()
    seen_ids = set()
    for project in projects:
        if not isinstance(project, dict) or set(project) != {"project", "writers", "expected_services"}:
            raise ValueError("CHECKPOINT_SUPERVISOR_ROSTER_INVALID")
        name, writers, services = project["project"], project["writers"], project["expected_services"]
        if (not isinstance(name, str) or not _PROJECT.fullmatch(name) or name in seen_projects
                or not isinstance(writers, list) or not writers or not isinstance(services, (list, set, tuple))):
            raise ValueError("CHECKPOINT_SUPERVISOR_ROSTER_INVALID")
        seen_projects.add(name)
        expected = list(services)
        if (not expected or len(expected) != len(set(expected))
                or any(not isinstance(service, str) or not _SERVICE.fullmatch(service) for service in expected)):
            raise ValueError("CHECKPOINT_SUPERVISOR_ROSTER_INVALID")
        rows = []
        for writer in writers:
            if (not isinstance(writer, dict) or set(writer) !=
                    {"service", "container_id", "image_id", "network_mode"}
                    or not isinstance(writer["service"], str) or not _SERVICE.fullmatch(writer["service"])
                    or not isinstance(writer["container_id"], str) or not _CONTAINER.fullmatch(writer["container_id"])
                    or not isinstance(writer["image_id"], str) or not _IMAGE.fullmatch(writer["image_id"])
                    or not isinstance(writer["network_mode"], str) or not writer["network_mode"]):
                raise ValueError("CHECKPOINT_SUPERVISOR_ROSTER_INVALID")
            if writer["container_id"] in seen_ids:
                raise ValueError("CHECKPOINT_SUPERVISOR_ROSTER_INVALID")
            seen_ids.add(writer["container_id"])
            rows.append({key: writer[key] for key in sorted(writer)})
        if len({row["service"] for row in rows}) != len(rows) or {row["service"] for row in rows} != set(expected):
            raise ValueError("CHECKPOINT_SUPERVISOR_ROSTER_INVALID")
        normalized.append({"project": name, "writers": tuple(sorted(rows, key=lambda row: row["service"])),
                           "expected_services": tuple(sorted(expected))})
    return tuple(sorted(normalized, key=lambda row: row["project"]))


class PinnedCaptureSupervisor:
    """Expose only exact pinned Docker inspect/stop/start and roster GET.

    `approved_projects` must be a separate, independently reviewed readback,
    not copied from the capture plan. The backend is an injected module-like
    object reusing E2's tested Docker Engine, cgroup, and drained checks.
    """

    def __init__(self, *, approved_projects: list[dict], backend):
        self._approved = _normalize_projects(approved_projects)
        if (not callable(getattr(backend, "docker", None))
                or not callable(getattr(backend, "_engine", None))
                or not callable(getattr(backend, "cgroup", None))
                or not callable(getattr(backend, "check_drained", None))
                or getattr(backend, "DOCKER_HOST", None) != _DOCKER_SOCKET):
            raise ValueError("CHECKPOINT_SUPERVISOR_BACKEND_INVALID")
        self._backend = backend
        self._writers = {
            row["container_id"]: (project["project"], row["service"])
            for project in self._approved for row in project["writers"]
        }
        self._project_names = {project["project"] for project in self._approved}

    def assert_projects(self, projects: list[dict]) -> None:
        if _normalize_projects(projects) != self._approved:
            raise ValueError("CHECKPOINT_SUPERVISOR_PLAN_ROSTER_MISMATCH")

    def docker(self, *args: str) -> str:
        if (len(args) == 2 and args[0] == "inspect"
                and isinstance(args[1], str) and args[1] in self._writers):
            return self._backend.docker(*args)
        if (len(args) == 4 and args[:2] == ("stop", "--time") and args[2] == "10"
                and args[3] in self._writers):
            return self._backend.docker(*args)
        if len(args) == 2 and args[0] == "start" and args[1] in self._writers:
            return self._backend.docker(*args)
        raise ValueError("CHECKPOINT_SUPERVISOR_DOCKER_OPERATION_FORBIDDEN")

    def _engine(self, method: str, path: str) -> tuple[int, str]:
        if method != "GET":
            raise ValueError("CHECKPOINT_SUPERVISOR_ENGINE_OPERATION_FORBIDDEN")
        parsed = urlsplit(path)
        if parsed.path != "/containers/json" or parsed.fragment or parsed.netloc:
            raise ValueError("CHECKPOINT_SUPERVISOR_ENGINE_PATH_FORBIDDEN")
        try:
            query = parse_qs(parsed.query, strict_parsing=True)
            if set(query) != {"all", "filters"} or query["all"] != ["1"]:
                raise ValueError
            filters = json.loads(query["filters"][0])
        except (ValueError, KeyError, IndexError, json.JSONDecodeError):
            raise ValueError("CHECKPOINT_SUPERVISOR_ENGINE_QUERY_FORBIDDEN") from None
        if not isinstance(filters, dict) or set(filters) != {"label"}:
            raise ValueError("CHECKPOINT_SUPERVISOR_ENGINE_QUERY_FORBIDDEN")
        labels = filters["label"]
        if (not isinstance(labels, list) or len(labels) != 1
                or not isinstance(labels[0], str) or not labels[0].startswith("com.docker.compose.project=")):
            raise ValueError("CHECKPOINT_SUPERVISOR_ENGINE_QUERY_FORBIDDEN")
        project = labels[0].split("=", 1)[1]
        if project not in self._project_names:
            raise ValueError("CHECKPOINT_SUPERVISOR_ENGINE_PROJECT_FORBIDDEN")
        return self._backend._engine("GET", path)

    def cgroup(self, container: dict):
        if not isinstance(container, dict) or container.get("Id") not in self._writers:
            raise ValueError("CHECKPOINT_SUPERVISOR_CONTAINER_FORBIDDEN")
        return self._backend.cgroup(container)

    def check_drained(self, container: dict, group) -> None:
        if not isinstance(container, dict) or container.get("Id") not in self._writers:
            raise ValueError("CHECKPOINT_SUPERVISOR_CONTAINER_FORBIDDEN")
        return self._backend.check_drained(container, group)
