from datetime import datetime, timedelta, timezone
import json

import pytest

from capacity_observer import interval
from guest_capacity_vm113 import NEWS_MOUNT, VM113_FILESYSTEMS, journal_sample
from omv_vm113_capacity_probe import _parse_vm113_sample
from summarize_capacity_window import _read_rows, analyze_capacity_window, main


PERIOD = 60
MIN_DURATION = PERIOD * 2


def samples(*, oom_increment=0, boot_id="00000000-0000-0000-0000-000000000001"):
    rows = []
    base_time = datetime(2026, 11, 29, tzinfo=timezone.utc)
    previous = None
    for index in range(3):
        sample = {
            "boot_id": boot_id,
            "device": "8:32",
            "uptime_seconds": 100 + index * PERIOD,
            "oom_kills": 3 + (oom_increment if index == 2 else 0),
            "volume_read_bytes": 1000 + index * 600,
            "volume_written_bytes": 2000 + index * 300,
            "memory_available_bytes": 6_000 - index * 100,
            "memory_total_bytes": 10_000,
            "volume_available_bytes": 9_000 - index * 200,
            "volume_available_inodes": 800 - index * 20,
            "cpu_total_ticks": 1000 + index * 100,
            "cpu_idle_ticks": 700 + index * 50,
            "swap_total_bytes": 4000,
            "swap_free_bytes": 3000 - index * 100,
            "swap_in_bytes": 500 + index * 20,
            "swap_out_bytes": 700 + index * 30,
        }
        row = {
            "state": "observed",
            "sample": sample,
            "sequence": index,
            "observed_at": (base_time + timedelta(seconds=PERIOD * index)).isoformat(),
        }
        if previous is not None:
            row.update(interval(previous, {"state": "observed", "sample": sample}, PERIOD,
                                observer_elapsed=PERIOD))
        rows.append(row)
        previous = row
    return rows


def analyze(rows, **kwargs):
    return analyze_capacity_window(
        rows, expected_count=3, period_seconds=PERIOD,
        minimum_duration_seconds=MIN_DURATION, **kwargs,
    )


def psi(index=0):
    def series(base):
        return {"avg10": base + index, "avg60": base, "avg300": base / 2, "total_us": 1000 + index * 100}
    return {"schema": "linux-psi-v1", "cpu": {"some": series(1)},
            "memory": {"some": series(2), "full": series(3)},
            "io": {"some": series(4), "full": series(5)}}


def docker_storage(available_bytes=7000, available_inodes=700):
    return {
        "data_root": "/var/lib/docker", "mountpoint": "/", "device": "8:1",
        "available_bytes": available_bytes, "available_inodes": available_inodes,
        "containerd": {"data_root": "/var/lib/containerd", "mountpoint": "/", "device": "8:1"},
    }


def test_legacy_capacity_rows_without_psi_remain_accepted_as_optional():
    result = analyze(samples())
    assert result["psi_required"] is False
    assert result["psi_sample_count"] == 0
    assert result["psi_complete"] is False


def test_require_psi_blocks_missing_psi_and_reports_avg10_maxima():
    rows = samples()
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_PSI_REQUIRED"):
        analyze(rows, require_psi=True)
    for index, row in enumerate(rows):
        row["sample"]["pressure"] = psi(index)
        row["sample"]["docker_storage"] = docker_storage(
            7000 - index * 100, 700 - index * 10,
        )
    result = analyze(rows, require_psi=True)
    assert result["psi_complete"] is True
    assert result["psi_sample_count"] == 3
    assert result["psi_avg10_maxima"]["cpu.some"] == 3
    assert result["psi_avg10_maxima"]["io.full"] == 7
    assert result["docker_storage_required"] is True
    assert result["capacity_sample_gate_status"] == "not_assessed"


