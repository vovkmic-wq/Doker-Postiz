"""Fixture-only Docker lifecycle and cgroup proof for two explicitly bound containers."""

import argparse
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import socket
from urllib.parse import quote, urlsplit
import time


PROJECT = os.environ.get("E2_DOCKER_PROJECT", "maxpostiz-e2-supervisor")
NETWORK_MODE = os.environ.get("E2_DOCKER_NETWORK_MODE", "none")
RESTART_POLICY = os.environ.get("E2_DOCKER_RESTART_POLICY", "no")
DOCKER_HOST = os.environ.get("E2_DOCKER_HOST", "unix:///var/run/docker.sock")


class _UnixHTTPConnection(HTTPConnection):
    def connect(self):
        stream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        stream.settimeout(self.timeout)
        stream.connect(urlsplit(DOCKER_HOST).path)
        self.sock = stream


def _engine(method, path, *, timeout=25):
    host = urlsplit(DOCKER_HOST)
    if host.scheme == "tcp" and host.hostname and host.port:
        connection = HTTPConnection(host.hostname, host.port, timeout=timeout)
    elif host.scheme == "unix" and host.path:
        connection = _UnixHTTPConnection("localhost", timeout=timeout)
    else:
        raise ValueError("invalid Docker API endpoint")
    try:
        connection.request(method, path)
        response = connection.getresponse()
        payload = response.read()
        if response.status not in (200, 204, 304):
            raise RuntimeError(f"DOCKER_ENGINE_HTTP_{response.status}")
        return response.status, payload.decode("utf-8")
    finally:
        connection.close()


def docker(*args):
    """Narrow Docker Engine API client; intentionally has no exec/create/remove."""
    if len(args) == 2 and args[0] == "inspect" and re.fullmatch(r"[0-9a-f]{64}", args[1]):
        _status, body = _engine("GET", f"/containers/{quote(args[1], safe='')}/json")
        return json.dumps([json.loads(body)])
    if len(args) == 4 and args[0] == "stop" and args[1] == "--time":
        if not args[2].isdigit() or not 0 <= int(args[2]) <= 10:
            raise ValueError("container stop timeout is outside policy")
        ident = args[3]
        if not re.fullmatch(r"[0-9a-f]{64}", ident):
            raise ValueError("full container ID required")
        _engine("POST", f"/containers/{quote(ident, safe='')}/stop?t={int(args[2])}")
        return ""
    if len(args) == 2 and args[0] == "start":
        ident = args[1]
        if not re.fullmatch(r"[0-9a-f]{64}", ident):
            raise ValueError("full container ID required")
        _engine("POST", f"/containers/{quote(ident, safe='')}/start")
        return ""
    if len(args) == 3 and args[:2] == ("kill", "--signal") and args[2] == "KILL":
        raise ValueError("kill requires an explicitly bound full container ID")
    if len(args) == 4 and args[:3] == ("kill", "--signal", "KILL"):
        ident = args[3]
        if not re.fullmatch(r"[0-9a-f]{64}", ident):
            raise ValueError("full container ID required")
        _engine("POST", f"/containers/{quote(ident, safe='')}/kill?signal=KILL")
        return ""
    if len(args) == 2 and args[0] == "wait":
        ident = args[1]
        if not re.fullmatch(r"[0-9a-f]{64}", ident):
            raise ValueError("full container ID required")
        _status, body = _engine("POST", f"/containers/{quote(ident, safe='')}/wait?condition=not-running")
        return str(json.loads(body)["StatusCode"])
    raise ValueError("Docker operation is outside the supervisor allowlist")


def inspect(ident):
    if not re.fullmatch(r"[0-9a-f]{64}", ident):
        raise ValueError("full container ID required")
    spec = json.loads(docker("inspect", ident))[0]
    labels = spec["Config"]["Labels"] or {}
    if (spec["Id"] != ident or labels.get("com.docker.compose.project") != PROJECT
            or spec["HostConfig"]["NetworkMode"] != NETWORK_MODE
            or spec["HostConfig"]["RestartPolicy"]["Name"] != RESTART_POLICY):
        raise ValueError("container is outside the pinned supervisor boundary")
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
