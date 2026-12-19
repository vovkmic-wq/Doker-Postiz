import json
import os
from pathlib import Path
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
    assert "memory_limit_unlimited" not in result and "memory_limit_bytes" not in result
    assert "memory_events_max" not in result and "memory_swap_current_bytes" not in result
    import pytest
    with pytest.raises(ValueError, match="MISMATCH"):
        container_memory("b" * 64, 51, proc=proc, cgroups=root)


@pytest.mark.parametrize(("limit", "expected"), [("max", {"memory_limit_unlimited": True}),
                                                   ("1073741824", {"memory_limit_bytes": 1073741824})])
def test_container_memory_adds_optional_cgroup_capacity_counters(tmp_path, limit, expected):
    from guest_capacity import container_memory

    cid = "c" * 64
    group = "system.slice/docker-" + cid + ".scope"
    proc, root = tmp_path / "proc", tmp_path / "cgroups"
    current = proc / "71"
    current.mkdir(parents=True)
    (current / "cgroup").write_text("0::/" + group + "\n")
    (current / "status").write_text("VmRSS:\t20 kB\n")
    cg = root / group
    cg.mkdir(parents=True)
    for name, value in {
        "memory.stat": (
            "anon 2048\nfile 4096\ninactive_file 3072\nactive_file 1024\n"
            "shmem 512\nworkingset_refault_anon 7\nworkingset_refault_file 11\n"
        ),
        "memory.events": "oom_kill 0\nmax 2\nhigh 3\noom 1\n",
        "memory.current": "8192", "memory.peak": "16384", "memory.max": limit,
        "memory.swap.current": "2048", "cgroup.procs": "71\n",
    }.items():
        (cg / name).write_text(value)

    result = container_memory(cid, 71, proc=proc, cgroups=root)
    assert result["memory_current_bytes"] == 8192
    assert {key: result[key] for key in expected} == expected
    assert result["memory_events_max"] == 2
    assert result["memory_events_high"] == 3
    assert result["memory_events_oom"] == 1
    assert result["inactive_file_bytes"] == 3072
    assert result["active_file_bytes"] == 1024
    assert result["shmem_bytes"] == 512
    assert result["workingset_refault_anon_events"] == 7
    assert result["workingset_refault_file_events"] == 11
    assert result["memory_swap_current_bytes"] == 2048


@pytest.mark.parametrize("cpu_full", ["", "full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n"])
def test_guest_pressure_reader_collects_complete_linux_proc_series(tmp_path, cpu_full):
    from guest_capacity import read_pressure

    (tmp_path / "cpu").write_text("some avg10=1.00 avg60=2.00 avg300=3.00 total=11\n" + cpu_full)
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
    docker = {
        "data_root": guest_capacity.A22N_MOUNT + "/docker",
        "mountpoint": guest_capacity.A22N_MOUNT,
        "device": legacy["device"], "available_bytes": 1, "available_inodes": 1,
    }
    monkeypatch.setattr(guest_capacity, "docker_storage_sample", lambda: dict(docker))
    monkeypatch.setattr(guest_capacity, "containerd_storage_sample", lambda: {
        "data_root": guest_capacity.A22N_MOUNT + "/containerd",
        "mountpoint": guest_capacity.A22N_MOUNT,
        "device": legacy["device"], "available_bytes": 1, "available_inodes": 1,
    })
    monkeypatch.setattr(guest_capacity, "_docker_mount_identity",
                        lambda _mount: (guest_capacity.A22N_MOUNT, guest_capacity.A22N_MOUNT_UUID))
    assert guest_capacity.read_sample("unused") == legacy
    assert guest_capacity.read_a22n_sample(guest_capacity.A22N_MOUNT)["docker_storage"]["available_bytes"] == 1


def test_a22n_storage_validation_requires_containerd_on_same_filesystem():
    import guest_capacity

    storage = {
        "data_root": guest_capacity.A22N_MOUNT + "/docker",
        "mountpoint": guest_capacity.A22N_MOUNT,
        "device": "8:32", "available_bytes": 1024, "available_inodes": 99,
        "containerd": {"data_root": "/var/lib/containerd", "mountpoint": "/", "device": "8:1"},
    }
    with pytest.raises(ValueError, match="CAPACITY_DOCKER_ROOT_INVALID"):
        guest_capacity.validate_a22n_container_storage(storage)


