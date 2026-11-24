"""Docker proof boundary for the existing 0.15.28 quarantine transaction."""

from pathlib import Path
import time

import docker_supervisor as docker
from max_postiz_agent import oom_quarantine, oom_supervisor


def quarantine_stopped_pair(core, plan, bindings, receipt_dir, *, clock=time.time):
    """Keep both containers stopped until stock quarantine commits.

    Bindings are captured by the trusted supervisor while both roles still
    have visible cgroups. Callers must hold the exclusive lifecycle lock.
    """
    oom_supervisor._require_root()
    plan_hash = oom_supervisor.validate_plan(plan)
    directory = oom_supervisor._plain(receipt_dir)
    oom_supervisor._trusted(directory, directory=True)
    oom_supervisor._require(set(bindings) == {"worker", "gateway"})
    oom_supervisor._require(bindings["worker"]["id"] != bindings["gateway"]["id"])
    path = directory / (plan["operation_id"] + ".docker.json")

    def observe():
        boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        proof = {}
        for role, binding in bindings.items():
            ident = binding["id"]
            spec = docker.inspect(ident)
            group = Path(binding["group"])
            oom_supervisor._require(
                group.is_absolute() and group.is_relative_to("/sys/fs/cgroup")
                and ".." not in group.parts and ident in group.name
                and spec["Image"] == binding["image"] and boot_id == binding["boot_id"]
                and spec["State"]["StartedAt"] == binding["started_at"],
                "OOM_DRAIN_TRANSPORT_CHANGED",
            )
            docker.check_drained(spec, group)
            proof[role] = {**binding, "finished_at": spec["State"]["FinishedAt"]}
        return boot_id, proof

    boot_id, stopped = observe()
    journals = oom_supervisor._journal_hashes(core.settings.root, plan)
    receipt = {
        "contract": oom_quarantine.RECEIPT_CONTRACT,
        "backend": "docker-pair-v1",
        "operation_id": plan["operation_id"], "plan_hash": plan_hash,
        "completed_at": clock(), "boot_id": boot_id,
        "local_execution_ended": True, "publication_performed": False,
        "external_outcome": "unknown", "journal_hashes": journals,
        "transports": [{"scope": row["scope"], "docker_pair": stopped}
                       for row in plan["dispatches"]],
    }
    if path.exists():
        previous = oom_supervisor._read(path)["receipt"]
        receipt["completed_at"] = previous["completed_at"]
        oom_supervisor._require(previous == receipt, "OOM_DRAIN_TRANSPORT_CHANGED")
    else:
        oom_supervisor._write(path, receipt)

    def verify():
        oom_supervisor._require(observe() == (boot_id, stopped), "OOM_DRAIN_TRANSPORT_CHANGED")
        oom_supervisor._require(oom_supervisor._journal_hashes(core.settings.root, plan) == journals)
        saved = oom_supervisor._read(path)
        oom_supervisor._require(saved["receipt"] == receipt)
        return saved

    return oom_quarantine.quarantine(core, plan["primary_dispatch_id"], plan=plan,
                                     verify_receipt=verify)