def test_a22n_psi_gate_cannot_pass_without_docker_root_floors():
    rows = samples()
    for row in rows:
        row["sample"]["pressure"] = psi()
        row["sample"]["docker_storage"] = docker_storage()
    result = analyze(rows, require_psi=True, minimum_memory_available_bytes=1,
                     minimum_volume_available_bytes=1, minimum_volume_available_inodes=1,
                     minimum_guest_elapsed_fraction=0.99)
    assert result["capacity_sample_gate_status"] == "not_assessed"
    assert result["required_thresholds_complete"] is False


def test_vm113_capacity_requires_independent_containerd_floor_and_stable_device():
    rows = samples()
    docker_mount = "/srv/editorial-containers"
    for index, row in enumerate(rows):
        row["sample"] = journal_sample({
            "schema": "linux-capacity-vm113-v1",
            "news": {**row["sample"], "pressure": psi(index)},
            "news_mount_uuid": VM113_FILESYSTEMS[NEWS_MOUNT],
            "docker": {
                "data_root": docker_mount + "/docker", "mountpoint": docker_mount,
                "mount_uuid": VM113_FILESYSTEMS[docker_mount], "device": "8:0",
                "available_bytes": 10000, "available_inodes": 800,
            },
            "containerd": {
                "data_root": "/var/lib/containerd", "mountpoint": "/",
                "mount_uuid": VM113_FILESYSTEMS["/"], "device": "8:17",
                "available_bytes": 3000 - index * 100, "available_inodes": 300,
            },
        })
    limits = {
        "require_vm113_storage": True, "minimum_memory_available_bytes": 1,
        "minimum_volume_available_bytes": 1, "minimum_volume_available_inodes": 1,
        "minimum_guest_elapsed_fraction": 0.99, "minimum_docker_root_available_bytes": 1,
        "minimum_docker_root_available_inodes": 1, "minimum_containerd_available_inodes": 1,
    }
    assert analyze(rows, **limits)["capacity_sample_gate_status"] == "not_assessed"
    passed = analyze(rows, **limits, minimum_containerd_available_bytes=2800)
    assert passed["capacity_sample_gate_status"] == "passed"
    assert passed["minimum_containerd_available_bytes"] == 2800
    valid = {"schema": "linux-capacity-v1", **rows[0]["sample"]}
    parsed, error = _parse_vm113_sample(json.dumps(valid))
    assert error is None and parsed["vm113_storage"] == valid["vm113_storage"]
    corrupted = json.loads(json.dumps(valid))
    corrupted["vm113_storage"]["containerd"]["device"] = corrupted["device"]
    assert _parse_vm113_sample(json.dumps(corrupted)) == (None, "guest_vm113_storage_invalid")
    assert _parse_vm113_sample(json.dumps({**valid, "pressure": {}})) == (
        None, "guest_vm113_storage_invalid",
    )
    duplicate = json.dumps(valid)[:-1] + ', "vm113_storage": {}}'
    assert _parse_vm113_sample(duplicate) == (None, "guest_output_invalid_json")
    assert analyze(rows, **limits, minimum_containerd_available_bytes=2801)["capacity_sample_gate_status"] == "failed"
    rows[2]["sample"]["vm113_storage"]["containerd"]["device"] = "8:18"
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_VM113_STORAGE_CHANGED"):
        analyze(rows, **limits, minimum_containerd_available_bytes=2800)


@pytest.mark.parametrize("mutate", [
    lambda p: p["cpu"]["some"].update(avg10=float("nan")),
    lambda p: p["memory"]["full"].update(avg60=101),
    lambda p: p["io"].pop("full"),
    lambda p: p["cpu"]["some"].update(total_us=True),
])
def test_invalid_psi_is_rejected(mutate):
    rows = samples()
    for row in rows:
        row["sample"]["pressure"] = psi()
    mutate(rows[1]["sample"]["pressure"])
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_PSI_INVALID"):
        analyze(rows)


def test_decreasing_psi_monotonic_total_is_rejected():
    rows = samples()
    for index, row in enumerate(rows):
        row["sample"]["pressure"] = psi(index)
        row["sample"]["docker_storage"] = docker_storage()
    rows[2]["sample"]["pressure"]["cpu"]["some"]["total_us"] = 1
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_PSI_TOTAL_DECREASED"):
        analyze(rows, require_psi=True)