@pytest.mark.parametrize("field", [
    "data_root", "mountpoint", "containerd.data_root", "containerd.mountpoint",
])
def test_a22n_storage_validation_rejects_parent_path_segments(field):
    import guest_capacity

    storage = {
        "data_root": guest_capacity.A22N_MOUNT + "/docker",
        "mountpoint": guest_capacity.A22N_MOUNT,
        "device": "8:32", "available_bytes": 1024, "available_inodes": 99,
        "containerd": {
            "data_root": guest_capacity.A22N_MOUNT + "/containerd",
            "mountpoint": guest_capacity.A22N_MOUNT, "device": "8:32",
        },
    }
    value = (guest_capacity.A22N_MOUNT + "/../outside"
             if field.endswith("data_root") else guest_capacity.A22N_MOUNT + "/..")
    if field.startswith("containerd."):
        storage["containerd"][field.split(".", 1)[1]] = value
    else:
        storage[field] = value
    with pytest.raises(ValueError, match="CAPACITY_DOCKER_ROOT_INVALID"):
        guest_capacity.validate_a22n_container_storage(storage)


def test_containerd_root_resolution_accepts_only_live_root_argument_forms():
    import guest_capacity

    executable = Path("/usr/bin/containerd").resolve()
    assert guest_capacity._containerd_root_argument([str(executable)], executable) is None
    assert guest_capacity._containerd_root_argument(
        [str(executable), "--root", "/srv/containerd"], executable,
    ) == "/srv/containerd"
    assert guest_capacity._containerd_root_argument(
        [str(executable), "--root=/srv/containerd"], executable,
    ) == "/srv/containerd"
    with pytest.raises(ValueError, match="CAPACITY_CONTAINERD_PROCESS_ARGS_UNSUPPORTED"):
        guest_capacity._containerd_root_argument(
            [str(executable), "--config", "/etc/containerd/config.toml"], executable,
        )


@pytest.mark.parametrize("raw,expected", [
    ("root = '/var/lib/containerd'\n", "/var/lib/containerd"),
    ("root = 'relative/path'\n", None),
    ("invalid = [\n", None),
])
def test_containerd_config_root_is_canonical_or_rejected(raw, expected):
    import guest_capacity

    if expected is None:
        with pytest.raises(ValueError, match="CAPACITY_CONTAINERD_(ROOT|CONFIG)_INVALID"):
            guest_capacity._containerd_config_root(raw)
    else:
        assert guest_capacity._containerd_config_root(raw) == expected


def test_containerd_import_directory_state_detects_added_override(tmp_path):
    import guest_capacity

    directory = tmp_path / "conf.d"
    assert guest_capacity._containerd_include_state(directory)["exists"] is False
    directory.mkdir()
    before = guest_capacity._containerd_include_state(directory)
    (directory / "storage.toml").write_text("root = '/srv/containerd'\n", encoding="utf-8")
    after = guest_capacity._containerd_include_state(directory)
    assert before != after
    assert after["files"] == ("storage.toml",)


def test_containerd_process_start_ticks_read_proc_stat_with_parenthesis_in_name(tmp_path):
    import guest_capacity

    process_dir = tmp_path / "containerd"
    process_dir.mkdir()
    (process_dir / "stat").write_text(
        "123 (containerd (worker)) S " + " ".join(str(value) for value in range(4, 23)),
        encoding="ascii",
    )
    assert guest_capacity._containerd_process_start_ticks(process_dir) == 22


