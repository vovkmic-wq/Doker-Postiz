"""Exercise the profile's 4 MiB / three-file Docker log rotation on VM113."""

import json
import subprocess

IMAGE = "sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971"


def run():
    generator = (
        "import sys;print('first-rotation-marker');"
        "sys.stdout.writelines('x'*1016+('%07d' % i)+chr(10) for i in range(16384));"
        "print('last-rotation-marker')"
    )
    args = [
        "docker",
        "create",
        "--pull",
        "never",
        "--network",
        "none",
        "--memory",
        "64m",
        "--cpus",
        "0.3",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--log-driver",
        "json-file",
        "--log-opt",
        "max-size=4m",
        "--log-opt",
        "max-file=3",
        "--entrypoint",
        "/opt/venv/bin/python",
        IMAGE,
        "-c",
        generator,
    ]
    cid = subprocess.check_output(args, text=True).strip()
    try:
        subprocess.run(["docker", "start", cid], stdout=subprocess.DEVNULL, check=True)
        if subprocess.check_output(["docker", "wait", cid], text=True).strip() != "0":
            raise RuntimeError("E8_LOG_FIXTURE_FAILED")
        state = json.loads(subprocess.check_output(["docker", "inspect", cid]))[0]
        config = state["HostConfig"]["LogConfig"]
        if state["State"]["OOMKilled"] or config != {
            "Type": "json-file",
            "Config": {"max-size": "4m", "max-file": "3"},
        }:
            raise ValueError("E8_LOG_CONFIG_UNEXPECTED")
        log = subprocess.check_output(["docker", "logs", cid])
        lines = log.splitlines()
        if (
            not 0 < len(lines) < 16385
            or b"first-rotation-marker" in lines
            or lines[-1] != b"last-rotation-marker"
        ):
            raise ValueError("E8_LOG_ROTATION_UNVERIFIED")
        print(
            json.dumps(
                {"lines_written": 16386, "lines_retained": len(lines), "stdout_retained_bytes": len(log)}
            )
        )
    finally:
        subprocess.run(["docker", "rm", "-v", cid], stdout=subprocess.DEVNULL, check=True)


if __name__ == "__main__":
    run()
