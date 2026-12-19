"""Validate and summarize a capacity-observer JSONL window without accepting D12."""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import sys
from typing import Any

from capacity_observer import interval
from guest_capacity import validate_a22n_container_storage, validate_docker_storage
from guest_capacity_vm113 import journal_sample
from strict_json import loads as strict_json_loads


MAX_INPUT_BYTES = 32 * 1024 * 1024
SAMPLE_INTEGER_FIELDS = (
    "oom_kills", "volume_read_bytes", "volume_written_bytes",
    "memory_available_bytes", "memory_total_bytes", "volume_available_bytes",
    "volume_available_inodes", "cpu_total_ticks", "cpu_idle_ticks",
    "swap_total_bytes", "swap_free_bytes", "swap_in_bytes", "swap_out_bytes",
)
RATE_FIELDS = (
    "swap_in_bytes_per_second", "swap_out_bytes_per_second",
    "read_bytes_per_second", "written_bytes_per_second", "cpu_busy_percent",
)
PSI_SERIES = ("cpu.some", "memory.some", "memory.full", "io.some", "io.full")


def _finite_number(value: Any, *, minimum: float = 0.0) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= minimum


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(fraction * len(ordered)) - 1)
    return ordered[index]


def _read_rows(path: Path) -> tuple[list[dict[str, Any]], bytes]:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = None
    try:
        before_path = path.lstat()
        if not stat.S_ISREG(before_path.st_mode) or stat.S_ISLNK(before_path.st_mode):
            raise ValueError("CAPACITY_WINDOW_INPUT_INVALID")
        descriptor = os.open(path, flags)
        before_fd = os.fstat(descriptor)
        if (not stat.S_ISREG(before_fd.st_mode)
                or _file_identity(before_fd) != _file_identity(before_path)):
            raise ValueError("CAPACITY_WINDOW_INPUT_INVALID")
        chunks = []
        total = 0
        while total <= MAX_INPUT_BYTES:
            chunk = os.read(descriptor, min(1024 * 1024, MAX_INPUT_BYTES + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
        after_fd = os.fstat(descriptor)
        after_path = path.lstat()
        if (_file_identity(after_fd) != _file_identity(before_fd)
                or _file_identity(after_path) != _file_identity(before_fd)):
            raise ValueError("CAPACITY_WINDOW_INPUT_INVALID")
        raw = b"".join(chunks)
    except ValueError:
        raise
    except OSError as exc:
        raise ValueError("CAPACITY_WINDOW_INPUT_INVALID") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)
    if not raw or len(raw) > MAX_INPUT_BYTES or not raw.endswith(b"\n"):
        raise ValueError("CAPACITY_WINDOW_INPUT_INVALID")
    rows = []
    for line in raw.splitlines():
        if not line or len(line) > 16 * 1024:
            raise ValueError("CAPACITY_WINDOW_ROW_INVALID")
        try:
            row = strict_json_loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError("CAPACITY_WINDOW_ROW_INVALID") from exc
        except ValueError as exc:
            code = ("CAPACITY_WINDOW_DUPLICATE_JSON_KEY"
                    if str(exc) == "JSON_DUPLICATE_KEY" else "CAPACITY_WINDOW_ROW_INVALID")
            raise ValueError(code) from exc
        if not isinstance(row, dict):
            raise ValueError("CAPACITY_WINDOW_ROW_INVALID")
        rows.append(row)
    return rows, raw


def _file_identity(value):
    """Return metadata used to bind the read descriptor to its pathname."""
    return (
        value.st_dev, value.st_ino, value.st_mode, value.st_size,
        value.st_mtime_ns, value.st_ctime_ns if os.name != "nt" else None,
    )


def analyze_capacity_window(
    rows: list[dict[str, Any]],
    *,
    expected_count: int,
    period_seconds: int,
    minimum_duration_seconds: int,
    minimum_memory_available_bytes: int | None = None,
    minimum_volume_available_bytes: int | None = None,
    minimum_volume_available_inodes: int | None = None,
    minimum_guest_elapsed_fraction: float | None = None,
    maximum_cpu_busy_percent: float | None = None,
    maximum_swap_out_bytes_per_second: int | None = None,
    require_psi: bool = False,
    minimum_docker_root_available_bytes: int | None = None,
    minimum_docker_root_available_inodes: int | None = None,
    require_docker_storage: bool = False,
    require_vm113_storage: bool = False,
    minimum_containerd_available_bytes: int | None = None,
    minimum_containerd_available_inodes: int | None = None,
) -> dict[str, Any]:
    """Check sample continuity and calculate observed minima/peaks.

    A passing result only accepts this capacity sample window. It never proves
    application watchdog health, mixed workload coverage, backup/restore, or D12.
    """
    # A22-N is selected by requiring complete PSI; it must also measure the
    # filesystem actually backing Docker, not just the separately mounted data volume.
    require_psi = require_psi or require_vm113_storage
    require_docker_storage = require_docker_storage or require_psi
    if not require_vm113_storage and (
        minimum_containerd_available_bytes is not None or minimum_containerd_available_inodes is not None
    ):
        raise ValueError("CAPACITY_WINDOW_VM113_STORAGE_MODE_REQUIRED")
    if (type(expected_count) is not int or not 2 <= expected_count <= 100_000
            or type(period_seconds) is not int or period_seconds <= 0
            or type(minimum_duration_seconds) is not int
            or minimum_duration_seconds < period_seconds * (expected_count - 1)):
        raise ValueError("CAPACITY_WINDOW_ARGUMENT_INVALID")
    thresholds = {
        "minimum_memory_available_bytes": minimum_memory_available_bytes,
        "minimum_volume_available_bytes": minimum_volume_available_bytes,
        "minimum_volume_available_inodes": minimum_volume_available_inodes,
        "minimum_guest_elapsed_fraction": minimum_guest_elapsed_fraction,
        "maximum_cpu_busy_percent": maximum_cpu_busy_percent,
        "maximum_swap_out_bytes_per_second": maximum_swap_out_bytes_per_second,
        "minimum_docker_root_available_bytes": minimum_docker_root_available_bytes,
        "minimum_docker_root_available_inodes": minimum_docker_root_available_inodes,
        "minimum_containerd_available_bytes": minimum_containerd_available_bytes,
        "minimum_containerd_available_inodes": minimum_containerd_available_inodes,
    }
    for name, value in thresholds.items():
        if value is None:
            continue
        if name == "minimum_guest_elapsed_fraction":
            valid = _finite_number(value, minimum=0) and value <= 1
        elif name == "maximum_cpu_busy_percent":
            valid = _finite_number(value, minimum=0) and value <= 100
        else:
            valid = type(value) is int and value >= 0
        if name.startswith("minimum_") and value <= 0:
            valid = False
        if not valid:
            raise ValueError("CAPACITY_WINDOW_THRESHOLD_INVALID")
    if len(rows) != expected_count:
        raise ValueError("CAPACITY_WINDOW_SAMPLE_COUNT_MISMATCH")

    samples: list[dict[str, Any]] = []
    psi_samples: list[dict[str, Any]] = []
    times: list[datetime] = []
    cpu: list[float] = []
    swap_out: list[float] = []
    read_rates: list[float] = []
    write_rates: list[float] = []
    new_oom_kills = 0
    guest_elapsed = 0.0
    previous_row = None
    previous_time = None

    for index, row in enumerate(rows):
        if row.get("sequence") != index or row.get("state") != "observed":
            raise ValueError("CAPACITY_WINDOW_SEQUENCE_OR_STATE_INVALID")
        sample = row.get("sample")
        if not isinstance(sample, dict):
            raise ValueError("CAPACITY_WINDOW_SAMPLE_INVALID")
        pressure = sample.get("pressure")
        if pressure is None:
            if require_psi:
                raise ValueError("CAPACITY_WINDOW_PSI_REQUIRED")
        else:
            pressure = _validate_psi(pressure)
            psi_samples.append(pressure)
        docker_storage = sample.get("docker_storage")
        if require_vm113_storage:
            split = sample.get("vm113_storage")
            if (
                not isinstance(split, dict)
                or set(split) != {"docker", "containerd", "news_mount_uuid"}
                or docker_storage is not None
            ):
                raise ValueError("CAPACITY_WINDOW_VM113_STORAGE_INVALID")
            journal_sample({"schema": "linux-capacity-vm113-v1", "news": sample, **split})
            previous_split = previous_row["sample"]["vm113_storage"] if previous_row else split
            for role in ("docker", "containerd"):
                if split[role]["device"] != previous_split[role]["device"]:
                    raise ValueError("CAPACITY_WINDOW_VM113_STORAGE_CHANGED")
        elif "vm113_storage" in sample:
            raise ValueError("CAPACITY_WINDOW_VM113_STORAGE_MODE_REQUIRED")
        if docker_storage is None:
            if require_docker_storage and not require_vm113_storage:
                raise ValueError("CAPACITY_WINDOW_DOCKER_STORAGE_REQUIRED")
        else:
            try:
                docker_storage = (
                    validate_a22n_container_storage(docker_storage)
                    if require_docker_storage else validate_docker_storage(docker_storage)
                )
            except ValueError as exc:
                raise ValueError("CAPACITY_WINDOW_DOCKER_STORAGE_INVALID") from exc
            sample["docker_storage"] = docker_storage
        if (not isinstance(sample.get("boot_id"), str) or not sample["boot_id"]
                or not isinstance(sample.get("device"), str) or not sample["device"]
                or not _finite_number(sample.get("uptime_seconds"))):
            raise ValueError("CAPACITY_WINDOW_SAMPLE_INVALID")
        if any(type(sample.get(key)) is not int or sample[key] < 0 for key in SAMPLE_INTEGER_FIELDS):
            raise ValueError("CAPACITY_WINDOW_SAMPLE_INVALID")
        if (sample["memory_total_bytes"] <= 0
                or sample["memory_available_bytes"] > sample["memory_total_bytes"]
                or sample["cpu_idle_ticks"] > sample["cpu_total_ticks"]
                or sample["swap_free_bytes"] > sample["swap_total_bytes"]):
            raise ValueError("CAPACITY_WINDOW_SAMPLE_INVALID")
        try:
            observed_at = datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))
        except (KeyError, AttributeError, TypeError, ValueError) as exc:
            raise ValueError("CAPACITY_WINDOW_TIMESTAMP_INVALID") from exc
        if observed_at.tzinfo is None or observed_at.utcoffset().total_seconds() != 0:
            raise ValueError("CAPACITY_WINDOW_TIMESTAMP_INVALID")
        if previous_time is not None:
            wall_elapsed = (observed_at - previous_time).total_seconds()
            if wall_elapsed <= 0 or wall_elapsed > period_seconds * 1.5:
                raise ValueError("CAPACITY_WINDOW_OBSERVATION_GAP")
        else:
            wall_elapsed = None

        if previous_row is None:
            if "continuity" in row:
                raise ValueError("CAPACITY_WINDOW_FIRST_SAMPLE_INVALID")
            if (sample["cpu_total_ticks"] <= 0
                    or sample["swap_total_bytes"] < sample["swap_free_bytes"]):
                raise ValueError("CAPACITY_WINDOW_SAMPLE_INVALID")
        else:
            if (sample["boot_id"] != previous_row["sample"]["boot_id"]
                    or sample["device"] != previous_row["sample"]["device"]):
                raise ValueError("CAPACITY_WINDOW_IDENTITY_CHANGED")
            previous_docker = previous_row["sample"].get("docker_storage")
            if (docker_storage is None) != (previous_docker is None):
                raise ValueError("CAPACITY_WINDOW_DOCKER_IDENTITY_CHANGED")
            if docker_storage is not None:
                identity_keys = ["data_root", "mountpoint", "device"]
                if ("containerd" in docker_storage) != ("containerd" in previous_docker):
                    raise ValueError("CAPACITY_WINDOW_DOCKER_IDENTITY_CHANGED")
                if "containerd" in docker_storage:
                    identity_keys.append("containerd")
                if any(docker_storage[key] != previous_docker[key] for key in identity_keys):
                    raise ValueError("CAPACITY_WINDOW_DOCKER_IDENTITY_CHANGED")
            recomputed = interval(previous_row, {"state": "observed", "sample": sample},
                                  period_seconds, observer_elapsed=wall_elapsed)
            if row.get("continuity") != "continuous" or recomputed.get("continuity") != "continuous":
                raise ValueError("CAPACITY_WINDOW_DISCONTINUITY")
            for key in ("elapsed_seconds", *RATE_FIELDS, "oom_kills"):
                actual = row.get(key)
                expected = recomputed.get(key)
                if (not _finite_number(actual) or (key == "oom_kills" and type(actual) is not int)
                        or expected is None
                        or not math.isclose(float(actual), float(expected), rel_tol=1e-6, abs_tol=1e-5)):
                    raise ValueError("CAPACITY_WINDOW_DERIVED_METRIC_MISMATCH")
            guest_elapsed += float(row["elapsed_seconds"])
            new_oom_kills += row["oom_kills"]
            cpu.append(float(row["cpu_busy_percent"]))
            swap_out.append(float(row["swap_out_bytes_per_second"]))
            read_rates.append(float(row["read_bytes_per_second"]))
            write_rates.append(float(row["written_bytes_per_second"]))

        samples.append(sample)
        times.append(observed_at)
        previous_row = row
        previous_time = observed_at

    wall_duration = (times[-1] - times[0]).total_seconds()
    # The observation window is elapsed UTC wall time. Guest uptime is a separate
    # monotonic counter used to validate intervals and calculate rates; small clock
    # drift between the guest and observer must not make a complete window fail.
    if wall_duration < minimum_duration_seconds:
        raise ValueError("CAPACITY_WINDOW_DURATION_TOO_SHORT")
    previous_totals = {}
    psi_maxima = {key: None for key in PSI_SERIES}
    for pressure in psi_samples:
        for key in PSI_SERIES:
            resource, series = key.split(".")
            record = pressure[resource][series]
            previous = previous_totals.get(key)
            if previous is not None and record["total_us"] < previous:
                raise ValueError("CAPACITY_WINDOW_PSI_TOTAL_DECREASED")
            previous_totals[key] = record["total_us"]
            value = record["avg10"]
            psi_maxima[key] = value if psi_maxima[key] is None else max(psi_maxima[key], value)

    minimums = {
        "minimum_memory_available_bytes": min(row["memory_available_bytes"] for row in samples),
        "minimum_volume_available_bytes": min(row["volume_available_bytes"] for row in samples),
        "minimum_volume_available_inodes": min(row["volume_available_inodes"] for row in samples),
    }
    if require_vm113_storage:
        docker_samples = [row["vm113_storage"]["docker"] for row in samples]
        containerd_samples = [row["vm113_storage"]["containerd"] for row in samples]
    else:
        docker_samples = [row["docker_storage"] for row in samples if "docker_storage" in row]
        containerd_samples = []
    docker_minimums = {
        "minimum_docker_root_available_bytes": min(
            (row["available_bytes"] for row in docker_samples), default=None
        ),
        "minimum_docker_root_available_inodes": min(
            (row["available_inodes"] for row in docker_samples), default=None
        ),
    }
    if require_vm113_storage:
        docker_minimums.update(
            minimum_containerd_available_bytes=min(row["available_bytes"] for row in containerd_samples),
            minimum_containerd_available_inodes=min(row["available_inodes"] for row in containerd_samples),
        )
    guest_elapsed_fraction = guest_elapsed / wall_duration
    limits_assessed = any(value is not None for value in thresholds.values())
    required_limits = (
        "minimum_memory_available_bytes", "minimum_volume_available_bytes",
        "minimum_volume_available_inodes", "minimum_guest_elapsed_fraction",
    )
    if require_docker_storage:
        required_limits += (
            "minimum_docker_root_available_bytes", "minimum_docker_root_available_inodes",
        )
    if require_vm113_storage:
        required_limits += ("minimum_containerd_available_bytes", "minimum_containerd_available_inodes")
    thresholds_complete = all(thresholds[key] is not None for key in required_limits)
    limit_checks: dict[str, bool] = {}
    for key in ("minimum_memory_available_bytes", "minimum_volume_available_bytes",
                "minimum_volume_available_inodes"):
        if thresholds[key] is not None:
            limit_checks[key] = minimums[key] >= thresholds[key]
    for key in docker_minimums:
        if thresholds[key] is not None:
            limit_checks[key] = (
                docker_minimums[key] is not None and docker_minimums[key] >= thresholds[key]
            )
    if thresholds["minimum_guest_elapsed_fraction"] is not None:
        limit_checks["minimum_guest_elapsed_fraction"] = (
            guest_elapsed_fraction >= thresholds["minimum_guest_elapsed_fraction"]
        )
    if thresholds["maximum_cpu_busy_percent"] is not None:
        limit_checks["maximum_cpu_busy_percent"] = (
            _percentile(cpu, 0.95) is not None
            and _percentile(cpu, 0.95) <= thresholds["maximum_cpu_busy_percent"]
        )
    if thresholds["maximum_swap_out_bytes_per_second"] is not None:
        limit_checks["maximum_swap_out_bytes_per_second"] = (
            max(swap_out, default=0) <= thresholds["maximum_swap_out_bytes_per_second"]
        )
    if new_oom_kills:
        capacity_status = "failed"
    elif not limits_assessed or not thresholds_complete:
        capacity_status = "not_assessed"
    elif all(limit_checks.values()):
        capacity_status = "passed"
    else:
        capacity_status = "failed"

    return {
        "schema": "capacity-window-summary-v1",
        "scope": "capacity_samples_only",
        "window_complete": True,
        "expected_count": expected_count,
        "sample_count": len(samples),
        "psi_required": require_psi,
        "docker_storage_required": require_docker_storage,
        "docker_storage_sample_count": len(docker_samples),
        "docker_storage_identity": ({key: docker_samples[0][key]
                                     for key in ("data_root", "mountpoint", "device", "containerd")
                                     if key in docker_samples[0]}
                                    if docker_samples else None),
        **({"containerd_storage_identity": {
            key: containerd_samples[0][key] for key in ("data_root", "mountpoint", "device", "mount_uuid")
        }} if require_vm113_storage else {}),
        "psi_sample_count": len(psi_samples),
        "psi_complete": len(psi_samples) == len(samples),
        "psi_avg10_maxima": psi_maxima,
        "expected_period_seconds": period_seconds,
        "guest_elapsed_seconds": round(guest_elapsed, 3),
        "wall_elapsed_seconds": round(wall_duration, 3),
        "guest_elapsed_fraction": round(guest_elapsed_fraction, 9),
        "start_observed_at": times[0].isoformat(),
        "end_observed_at": times[-1].isoformat(),
        "boot_id": samples[0]["boot_id"],
        "device": samples[0]["device"],
        "oom_kills_during_window": new_oom_kills,
        **minimums,
        **docker_minimums,
        "cpu_busy_percent_p95": _percentile(cpu, 0.95),
        "cpu_busy_percent_max": max(cpu, default=None),
        "swap_out_bytes_per_second_max": max(swap_out, default=None),
        "read_bytes_per_second_max": max(read_rates, default=None),
        "written_bytes_per_second_max": max(write_rates, default=None),
        "limits_assessed": limits_assessed,
        "thresholds": thresholds,
        "thresholds_authentication": "caller_supplied_not_authenticated",
        "required_thresholds_complete": thresholds_complete,
        "limit_checks": limit_checks,
        "capacity_sample_gate_status": capacity_status,
        "full_d12_acceptance": False,
        "full_stack_workload_proof": False,
    }


