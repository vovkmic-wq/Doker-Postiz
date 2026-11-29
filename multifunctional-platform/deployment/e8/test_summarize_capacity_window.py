from datetime import datetime, timedelta, timezone
import json

import pytest

from capacity_observer import interval
from summarize_capacity_window import analyze_capacity_window, main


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
