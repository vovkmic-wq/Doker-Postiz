"""Prepare-only launcher for the exact installed 0.15.28 editorial package.

This process reuses the supported NEWS preparation cycle but deliberately starts
no API listener, dispatch loop, Postiz sender, or browser transport.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import re
import signal
import threading

from max_postiz_agent.hub_cli import build
from max_postiz_agent.server_state import ServerState


def run_preparation_loop(core, store, stop_event, *, interval_seconds: int = 5) -> None:
    """Poll only the preparation-specific ReserveServerCycle entrypoint."""
    from max_postiz_agent.hourly_reserve import PreparationState, ReserveServerCycle

    store.read()
    preparer = ReserveServerCycle(core, state=PreparationState(store))
    _run_preparation_loop(preparer, store, stop_event, interval_seconds=interval_seconds)


def _run_preparation_loop(preparer, store, stop_event, *, interval_seconds: int = 5) -> None:
    """Call `prepare_once` exclusively; the publisher path is not reachable here."""
    while not stop_event.is_set():
        try:
            preparer.prepare_once()
        except Exception as exc:  # noqa: BLE001 - emit only a bounded safe code
            code = getattr(exc, "code", "EDITORIAL_PREPARATION_ERROR")
            if not isinstance(code, str) or re.fullmatch(r"[A-Z0-9_]{1,80}", code) is None:
                code = "EDITORIAL_PREPARATION_ERROR"
            logging.getLogger(__name__).error("EDITORIAL_PREPARATION_BLOCKED %s", code)
            try:
                store.progress("preparation", "blocked", last_error={"code": code})
            except Exception:
                logging.getLogger(__name__).error("EDITORIAL_STATE_UNAVAILABLE")
        stop_event.wait(interval_seconds)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="0.15.28 prepare-only worker")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--interval-seconds", type=int, default=5)
    args = parser.parse_args(argv)
    if not 1 <= args.interval_seconds <= 300:
        parser.error("interval must be in [1, 300]")

    core = build(args.root.resolve(), activate=False, initialize=False)
    store = ServerState(core)
    stop_event = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_args: stop_event.set())
    signal.signal(signal.SIGINT, lambda *_args: stop_event.set())
    try:
        run_preparation_loop(core, store, stop_event, interval_seconds=args.interval_seconds)
    finally:
        core.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