def _validate_psi(value: Any) -> dict[str, Any]:
    expected = {"schema", "cpu", "memory", "io"}
    if not isinstance(value, dict) or set(value) != expected or value.get("schema") != "linux-psi-v1":
        raise ValueError("CAPACITY_WINDOW_PSI_INVALID")
    result = {"schema": "linux-psi-v1"}
    try:
        for resource, names in (("cpu", ("some",)), ("memory", ("some", "full")), ("io", ("some", "full"))):
            if not isinstance(value[resource], dict) or set(value[resource]) != set(names):
                raise ValueError
            result[resource] = {}
            for name in names:
                fields = value[resource][name]
                if not isinstance(fields, dict) or set(fields) != {"avg10", "avg60", "avg300", "total_us"}:
                    raise ValueError
                for avg in ("avg10", "avg60", "avg300"):
                    number = fields[avg]
                    if type(number) not in (int, float) or not math.isfinite(number) or not 0 <= number <= 100:
                        raise ValueError
                if type(fields["total_us"]) is not int or fields["total_us"] < 0:
                    raise ValueError
                result[resource][name] = dict(fields)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("CAPACITY_WINDOW_PSI_INVALID") from exc
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--expected-count", type=int, required=True)
    parser.add_argument("--period-seconds", type=int, required=True)
    parser.add_argument("--minimum-duration-seconds", type=int, required=True)
    parser.add_argument("--minimum-memory-available-bytes", type=int)
    parser.add_argument("--minimum-volume-available-bytes", type=int)
    parser.add_argument("--minimum-volume-available-inodes", type=int)
    parser.add_argument("--minimum-guest-elapsed-fraction", type=float)
    parser.add_argument("--maximum-cpu-busy-percent", type=float)
    parser.add_argument("--maximum-swap-out-bytes-per-second", type=int)
    parser.add_argument("--require-psi", action="store_true", help="Require complete PSI in every sample (A22-N).")
    parser.add_argument("--minimum-docker-root-available-bytes", type=int)
    parser.add_argument("--minimum-docker-root-available-inodes", type=int)
    parser.add_argument("--require-docker-storage", action="store_true",
                        help="Require stable Docker data-root filesystem samples (A22-N).")
    parser.add_argument("--require-vm113-storage", action="store_true")
    parser.add_argument("--minimum-containerd-available-bytes", type=int)
    parser.add_argument("--minimum-containerd-available-inodes", type=int)
    args = parser.parse_args(argv)
    try:
        rows, raw = _read_rows(args.input)
        summary = analyze_capacity_window(
            rows, expected_count=args.expected_count, period_seconds=args.period_seconds,
            minimum_duration_seconds=args.minimum_duration_seconds,
            minimum_memory_available_bytes=args.minimum_memory_available_bytes,
            minimum_volume_available_bytes=args.minimum_volume_available_bytes,
            minimum_volume_available_inodes=args.minimum_volume_available_inodes,
            minimum_guest_elapsed_fraction=args.minimum_guest_elapsed_fraction,
            maximum_cpu_busy_percent=args.maximum_cpu_busy_percent,
            maximum_swap_out_bytes_per_second=args.maximum_swap_out_bytes_per_second,
            require_psi=args.require_psi,
            minimum_docker_root_available_bytes=args.minimum_docker_root_available_bytes,
            minimum_docker_root_available_inodes=args.minimum_docker_root_available_inodes,
            require_docker_storage=args.require_docker_storage,
            require_vm113_storage=args.require_vm113_storage,
            minimum_containerd_available_bytes=args.minimum_containerd_available_bytes,
            minimum_containerd_available_inodes=args.minimum_containerd_available_inodes,
        )
        summary["input_bytes"] = len(raw)
        summary["input_sha256"] = hashlib.sha256(raw).hexdigest()
        summary["input_authentication"] = "unkeyed_sha256_only"
        json.dump(summary, sys.stdout, sort_keys=True, separators=(",", ":"))
        sys.stdout.write("\n")
        return 0 if summary["capacity_sample_gate_status"] == "passed" else 1
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        code = str(exc) if str(exc).startswith("CAPACITY_WINDOW_") else "CAPACITY_WINDOW_INVALID"
        print(json.dumps({"schema": "capacity-window-summary-v1", "error": code}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
