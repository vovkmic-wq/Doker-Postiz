"""Bounded automatic recovery pass for the isolated VM113 Docker pair."""

from pathlib import Path
import time
from uuid import uuid4

import docker_supervisor as docker
from docker_quarantine import quarantine_stopped_pair
from max_postiz_agent import oom_quarantine, oom_recovery, oom_supervisor
from max_postiz_agent.server_maintenance import guard_restart_operation


def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def capture_bindings(worker, gateway):
    if worker == gateway:
        raise ValueError("roles must use different containers")
    boot = boot_id()
    bindings = {}
    for role, ident in (("worker", worker), ("gateway", gateway)):
        item = docker.inspect(ident)
        bindings[role] = {
            "id": ident, "image": item["Image"], "group": str(docker.cgroup(item)),
            "started_at": item["State"]["StartedAt"], "boot_id": boot,
        }
    return bindings


def _bound(binding):
    item = docker.inspect(binding["id"])
    oom_supervisor._require(
        item["Image"] == binding["image"] and boot_id() == binding["boot_id"],
        "OOM_DRAIN_TRANSPORT_CHANGED",
    )
    return item


def _drain(core, plan, bindings):
    # Check both role bindings before the first stop. A changed generation
    # before quarantine may still hold a different in-flight effect.
    for binding in bindings.values():
        item = _bound(binding)
        oom_supervisor._require(item["State"]["StartedAt"] == binding["started_at"],
                                "OOM_DRAIN_TRANSPORT_CHANGED")
    for role in ("gateway", "worker"):
        oom_recovery._assert_fenced(core, plan)
        binding = bindings[role]
        if _bound(binding)["State"]["Running"]:
            docker.docker("stop", "--time", "3", binding["id"])
        docker.check_drained(_bound(binding), Path(binding["group"]))


def _resume(core, plan, proof, bindings, clock):
    guard_restart_operation(core)
    with core.db.session.begin() as session:
        control, marker = oom_recovery._checked_control(session, plan)
        stored = oom_recovery._applied_in_session(session, plan)
        oom_supervisor._require(stored is not None and stored["proof"] == proof)
        # Keep the durable fence through partial start and until both roles
        # report a healthy generation. Retrying starts only a stopped role.
        for role in ("gateway", "worker"):
            binding = bindings[role]
            item = _bound(binding)
            if not item["State"]["Running"]:
                docker.docker("start", binding["id"])
        deadline = time.monotonic() + 30
        while True:
            ready = True
            for binding in bindings.values():
                state = _bound(binding)["State"]
                ready &= (state["Running"] and not state["Restarting"] and not state["Paused"]
                          and state["StartedAt"] != binding["started_at"]
                          and state.get("Health", {}).get("Status") == "healthy")
            if ready:
                break
            oom_supervisor._require(time.monotonic() < deadline, "OOM_RECOVERY_START_UNCONFIRMED")
            time.sleep(1)
        control.runtime = {**control.runtime, "oom_recovery": {
            **marker, "phase": "completed", "completed_at": clock(),
            "proof_sha256": proof["sha256"], "permanent_no_retry": True,
        }}


def run_once(core, *, bindings, receipt_dir, clock=time.time):
    """Select, fence, drain, apply stock quarantine, then resume the Docker pair."""
    oom_supervisor._require_root()
    directory = oom_supervisor._plain(receipt_dir)
    oom_supervisor._trusted(directory, directory=True)
    oom_supervisor._require(set(bindings) == {"worker", "gateway"}
                            and bindings["worker"]["id"] != bindings["gateway"]["id"])
    with open_lock(directory / "controller.lock"):
        marker, paused = oom_recovery._marker(core)
        if paused:
            return {"status": "paused"}
        if marker is None or marker.get("phase") == "completed":
            guard_restart_operation(core)
            candidate = oom_recovery._candidate(core)
            if candidate is None:
                return {"status": "idle"}
            primary, rows = candidate
            plan = oom_quarantine.make_plan(
                core, primary, operation_id=uuid4().hex, fence=True,
                journals=oom_recovery._journals(core.settings.root, rows),
            )
        else:
            oom_supervisor._require(marker.get("phase") in oom_recovery.PHASES)
            plan = marker["plan"]
        oom_supervisor.validate_plan(plan)
        oom_recovery._assert_fenced(core, plan)
        checkpoint = directory / (plan["operation_id"] + ".docker-bindings.json")
        applied = oom_recovery._applied(core, plan)
        if checkpoint.exists():
            oom_supervisor._require(oom_supervisor._read(checkpoint)["receipt"] == bindings,
                                    "OOM_DRAIN_TRANSPORT_CHANGED")
        else:
            oom_supervisor._require(applied is None)
            oom_supervisor._write(checkpoint, bindings)
        if applied is None:
            oom_recovery._phase(core, plan, "draining")
            _drain(core, plan, bindings)
            oom_recovery._phase(core, plan, "applying")
            applied = quarantine_stopped_pair(core, plan, bindings, directory, clock=clock)
        proof = oom_supervisor._read(directory / (plan["operation_id"] + ".docker.json"))
        oom_supervisor._require(applied["proof"] == proof
                                and proof["receipt"]["backend"] == "docker-pair-v1")
        oom_recovery._phase(core, plan, "resuming")
        _resume(core, plan, proof, bindings, clock)
        return {"status": "recovered", "external_outcome": "unknown", "permanent_no_retry": True}


def open_lock(path):
    from os import fdopen

    return fdopen(oom_supervisor._lock_controller(path), "rb")