@pytest.mark.skipif(os.name != "posix", reason="active containerd identity uses Linux /proc and systemd")
def test_containerd_storage_sample_rechecks_active_process_after_filesystem_sample(tmp_path, monkeypatch):
    import guest_capacity

    binary = tmp_path / "containerd"
    binary.write_text("synthetic executable identity", encoding="ascii")
    root = tmp_path / "containerd-data"
    root.mkdir()
    process_dir = tmp_path / "proc" / "1234"
    process_dir.mkdir(parents=True)
    (process_dir / "exe").symlink_to(binary)
    cmdline = f"{binary}\0--root\0{root}\0".encode()
    (process_dir / "cmdline").write_bytes(cmdline)
    (process_dir / "stat").write_text(
        "123 (containerd) S " + " ".join(str(value) for value in range(4, 23)), encoding="ascii",
    )

    def command_run(command, **_kwargs):
        if command == ["systemctl", "is-active", "containerd"]:
            return CompletedProcess(command, 0, b"active\n", b"")
        if command == ["systemctl", "show", "--property=MainPID", "--value", "containerd"]:
            return CompletedProcess(command, 0, b"1234\n", b"")
        raise AssertionError(f"unexpected process command: {command!r}")

    monkeypatch.setattr(guest_capacity.os.path, "ismount", lambda path: Path(path) == root)

    def change_process_generation(*, root_path):
        (process_dir / "stat").write_text(
            "123 (containerd) S " + " ".join(str(value) for value in range(4, 23))[:-2] + " 23",
            encoding="ascii",
        )
        return {"data_root": str(root_path), "mountpoint": str(root), "device": "8:32",
                "available_bytes": 1024, "available_inodes": 100}

    monkeypatch.setattr(guest_capacity, "docker_storage_sample", change_process_generation)
    with pytest.raises(ValueError, match="CAPACITY_CONTAINERD_PROCESS_CHANGED"):
        guest_capacity.containerd_storage_sample(
            command_run=command_run, proc_root=tmp_path / "proc", which=lambda _name: str(binary),
        )


