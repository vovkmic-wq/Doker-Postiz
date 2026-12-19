"""Long-running, signal-aware runner for the existing Docker recovery pass."""

import argparse
import importlib
import json
import os
from pathlib import Path
import re
import signal
import threading


def _recovery():
    return importlib.import_module("docker_recovery")


def core_for(root):
    """Build the existing editorial core without migrations or target bootstrap."""
    from max_postiz_agent.cli import load_env
    from max_postiz_agent.config import Settings
    from max_postiz_agent.db import Database
    from max_postiz_agent.hub import HubService

    root = Path(root).resolve(strict=True)
    load_env(root)
    settings = Settings.load(root)
    return HubService(settings, Database(settings), bootstrap_targets=False)


def _bindings(core, worker_id, gateway_id, receipt_dir):
    from max_postiz_agent import oom_recovery, oom_supervisor

    marker, _paused = oom_recovery._marker(core)
    saved = _saved_bindings(marker, receipt_dir, phases=oom_recovery.PHASES,
                            reader=oom_supervisor._read)
    if saved is not None:
        return saved
    return _recovery().capture_bindings(worker_id, gateway_id)


def _saved_bindings(marker, receipt_dir, *, phases, reader):
    if marker and marker.get("phase") in phases:
        checkpoint = Path(receipt_dir) / (marker["plan"]["operation_id"] + ".docker-bindings.json")
        if checkpoint.exists():
            saved = reader(checkpoint)
            return saved["receipt"]
    return None


def _event(stream, event, **fields):
    stream.write(json.dumps({"event": event, **fields}, sort_keys=True) + "\n")
    stream.flush()


def run_loop(core, *, worker_id, gateway_id, receipt_dir, stop_event,
             interval=5, max_backoff=60, sleeper=None, stream=None, recovery=None):
    """Run durable recovery passes until signalled; never invokes publication."""
    if worker_id == gateway_id:
        raise ValueError("recovery roles must be distinct")
    if not 1 <= interval <= 300 or not interval <= max_backoff <= 3600:
        raise ValueError("invalid polling interval")
    sleep = sleeper or stop_event.wait
    output = stream or os.sys.stdout
    recovery = recovery or _recovery()
    backoff = interval
    passes = 0
    while not stop_event.is_set():
        try:
            bindings = _bindings(core, worker_id, gateway_id, receipt_dir)
            result = recovery.run_once(core, bindings=bindings, receipt_dir=receipt_dir)
            passes += 1
            status = result.get("status")
            _event(output, "recovery_pass", status=status, external_outcome=result.get("external_outcome"),
                   permanent_no_retry=result.get("permanent_no_retry"))
            backoff = interval
        except Exception as exc:
            # Exception strings may contain paths or remote data; only the class is logged.
            fields = {"error_type": type(exc).__name__, "retry_after": backoff}
            # AgentError codes are stable machine identifiers. Validate their
            # shape before logging; never serialize arbitrary exception text.
            code = getattr(exc, "code", None)
            if isinstance(code, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,95}", code):
                fields["error_code"] = code
            _event(output, "recovery_pass_error", **fields)
            sleep(backoff)
            backoff = min(max_backoff, max(interval, backoff * 2))
            continue
        sleep(interval)
    _event(output, "recovery_supervisor_stopped", passes=passes)
    return passes


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--receipt-dir", type=Path, required=True)
    parser.add_argument("--worker-id", required=True)
    parser.add_argument("--gateway-id", required=True)
    parser.add_argument("--interval", type=int, default=5)
    parser.add_argument("--max-backoff", type=int, default=60)
    args = parser.parse_args(argv)
    from max_postiz_agent import oom_supervisor
    stop = threading.Event()

    def request_stop(_signum, _frame):
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    core = core_for(args.root)
    try:
        oom_supervisor._require_root()
        oom_supervisor._plain(args.receipt_dir)
        oom_supervisor._trusted(args.receipt_dir, directory=True)
        run_loop(core, worker_id=args.worker_id, gateway_id=args.gateway_id,
                 receipt_dir=args.receipt_dir, stop_event=stop, interval=args.interval,
                 max_backoff=args.max_backoff)
    finally:
        core.db.engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
