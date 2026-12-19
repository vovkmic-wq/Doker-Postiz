"""Collect a VM113 capacity window from an always-on OpenMediaVault monitor."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import time
from typing import Any, Optional, Tuple

from capacity_observer import interval


PVE_HOST = "10.20.30.142"
PVE_USER = "root"
VMID = "113"
GUEST_SCRIPT = "/srv/max-postiz-e1/d12-monitor-20261128-59db1c08/guest_capacity.py"
GUEST_MOUNT = "/srv/max-postiz-e1"
MAX_GUEST_BYTES = 4096
COUNTERS = ("oom_kills", "volume_read_bytes", "volume_written_bytes")
GAUGES = (
    "memory_available_bytes", "memory_total_bytes", "volume_available_bytes",
    "volume_available_inodes",
)
SWAP = ("swap_total_bytes", "swap_free_bytes", "swap_in_bytes", "swap_out_bytes")
CPU = ("cpu_total_ticks", "cpu_idle_ticks")


def _failure(state: str, code: str, durations: dict[str, Optional[int]], **extra) -> dict:
    return {
        "state": state,
        "probe_failure_code": code,
        "probe_stage_durations_ms": durations,
        **extra,
    }


def _duration(started: int) -> int:
    return max(0, round((time.perf_counter_ns() - started) / 1_000_000))


def _parse_sample(raw: str) -> Tuple[Optional[dict[str, Any]], Optional[str]]:
    try:
        encoded = raw.encode("utf-8", errors="strict")
    except UnicodeError:
        return None, "guest_output_encoding_invalid"
    if not 1 <= len(encoded) <= MAX_GUEST_BYTES:
        return None, "guest_output_size_invalid"
    try:
        row = json.loads(raw)
    except (json.JSONDecodeError, UnicodeError):
        return None, "guest_output_invalid_json"
    if not isinstance(row, dict) or row.get("schema") != "linux-capacity-v1":
        return None, "guest_output_schema_invalid"
    boot_id = row.get("boot_id")
    device = row.get("device")
    uptime = row.get("uptime_seconds")
    if (not isinstance(boot_id, str)
            or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot_id)
            or not isinstance(device, str) or not re.fullmatch(r"[0-9]+:[0-9]+", device)
            or type(uptime) not in (int, float) or not math.isfinite(uptime) or uptime < 0):
        return None, "guest_output_identity_invalid"
    if any(type(row.get(key)) is not int or row[key] < 0 for key in COUNTERS + GAUGES):
        return None, "guest_output_metrics_invalid"
    if (row["memory_total_bytes"] <= 0
            or row["memory_available_bytes"] > row["memory_total_bytes"]):
        return None, "guest_output_metrics_invalid"
    included = ()
    if any(key in row for key in CPU):
        if (not all(type(row.get(key)) is int and row[key] >= 0 for key in CPU)
                or row["cpu_idle_ticks"] > row["cpu_total_ticks"]):
            return None, "guest_output_metrics_invalid"
        included += CPU
    if any(key in row for key in SWAP):
        if (not all(type(row.get(key)) is int and row[key] >= 0 for key in SWAP)
                or row["swap_free_bytes"] > row["swap_total_bytes"]):
            return None, "guest_output_metrics_invalid"
        included += SWAP
    keys = ("boot_id", "device", "uptime_seconds", *COUNTERS, *GAUGES, *included)
    return {key: row[key] for key in keys}, None


def _classify_ssh_failure(stderr: bytes) -> str:
    message = stderr.decode("utf-8", errors="ignore").lower()
    if "host key verification failed" in message or "remote host identification has changed" in message:
        return "pve_host_key_mismatch"
    if "permission denied" in message:
        return "pve_ssh_auth_denied"
    if "connection timed out" in message or "operation timed out" in message:
        return "pve_ssh_timeout"
    if "no route to host" in message or "network is unreachable" in message:
        return "pve_ssh_route_unavailable"
    return "pve_ssh_command_failed"


def _remote_qga_wrapper(timeout_seconds: int, *, guest_argv=None) -> str:
    if guest_argv is None:
        guest_argv = ["python3", GUEST_SCRIPT, GUEST_MOUNT]
    command = ["qm", "guest", "exec", VMID, "--timeout", str(timeout_seconds), "--", *guest_argv]
    return f"""import json, subprocess, time
command = {json.dumps(command)}
started = time.perf_counter_ns()
try:
    result = subprocess.run(command, capture_output=True, timeout={timeout_seconds + 5}, check=False)
    response = {{"status": "returned", "returncode": result.returncode,
                "stdout": result.stdout.decode("utf-8", "replace"),
                "stderr_nonempty": bool(result.stderr)}}
except subprocess.TimeoutExpired:
    response = {{"status": "timeout"}}
except OSError:
    response = {{"status": "spawn_error"}}
