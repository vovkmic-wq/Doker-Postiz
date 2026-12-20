"""Dispatch NEWS through one pinned Telegram or MAX browser target."""

from __future__ import annotations

import argparse
import os
import signal
import socket
import sys
import threading
import time
from pathlib import Path
import re

from .config import AgentError, fingerprint
from .hub_cli import build
from .news_max_stop import MaxDispatchStop
from .server_state import ServerState


def target_scope(core, target_id: str, approved_binding_hash: str,
                 approved_database_identity_sha256: str, *,
                 max_browser: bool = False, dispatch_id: str | None = None) -> dict[str, str]:
    """Return the immutable configured binding for one enabled target."""
    if (not isinstance(target_id, str) or not target_id
            or not isinstance(approved_binding_hash, str)
            or not re.fullmatch(r"[a-f0-9]{64}", approved_binding_hash)
            or not isinstance(approved_database_identity_sha256, str)
            or not re.fullmatch(r"[a-f0-9]{64}", approved_database_identity_sha256)
            or ((max_browser or dispatch_id is not None
                 or os.environ.get("EDITORIAL_STORAGE_ADMISSION_MODE") == "required")
                and not valid_dispatch_id(dispatch_id))):
        raise AgentError("NEWS_DISPATCH_SCOPE_INVALID", 409)
    actual_database_identity = core.dispatch_database_identity_sha256()
    if actual_database_identity != approved_database_identity_sha256:
        raise AgentError("NEWS_DISPATCH_DATABASE_IDENTITY_MISMATCH", 409)
    matches = [row for row in core.publishing.get("targets", []) if row.get("id") == target_id]
    if len(matches) != 1:
        raise AgentError("NEWS_DISPATCH_SCOPE_STALE", 409)
    target = matches[0]
    expected_route = ("max", "max_browser") if max_browser else ("telegram", "telegram_api")
    if (target.get("enabled") is not True
            or (target.get("platform"), target.get("route")) != expected_route
            or not isinstance(target.get("profile_id"), str)
            or not isinstance(target.get("destination"), str) or not target["destination"]):
        raise AgentError("NEWS_DISPATCH_SCOPE_STALE", 409)
    profile = core.settings.channel(target["profile_id"])
    if (profile.get("enabled") is not True
            or profile.get("publication", {}).get("mode") == "dry_run"):
        raise AgentError("NEWS_DISPATCH_SCOPE_STALE", 409)
    actual_binding_hash = fingerprint({"target": target, "editorial_config": core.settings.hash})
    if actual_binding_hash != approved_binding_hash:
        raise AgentError("NEWS_DISPATCH_SCOPE_PIN_MISMATCH", 409)
    if max_browser:
        settings = core.settings.app.get("max", {})
        if (settings.get("adapter_mode") != "browser"
                or settings.get("browser", {}).get("worker_lock_proof_required") is not True
                or settings["browser"].get("news_send_admission_required") is not True
                or os.environ.get("MAX_EXISTING_BROWSER_PROFILE")):
            raise AgentError("MAX_BROWSER_AUTHORITY_CONFIGURATION_INVALID", 409)
    return {
        "target_id": target["id"],
        "profile_id": target["profile_id"],
        "platform": target["platform"],
        "route": target["route"],
        "destination": target["destination"],
        "binding_hash": actual_binding_hash,
        "database_identity_sha256": actual_database_identity,
        **({"dispatch_id": dispatch_id} if dispatch_id is not None else {}),
    }


def valid_dispatch_id(value):
    return (isinstance(value, str)
            and bool(re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", value)))


def _wait_for_happ_relay(stop, timeout=15):
    """Wait for the Compose sidecar before claiming a dispatch."""
    deadline = time.monotonic() + timeout
    while not stop.is_set() and time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", 17809), timeout=0.25):
                return True
        except OSError:
            stop.wait(0.25)
    if stop.is_set():
        return False
    raise AgentError("NEWS_TELEGRAM_RELAY_NOT_READY", 503)


def run_worker(core, target_id: str, approved_binding_hash: str,
               approved_database_identity_sha256: str, stop: threading.Event,
               interval_seconds: int = 5, *, state_factory=ServerState,
               max_browser: bool = False, dispatch_id: str | None = None) -> None:
    """Serialize exact jobs per transport while fencing legacy workers."""
    if type(interval_seconds) is not int or not 1 <= interval_seconds <= 300:
        raise AgentError("NEWS_DISPATCH_INTERVAL_INVALID", 409)
    if core.db.engine.dialect.name != "postgresql":
        raise AgentError("NEWS_DISPATCH_POSTGRES_REQUIRED", 409)
    scope = target_scope(core, target_id, approved_binding_hash,
                         approved_database_identity_sha256, max_browser=max_browser, dispatch_id=dispatch_id)
    state = state_factory(core)
    control = state.read()
    if control["paused"]:
        raise AgentError("EDITORIAL_PAUSED", 409)
    if dispatch_id is not None:
        lock = state.news_dispatch_lock("max" if max_browser else "telegram")
    else:
        lock = state.worker_lock(authority_proof=True) if max_browser else state.worker_lock()
    with lock as acquired:
        if not acquired:
            raise AgentError("EDITORIAL_WORKER_ALREADY_RUNNING", 409)
        if max_browser:
            core.news_max_stop_fd = getattr(stop, "reader_fd", None)
        if (dispatch_id is not None and not max_browser
                and os.environ.get("NEWS_TELEGRAM_PROXY") == "http://127.0.0.1:17809"
                and not _wait_for_happ_relay(stop)):
            return
        while not stop.is_set():
            completed = core.publish_due(target_scope=scope, stop_requested=stop.is_set)
            if dispatch_id is not None:
                if completed != 1:
                    raise AgentError("NEWS_MAX_DISPATCH_NOT_CONFIRMED" if max_browser
                                     else "NEWS_TELEGRAM_DISPATCH_NOT_CONFIRMED", 409)
                break
            stop.wait(interval_seconds)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="NEWS scoped dispatch worker")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--target-id", required=True)
    parser.add_argument("--binding-hash", required=True,
                        help="Operator-approved exact target/config binding SHA-256")
    parser.add_argument("--database-identity-sha256", required=True,
                        help="Operator-approved disposable PostgreSQL identity SHA-256")
    parser.add_argument("--interval-seconds", type=int, default=5)
    parser.add_argument("--max-browser", action="store_true",
                        help="Dispatch one due item for a pinned MAX browser target")
    parser.add_argument("--dispatch-id", help="Exact approved MAX or Telegram dispatch ID")
    args = parser.parse_args(argv)
    stop = None
    core = None
    try:
        stop = MaxDispatchStop() if args.max_browser else threading.Event()
        for signum in (signal.SIGINT, signal.SIGTERM):
            signal.signal(signum, lambda _signum, _frame: stop.set())
        core = build(args.root.resolve(), activate=False, initialize=False)
        run_worker(core, args.target_id, args.binding_hash,
                   args.database_identity_sha256, stop, args.interval_seconds,
                   max_browser=args.max_browser, dispatch_id=args.dispatch_id)
        return 0
    except AgentError as exc:
        print(exc.code, file=sys.stderr)
        return 78
    except Exception:
        print("NEWS_DISPATCH_WORKER_ERROR", file=sys.stderr)
        return 70
    finally:
        if core is not None:
            core.close()
        if isinstance(stop, MaxDispatchStop):
            stop.close()


if __name__ == "__main__":
    raise SystemExit(main())
