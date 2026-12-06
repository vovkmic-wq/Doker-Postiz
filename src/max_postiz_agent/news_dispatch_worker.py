"""A Telegram-only NEWS dispatch loop using the existing worker fence."""

from __future__ import annotations

import argparse
import signal
import sys
import threading
from pathlib import Path
import re

from .config import AgentError, fingerprint
from .hub_cli import build
from .server_state import ServerState


def target_scope(core, target_id: str, approved_binding_hash: str,
                 approved_database_identity_sha256: str) -> dict[str, str]:
    """Return the immutable configured binding for one enabled Telegram target."""
    if (not isinstance(target_id, str) or not target_id
            or not isinstance(approved_binding_hash, str)
            or not re.fullmatch(r"[a-f0-9]{64}", approved_binding_hash)
            or not isinstance(approved_database_identity_sha256, str)
            or not re.fullmatch(r"[a-f0-9]{64}", approved_database_identity_sha256)):
        raise AgentError("NEWS_DISPATCH_SCOPE_INVALID", 409)
    actual_database_identity = core.dispatch_database_identity_sha256()
    if actual_database_identity != approved_database_identity_sha256:
        raise AgentError("NEWS_DISPATCH_DATABASE_IDENTITY_MISMATCH", 409)
    matches = [row for row in core.publishing.get("targets", []) if row.get("id") == target_id]
    if len(matches) != 1:
        raise AgentError("NEWS_DISPATCH_SCOPE_STALE", 409)
    target = matches[0]
    if (target.get("enabled") is not True or target.get("platform") != "telegram"
            or target.get("route") != "telegram_api"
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
    return {
        "target_id": target["id"],
        "profile_id": target["profile_id"],
        "platform": target["platform"],
        "route": target["route"],
        "destination": target["destination"],
        "binding_hash": actual_binding_hash,
        "database_identity_sha256": actual_database_identity,
    }


def run_worker(core, target_id: str, approved_binding_hash: str,
               approved_database_identity_sha256: str, stop: threading.Event,
               interval_seconds: int = 5, *, state_factory=ServerState) -> None:
    """Hold the common sender lock and run only one exact Telegram target scope."""
    if type(interval_seconds) is not int or not 1 <= interval_seconds <= 300:
        raise AgentError("NEWS_DISPATCH_INTERVAL_INVALID", 409)
    if core.db.engine.dialect.name != "postgresql":
        raise AgentError("NEWS_DISPATCH_POSTGRES_REQUIRED", 409)
    scope = target_scope(core, target_id, approved_binding_hash,
                         approved_database_identity_sha256)
    state = state_factory(core)
    control = state.read()
    if control["paused"]:
        raise AgentError("EDITORIAL_PAUSED", 409)
    with state.worker_lock() as acquired:
        if not acquired:
            raise AgentError("EDITORIAL_WORKER_ALREADY_RUNNING", 409)
        while not stop.is_set():
            core.publish_due(target_scope=scope, stop_requested=stop.is_set)
            stop.wait(interval_seconds)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="NEWS scoped Telegram dispatch worker")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--target-id", required=True)
    parser.add_argument("--binding-hash", required=True,
                        help="Operator-approved exact target/config binding SHA-256")
    parser.add_argument("--database-identity-sha256", required=True,
                        help="Operator-approved disposable PostgreSQL identity SHA-256")
    parser.add_argument("--interval-seconds", type=int, default=5)
    args = parser.parse_args(argv)
    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda _signum, _frame: stop.set())
    core = None
    try:
        core = build(args.root.resolve(), activate=False, initialize=False)
        run_worker(core, args.target_id, args.binding_hash,
                   args.database_identity_sha256, stop, args.interval_seconds)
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


if __name__ == "__main__":
    raise SystemExit(main())