response["qga_elapsed_ms"] = max(0, round((time.perf_counter_ns() - started) / 1_000_000))
print(json.dumps(response, separators=(",", ":")))
"""


def _remote_qga_command(timeout_seconds: int, *, guest_argv=None) -> str:
    # This wrapper emits only the QGA response and monotonic duration; it never
    # writes raw stderr or credentials into the monitor journal.
    import base64

    encoded = base64.b64encode(
        _remote_qga_wrapper(timeout_seconds, guest_argv=guest_argv).encode("utf-8")
    ).decode("ascii")
    return "python3 -c " + shlex.quote(
        "import base64;exec(compile(base64.b64decode('" + encoded + "'),'qga-probe','exec'))"
    )


def probe_once(password_file: Path, known_hosts: Path, *, timeout_seconds: int = 60,
               guest_argv=None, sample_parser=_parse_sample) -> dict:
    durations: dict[str, Optional[int]] = {
        "route": None, "pve_tcp_connect": None, "ssh_qga_roundtrip": None,
        "qga_exec": None, "guest_format": None,
    }
    started = time.perf_counter_ns()
    try:
        route = subprocess.run(
            ["ip", "route", "get", PVE_HOST], capture_output=True,
            timeout=3, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        durations["route"] = _duration(started)
        return _failure("probe_unavailable", "route_probe_error", durations)
    durations["route"] = _duration(started)
    if route.returncode != 0:
        return _failure("probe_unavailable", "route_unavailable", durations)
    route_match = re.search(rb"\bdev\s+([A-Za-z0-9_.-]+)", route.stdout)
    if not route_match:
        return _failure("invalid_sample", "route_output_invalid", durations)
    route_device = route_match.group(1).decode("ascii")

    started = time.perf_counter_ns()
    try:
        with socket.create_connection((PVE_HOST, 22), timeout=4):
            pass
    except socket.timeout:
        durations["pve_tcp_connect"] = _duration(started)
        return _failure("probe_unavailable", "pve_tcp_timeout", durations,
                        route_device=route_device)
    except OSError:
        durations["pve_tcp_connect"] = _duration(started)
        return _failure("probe_unavailable", "pve_tcp_unavailable", durations,
                        route_device=route_device)
    durations["pve_tcp_connect"] = _duration(started)

    if not shutil.which("sshpass") or not shutil.which("ssh"):
        return _failure("probe_unavailable", "ssh_client_missing", durations,
                        route_device=route_device)
    remote = _remote_qga_command(timeout_seconds, guest_argv=guest_argv)
    ssh_command = [
        "sshpass", "-f", str(password_file), "ssh", "-T",
        "-o", "BatchMode=no", "-o", "PreferredAuthentications=password",
        "-o", "PubkeyAuthentication=no", "-o", "PasswordAuthentication=yes",
        "-o", "NumberOfPasswordPrompts=1", "-o", "StrictHostKeyChecking=yes",
        "-o", "UserKnownHostsFile=" + str(known_hosts), "-o", "ConnectTimeout=8",
        "-o", "ConnectionAttempts=1", PVE_USER + "@" + PVE_HOST, remote,
    ]
    started = time.perf_counter_ns()
    try:
        ssh_result = subprocess.run(
            ssh_command, stdin=subprocess.DEVNULL, capture_output=True,
            timeout=timeout_seconds + 18, check=False,
        )
    except subprocess.TimeoutExpired:
        durations["ssh_qga_roundtrip"] = _duration(started)
        return _failure("probe_unavailable", "ssh_qga_timeout", durations,
                        route_device=route_device)
    except OSError:
        durations["ssh_qga_roundtrip"] = _duration(started)
        return _failure("probe_unavailable", "ssh_spawn_error", durations,
                        route_device=route_device)
    durations["ssh_qga_roundtrip"] = _duration(started)
    if ssh_result.returncode != 0:
        return _failure("probe_unavailable", _classify_ssh_failure(ssh_result.stderr),
                        durations, route_device=route_device)
    try:
        bridge = json.loads(ssh_result.stdout)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _failure("invalid_sample", "qga_bridge_invalid_json", durations,
                        route_device=route_device)
    if not isinstance(bridge, dict) or bridge.get("status") not in {
        "returned", "timeout", "spawn_error",
    }:
        return _failure("invalid_sample", "qga_bridge_schema_invalid", durations,
                        route_device=route_device)
    qga_ms = bridge.get("qga_elapsed_ms")
    if type(qga_ms) is int and qga_ms >= 0:
        durations["qga_exec"] = qga_ms
    if bridge["status"] == "timeout":
        return _failure("probe_unavailable", "qga_timeout", durations,
                        route_device=route_device)
    if bridge["status"] == "spawn_error":
        return _failure("probe_unavailable", "qga_spawn_error", durations,
                        route_device=route_device)
    if bridge.get("returncode") != 0 or bridge.get("stderr_nonempty") is True:
        return _failure("probe_unavailable", "qga_command_failed", durations,
                        route_device=route_device)
    qga_output = bridge.get("stdout")
    if not isinstance(qga_output, str) or len(qga_output.encode("utf-8")) > 8192:
        return _failure("invalid_sample", "qga_response_size_invalid", durations,
                        route_device=route_device)
    try:
        guest_result = json.loads(qga_output)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _failure("invalid_sample", "qga_response_invalid_json", durations,
                        route_device=route_device)
    if not isinstance(guest_result, dict) or guest_result.get("exited") != 1:
        return _failure("probe_unavailable", "qga_guest_not_exited", durations,
                        route_device=route_device)
    exit_code = guest_result.get("exitcode")
    if type(exit_code) is not int or exit_code != 0:
        return _failure("invalid_sample", "guest_script_nonzero_exit", durations,
                        route_device=route_device, guest_exit_code=exit_code)
    guest_output = guest_result.get("out-data")
    if not isinstance(guest_output, str):
        return _failure("invalid_sample", "guest_output_missing", durations,
                        route_device=route_device)
    started = time.perf_counter_ns()
    sample, format_error = sample_parser(guest_output)
    durations["guest_format"] = _duration(started)
    if format_error:
        return _failure("invalid_sample", format_error, durations,
                        route_device=route_device)
    return {
        "state": "observed", "sample": sample,
        "probe_failure_code": None,
        "probe_stage_durations_ms": durations,
        "route_device": route_device,
    }


def _validate_private_file(path: Path, *, secret: bool) -> None:
    if path.is_symlink() or not path.is_file():
        raise ValueError("MONITOR_INPUT_FILE_INVALID")
    if secret and stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise ValueError("MONITOR_SECRET_PERMISSIONS_INVALID")


def collect(args: argparse.Namespace, *, probe=None) -> int:
    probe = probe or probe_once
    password_file = args.password_file.resolve(strict=True)
    known_hosts = args.known_hosts.resolve(strict=True)
    output = args.output.absolute()
    _validate_private_file(password_file, secret=True)
    _validate_private_file(known_hosts, secret=False)
    if output.exists() or output.is_symlink() or not output.parent.is_dir():
        raise ValueError("MONITOR_OUTPUT_MUST_BE_NEW")
    if stat.S_IMODE(output.parent.stat().st_mode) & 0o077:
        raise ValueError("MONITOR_OUTPUT_DIRECTORY_NOT_PRIVATE")
    if not 1 <= args.timeout_seconds < args.period_seconds:
        raise ValueError("MONITOR_TIMEOUT_INVALID")
    if not 2 <= args.count <= 100_000:
        raise ValueError("MONITOR_COUNT_INVALID")

    previous = None
    previous_observed = None
    deadline = time.monotonic()
    last_state = None
    os.umask(0o077)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        for sequence in range(args.count):
            time.sleep(max(0, deadline - time.monotonic()))
            current = probe(password_file, known_hosts, timeout_seconds=args.timeout_seconds)
            observed_monotonic = time.monotonic()
            if sequence == 0:
                # The verifier measures from the first recorded observation.
                deadline = observed_monotonic
            elapsed = observed_monotonic - previous_observed if previous_observed is not None else None
            current.update(interval(previous, current, args.period_seconds,
                                    observer_elapsed=elapsed))
            current["sequence"] = sequence
            current["observed_at"] = datetime.now(timezone.utc).isoformat()
            stream.write(json.dumps(current, allow_nan=False, separators=(",", ":")) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
            if (sequence == 0 or current["state"] != last_state
                    or current.get("continuity") == "observation_gap"
                    or current.get("probe_failure_code") is not None
                    or sequence % 30 == 0):
                print(json.dumps({
                    "sequence": sequence,
                    "observed_at": current["observed_at"],
                    "state": current["state"],
                    "probe_failure_code": current["probe_failure_code"],
                    "probe_stage_durations_ms": current["probe_stage_durations_ms"],
                    "continuity": current.get("continuity"),
                }, separators=(",", ":")), flush=True)
            last_state = current["state"]
            previous = current
            previous_observed = observed_monotonic
            deadline = max(deadline + args.period_seconds, time.monotonic() + 0.001)
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--password-file", type=Path, required=True)
    parser.add_argument("--known-hosts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--period-seconds", type=int, default=120)
    parser.add_argument("--timeout-seconds", type=int, default=60)
    args = parser.parse_args(argv)
    try:
        return collect(args)
    except (OSError, ValueError, TypeError) as exc:
        code = str(exc) if str(exc).startswith("MONITOR_") else "MONITOR_STARTUP_FAILED"
        print(json.dumps({"schema": "d12-monitor-error-v1", "error": code}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
