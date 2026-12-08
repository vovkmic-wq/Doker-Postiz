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


def _offline_generation(supervisor, container: dict, group: Path | None, *, recovery_only: bool = False) -> tuple:
    state = container["State"]
    if (state["Status"] != "exited" or state["Pid"] != 0
            or any(state[key] for key in ("Running", "Restarting", "Paused", "Dead", "OOMKilled"))
            or type(state["ExitCode"]) is not int or not 0 <= state["ExitCode"] <= 255
            or (not recovery_only and state["ExitCode"] not in {0, 143}) or state["Error"]):
        raise ValueError("STORAGE_FENCE_WRITER_NOT_DRAINED")
    if group is not None:
        supervisor.check_drained(container, group)
    return (state["StartedAt"], state["FinishedAt"], state["ExitCode"], container["RestartCount"])


def _validate_writer_plan(project: str, writers: list[dict], expected_services: set[str]) -> dict[str, str]:
    if (not isinstance(project, str) or not _NAME.fullmatch(project)
            or not isinstance(writers, list) or not 1 <= len(writers) <= 64
            or not isinstance(expected_services, set)
            or any(not isinstance(service, str) or not _NAME.fullmatch(service)
                   for service in expected_services)
            or any(not isinstance(row, dict) or set(row) != _FIELDS
                   or any(not isinstance(value, str) for value in row.values())
                   or not _NAME.fullmatch(row["service"]) or not _CONTAINER.fullmatch(row["container_id"])
                   or not _IMAGE.fullmatch(row["image_id"]) or not row["network_mode"] for row in writers)):
        raise ValueError("STORAGE_FENCE_WRITER_PLAN_INVALID")
    roster = {writer["service"]: writer["container_id"] for writer in writers}
    if (len(roster) != len(writers) or len(set(roster.values())) != len(writers)
            or set(roster) != expected_services):
        raise ValueError("STORAGE_FENCE_WRITER_PLAN_INVALID")
    return roster


def _preflight_writers(supervisor, project: str, writers: list[dict], roster: dict[str, str]) -> dict:
    """Inspect every writer in one project without changing lifecycle state."""
    _verify_roster(supervisor, project, roster)
    inspected = {row["service"]: _inspect_writer(supervisor, project, row) for row in writers}
    groups, original = {}, {}
    for role, container in inspected.items():
        state = container["State"]
        original[role] = {
            "running": state["Status"] == "running" and state["Running"] is True,
            "started_at": state["StartedAt"],
            "restart_count": container["RestartCount"],
        }
        if (state["Status"] == "running" and state["Running"]
                and not any(state[key] for key in ("Restarting", "Paused", "Dead", "OOMKilled"))):
            groups[role] = supervisor.cgroup(container)
        else:
            _offline_generation(supervisor, container, None)
    return {"project": project, "writers": writers, "roster": roster,
            "inspected": inspected, "groups": groups, "original": original}


def _stop_and_capture(supervisor, plan: dict, attempted_stops: set[str] | None = None) -> dict[str, tuple]:
    generations = {}
    attempted_stops = attempted_stops if attempted_stops is not None else set()
    for row in plan["writers"]:
        role = row["service"]
        previous = plan["inspected"][role]
        current = _inspect_writer(supervisor, plan["project"], row)
        # A health probe updates the Docker log without changing the writer generation.
        current_state = {key: value for key, value in current["State"].items() if key != "Health"}
        previous_state = {key: value for key, value in previous["State"].items() if key != "Health"}
        if (current_state, current["RestartCount"]) != (previous_state, previous["RestartCount"]):
            raise ValueError("STORAGE_FENCE_WRITER_CHANGED")
        if role in plan["groups"]:
            attempted_stops.add(row["container_id"])
            try:
                supervisor.docker("stop", "--time", "10", row["container_id"])
            except BaseException:
                # If Docker returned an error after stopping, record the terminal
                # generation only when the exact original container is drained.
                try:
                    stopped = _inspect_writer(supervisor, plan["project"], row)
                    terminal = _offline_generation(supervisor, stopped, plan["groups"].get(role))
                    if terminal[0] == previous["State"]["StartedAt"]:
                        plan.setdefault("generations", {})[role] = terminal
                except Exception:
                    plan.setdefault("recovery_errors", []).append("STORAGE_FENCE_WRITER_RECOVERY_FAILED")
                raise
        state = _inspect_writer(supervisor, plan["project"], row)
        if role in plan["groups"]:
            # A successful stop can drain the original generation with an exit
            # code that disqualifies capture. Record it for compensation only.
            terminal = _offline_generation(supervisor, state, plan["groups"][role], recovery_only=True)
            if terminal[0] != current["State"]["StartedAt"] or terminal[3] != current["RestartCount"]:
                raise ValueError("STORAGE_FENCE_WRITER_CHANGED")
            plan.setdefault("generations", {})[role] = terminal
            if terminal[2] not in {0, 143}:
                raise ValueError("STORAGE_FENCE_WRITER_NOT_DRAINED")
        else:
            terminal = _offline_generation(supervisor, state, None)
        generations[role] = terminal
        plan.setdefault("generations", {})[role] = generations[role]
        if generations[role][0] != current["State"]["StartedAt"]:
            raise ValueError("STORAGE_FENCE_WRITER_CHANGED")
    return generations