def test_missing_data_mount_blocks_a22n_before_docker_query(tmp_path, monkeypatch):
    import guest_capacity

    called = False

    def docker_info(*_args, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("Docker must not be queried when the data volume is absent")

    monkeypatch.setattr(guest_capacity.os.path, "ismount", lambda _path: False)
    with pytest.raises(ValueError, match="CAPACITY_DATA_VOLUME_NOT_MOUNTED"):
        guest_capacity.read_a22n_sample(guest_capacity.A22N_MOUNT)
    assert called is False


def _a22n_capacity_fakes(monkeypatch, *, docker_mount, docker_device,
                         data_root, mount_identity):
    import guest_capacity

    base = sample()
    base["device"] = "8:32"
    storage = {
        "data_root": data_root, "mountpoint": docker_mount,
        "device": docker_device, "available_bytes": 1024, "available_inodes": 99,
    }
    monkeypatch.setattr(guest_capacity, "read_sample", lambda _volume: dict(base))
    monkeypatch.setattr(guest_capacity, "docker_storage_sample", lambda: dict(storage))
    monkeypatch.setattr(guest_capacity, "containerd_storage_sample", lambda: {
        "data_root": docker_mount.rstrip("/") + "/containerd",
        "mountpoint": docker_mount,
        "device": docker_device, "available_bytes": 1024, "available_inodes": 99,
    })
    monkeypatch.setattr(guest_capacity, "_docker_mount_identity", lambda _mount: mount_identity)
    return guest_capacity


def test_a22n_rejects_docker_root_on_root_filesystem(monkeypatch):
    module = _a22n_capacity_fakes(
        monkeypatch, docker_mount="/", docker_device="8:1", data_root="/var/lib/docker",
        mount_identity=("/", "root-fs-uuid"),
    )
    with pytest.raises(ValueError, match="CAPACITY_A22N_DOCKER_MOUNT_MISMATCH"):
        module.read_a22n_sample(module.A22N_MOUNT)


def test_a22n_accepts_docker_root_on_exact_pinned_dedicated_mount(monkeypatch):
    import guest_capacity

    module = _a22n_capacity_fakes(
        monkeypatch, docker_mount=guest_capacity.A22N_MOUNT, docker_device="8:32",
        data_root=guest_capacity.A22N_MOUNT + "/docker", mount_identity=(
            guest_capacity.A22N_MOUNT, guest_capacity.A22N_MOUNT_UUID,
        ),
    )
    result = module.read_a22n_sample(module.A22N_MOUNT)
    assert result["docker_storage"]["mountpoint"] == module.A22N_MOUNT
    assert result["docker_storage"]["device"] == result["device"]
    assert result["docker_storage"]["containerd"]["mountpoint"] == module.A22N_MOUNT


def test_a22n_rejects_unavailable_containerd_service(monkeypatch):
    import guest_capacity

    monkeypatch.setattr(guest_capacity.subprocess, "run", lambda *_args, **_kwargs: CompletedProcess([], 3, b"inactive\n", b""))
    with pytest.raises(ValueError, match="CAPACITY_CONTAINERD_UNAVAILABLE"):
        guest_capacity.containerd_storage_sample()


def test_a22n_rejects_containerd_root_on_root_filesystem(monkeypatch):
    import guest_capacity

    module = _a22n_capacity_fakes(
        monkeypatch, docker_mount=guest_capacity.A22N_MOUNT, docker_device="8:32",
        data_root=guest_capacity.A22N_MOUNT + "/docker",
        mount_identity=(guest_capacity.A22N_MOUNT, guest_capacity.A22N_MOUNT_UUID),
    )
    monkeypatch.setattr(module, "containerd_storage_sample", lambda: {
        "data_root": "/var/lib/containerd", "mountpoint": "/", "device": "8:1",
        "available_bytes": 1024, "available_inodes": 99,
    })
    with pytest.raises(ValueError, match="CAPACITY_A22N_CONTAINERD_MOUNT_MISMATCH"):
        module.read_a22n_sample(module.A22N_MOUNT)


def test_a22n_mount_pins_match_external_observer_constants():
    import a22n_external_observer
    import guest_capacity

    assert guest_capacity.A22N_MOUNT == a22n_external_observer.MOUNT
    assert guest_capacity.A22N_MOUNT_UUID == a22n_external_observer.MOUNT_UUID


def test_a22n_rejects_production_mount_override():
    import guest_capacity

    with pytest.raises(ValueError, match="CAPACITY_A22N_MOUNT_PIN_INVALID"):
        guest_capacity.read_a22n_sample(guest_capacity.A22N_MOUNT, expected_mount="/")


@pytest.mark.parametrize("stdout", [
    b"/srv/max-postiz-e1 7d98e85c-89b0-427d-a602-e6918991106c\n",
])
def test_findmnt_identity_reader_accepts_only_exact_single_target(stdout, monkeypatch):
    import guest_capacity

    seen = []

    def run(argv, **kwargs):
        seen.append((argv, kwargs))
        return CompletedProcess(argv, 0, stdout, b"ignored diagnostic")

    monkeypatch.setattr(guest_capacity.subprocess, "run", run)
    assert guest_capacity._docker_mount_identity(guest_capacity.A22N_MOUNT) == (
        guest_capacity.A22N_MOUNT, guest_capacity.A22N_MOUNT_UUID,
    )
    assert seen[0][0] == [
        "findmnt", "--noheadings", "--raw", "--output", "TARGET,UUID",
        "--target", guest_capacity.A22N_MOUNT,
    ]
    assert seen[0][1]["timeout"] == 5


@pytest.mark.parametrize("stdout", [
    b"/srv/max-postiz-e1\n",
    b"/srv/max-postiz-e1 7d98e85c-89b0-427d-a602-e6918991106c\n/extra uuid\n",
    b"/srv/../srv/max-postiz-e1 7d98e85c-89b0-427d-a602-e6918991106c\n",
])
def test_findmnt_identity_reader_rejects_malformed_or_ambiguous(stdout, monkeypatch):
    import guest_capacity

    monkeypatch.setattr(guest_capacity.subprocess, "run", lambda argv, **kwargs: CompletedProcess(argv, 0, stdout, b""))
    with pytest.raises(ValueError, match="CAPACITY_A22N_DOCKER_MOUNT_IDENTITY_INVALID"):
        guest_capacity._docker_mount_identity(guest_capacity.A22N_MOUNT)


@pytest.mark.parametrize("mount_identity,error", [
    (None, "CAPACITY_A22N_DOCKER_MOUNT_IDENTITY_UNAVAILABLE"),
    (("/srv/max-postiz-e1", "00000000-0000-0000-0000-000000000000"),
     "CAPACITY_A22N_DOCKER_MOUNT_UUID_MISMATCH"),
    (("/srv", "7d98e85c-89b0-427d-a602-e6918991106c"),
     "CAPACITY_A22N_DOCKER_MOUNT_MISMATCH"),
])
def test_a22n_missing_or_replaced_docker_mount_fails_closed(monkeypatch, mount_identity, error):
    import guest_capacity

    def mount_probe(_mount):
        if mount_identity is None:
            raise ValueError("CAPACITY_A22N_DOCKER_MOUNT_IDENTITY_UNAVAILABLE")
        return mount_identity

    module = _a22n_capacity_fakes(
        monkeypatch, docker_mount=guest_capacity.A22N_MOUNT, docker_device="8:32",
        data_root=guest_capacity.A22N_MOUNT + "/docker", mount_identity=mount_identity,
    )
    monkeypatch.setattr(module, "_docker_mount_identity", mount_probe)
    with pytest.raises(ValueError, match=error):
        module.read_a22n_sample(module.A22N_MOUNT)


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
