"""Host-only relay for the VM113 recovery fixture; no Docker socket in pytest."""

import json
from pathlib import Path
import subprocess
import sys
import time

import docker_supervisor as docker


def main():
    directory = Path(sys.argv[1])
    worker, gateway = sys.argv[2:4]
    roles = {"worker": worker, "gateway": gateway}
    for ident in roles.values():
        docker.inspect(ident)
    test = subprocess.Popen(sys.argv[4:])
    try:
        for index in range(1, 160):
            request = directory / f"request-{index}.json"
            deadline = time.monotonic() + 45
            while not request.exists():
                if test.poll() is not None:
                    return test.returncode
                if time.monotonic() >= deadline:
                    raise TimeoutError("fixture relay deadline")
                time.sleep(0.03)
            try:
                value = json.loads(request.read_text())
                ident = roles[value["role"]]
                spec = docker.inspect(ident)
                if value["action"] == "start":
                    docker.docker("start", ident)
                    spec = docker.inspect(ident)
                elif value["action"] != "inspect":
                    raise ValueError("invalid fixture action")
                reply = {"Image": spec["Image"], "State": spec["State"]}
            except (KeyError, OSError, ValueError, subprocess.SubprocessError):
                reply = {"error": "fixture relay operation failed"}
            path = directory / f"reply-{index}.tmp"
            path.write_text(json.dumps(reply))
            path.replace(directory / f"reply-{index}.json")
        raise RuntimeError("fixture exceeded operation budget")
    finally:
        if test.poll() is None:
            test.terminate()
            test.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(main())