def test_complete_continuous_capacity_window_with_thresholds_passes():
    result = analyze(
        samples(), minimum_memory_available_bytes=5_800,
        minimum_volume_available_bytes=8_600,
        minimum_volume_available_inodes=760,
        minimum_guest_elapsed_fraction=0.99,
        maximum_cpu_busy_percent=51,
        maximum_swap_out_bytes_per_second=1,
    )

    assert result["window_complete"] is True
    assert result["sample_count"] == 3
    assert result["guest_elapsed_seconds"] == 120
    assert result["guest_elapsed_fraction"] == 1
    assert result["minimum_memory_available_bytes"] == 5_800
    assert result["minimum_volume_available_bytes"] == 8_600
    assert result["minimum_volume_available_inodes"] == 760
    assert result["cpu_busy_percent_p95"] == 50
    assert result["capacity_sample_gate_status"] == "passed"
    assert result["full_d12_acceptance"] is False
    assert result["full_stack_workload_proof"] is False


def test_a22n_window_tracks_docker_root_separately_and_checks_both_filesystem_floors():
    rows = samples()
    for index, row in enumerate(rows):
        row["sample"]["docker_storage"] = docker_storage(
            7000 - index * 500, 700 - index * 50,
        )
    result = analyze(
        rows, minimum_memory_available_bytes=1, minimum_volume_available_bytes=1,
        minimum_volume_available_inodes=1, minimum_guest_elapsed_fraction=0.99,
        minimum_docker_root_available_bytes=6000,
        minimum_docker_root_available_inodes=600,
        require_docker_storage=True,
    )
    assert result["capacity_sample_gate_status"] == "passed"
    assert result["minimum_volume_available_bytes"] == 8600
    assert result["minimum_docker_root_available_bytes"] == 6000
    assert result["minimum_docker_root_available_inodes"] == 600
    assert result["docker_storage_identity"] == {
        "data_root": "/var/lib/docker", "mountpoint": "/", "device": "8:1",
        "containerd": {"data_root": "/var/lib/containerd", "mountpoint": "/", "device": "8:1"},
    }


def test_a22n_requires_stable_docker_root_identity_and_sample():
    rows = samples()
    for row in rows:
        row["sample"]["docker_storage"] = docker_storage()
    rows[2]["sample"]["docker_storage"]["device"] = "8:2"
    rows[2]["sample"]["docker_storage"]["containerd"]["device"] = "8:2"
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_DOCKER_IDENTITY_CHANGED"):
        analyze(rows, require_docker_storage=True)
    rows[2]["sample"].pop("docker_storage")
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_DOCKER_STORAGE_REQUIRED"):
        analyze(rows, require_docker_storage=True)


def test_a22n_rejects_missing_or_changed_containerd_identity():
    rows = samples()
    for row in rows:
        row["sample"]["docker_storage"] = docker_storage()
    rows[1]["sample"]["docker_storage"].pop("containerd")
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_DOCKER_STORAGE_INVALID"):
        analyze(rows, require_docker_storage=True)
    for row in rows:
        row["sample"]["docker_storage"] = docker_storage()
    rows[2]["sample"]["docker_storage"]["containerd"]["data_root"] = "/var/lib/containerd-alt"
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_DOCKER_IDENTITY_CHANGED"):
        analyze(rows, require_docker_storage=True)


