"""Collect bounded, sanitized application metrics from one read-only probe command."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from datetime import timedelta
from functools import lru_cache
import hashlib
import json
import math
import os
import re
import shutil
import signal
from pathlib import Path
import subprocess
import sys
import threading
import time

from jsonschema import Draft202012Validator, FormatChecker


SCHEMA_PATH = Path(__file__).with_name("application_metrics.schema.json")
SCHEMA_SHA256 = "73c6b027fb1a455fa3f65c83ff205bb5a5bad8e672ca5fea0446653fee6a865c"
METRIC_NAMES = (
    "source_lag", "reserve_ready_count", "reserve_oldest_age_seconds",
    "pending_count", "unknown_count", "quarantine_count", "model_queue_count",
    "model_queue_oldest_age_seconds", "verified_backup", "verified_restore",
)
PROFILES = ("news", "recipes", "finance", "trend_media", "science_legacy")
PROFILE_REQUIRED_METRICS = {
    "news": {"source_lag", "pending_count", "unknown_count", "quarantine_count",
             "model_queue_count", "model_queue_oldest_age_seconds", "verified_backup", "verified_restore"},
    "recipes": {"reserve_ready_count", "reserve_oldest_age_seconds", "pending_count",
                "unknown_count", "quarantine_count", "model_queue_count",
                "model_queue_oldest_age_seconds", "verified_backup", "verified_restore"},
    "finance": {"source_lag", "pending_count", "unknown_count", "quarantine_count",
                "model_queue_count", "model_queue_oldest_age_seconds", "verified_backup", "verified_restore"},
    "trend_media": {"source_lag", "pending_count", "unknown_count", "quarantine_count",
                    "model_queue_count", "model_queue_oldest_age_seconds", "verified_backup", "verified_restore"},
    "science_legacy": {"source_lag", "pending_count", "unknown_count", "quarantine_count",
                       "model_queue_count", "model_queue_oldest_age_seconds", "verified_backup", "verified_restore"},
}
MAX_PROBE_BYTES = 262_144
MAX_CLOCK_SKEW_SECONDS = 30
PROBE_ENV_ALLOWLIST = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL", "TZ")


@lru_cache(maxsize=1)
def _schema_validator() -> Draft202012Validator:
    """Load the schema only when its LF-canonical source digest matches this adapter."""
    raw = SCHEMA_PATH.read_bytes()
    canonical = raw.replace(b"\r\n", b"\n")
    if hashlib.sha256(canonical).hexdigest() != SCHEMA_SHA256:
        raise ValueError("APPLICATION_METRICS_SCHEMA_PIN_MISMATCH")
    document = json.loads(raw)
    Draft202012Validator.check_schema(document)
    return Draft202012Validator(document, format_checker=FormatChecker())


def _utc(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("APPLICATION_METRICS_TIMESTAMP_INVALID")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("APPLICATION_METRICS_TIMESTAMP_INVALID")
    return parsed.astimezone(timezone.utc)


def _now_iso(now: datetime) -> str:
    return now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _unavailable_metrics(reason: str) -> dict:
    return {name: {"state": "unavailable", "reason_code": reason} for name in METRIC_NAMES}


def _reject_constant(value: str):
    raise ValueError("APPLICATION_METRICS_NONFINITE_NUMBER")


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("APPLICATION_METRICS_NONFINITE_NUMBER")
    return number


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("APPLICATION_METRICS_DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def _terminate_probe_tree(process: subprocess.Popen) -> None:
    """Best-effort termination of the private process group created for a probe."""
    if os.name == "nt":
        taskkill = shutil.which("taskkill")
        if taskkill:
            try:
                subprocess.run(
                    [taskkill, "/PID", str(process.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, timeout=5, check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    env={key: os.environ[key] for key in PROBE_ENV_ALLOWLIST if key in os.environ},
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        process.kill()
    except OSError:
        pass


def _observation(
    *, instance_id: str, profile: str, sequence: int, now: datetime,
    window_id: str, state: str, coverage: str, metrics: dict, snapshot_at: str | None,
    reason_code: str | None,
) -> dict:
    row = {
        "schema": "editorial-application-observation-v2",
        "instance_id": instance_id,
        "profile": profile,
        "window_id": window_id,
        "sequence": sequence,
        "observed_at": _now_iso(now),
        "snapshot_at": snapshot_at,
        "state": state,
        "coverage": coverage,
        "metrics": metrics,
        "reason_code": reason_code,
    }
    errors = list(_schema_validator().iter_errors(row))
    if errors:
        raise ValueError("APPLICATION_METRICS_OUTPUT_INVALID")
    return row


def normalize_probe(
    payload: object, *, instance_id: str, profile: str, sequence: int,
    now: datetime, max_age_seconds: int, window_id: str = "test-window",
    previous_snapshot_at: datetime | None = None,
    previous_metric_times: dict[str, datetime] | None = None,
) -> tuple[dict, datetime | None, dict[str, datetime]]:
    """Validate, freshness-gate and redact one probe snapshot without persisting raw data."""
    if not isinstance(payload, dict) or set(payload) != {"schema", "instance_id", "profile", "snapshot_at", "metrics"}:
        return (_observation(
            instance_id=instance_id, profile=profile, sequence=sequence, now=now,
            window_id=window_id,
            state="invalid_sample", coverage="invalid", metrics=_unavailable_metrics("query_failed"),
            snapshot_at=None, reason_code="invalid_probe_payload",
        ), previous_snapshot_at, previous_metric_times or {})
    if (payload.get("schema") != "editorial-application-probe-v2"
            or payload.get("instance_id") != instance_id
            or payload.get("profile") != profile):
        return (_observation(
            instance_id=instance_id, profile=profile, sequence=sequence, now=now,
            window_id=window_id,
            state="invalid_sample", coverage="invalid", metrics=_unavailable_metrics("query_failed"),
            snapshot_at=None, reason_code="invalid_probe_payload",
        ), previous_snapshot_at, previous_metric_times or {})
    try:
        snapshot_time = _utc(payload["snapshot_at"])
        now_utc = now.astimezone(timezone.utc)
        if snapshot_time > now_utc + timedelta(seconds=MAX_CLOCK_SKEW_SECONDS):
            raise ValueError
        if previous_snapshot_at is not None and snapshot_time <= previous_snapshot_at:
            raise RuntimeError("probe_timestamp_not_monotonic")
        json.dumps(payload, allow_nan=False)
        metrics = payload["metrics"]
        if not isinstance(metrics, dict) or set(metrics) != set(METRIC_NAMES):
            raise ValueError
        accepted_metric_times = dict(previous_metric_times or {})
        normalized = {}
        unavailable = False
        snapshot_stale = (now_utc - snapshot_time).total_seconds() > max_age_seconds
        for name, metric in metrics.items():
            if metric["state"] != "observed":
                normalized[name] = metric
                unavailable |= metric["state"] == "unavailable"
                continue
            measured_at = _utc(metric["measured_at"])
            if measured_at > snapshot_time + timedelta(seconds=MAX_CLOCK_SKEW_SECONDS):
                raise ValueError
            if measured_at > now_utc + timedelta(seconds=MAX_CLOCK_SKEW_SECONDS):
                raise ValueError
            if name in accepted_metric_times and measured_at <= accepted_metric_times[name]:
                raise RuntimeError("probe_timestamp_not_monotonic")
            accepted_metric_times[name] = measured_at
            age = (now_utc - measured_at).total_seconds()
            if age < -MAX_CLOCK_SKEW_SECONDS:
                raise ValueError
            if snapshot_stale or age > max_age_seconds:
                normalized[name] = {"state": "unavailable", "reason_code": "stale"}
                unavailable = True
            else:
                normalized[name] = metric
        for name in PROFILE_REQUIRED_METRICS[profile]:
            if normalized[name]["state"] == "not_applicable":
                normalized[name] = {"state": "unavailable", "reason_code": "not_configured"}
                unavailable = True
        source_metric = normalized["source_lag"]
        if source_metric["state"] == "observed":
            source_keys = [entry["source_key"] for entry in source_metric["value"]]
            if len(source_keys) != len(set(source_keys)):
                raise ValueError
        row = _observation(
            instance_id=instance_id, profile=profile, sequence=sequence, now=now,
            window_id=window_id,
            state="observed", coverage="partial" if unavailable else "complete",
            metrics=normalized, snapshot_at=_now_iso(snapshot_time), reason_code=None,
        )
        return row, snapshot_time, accepted_metric_times
    except RuntimeError as exc:
        if str(exc) != "probe_timestamp_not_monotonic":
            raise
        row = _observation(
            instance_id=instance_id, profile=profile, sequence=sequence, now=now,
            window_id=window_id,
            state="invalid_sample", coverage="invalid", metrics=_unavailable_metrics("query_failed"),
            snapshot_at=payload.get("snapshot_at") if isinstance(payload.get("snapshot_at"), str) else None,
            reason_code="probe_timestamp_not_monotonic",
        )
        return row, previous_snapshot_at, previous_metric_times or {}
    except (ValueError, TypeError, KeyError, OverflowError, json.JSONDecodeError):
        row = _observation(
            instance_id=instance_id, profile=profile, sequence=sequence, now=now,
            window_id=window_id,
            state="invalid_sample", coverage="invalid", metrics=_unavailable_metrics("query_failed"),
            snapshot_at=None, reason_code="invalid_probe_payload",
        )
        return row, previous_snapshot_at, previous_metric_times or {}


def run_probe(command: list[str], timeout_seconds: int) -> tuple[str, object]:
    """Run a trusted probe with a hard stdout cap and no retained diagnostics."""
    process = None
    chunks: list[bytes] = []
    overflow = threading.Event()

    def drain_stdout(pipe) -> None:
        remaining = MAX_PROBE_BYTES + 1
        try:
            while remaining:
                chunk = pipe.read(min(8192, remaining))
                if not chunk:
                    return
                chunks.append(chunk)
                remaining -= len(chunk)
            overflow.set()
            if process is not None:
                _terminate_probe_tree(process)
        finally:
            pipe.close()

    try:
        minimal_env = {key: os.environ[key] for key in PROBE_ENV_ALLOWLIST if key in os.environ}
        process = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=minimal_env, start_new_session=(os.name != "nt"),
            creationflags=(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0),
        )
        reader = threading.Thread(target=drain_stdout, args=(process.stdout,), daemon=True)
        reader.start()
        try:
            return_code = process.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            _terminate_probe_tree(process)
            process.wait()
            reader.join(timeout=1)
            return "probe_timeout", None
        reader.join(timeout=1)
        if reader.is_alive():
            process.kill()
            return "invalid_probe_payload", None
        if overflow.is_set():
            return "invalid_probe_payload", None
    except OSError:
        return "probe_unavailable", None
    if return_code != 0:
        return "probe_unavailable", None
    stdout = b"".join(chunks)
    if not 1 <= len(stdout) <= MAX_PROBE_BYTES:
        return "invalid_probe_payload", None
    try:
        return "ok", json.loads(
            stdout, parse_constant=_reject_constant,
            parse_float=_finite_float, object_pairs_hook=_unique_object,
        )
    except (json.JSONDecodeError, UnicodeError):
        return "invalid_probe_payload", None


def unavailable_observation(*, instance_id: str, profile: str, sequence: int,
                            window_id: str = "test-window",
                            now: datetime, reason: str) -> dict:
    state = "probe_unavailable" if reason in {"probe_timeout", "probe_unavailable"} else "invalid_sample"
    coverage = "unavailable" if state == "probe_unavailable" else "invalid"
    metric_reason = "source_unavailable" if state == "probe_unavailable" else "query_failed"
    return _observation(
        instance_id=instance_id, profile=profile, sequence=sequence, now=now,
        window_id=window_id,
        state=state, coverage=coverage, metrics=_unavailable_metrics(metric_reason),
        snapshot_at=None, reason_code=reason,
    )


def observe(command: list[str], args) -> None:
    """Append a single-writer observation stream for one explicit window."""
    if not command or args.count < 1 or args.period < 1 or not 1 <= args.timeout < args.period:
        raise ValueError("APPLICATION_METRICS_ARGUMENTS_INVALID")
    if not args.lock_dir.is_dir():
        raise ValueError("APPLICATION_METRICS_LOCK_DIR_REQUIRED")
    lock_path = args.lock_dir / (
        f".{args.instance}.{args.profile}.{args.window_id}.application-metrics.lock"
    )
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    previous_snapshot = None
    previous_metric_times: dict[str, datetime] = {}
    deadline = time.monotonic()
    window_started = False
    try:
        os.write(lock_fd, f"pid={os.getpid()}\n".encode("ascii"))
        os.fsync(lock_fd)
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            window_started = True
            for sequence in range(args.count):
                time.sleep(max(0, deadline - time.monotonic()))
                status, payload = run_probe(command, args.timeout)
                now = datetime.now(timezone.utc)
                if status != "ok":
                    row = unavailable_observation(
                        instance_id=args.instance, profile=args.profile, sequence=sequence,
                        window_id=args.window_id,
                        now=now, reason=status,
                    )
                else:
                    row, previous_snapshot, previous_metric_times = normalize_probe(
                        payload, instance_id=args.instance, profile=args.profile,
                        window_id=args.window_id,
                        sequence=sequence, now=now, max_age_seconds=args.max_age,
                        previous_snapshot_at=previous_snapshot,
                        previous_metric_times=previous_metric_times,
                    )
                stream.write(json.dumps(row, allow_nan=False, separators=(",", ":")) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
                print(json.dumps({key: row[key] for key in
                                  ("sequence", "observed_at", "state", "coverage", "reason_code")},
                                 separators=(",", ":")), flush=True)
                deadline = max(deadline + args.period, time.monotonic() + 0.001)
    except BaseException:
        # Keep a started window's lock after interruption; preflight failures are safe to release.
        os.close(lock_fd)
        if not window_started:
            lock_path.unlink(missing_ok=True)
        raise
    else:
        os.lseek(lock_fd, 0, os.SEEK_SET)
        os.ftruncate(lock_fd, 0)
        os.write(lock_fd, b"status=complete\n")
        os.fsync(lock_fd)
        os.close(lock_fd)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--lock-dir", type=Path, required=True)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--profile", choices=PROFILES, required=True)
    parser.add_argument("--window-id", required=True)
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--period", type=int, default=60)
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument("--max-age", type=int, default=180)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if (not command or not isinstance(args.instance, str)
            or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", args.instance)
            or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", args.window_id)
            or args.max_age < 0 or args.count < 1 or args.period < 1
            or not 1 <= args.timeout < args.period):
        parser.error("require a probe command, identity, positive count, and timeout below period")
    try:
        observe(command, args)
    except (OSError, ValueError) as exc:
        code = str(exc) if str(exc).isupper() and str(exc).replace("_", "").isalnum() else "APPLICATION_METRICS_OBSERVER_FAILED"
        print(code, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