def _check_plan(supervisor, plan: dict, read_boot_id, boot_id: str) -> str:
    if read_boot_id() != boot_id:
        raise ValueError("STORAGE_FENCE_HOST_GENERATION_CHANGED")
    _verify_roster(supervisor, plan["project"], plan["roster"])
    for row in plan["writers"]:
        role = row["service"]
        current = _inspect_writer(supervisor, plan["project"], row)
        if _offline_generation(supervisor, current, plan["groups"].get(role)) != plan["generations"][role]:
            raise ValueError("STORAGE_FENCE_WRITER_CHANGED")
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _recover_originally_running(supervisor, plans: list[dict], read_boot_id, boot_id: str) -> list[str]:
    """Best-effort recovery of only unchanged, originally running exact IDs."""
    try:
        if read_boot_id() != boot_id:
            return (["STORAGE_FENCE_HOST_GENERATION_CHANGED"]
                    if any(plan.get("attempted_stops") for plan in plans) else [])
    except Exception:
        return (["STORAGE_FENCE_HOST_GENERATION_CHANGED"]
                if any(plan.get("attempted_stops") for plan in plans) else [])
    failures = []
    for plan in reversed(plans):
        failures.extend(plan.get("recovery_errors", []))
        try:
            _verify_roster(supervisor, plan["project"], plan["roster"])
        except Exception:
            failures.append("STORAGE_FENCE_WRITER_ROSTER_CHANGED")
            continue
        for row in reversed(plan["writers"]):
            role = row["service"]
            original = plan["original"][role]
            if not original["running"] or row["container_id"] not in plan.get("attempted_stops", set()):
                continue
            try:
                current = _inspect_writer(supervisor, plan["project"], row)
                state = current["State"]
                if (state["Status"] == "running" and state["Running"]
                        and state["StartedAt"] == original["started_at"]
                        and current["RestartCount"] == original["restart_count"]):
                    continue
                if (state["Status"] != "exited" or state["Pid"] != 0
                        or state["StartedAt"] != original["started_at"]
                        or current["RestartCount"] != original["restart_count"]):
                    failures.append("STORAGE_FENCE_WRITER_CHANGED")
                    continue
                terminal = _offline_generation(supervisor, current, plan["groups"].get(role), recovery_only=True)
                if plan.get("generations", {}).get(role) != terminal:
                    failures.append("STORAGE_FENCE_WRITER_CHANGED")
                    continue
                supervisor.docker("start", row["container_id"])
                started = _inspect_writer(supervisor, plan["project"], row)
                if started["State"]["Status"] != "running" or not started["State"]["Running"]:
                    failures.append("STORAGE_FENCE_WRITER_RECOVERY_FAILED")
            except Exception:
                # Recovery must never mask the original capture/check exception.
                failures.append("STORAGE_FENCE_WRITER_RECOVERY_FAILED")
                continue
    return failures


@contextmanager
def hold_checkpoint_writers(*, supervisor, project: str, writers: list[dict],
                            expected_services: set[str], read_boot_id=_read_boot_id):
    """Leave drained writers offline and check all exact bindings before every capture.

    The administrative caller must hold the per-instance maintenance lock and
    prohibit other lifecycle controllers while this context is open.
    """
    roster = _validate_writer_plan(project, writers, expected_services)

    boot_id = read_boot_id()
    plan = _preflight_writers(supervisor, project, writers, roster)
    _stop_and_capture(supervisor, plan)

    def check():
        return _check_plan(supervisor, plan, read_boot_id, boot_id)

    check()
    yield check
    check()


@contextmanager
def hold_checkpoint_writers_multi(*, supervisor, projects: list[dict], read_boot_id=_read_boot_id):
    """Drain writers across independent Compose projects as one capture fence.

    Every project is fully preflighted before the first stop. On failure, only
    containers that were running at preflight and still match their exact
    identity/generation are restarted. The caller must hold the maintenance
    lock and suspend all external lifecycle controllers for the whole context.
    """
    if not isinstance(projects, list) or not 1 <= len(projects) <= 16:
        raise ValueError("STORAGE_FENCE_WRITER_PLAN_INVALID")
    if any(not isinstance(item, dict) or set(item) != {"project", "writers", "expected_services"}
           for item in projects):
        raise ValueError("STORAGE_FENCE_WRITER_PLAN_INVALID")
    rosters = [_validate_writer_plan(item["project"], item["writers"], item["expected_services"])
               for item in projects]
    project_names = [item["project"] for item in projects]
    all_ids = [row["container_id"] for item in projects for row in item["writers"]]
    if len(set(project_names)) != len(project_names) or len(set(all_ids)) != len(all_ids):
        raise ValueError("STORAGE_FENCE_WRITER_PLAN_INVALID")
    boot_id = read_boot_id()
    plans = []
    attempted_stops = set()
    try:
        # Preflight the complete multi-project inventory before any stop call.
        for item, roster in zip(projects, rosters, strict=True):
            plans.append(_preflight_writers(supervisor, item["project"], item["writers"], roster))
            plans[-1]["attempted_stops"] = attempted_stops
        if read_boot_id() != boot_id:
            raise ValueError("STORAGE_FENCE_HOST_GENERATION_CHANGED")
        for plan in plans:
            _stop_and_capture(supervisor, plan, attempted_stops)

        def check():
            if read_boot_id() != boot_id:
                raise ValueError("STORAGE_FENCE_HOST_GENERATION_CHANGED")
            stamps = [_check_plan(supervisor, plan, read_boot_id, boot_id) for plan in plans]
            return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z") if stamps else None

        check()
        yield check
        check()
    except BaseException as error:
        failures = _recover_originally_running(supervisor, plans, read_boot_id, boot_id)
        if failures and error is not None and hasattr(error, "add_note"):
            error.add_note("Checkpoint writer recovery incomplete: " + ", ".join(sorted(set(failures))))
        raise
    else:
        failures = _recover_originally_running(supervisor, plans, read_boot_id, boot_id)
        if failures:
            raise ValueError("STORAGE_FENCE_WRITER_RECOVERY_FAILED")