@pytest.mark.parametrize("identity_field", ["data_root", "mountpoint", "device"])
def test_a22n_rejects_each_docker_root_identity_change(identity_field):
    rows = samples()
    for row in rows:
        row["sample"]["docker_storage"] = docker_storage()
    rows[2]["sample"]["docker_storage"][identity_field] = {
        "data_root": "/var/lib/docker-alt", "mountpoint": "/var/lib", "device": "8:2",
    }[identity_field]
    if identity_field in {"mountpoint", "device"}:
        rows[2]["sample"]["docker_storage"]["containerd"]["mountpoint"] = (
            rows[2]["sample"]["docker_storage"]["mountpoint"]
        )
        rows[2]["sample"]["docker_storage"]["containerd"]["device"] = (
            rows[2]["sample"]["docker_storage"]["device"]
        )
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_DOCKER_IDENTITY_CHANGED"):
        analyze(rows, require_docker_storage=True)


@pytest.mark.parametrize(
    ("below", "expected_failure"),
    [("available_bytes", "minimum_docker_root_available_bytes"),
     ("available_inodes", "minimum_docker_root_available_inodes")],
)
def test_docker_root_byte_and_inode_floors_fail_independently(below, expected_failure):
    rows = samples()
    for row in rows:
        row["sample"]["docker_storage"] = docker_storage()
    rows[2]["sample"]["docker_storage"][below] = 5999 if below == "available_bytes" else 599
    result = analyze(
        rows, minimum_memory_available_bytes=1, minimum_volume_available_bytes=1,
        minimum_volume_available_inodes=1, minimum_guest_elapsed_fraction=0.99,
        minimum_docker_root_available_bytes=6000,
        minimum_docker_root_available_inodes=600,
        require_docker_storage=True,
    )
    assert result["capacity_sample_gate_status"] == "failed"
    assert result["limit_checks"][expected_failure] is False


def test_guest_uptime_ratio_equal_to_configured_floor_passes():
    result = analyze(
        samples(), minimum_memory_available_bytes=1,
        minimum_volume_available_bytes=1,
        minimum_volume_available_inodes=1,
        minimum_guest_elapsed_fraction=1.0,
    )

    assert result["guest_elapsed_fraction"] == 1.0
    assert result["limit_checks"]["minimum_guest_elapsed_fraction"] is True
    assert result["capacity_sample_gate_status"] == "passed"


def test_data_quality_does_not_claim_capacity_without_limits():
    result = analyze(samples())
    assert result["window_complete"] is True
    assert result["limits_assessed"] is False
    assert result["capacity_sample_gate_status"] == "not_assessed"


def test_window_duration_uses_utc_wall_time_with_small_guest_uptime_drift():
    rows = samples()
    for index in (1, 2):
        rows[index]["sample"]["uptime_seconds"] -= 0.1 * index
        rows[index].update(interval(
            rows[index - 1],
            {"state": "observed", "sample": rows[index]["sample"]},
            PERIOD,
            observer_elapsed=PERIOD,
        ))

    result = analyze(rows, minimum_memory_available_bytes=1,
                     minimum_volume_available_bytes=1,
                     minimum_volume_available_inodes=1,
                     minimum_guest_elapsed_fraction=0.99)

    assert result["wall_elapsed_seconds"] == 120
    assert result["guest_elapsed_seconds"] == 119.8
    assert result["window_complete"] is True
    assert result["guest_elapsed_fraction"] == 0.998333333
    assert result["capacity_sample_gate_status"] == "passed"


def test_low_guest_uptime_ratio_fails_capacity_gate():
    rows = samples()
    for index in (1, 2):
        rows[index]["sample"]["uptime_seconds"] -= 30 * index
        rows[index].update(interval(
            rows[index - 1],
            {"state": "observed", "sample": rows[index]["sample"]},
            PERIOD,
            observer_elapsed=PERIOD,
        ))

    result = analyze(
        rows,
        minimum_memory_available_bytes=1,
        minimum_volume_available_bytes=1,
        minimum_volume_available_inodes=1,
        minimum_guest_elapsed_fraction=0.99,
    )

    assert result["wall_elapsed_seconds"] == 120
    assert result["guest_elapsed_fraction"] == 0.5
    assert result["limit_checks"]["minimum_guest_elapsed_fraction"] is False
    assert result["capacity_sample_gate_status"] == "failed"


