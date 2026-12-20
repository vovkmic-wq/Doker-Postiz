from pathlib import Path
import shlex


def test_systemd_parallel_handoff():
    unit = Path(__file__).parent / "systemd" / "news113-dispatch@.service"
    lines = unit.read_text(encoding="utf-8").splitlines()
    command, = [shlex.split(line.removeprefix("ExecStart=")) for line in lines if line.startswith("ExecStart=")]
    # Maintenance retains an exclusive fence. Senders share it and use
    # channel-specific PostgreSQL locks inside the pinned worker.
    assert command[:5] == ["/usr/bin/flock", "--shared", "-w", "55", "/run/news113-dispatch.lock"]
    assert command[5:] == ["/usr/bin/python3", "-IB", "/usr/local/libexec/news113-dispatch", "once", "%i"]
    assert "Restart=no" in lines
