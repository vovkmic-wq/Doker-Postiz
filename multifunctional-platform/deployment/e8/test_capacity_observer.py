import json
import os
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


def test_guest_pressure_reader_collects_complete_linux_proc_series(tmp_path):
    from guest_capacity import read_pressure

    (tmp_path / "cpu").write_text("some avg10=1.00 avg60=2.00 avg300=3.00 total=11\n")
    (tmp_path / "memory").write_text(
        "some avg10=4.00 avg60=5.00 avg300=6.00 total=22\n"
        "full avg10=0.10 avg60=0.20 avg300=0.30 total=33\n"
    )
    (tmp_path / "io").write_text(
        "some avg10=7.00 avg60=8.00 avg300=9.00 total=44\n"
        "full avg10=0.40 avg60=0.50 avg300=0.60 total=55\n"
    )
    result = read_pressure(tmp_path)
    assert result["cpu"]["some"]["avg10"] == 1
    assert result["memory"]["full"]["total_us"] == 33
    assert result["io"]["some"]["avg300"] == 9


@pytest.mark.skipif(os.name != "posix", reason="Docker storage sampler reads Linux filesystem metadata")
def test_docker_storage_sample_reads_only_daemon_root_mount_and_free_counters(tmp_path, monkeypatch):
    import guest_capacity

    root = tmp_path / "docker-root"
    root.mkdir()
    calls = []

    def docker_info(command, **kwargs):
        calls.append((command, kwargs))
        return CompletedProcess(command, 0, (str(root) + "\n").encode(), b"")

    monkeypatch.setattr(guest_capacity.os.path, "ismount", lambda path: str(path) == str(root))
    monkeypatch.setattr(guest_capacity.os, "major", lambda _device: 8, raising=False)
    monkeypatch.setattr(guest_capacity.os, "minor", lambda _device: 1, raising=False)
    fs = type("Statvfs", (), {"f_bavail": 20, "f_frsize": 1024, "f_favail": 30})()
    result = guest_capacity.docker_storage_sample(
        docker_info=docker_info, open_directory=lambda *_: 77,
        fstat_fd=lambda _fd: root.stat(), statvfs_path=lambda _path: fs,
        close_fd=lambda _fd: None,
    )
    assert result["data_root"] == str(root)
    assert result["mountpoint"] == str(root)
    assert result["available_bytes"] == 20 * 1024 and result["available_inodes"] == 30
    assert len(calls) == 1 and calls[0][0][-2:] == ["--format", "{{.DockerRootDir}}"]
    assert calls[0][1]["timeout"] == 5


def test_docker_storage_sample_rejects_noncanonical_root_and_keeps_legacy_schema(tmp_path, monkeypatch):
    import guest_capacity

    root = tmp_path / "docker-root"
    root.mkdir()
    monkeypatch.setattr(guest_capacity.os.path, "ismount", lambda _path: True)
    with pytest.raises(ValueError, match="CAPACITY_DOCKER_ROOT_INVALID"):
        guest_capacity.validate_docker_storage({
            "data_root": "/var//lib/docker", "mountpoint": "/", "device": "8:1",
            "available_bytes": 1, "available_inodes": 1,
        })
    legacy = sample()
    monkeypatch.setattr(guest_capacity, "read_sample", lambda _volume: dict(legacy))
    monkeypatch.setattr(guest_capacity, "docker_storage_sample", lambda: {"available_bytes": 1})
    assert guest_capacity.read_sample("unused") == legacy
    assert guest_capacity.read_a22n_sample("unused")["docker_storage"]["available_bytes"] == 1


def test_missing_data_mount_blocks_a22n_before_docker_query(tmp_path, monkeypatch):
    import guest_capacity

    called = False

    def docker_info(*_args, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("Docker must not be queried when the data volume is absent")

    monkeypatch.setattr(guest_capacity.os.path, "ismount", lambda _path: False)
    with pytest.raises(ValueError, match="CAPACITY_DATA_VOLUME_NOT_MOUNTED"):
        guest_capacity.read_a22n_sample(tmp_path)
    assert called is False


@pytest.mark.parametrize("mode", ["nonzero", "timeout", "malformed"])
def test_docker_info_failure_or_malformed_root_fails_closed(mode):
    import guest_capacity

    def docker_info(*_args, **_kwargs):
        if mode == "timeout":
            raise TimeoutExpired("docker info", 5)
        if mode == "nonzero":
            return CompletedProcess([], 1, b"", b"private diagnostic")
        return CompletedProcess([], 0, b"/var/lib/docker\n/extra\n", b"")

    expected = "CAPACITY_DOCKER_ROOT_UNAVAILABLE" if mode != "malformed" else "CAPACITY_DOCKER_ROOT_INVALID"
    with pytest.raises(ValueError, match=expected):
        guest_capacity.docker_storage_sample(docker_info=docker_info)


def test_docker_storage_sample_fails_closed_if_root_path_changes_during_measurement(tmp_path, monkeypatch):
    import guest_capacity

    root = tmp_path / "docker-root"
    root.mkdir()
    original = root.stat()
    fs = type("Statvfs", (), {"f_bavail": 1, "f_frsize": 1024, "f_favail": 1})()

    def replace_path(_path):
        root.rename(tmp_path / "old-docker-root")
        root.mkdir()
        return fs

    monkeypatch.setattr(guest_capacity.os.path, "ismount", lambda path: str(path) == str(root))
    with pytest.raises(ValueError, match="CAPACITY_DOCKER_ROOT_CHANGED"):
        guest_capacity.docker_storage_sample(
            root_path=root, open_directory=lambda *_: 77,
            fstat_fd=lambda _fd: original, statvfs_path=replace_path,
            close_fd=lambda _fd: None,
        )


@pytest.mark.parametrize("error", [FileNotFoundError(), ValueError("bad PSI"), UnicodeDecodeError("ascii", b"x", 0, 1, "bad")])
def test_optional_pressure_preserves_legacy_counters_when_psi_is_unavailable_or_malformed(monkeypatch, error):
    import guest_capacity

    monkeypatch.setattr(guest_capacity, "read_pressure", lambda: (_ for _ in ()).throw(error))
    assert guest_capacity.optional_pressure() is None
    counters = {"memory_available_bytes": 128, "oom_kills": 0}
    assert guest_capacity.add_optional_pressure(counters) == counters


@pytest.mark.parametrize("cpu_line", [
    "some avg10=1 avg60=2 avg300=3 total=4 garbage\n",
    "some avg10=1 avg10=2 avg60=2 avg300=3 total=4\n",
    "some avg10=1=oops avg60=2 avg300=3 total=4\n",
    "some avg10=1 avg60=2 avg300=3 total=4 extra=5\n",
])
def test_guest_pressure_reader_rejects_malformed_or_duplicate_fields(tmp_path, cpu_line):
    from guest_capacity import read_pressure
    import pytest

    (tmp_path / "cpu").write_text(cpu_line)
    (tmp_path / "memory").write_text(
        "some avg10=1 avg60=2 avg300=3 total=4\nfull avg10=1 avg60=2 avg300=3 total=4\n"
    )
    (tmp_path / "io").write_text(
        "some avg10=1 avg60=2 avg300=3 total=4\nfull avg10=1 avg60=2 avg300=3 total=4\n"
    )
    with pytest.raises(ValueError, match="CAPACITY_PSI_INVALID"):
        read_pressure(tmp_path)
