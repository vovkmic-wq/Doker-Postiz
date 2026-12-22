"""Check systemd job ordering in the VM113 oneshot checkpoint process."""

import os


def waiting_behind_checkpoint(service, state, after, own, jobs):
    if (
        state["LoadState"] != "loaded"
        or state["ActiveState"] not in ("failed", "inactive")
        or state["MainPID"] != "0"
        or state["ControlPID"] != "0"
    ):
        return False
    if not state["Job"]:
        return True
    name = "news113-full-checkpoint.service"
    if (
        name not in after.split()
        or own.get("Type") != "oneshot"
        or own.get("ActiveState") != "activating"
        or own.get("MainPID") != str(os.getpid())
    ):
        return False
    rows = [line.split() for line in jobs.splitlines() if service + ".service" in line.split()]
    return len(rows) == 1 and rows[0] == [state["Job"], service + ".service", "start", "waiting"]
