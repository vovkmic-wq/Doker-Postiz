from argparse import Namespace
from datetime import datetime, timedelta, timezone
import json
from subprocess import CompletedProcess
from types import SimpleNamespace

import pytest

import omv_d12_capacity_observer as observer


def sample():
    return {
        "schema": "linux-capacity-v1",
        "boot_id": "00000000-0000-0000-0000-000000000001",
        "device": "8:32",
        "uptime_seconds": 180.5,
        "oom_kills": 0,
        "volume_read_bytes": 100,
        "volume_written_bytes": 200,
        "memory_available_bytes": 4096,
        "memory_total_bytes": 8192,
        "volume_available_bytes": 10000,
        "volume_available_inodes": 1000,
        "cpu_total_ticks": 100,
        "cpu_idle_ticks": 70,
        "swap_total_bytes": 4096,
        "swap_free_bytes": 2048,
        "swap_in_bytes": 0,
        "swap_out_bytes": 0,
    }


def test_guest_sample_parser_keeps_only_capacity_fields():
    row, error = observer._parse_sample(json.dumps({
        **sample(), "private": "drop", "pressure": {"synthetic": True},
        "docker_storage": {"data_root": "/var/lib/docker", "available_bytes": 1},
    }))
    assert error is None
    assert row["boot_id"] == sample()["boot_id"]
    assert "private" not in row
    assert "pressure" not in row
    assert "docker_storage" not in row


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("not-json", "guest_output_invalid_json"),
        (json.dumps({"schema": "other"}), "guest_output_schema_invalid"),
        (json.dumps({**sample(), "memory_available_bytes": 9000}), "guest_output_metrics_invalid"),
        (json.dumps({**sample(), "device": "private"}), "guest_output_identity_invalid"),
    ],
)
def test_guest_sample_parser_returns_sanitized_format_reason(raw, expected):
    row, error = observer._parse_sample(raw)
    assert row is None
    assert error == expected


@pytest.mark.parametrize(
    ("stderr", "expected"),
    [
        (b"Permission denied (publickey,password).", "pve_ssh_auth_denied"),
        (b"Host key verification failed.", "pve_host_key_mismatch"),
        (b"Connection timed out", "pve_ssh_timeout"),
        (b"No route to host", "pve_ssh_route_unavailable"),
        (b"private details must not escape", "pve_ssh_command_failed"),
    ],
)
def test_ssh_errors_map_to_bounded_codes_without_persisting_raw_text(stderr, expected):
    assert observer._classify_ssh_failure(stderr) == expected


def test_qga_remote_wrapper_is_pinned_to_vm113_read_only_capacity_command():
    wrapper = observer._remote_qga_wrapper(60)
    compile(wrapper, "qga-wrapper", "exec")
    assert '"113"' in wrapper
    assert observer.GUEST_SCRIPT in wrapper
    assert observer.GUEST_MOUNT in wrapper
    assert "stderr_nonempty" in wrapper
    assert "qm" in wrapper


def test_route_failure_has_reason_code_and_stage_latency(monkeypatch, tmp_path):
    password = tmp_path / "password"
    known_hosts = tmp_path / "known_hosts"
    password.write_text("synthetic", encoding="utf-8")
    known_hosts.write_text("synthetic", encoding="utf-8")
    monkeypatch.setattr(
        observer.subprocess, "run",
        lambda *_args, **_kwargs: CompletedProcess([], 2, b"", b"not persisted"),
    )

    row = observer.probe_once(password, known_hosts)

    assert row["state"] == "probe_unavailable"
    assert row["probe_failure_code"] == "route_unavailable"
    assert isinstance(row["probe_stage_durations_ms"]["route"], int)
    assert "not persisted" not in json.dumps(row)


def test_window_span_is_measured_from_the_first_completed_probe(monkeypatch, tmp_path):
    elapsed = 0.0
    started = datetime(2026, 12, 1, tzinfo=timezone.utc)
    probe_latencies = iter((6.0, 0.5, 0.25))

    def sleep(seconds):
        nonlocal elapsed
        elapsed += seconds

    def probe(*_args, **_kwargs):
        sleep(next(probe_latencies))
        return {
            "state": "observed",
            "probe_failure_code": None,
            "probe_stage_durations_ms": {},
            "sample": {**sample(), "uptime_seconds": 180.5 + elapsed},
        }

    monkeypatch.setattr(observer, "time", SimpleNamespace(monotonic=lambda: elapsed, sleep=sleep))
    monkeypatch.setattr(
        observer, "datetime", SimpleNamespace(now=lambda tz: started + timedelta(seconds=elapsed)),
    )
    monkeypatch.setattr(observer, "probe_once", probe)
    monkeypatch.setattr(observer, "_validate_private_file", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(observer, "stat", SimpleNamespace(S_IMODE=lambda _mode: 0o700))
    monkeypatch.setattr(observer.os, "umask", lambda _mode: None)
    input_path = tmp_path / "input"
    input_path.touch()
    output = tmp_path / "window.jsonl"

    assert observer.collect(Namespace(
        password_file=input_path, known_hosts=input_path, output=output,
        count=3, period_seconds=120, timeout_seconds=60,
    )) == 0
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    times = [datetime.fromisoformat(row["observed_at"]) for row in rows]
    assert [row["sequence"] for row in rows] == [0, 1, 2]
    assert [row["continuity"] for row in rows[1:]] == ["continuous", "continuous"]
    assert (times[-1] - times[0]).total_seconds() >= 240
