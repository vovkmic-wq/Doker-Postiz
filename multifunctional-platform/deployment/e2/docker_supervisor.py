"""Fixture-only Docker lifecycle and cgroup proof for two explicitly bound containers."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import time


PROJECT = "maxpostiz-e2-supervisor"


def docker(*args):
    return subprocess.run(
        ["/usr/bin/docker", "container", *args], check=True, capture_output=True,
        text=True, timeout=25, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
    ).stdout.strip()


def inspect(ident):
    if not re.fullmatch(r"[0-9a-f]{64}", ident):
        raise ValueError("full container ID required")
    spec = json.loads(docker("inspect", ident))[0]
    labels = spec["Config"]["Labels"] or {}
    if (spec["Id"] != ident or labels.get("com.docker.compose.project") != PROJECT
            or spec["HostConfig"]["NetworkMode"] != "none"
            or spec["HostConfig"]["RestartPolicy"]["Name"] != "no"):
        raise ValueError("container is outside the offline supervisor fixture")
    return spec


def cgroup(spec):
    pid = spec["State"]["Pid"]
    lines = Path(f"/proc/{pid}/cgroup").read_text().splitlines()
    groups = [line[3:] for line in lines if line.startswith("0::")]
    if len(groups) != 1 or spec["Id"] not in groups[0] or ".." in Path(groups[0]).parts:
        raise ValueError("cannot prove container cgroup")
    return Path("/sys/fs/cgroup") / groups[0].lstrip("/")


def check_drained(spec, group):
    state = spec["State"]
    if state["Status"] != "exited" or state["Pid"] != 0 or any(
            state[key] for key in ("Running", "Restarting", "Paused")):
        raise RuntimeError("container is not drained")
    try:
        events = dict(row.split() for row in (group / "cgroup.events").read_text().splitlines())
    except FileNotFoundError:
        if group.exists():
            raise
        return
    if events.get("populated") != "0":
        raise RuntimeError("processes remain in container cgroup")


def exercise_armed_crash(worker, gateway, original_worker_group):
    if worker == gateway:
        raise ValueError("roles must use different containers")
    offline = {ident: inspect(ident) for ident in (worker, gateway)}
    if offline[worker]["State"]["ExitCode"] != 137:
        raise RuntimeError("worker has no SIGKILL proof")
    expected = Path("/sys/fs/cgroup") / original_worker_group.lstrip("/")
    if (expected == Path("/sys/fs/cgroup") or ".." in expected.parts
            or worker not in expected.name):
        raise ValueError("original worker cgroup does not match its container ID")
    check_drained(offline[worker], expected)
    gateway_group = cgroup(offline[gateway])
    docker("stop", "--time", "3", gateway)
    check_drained(inspect(gateway), gateway_group)
    for ident in (gateway, worker):
        if inspect(ident)["Image"] != offline[ident]["Image"]:
            raise RuntimeError("container image changed")
        docker("start", ident)
        after = inspect(ident)
        if not after["State"]["Running"] or after["State"]["StartedAt"] == offline[ident]["State"]["StartedAt"]:
            raise RuntimeError("new running generation was not observed")
        cgroup(after)
    print(json.dumps({"worker_exit": 137, "both_cgroups_drained": True,
                      "same_containers_restarted": True, "external_outcome": "unknown"}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker")
    parser.add_argument("gateway")
    args = parser.parse_args()
    if args.worker == args.gateway:
        parser.error("roles must use different containers")
    worker = inspect(args.worker)
    gateway = inspect(args.gateway)
    if not worker["State"]["Running"] or not gateway["State"]["Running"]:
        raise RuntimeError("both fixture containers must be running before injection")
    group = cgroup(worker).relative_to("/sys/fs/cgroup").as_posix()
    docker("kill", "--signal", "KILL", args.worker)
    deadline = time.monotonic() + 5
    while inspect(args.worker)["State"]["Running"]:
        if time.monotonic() >= deadline:
            raise RuntimeError("SIGKILL did not stop worker")
        time.sleep(0.1)
    exercise_armed_crash(args.worker, args.gateway, group)


if __name__ == "__main__":
    main()
