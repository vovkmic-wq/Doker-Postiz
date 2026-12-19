"""Runtime-only probe for the persistent-loop behavior in the E1 Python image."""

import io
import json
import threading
from types import SimpleNamespace

import docker_recovery_daemon as daemon


def main():
    stop = threading.Event()
    output = io.StringIO()
    delays = []
    calls = []

    daemon._bindings = lambda *_args: {"fixture_bindings": True}

    def run_once(_core, **_kwargs):
        calls.append(True)
        if len(calls) == 1:
            raise RuntimeError("fixture secret must stay redacted")
        return {"status": "idle"}

    def wait(delay):
        delays.append(delay)
        if len(delays) == 2:
            stop.set()

    passes = daemon.run_loop(
        object(), worker_id="fixture-worker", gateway_id="fixture-gateway",
        receipt_dir="/unused", stop_event=stop, interval=1, max_backoff=2,
        sleeper=wait, stream=output, recovery=SimpleNamespace(run_once=run_once),
    )
    events = [json.loads(line) for line in output.getvalue().splitlines()]
    assert calls == [True, True]
    assert delays == [1, 1]
    assert passes == 1
    assert events[0]["event"] == "recovery_pass_error"
    assert "secret" not in output.getvalue()
    assert events[-1] == {"event": "recovery_supervisor_stopped", "passes": 1}
    print(json.dumps({"persistent_cycle": True, "graceful_stop": True,
                      "exception_redacted": True, "external_publications": 0}))


if __name__ == "__main__":
    main()