def test_window_shorter_than_minimum_utc_wall_time_is_rejected():
    rows = samples()
    base_time = datetime.fromisoformat(rows[0]["observed_at"])
    for index in (1, 2):
        rows[index]["observed_at"] = (base_time + timedelta(seconds=59 * index)).isoformat()
        rows[index].update(interval(
            rows[index - 1],
            {"state": "observed", "sample": rows[index]["sample"]},
            PERIOD,
            observer_elapsed=59,
        ))

    with pytest.raises(ValueError, match="CAPACITY_WINDOW_DURATION_TOO_SHORT"):
        analyze(rows)


def test_partial_resource_floors_cannot_pass_capacity_gate():
    result = analyze(samples(), minimum_memory_available_bytes=1,
                     minimum_volume_available_bytes=1)
    assert result["limits_assessed"] is True
    assert result["required_thresholds_complete"] is False
    assert result["capacity_sample_gate_status"] == "not_assessed"


def test_complete_resource_floors_without_guest_ratio_remain_unassessed():
    result = analyze(
        samples(), minimum_memory_available_bytes=1,
        minimum_volume_available_bytes=1,
        minimum_volume_available_inodes=1,
    )

    assert result["required_thresholds_complete"] is False
    assert result["capacity_sample_gate_status"] == "not_assessed"


def test_observed_oom_fails_capacity_even_when_other_limits_pass():
    result = analyze(samples(oom_increment=1), minimum_memory_available_bytes=1)
    assert result["oom_kills_during_window"] == 1
    assert result["capacity_sample_gate_status"] == "failed"


@pytest.mark.parametrize("change", [
    lambda rows: rows.pop(),
    lambda rows: rows[1].update(continuity="observation_gap"),
    lambda rows: rows[1]["sample"].update(boot_id="00000000-0000-0000-0000-000000000002"),
    lambda rows: rows[1].update(read_bytes_per_second=999),
    lambda rows: rows[1].update(sequence=7),
])
def test_incomplete_or_inconsistent_window_is_rejected(change):
    rows = samples()
    change(rows)
    with pytest.raises(ValueError):
        analyze(rows)


def test_stopped_guest_uptime_is_rejected_as_discontinuous():
    rows = samples()
    rows[1]["sample"]["uptime_seconds"] = rows[0]["sample"]["uptime_seconds"]

    with pytest.raises(ValueError, match="CAPACITY_WINDOW_DISCONTINUITY"):
        analyze(rows)


def test_limits_fail_closed_at_the_observed_minimum():
    result = analyze(samples(), minimum_memory_available_bytes=5_801,
                     minimum_volume_available_bytes=1,
                     minimum_volume_available_inodes=1,
                     minimum_guest_elapsed_fraction=0.99)
    assert result["limit_checks"]["minimum_memory_available_bytes"] is False
    assert result["capacity_sample_gate_status"] == "failed"


def test_zero_capacity_floor_is_not_an_assessment():
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_THRESHOLD_INVALID"):
        analyze(samples(), minimum_memory_available_bytes=0)


@pytest.mark.parametrize("ratio", [0, 1.01, float("nan")])
def test_guest_elapsed_fraction_threshold_must_be_valid(ratio):
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_THRESHOLD_INVALID"):
        analyze(samples(), minimum_guest_elapsed_fraction=ratio)


def test_window_duration_cannot_be_configured_below_nominal_span():
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_ARGUMENT_INVALID"):
        analyze_capacity_window(samples(), expected_count=3, period_seconds=PERIOD,
                                minimum_duration_seconds=PERIOD - 1)


def test_cli_emits_hash_and_returns_nonzero_when_capacity_is_unassessed(tmp_path, capsys):
    path = tmp_path / "capacity.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in samples()), encoding="utf-8")
    result = main(["--input", str(path), "--expected-count", "3", "--period-seconds", "60",
                   "--minimum-duration-seconds", "120"])
    output = json.loads(capsys.readouterr().out)

    assert result == 1
    assert output["capacity_sample_gate_status"] == "not_assessed"
    assert len(output["input_sha256"]) == 64


