"""One-shot, fixture-only cgroup OOM workload for the A17 recovery test."""

from pathlib import Path
import signal
import subprocess
import sys
import time


ROOT = Path("/oom-trigger")


def _allocate_finite_memory():
    # Make the disposable child the clear memcg victim while PID 1 remains
    # alive long enough for the test to read cgroup.events and memory.events.
    Path("/proc/self/oom_score_adj").write_text("1000", encoding="ascii")
    chunks = []
    allocated = 0
    ceiling = 128 * 1024 * 1024
    while allocated < ceiling:
        chunk = bytearray(4 * 1024 * 1024)
        for offset in range(0, len(chunk), 4096):
            chunk[offset] = 1
        chunks.append(chunk)
        allocated += len(chunk)
    raise RuntimeError("synthetic allocation reached its finite 128 MiB ceiling without OOM")


def _wait_for_trigger():
    trigger = ROOT / "go"
    while True:
        try:
            trigger.unlink()
            return
        except FileNotFoundError:
            time.sleep(0.05)


def main():
    _wait_for_trigger()
    (ROOT / "consumed").touch(exist_ok=False)
    child = subprocess.Popen([sys.executable, __file__, "allocate"], close_fds=True)
    exit_code = child.wait()
    (ROOT / "child-exit").write_text(str(exit_code), encoding="ascii")
    if exit_code != -signal.SIGKILL:
        raise RuntimeError("bounded child survived without cgroup OOM SIGKILL")

    deadline = time.monotonic() + 30
    while not (ROOT / "ack").exists():
        if time.monotonic() >= deadline:
            raise RuntimeError("test did not acknowledge the captured cgroup OOM evidence")
        time.sleep(0.05)
    raise SystemExit(128 + signal.SIGKILL)


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "allocate":
        _allocate_finite_memory()
    main()
