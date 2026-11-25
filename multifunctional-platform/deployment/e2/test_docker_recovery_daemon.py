"""Pure synthetic tests for persistent supervisor scheduling and redaction."""

import io
import json
import threading
from types import SimpleNamespace

import docker_recovery_daemon as daemon


def test_loop_retries_transient_internal_failure_with_bounded_backoff(monkeypatch):
    delays = []
    output = io.StringIO()
    stop = threading.Event()
    calls = []

    monkeypatch.setattr(daemon, "_bindings", lambda *_args: {"fixture": True})

    def run_once(*_args, **_kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("do not log this remote value")
        return {"status": "idle"}

    recovery = SimpleNamespace(run_once=run_once)

    def sleep(delay):
        delays.append(delay)
        if len(delays) == 2:
            stop.set()

    result = daemon.run_loop(
        object(), worker_id="worker", gateway_id="gateway", receipt_dir="unused",
        stop_event=stop, interval=2, max_backoff=5, sleeper=sleep, stream=output,
        recovery=recovery,
    )

    assert result == 1
    assert delays == [2, 2]
    lines = [json.loads(line) for line in output.getvalue().splitlines()]
    assert lines[0] == {"event": "recovery_pass_error", "error_type": "RuntimeError", "retry_after": 2}
    assert "remote value" not in output.getvalue()
    assert lines[-1] == {"event": "recovery_supervisor_stopped", "passes": 1}


def test_loop_caps_backoff_and_rejects_same_container_for_both_roles(monkeypatch):
    delays = []
    stop = threading.Event()

    def run_once(*_args, **_kwargs):
        raise OSError("fixture")

    recovery = SimpleNamespace(run_once=run_once)

    def sleep(delay):
        delays.append(delay)
        if len(delays) == 4:
            stop.set()

    daemon.run_loop(object(), worker_id="w", gateway_id="g", receipt_dir="unused",
                    stop_event=stop, interval=2, max_backoff=5, sleeper=sleep,
                    stream=io.StringIO(), recovery=recovery)

    assert delays == [2, 4, 5, 5]
    try:
        daemon.run_loop(object(), worker_id="same", gateway_id="same", receipt_dir="unused",
                        stop_event=threading.Event())
    except ValueError as exc:
        assert str(exc) == "recovery roles must be distinct"
    else:
        raise AssertionError("same container must be refused")


def test_active_recovery_reuses_durable_generation_checkpoint(tmp_path):
    marker = {"phase": "resuming", "plan": {"operation_id": "op-123"}}
    checkpoint = tmp_path / "op-123.docker-bindings.json"
    checkpoint.write_text("checkpoint", encoding="utf-8")
    saved = {"worker": {"id": "a"}, "gateway": {"id": "b"}}
    seen = []

    actual = daemon._saved_bindings(
        marker, tmp_path, phases={"draining", "applying", "resuming"},
        reader=lambda path: (seen.append(path) or {"receipt": saved}),
    )

    assert actual == saved
    assert seen == [checkpoint]
