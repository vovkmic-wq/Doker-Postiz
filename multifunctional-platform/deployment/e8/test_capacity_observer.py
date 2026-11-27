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


def test_cpu_use_handles_old_samples_and_counter_discontinuity():
    old = {"state": "observed", "sample": {**sample(), "cpu_total_ticks": 100, "cpu_idle_ticks": 30}}
    current = {"state": "observed", "sample": {**sample(), "uptime_seconds": 120,
                                               "cpu_total_ticks": 200, "cpu_idle_ticks": 55}}
    assert observer.interval(old, current, 60)["cpu_busy_percent"] == 75
    current["sample"]["cpu_idle_ticks"] = 10
    assert "cpu_busy_percent" not in observer.interval(old, current, 60)
    assert "cpu_busy_percent" not in observer.interval({"state": "observed", "sample": sample()}, current, 60)


def test_probe_validates_optional_cpu_ticks(monkeypatch):
    raw = {**sample(), "cpu_total_ticks": 10, "cpu_idle_ticks": 5}
    monkeypatch.setattr(observer.subprocess, "run", lambda *a, **k: CompletedProcess([], 0, json.dumps(raw).encode()))
    assert observer.probe(["synthetic"], 2)["sample"]["cpu_idle_ticks"] == 5
    del raw["cpu_total_ticks"]
    assert observer.probe(["synthetic"], 2)["state"] == "invalid_sample"


def test_swap_io_is_measured_separately_from_data_volume_io(monkeypatch):
    raw = {**sample(), "swap_total_bytes": 8192, "swap_free_bytes":4096,
           "swap_in_bytes":4096, "swap_out_bytes":8192}
    monkeypatch.setattr(observer.subprocess, "run", lambda *a, **kw: CompletedProcess([], 0, json.dumps(raw).encode()))
    old = observer.probe(["sample"], 2)
    raw.update(uptime_seconds=120, swap_free_bytes=0, swap_out_bytes=8192 + 60 * 4096)
    new = observer.probe(["sample"], 2)
    delta = observer.interval(old, new, 60)
    assert delta["swap_out_bytes_per_second"] == 4096 and delta["swap_in_bytes_per_second"] == 0
    assert delta["written_bytes_per_second"] == 0
    assert "swap_out_bytes_per_second" not in observer.interval({"state":"observed","sample":sample()}, new, 60)
    assert "swap_out_bytes_per_second" not in observer.interval(old, new, 60, observer_elapsed=120)
    new["sample"]["swap_out_bytes"] = 0
    assert observer.interval(old, new, 60) == {"continuity":"counter_reset"}
    raw["swap_free_bytes"] = 16384
    assert observer.probe(["sample"], 2)["state"] == "invalid_sample"
    del raw["swap_free_bytes"]
    assert observer.probe(["sample"], 2)["state"] == "invalid_sample"

def test_container_memory_excludes_gone_and_reassigned_processes(tmp_path):
    from guest_capacity import container_memory

    cid = "a" * 64
    group = "system.slice/docker-" + cid + ".scope"
    proc, root = tmp_path / "proc", tmp_path / "cgroups"
    for pid, name in (("51", group), ("53", "other")):
        current = proc / pid
        current.mkdir(parents=True)
        (current / "cgroup").write_text("0::/" + name + "\n")
        (current / "status").write_text("VmRSS:\t12 kB\n")
    cg = root / group
    cg.mkdir(parents=True)
    for name, value in {
        "memory.stat": "anon 1024\nfile 25\n", "memory.events": "oom_kill 0\n",
        "memory.current": "20480", "memory.peak": "45056", "cgroup.procs": "51\n52\n53\n",
    }.items():
        (cg / name).write_text(value)
    result = container_memory(cid, 51, proc=proc, cgroups=root)
    assert result["rss_processes"] == 1 and result["rss_sum_bytes"] == 12 * 1024
    assert result["memory_peak_bytes"] == 45056 and result["oom_kills"] == 0
    import pytest
    with pytest.raises(ValueError, match="MISMATCH"):
        container_memory("b" * 64, 51, proc=proc, cgroups=root)
