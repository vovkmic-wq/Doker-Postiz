"""Run an external read-only probe, preserving failures and guest counter resets."""

import argparse
from datetime import datetime, timezone
import json
import math
import os
import re
from pathlib import Path
import subprocess
import time


COUNTERS = ("oom_kills", "volume_read_bytes", "volume_written_bytes")
SWAP = ("swap_total_bytes", "swap_free_bytes", "swap_in_bytes", "swap_out_bytes")
GAUGES = ("memory_available_bytes", "memory_total_bytes", "volume_available_bytes", "volume_available_inodes")


def probe(command, timeout):
    """The command prints one bounded, sanitized capacity sample for the guest."""
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return {"state": "probe_unavailable"}
    if result.returncode or not 1 <= len(result.stdout) <= 4096:
        return {"state": "probe_unavailable"}
    try:
        row = json.loads(result.stdout)
        if (row["schema"] != "linux-capacity-v1" or not isinstance(row["boot_id"], str)
                or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", row["boot_id"])
                or not isinstance(row["device"], str) or not re.fullmatch(r"[0-9]+:[0-9]+", row["device"])
                or not all(type(row[k]) is int and row[k] >= 0 for k in COUNTERS + GAUGES)
                or type(row["uptime_seconds"]) not in (int, float)
                or not math.isfinite(row["uptime_seconds"]) or row["uptime_seconds"] < 0):
            raise ValueError
        cpu = ("cpu_total_ticks", "cpu_idle_ticks")
        if any(k in row for k in cpu):
            if not all(type(row.get(k)) is int and row[k] >= 0 for k in cpu) or row[cpu[1]] > row[cpu[0]]:
                raise ValueError
        else:
            cpu = ()
        swap = ()
        if any(key in row for key in SWAP):
            if (not all(type(row.get(key)) is int and row[key] >= 0 for key in SWAP)
                    or row["swap_free_bytes"] > row["swap_total_bytes"]):
                return {"state": "invalid_sample"}
            swap = SWAP
        return {"state": "observed", "sample": {k: row[k] for k in (
            "boot_id", "device", "uptime_seconds", *COUNTERS, *GAUGES, *cpu, *swap)}}
    except (ValueError, KeyError, TypeError, OverflowError, UnicodeError):
        return {"state": "invalid_sample"}


def interval(previous, current, period, *, observer_elapsed=None):
    """No throughput is inferred across gaps, reboots or cumulative counter resets."""
    if current["state"] != "observed" or not previous or previous["state"] != "observed":
        return {}
    older, newer = previous["sample"], current["sample"]
    elapsed = newer["uptime_seconds"] - older["uptime_seconds"]
    if older["boot_id"] != newer["boot_id"]:
        return {"continuity": "reboot"}
    swap_counters = tuple(key for key in ("swap_in_bytes", "swap_out_bytes") if key in older and key in newer)
    if (older["device"] != newer["device"] or elapsed <= 0
            or any(newer[k] < older[k] for k in (*COUNTERS, *swap_counters))):
        return {"continuity": "counter_reset"}
    # A paused guest can lose an entire host interval while guest uptime barely moves.
    if observer_elapsed is not None and observer_elapsed > period * 1.5:
        return {"continuity": "observation_gap", "elapsed_seconds": elapsed,
                "observer_elapsed_seconds": observer_elapsed}
    if elapsed > period * 1.5:
        return {"continuity": "observation_gap", "elapsed_seconds": elapsed}
    cpu_metrics = {}
    if "cpu_total_ticks" in older and "cpu_total_ticks" in newer:
        total = newer["cpu_total_ticks"] - older["cpu_total_ticks"]
        idle = newer["cpu_idle_ticks"] - older["cpu_idle_ticks"]
        if total > 0 and 0 <= idle <= total:
            cpu_metrics["cpu_busy_percent"] = 100 * (total - idle) / total
    swap_rates = {key + "_per_second": (newer[key] - older[key]) / elapsed for key in swap_counters}
    return {"continuity": "continuous", **swap_rates, "elapsed_seconds": elapsed, **cpu_metrics,
            "oom_kills": newer["oom_kills"] - older["oom_kills"],
            "read_bytes_per_second": (newer["volume_read_bytes"] - older["volume_read_bytes"]) / elapsed,
            "written_bytes_per_second": (newer["volume_written_bytes"] - older["volume_written_bytes"]) / elapsed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--period", type=int, default=60)
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command or args.count < 1 or not 1 <= args.timeout < args.period:
        parser.error("require a probe command, positive --count, and --timeout below --period")
    # Separate files per run preserve incomplete observations after an observer restart.
    previous = None
    last_observation = None
    deadline = time.monotonic()
    with args.output.open("x", encoding="utf-8") as stream:
        for index in range(args.count):
            time.sleep(max(0, deadline - time.monotonic()))
            current = probe(command, args.timeout)
            observed = time.monotonic()
            observer_elapsed = observed - last_observation if last_observation is not None else None
            current.update(interval(previous, current, args.period, observer_elapsed=observer_elapsed))
            last_observation = observed
            current.update(sequence=index, observed_at=datetime.now(timezone.utc).isoformat())
            stream.write(json.dumps(current, allow_nan=False, separators=(",", ":")) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
            if (previous is None or current["state"] != previous["state"]
                    or current.get("oom_kills", 0) > 0
                    or current.get("continuity") in {"observation_gap", "counter_reset", "reboot"}):
                print(json.dumps({key: current[key] for key in ("sequence", "observed_at", "state", "continuity", "oom_kills")
                                  if key in current}), flush=True)
            previous = current
            deadline = max(deadline + args.period, time.monotonic() + 0.001)


if __name__ == "__main__":
    main()