def test_cli_passes_only_after_all_resource_floors_are_supplied(tmp_path, capsys):
    path = tmp_path / "capacity.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in samples()), encoding="utf-8")
    result = main([
        "--input", str(path), "--expected-count", "3", "--period-seconds", "60",
        "--minimum-duration-seconds", "120", "--minimum-memory-available-bytes", "5800",
        "--minimum-volume-available-bytes", "8600", "--minimum-volume-available-inodes", "760",
        "--minimum-guest-elapsed-fraction", "0.99",
    ])
    output = json.loads(capsys.readouterr().out)

    assert result == 0
    assert output["capacity_sample_gate_status"] == "passed"
    assert output["thresholds"]["minimum_volume_available_inodes"] == 760


def test_cli_stays_unassessed_when_only_guest_ratio_floor_is_missing(tmp_path, capsys):
    path = tmp_path / "capacity.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in samples()), encoding="utf-8")
    result = main([
        "--input", str(path), "--expected-count", "3", "--period-seconds", "60",
        "--minimum-duration-seconds", "120", "--minimum-memory-available-bytes", "5800",
        "--minimum-volume-available-bytes", "8600", "--minimum-volume-available-inodes", "760",
    ])
    output = json.loads(capsys.readouterr().out)

    assert result == 1
    assert output["required_thresholds_complete"] is False
    assert output["capacity_sample_gate_status"] == "not_assessed"
    assert output["thresholds_authentication"] == "caller_supplied_not_authenticated"
    assert output["input_authentication"] == "unkeyed_sha256_only"


def test_cli_require_psi_blocks_legacy_journal(tmp_path, capsys):
    path = tmp_path / "capacity.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in samples()), encoding="utf-8")
    result = main(["--input", str(path), "--expected-count", "3", "--period-seconds", "60",
                   "--minimum-duration-seconds", "120", "--require-psi"])
    assert result == 2
    assert json.loads(capsys.readouterr().err)["error"] == "CAPACITY_WINDOW_PSI_REQUIRED"


@pytest.mark.parametrize("line", [
    '{"sequence":0,"sequence":1}',
    '{"sample":{"pressure":{"cpu":{"some":{"avg10":1,"avg10":2}}}}}',
    '{"sample":{"pressure":null,"pressure":{"schema":"linux-psi-v1"}}}',
])
def test_capacity_journal_rejects_duplicate_json_keys_recursively(tmp_path, line):
    path = tmp_path / "duplicate.jsonl"
    path.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_DUPLICATE_JSON_KEY"):
        _read_rows(path)


def test_capacity_journal_reader_rejects_symlink(tmp_path):
    target = tmp_path / "target.jsonl"
    target.write_text(json.dumps({"state": "observed"}) + "\n", encoding="utf-8")
    link = tmp_path / "capacity.jsonl"
    try:
        link.symlink_to(target)
    except OSError as exc:
        pytest.skip(f"symlink creation unavailable: {exc}")
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_INPUT_INVALID"):
        _read_rows(link)


def test_capacity_journal_reader_detects_path_replacement_during_open(tmp_path, monkeypatch):
    import os
    import summarize_capacity_window

    path = tmp_path / "capacity.jsonl"
    replacement = tmp_path / "replacement.jsonl"
    moved = tmp_path / "opened.jsonl"
    path.write_text(json.dumps({"state": "observed"}) + "\n", encoding="utf-8")
    replacement.write_text(json.dumps({"state": "replacement"}) + "\n", encoding="utf-8")
    real_open = os.open

    def open_then_replace(target, flags):
        descriptor = real_open(target, flags)
        path.replace(moved)
        replacement.replace(path)
        return descriptor

    monkeypatch.setattr(summarize_capacity_window.os, "open", open_then_replace)
    with pytest.raises(ValueError, match="CAPACITY_WINDOW_INPUT_INVALID"):
        summarize_capacity_window._read_rows(path)
