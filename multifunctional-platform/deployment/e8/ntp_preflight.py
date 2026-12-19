"""Read-only preflight for host time synchronization before D12/A22 windows."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import ipaddress
import json
import re
import subprocess
import time
from typing import Optional


DEFAULT_EXPECTED_SOURCE = "10.20.30.143"
TARGET_POLICIES = {
    "omv-observer": {"mode": "chrony", "expected_source": None},
    "pve-host": {"mode": "chrony", "expected_source": DEFAULT_EXPECTED_SOURCE},
    "networked-host": {"mode": None, "expected_source": DEFAULT_EXPECTED_SOURCE},
    "vm113-guest": {"mode": "qga", "expected_source": DEFAULT_EXPECTED_SOURCE},
}
CHRONYC_PATH = "/usr/bin/chronyc"
TIMEDATECTL_PATH = "/usr/bin/timedatectl"


def _selected_chrony_source(output: str) -> Optional[str]:
    for line in output.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[0] == "^*":
            return fields[1]
    return None


def _chrony_leap_normal(output: str) -> bool:
    return any(
        re.match(r"^\s*Leap\s+status\s*:\s*Normal\s*$", line, re.IGNORECASE)
        for line in output.splitlines()
    )


def _chrony_reference_source(output: str) -> Optional[str]:
    for line in output.splitlines():
        match = re.match(
            r"^\s*Reference\s+ID\s*:\s*[^()]+\(([^()]+)\)\s*$",
            line,
            re.IGNORECASE,
        )
        candidate = match.group(1).strip() if match else None
        if candidate is None:
            bare = re.match(r"^\s*Reference\s+ID\s*:\s*(\S+)\s*$", line, re.IGNORECASE)
            candidate = bare.group(1) if bare else None
        if candidate is not None:
            try:
                return str(ipaddress.ip_address(candidate))
            except ValueError:
                return None
    return None


def check_chrony(
    sources_output: str,
    tracking_output: str,
    expected_source: Optional[str] = None,
    allow_any_source: bool = False,
) -> dict:
    selected = _selected_chrony_source(sources_output)
    tracking_source = _chrony_reference_source(tracking_output)
    leap_normal = _chrony_leap_normal(tracking_output)
    if selected is None:
        reason = "ntp_source_not_selected"
    elif not leap_normal:
        reason = "ntp_clock_not_synchronized"
    elif tracking_source is None or tracking_source != selected:
        reason = "ntp_tracking_source_mismatch"
    elif expected_source is None and not allow_any_source:
        reason = "ntp_source_policy_missing"
    elif expected_source is not None and selected != expected_source:
        reason = "ntp_expected_source_not_selected"
    else:
        reason = None
    return {
        "mode": "chrony",
        "selected_source": selected,
        "tracking_source": tracking_source,
        "expected_source": expected_source,
        "allow_any_source": allow_any_source,
        "synchronized": leap_normal,
        "passed": reason is None,
        "reason": reason,
    }


def _properties(output: str) -> dict[str, str]:
    values = {}
    for line in output.splitlines():
        key, separator, value = line.partition("=")
        if separator and key and key not in values:
            values[key] = value
    return values


def check_timesyncd(status_output: str, details_output: str) -> dict:
    status = status_output.strip().lower()
    values = _properties(details_output)
    server_name = values.get("ServerName")
    server_address = values.get("ServerAddress")
    selected = server_address or server_name
    synchronized = status in {"yes", "true", "1"}
    if not synchronized:
        reason = "ntp_clock_not_synchronized"
    elif selected is None:
        reason = "ntp_source_not_selected"
    elif server_address != DEFAULT_EXPECTED_SOURCE:
        reason = "ntp_expected_source_not_selected"
    else:
        reason = None
    return {
        "mode": "timesyncd",
        "selected_source": selected,
        "expected_source": DEFAULT_EXPECTED_SOURCE,
        "synchronized": synchronized,
        "passed": reason is None,
        "reason": reason,
    }


def _run(command: list[str], timeout: int = 5) -> tuple[Optional[str], Optional[str]]:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, "ntp_probe_timeout"
    except OSError:
        return None, "ntp_probe_unavailable"
    if result.returncode != 0:
        return None, "ntp_probe_failed"
    return result.stdout, None


def check_local(mode: str, target: str) -> dict:
    policy = TARGET_POLICIES.get(target)
    if policy is None:
        raise ValueError("NTP_TARGET_INVALID")
    expected_mode = policy["mode"]
    if expected_mode is not None and mode != expected_mode:
        raise ValueError("NTP_MODE_NOT_ALLOWED_FOR_TARGET")
    if mode not in {"chrony", "timesyncd"}:
        raise ValueError("NTP_MODE_INVALID")
    expected_source = policy["expected_source"]
    if mode == "chrony":
        sources, error = _run([CHRONYC_PATH, "-n", "sources"])
        if error:
            return {
                "mode": mode,
                "expected_source": expected_source,
                "passed": False,
                "reason": error,
            }
        tracking, error = _run([CHRONYC_PATH, "-n", "tracking"])
        if error:
            return {
                "mode": mode,
                "expected_source": expected_source,
                "passed": False,
                "reason": error,
            }
        return check_chrony(
            sources or "",
            tracking or "",
            expected_source,
            allow_any_source=target == "omv-observer",
        )
    if mode == "timesyncd":
        status, error = _run([TIMEDATECTL_PATH, "show", "--property=NTPSynchronized", "--value"])
        if error:
            return {
                "mode": mode,
                "expected_source": expected_source,
                "passed": False,
                "reason": error,
            }
        details, error = _run([TIMEDATECTL_PATH, "show-timesync", "--all"])
        if error:
            return {
                "mode": mode,
                "expected_source": expected_source,
                "passed": False,
                "reason": error,
            }
        return check_timesyncd(status or "", details or "")
    raise ValueError("NTP_MODE_INVALID")


def check_vm113_clock(max_skew_ms: int) -> dict:
    """Bound guest offset by bracketing a read-only sample on synchronized PVE."""
    host = check_local("chrony", "pve-host")
    report = {
        "mode": "qga",
        "vmid": 113,
        "host_ntp": host,
        "max_skew_ms": max_skew_ms,
        "passed": False,
    }
    if not host["passed"]:
        return {**report, "reason": "qga_host_ntp_failed"}
    started = time.monotonic_ns()
    before = time.time_ns()
    output, error = _run(
        ["/usr/sbin/qm", "guest", "exec", "113", "--timeout", "8", "--",
         "/usr/bin/date", "+%s%N"],
        timeout=10,
    )
    after = time.time_ns()
    round_trip = time.monotonic_ns() - started
    if error:
        return {**report, "reason": error}
    try:
        reply = json.loads(output or "")
        guest = reply["out-data"].strip()
        if (reply["exited"] != 1 or reply["exitcode"] != 0
                or not re.fullmatch(r"[0-9]{19}", guest)):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError):
        return {**report, "reason": "qga_clock_reply_invalid"}
    if after < before or abs((after - before) - round_trip) > 10_000_000:
        return {**report, "reason": "qga_host_clock_changed"}
    lower = int(guest) - after
    upper = int(guest) - before
    passed = max(abs(lower), abs(upper)) <= max_skew_ms * 1_000_000
    return {
        **report,
        "offset_lower_ns": lower,
        "offset_upper_ns": upper,
        "round_trip_ns": round_trip,
        "passed": passed,
        "reason": None if passed else "qga_guest_clock_outside_bound",
    }


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("chrony", "timesyncd", "qga"), required=True)
    parser.add_argument("--target", choices=tuple(TARGET_POLICIES), required=True)
    parser.add_argument("--max-skew-ms", type=int)
    args = parser.parse_args(argv)
    guest = (args.mode, args.target) == ("qga", "vm113-guest")
    if guest and (args.max_skew_ms is None or args.max_skew_ms <= 0):
        parser.error("VM113 requires an explicit positive --max-skew-ms")
    if not guest and args.max_skew_ms is not None:
        parser.error("--max-skew-ms applies only to VM113 in qga mode")
    try:
        report = (
            check_vm113_clock(args.max_skew_ms) if guest else check_local(args.mode, args.target)
        )
    except ValueError as exc:
        report = {"mode": args.mode, "target": args.target, "passed": False, "reason": str(exc)}
    report["target"] = args.target
    report.update(
        {
            "schema": "ntp-preflight-v1",
            "observed_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    print(json.dumps(report, sort_keys=True, separators=(",", ":")))
    return 0 if report.get("passed") is True else 2


if __name__ == "__main__":
    raise SystemExit(main())
