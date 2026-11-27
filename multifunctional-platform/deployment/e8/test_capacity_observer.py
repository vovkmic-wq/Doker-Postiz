import json
from subprocess import CompletedProcess, TimeoutExpired

import pytest

import capacity_observer as observer


def sample():
    return {
        "schema": "linux-capacity-v1",
        "boot_id": "00000000-0000-0000-0000-000000000001", "device": "8:32",
        "uptime_seconds": 60.0, "oom_kills": 1, "volume_read_bytes": 6000,
        "volume_written_bytes": 3000, "memory_available_bytes": 2048,
        "memory_total_bytes": 8192, "volume_available_bytes": 9000, "volume_available_inodes": 10,
    }


def test_probe_drops_unknown_fields_and_does_not_copy_diagnostics(monkeypatch):
    raw = {**sample(), "extra": "private"}
    monkeypatch.setattr(observer.subprocess, "run", lambda *a, **k: CompletedProcess([], 0, json.dumps(raw).encode()))
    result = observer.probe(["synthetic"], 2)
    assert result["state"] == "observed" and "extra" not in result["sample"]
    raw["device"] = "unexpected text"
    assert observer.probe(["synthetic"], 2) == {"state": "invalid_sample"}


def test_timeout_is_recorded_separately_from_zero_counters(monkeypatch):
    def timeout(*args, **kwargs):
        raise TimeoutExpired("synthetic", 2)
    monkeypatch.setattr(observer.subprocess, "run", timeout)
    current = observer.probe(["synthetic"], 2)
    assert current == {"state": "probe_unavailable"}
    assert observer.interval({"state": "observed", "sample": sample()}, current, 60) == {}


@pytest.mark.parametrize(("changes", "state"), [
    ({"boot_id": "other"}, "reboot"), ({"volume_read_bytes": 100}, "counter_reset"),
    ({"uptime_seconds": 300}, "observation_gap"),
])
def test_counter_rates_require_contiguous_samples(changes, state):
    older = {"state": "observed", "sample": sample()}
    newer = {"state": "observed", "sample": {**sample(), "uptime_seconds": 120, **changes}}
    result = observer.interval(older, newer, 60)
    assert result["continuity"] == state and "read_bytes_per_second" not in result


def test_contiguous_observations_report_deltas_and_reclaimable_capacity():
    older = {"state": "observed", "sample": sample()}
    newer = {"state": "observed", "sample": {**sample(), "uptime_seconds": 120,
             "volume_read_bytes": 6600, "oom_kills": 2}}
    result = observer.interval(older, newer, 60)
    assert result == {"continuity": "continuous", "elapsed_seconds": 60,
                      "oom_kills": 1, "read_bytes_per_second": 10, "written_bytes_per_second": 0}


def test_guest_clock_alone_cannot_hide_an_external_observation_gap():
    older = {"state": "observed", "sample": sample()}
    newer = {"state": "observed", "sample": {**sample(), "uptime_seconds": 120}}
    assert observer.interval(older, newer, 60, observer_elapsed=180) == {
        "continuity": "observation_gap", "elapsed_seconds": 60, "observer_elapsed_seconds": 180,
    }
