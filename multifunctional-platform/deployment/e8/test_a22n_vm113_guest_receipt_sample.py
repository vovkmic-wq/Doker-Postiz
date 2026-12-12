"""Synthetic tests for the read-only VM113 receipt sample helper."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from types import SimpleNamespace

import pytest

from a22n_compose_fd_probe import ComposeFDProbeError
from a22n_vm113_guest_receipt_sample import (
    GuestReceiptSampleError,
    collect_vm113_guest_receipt_sample,
    _measure_filesystem,
)
import a22n_vm113_guest_receipt_sample as sample_module


BOOT_ID = "00000000-0000-0000-0000-000000000113"
PEER = {"socket_peer_pid": 42, "socket_peer_uid": 0, "socket_peer_gid": 0}
DAEMON_ID = "synthetic-vm113-daemon"
DATA_ROOT = "/srv/max-postiz-e1/docker"
NETWORKS = ["news-profile-control", "news-profile-default"]
FILESYSTEMS = [
    {
        "paths": ["/"], "mountpoint": "/",
        "mount_uuid": "00000000-0000-0000-0000-000000000001", "device": "8:1",
        "minimum_available_bytes": 100, "minimum_available_inodes": 10,
    },
    {
        "paths": [DATA_ROOT], "mountpoint": "/srv/max-postiz-e1",
        "mount_uuid": "00000000-0000-0000-0000-000000000032", "device": "8:32",
        "minimum_available_bytes": 200, "minimum_available_inodes": 20,
    },
]
NETWORK_IDS = {NETWORKS[0]: "1" * 64, NETWORKS[1]: "2" * 64}


def _collector(*, network_reader=None, daemon_identity=None, docker_json_reader=None, filesystem_reader=None,
               socket_context=None):
    identity_fn = daemon_identity or (
        lambda fd, expected_peer=None, timeout=None, deadline=None: {"daemon_id": DAEMON_ID, **PEER}
    )
    info_fn = docker_json_reader or (
        lambda fd, endpoint, expected_peer=None, timeout=None, deadline=None: (
            {"ID": DAEMON_ID, "DockerRootDir": DATA_ROOT}, PEER,
        )
    )
    network_fn = network_reader or (
        lambda fd, key, name, expected_peer=None, timeout=None, deadline=None: {"id": NETWORK_IDS[name]}
    )
    fs_fn = filesystem_reader or (
        lambda mountpoint, _paths, remaining_timeout=None: {
            "mountpoint": mountpoint,
            "mount_uuid": next(row["mount_uuid"] for row in FILESYSTEMS if row["mountpoint"] == mountpoint),
            "device": next(row["device"] for row in FILESYSTEMS if row["mountpoint"] == mountpoint),
            "available_bytes": 5000,
            "available_inodes": 500,
        }
    )

    if socket_context is None:
        @contextmanager
        def socket_context(_path, *, deadline=None):
            yield 7, {"boot_id": BOOT_ID, **PEER, "daemon_id": DAEMON_ID}

    return sample_module._collect_with_test_dependencies(
        network_names=list(NETWORKS), expected_filesystems=deepcopy(FILESYSTEMS),
        capacity_reader=lambda: {"boot_id": BOOT_ID},
        socket_context=socket_context,
        daemon_identity_reader=identity_fn,
        docker_json_reader=info_fn,
        network_reader=network_fn,
        filesystem_reader=fs_fn,
    )


def test_guest_sample_returns_exact_read_only_v3_sample_and_network_ids():
    result = _collector()
    assert result["runtime_authorized"] is False
    assert result["network_ids"] == NETWORK_IDS
    assert result["sample"] == {
        "guest": {"vmid": 113, "boot_id": BOOT_ID},
        "docker": {"daemon_id": DAEMON_ID, "data_root": DATA_ROOT},
        "filesystems": [
            {"paths": ["/"], "mountpoint": "/", "mount_uuid": FILESYSTEMS[0]["mount_uuid"],
             "device": "8:1", "available_bytes": 5000, "available_inodes": 500},
            {"paths": [DATA_ROOT], "mountpoint": "/srv/max-postiz-e1",
             "mount_uuid": FILESYSTEMS[1]["mount_uuid"], "device": "8:32",
             "available_bytes": 5000, "available_inodes": 500},
        ],
    }


def test_public_collector_rejects_dependency_injection():
    with pytest.raises(TypeError):
        collect_vm113_guest_receipt_sample(
            network_names=list(NETWORKS), expected_filesystems=deepcopy(FILESYSTEMS),
            capacity_reader=lambda: pytest.fail("public collector must not accept this seam"),
        )


def test_guest_sample_reads_each_network_twice_and_rejects_id_change():
    seen = []

    def changing_network(_fd, _key, name, expected_peer=None, timeout=None, deadline=None):
        seen.append((name, expected_peer))
        index = sum(current == name for current, _ in seen)
        return {"id": ("a" if index == 1 else "b") * 64}

    with pytest.raises(GuestReceiptSampleError, match="A22N_GUEST_SAMPLE_NETWORKS_CHANGED"):
        _collector(network_reader=changing_network)
    assert [name for name, _peer in seen] == [NETWORKS[0], NETWORKS[1], NETWORKS[0], NETWORKS[1]]
    assert all(peer == PEER for _name, peer in seen)


def test_guest_sample_measures_filesystems_while_socket_is_held():
    held = False

    @contextmanager
    def socket_context(_path, *, deadline=None):
        nonlocal held
        held = True
        try:
            yield 7, {"boot_id": BOOT_ID, **PEER, "daemon_id": DAEMON_ID}
        finally:
            held = False

    def filesystem_reader(mountpoint, _paths, remaining_timeout=None):
        assert held
        row = next(row for row in FILESYSTEMS if row["mountpoint"] == mountpoint)
        return {
            "mountpoint": mountpoint, "mount_uuid": row["mount_uuid"], "device": row["device"],
            "available_bytes": 5000, "available_inodes": 500,
        }

    _collector(socket_context=socket_context, filesystem_reader=filesystem_reader)
    assert held is False


@pytest.mark.parametrize(
    ("change", "expected_error"),
    [
        ("network", "A22N_GUEST_SAMPLE_NETWORKS_CHANGED"),
        ("daemon", "A22N_GUEST_SAMPLE_DOCKER_IDENTITY_CHANGED"),
    ],
)
def test_guest_sample_rejects_docker_identity_change_during_filesystem_sampling(change, expected_error):
    filesystem_started = False

    def filesystem_reader(mountpoint, _paths, remaining_timeout=None):
        nonlocal filesystem_started
        filesystem_started = True
        row = next(row for row in FILESYSTEMS if row["mountpoint"] == mountpoint)
        return {
            "mountpoint": mountpoint, "mount_uuid": row["mount_uuid"], "device": row["device"],
            "available_bytes": 5000, "available_inodes": 500,
        }

    def network_reader(_fd, _key, name, expected_peer=None, timeout=None, deadline=None):
        value = "c" * 64 if change == "network" and filesystem_started else NETWORK_IDS[name]
        return {"id": value}

    def daemon_identity(_fd, expected_peer=None, timeout=None, deadline=None):
        identity = DAEMON_ID
        if change == "daemon" and filesystem_started:
            identity = "changed-synthetic-daemon"
        return {"daemon_id": identity, **PEER}

    with pytest.raises(GuestReceiptSampleError, match=expected_error):
        _collector(
            filesystem_reader=filesystem_reader,
            network_reader=network_reader,
            daemon_identity=daemon_identity,
        )


def test_guest_sample_rejects_peer_change():
    seen = 0

    def changing_identity(_fd, expected_peer=None, timeout=None, deadline=None):
        nonlocal seen
        seen += 1
        return {"daemon_id": DAEMON_ID, **(PEER if seen < 3 else {**PEER, "socket_peer_pid": 43})}

    with pytest.raises(GuestReceiptSampleError, match="A22N_GUEST_SAMPLE_DOCKER_IDENTITY_CHANGED"):
        _collector(daemon_identity=changing_identity)


def test_guest_sample_rejects_mount_uuid_or_device_drift():
    def wrong_mount(mountpoint, _paths, remaining_timeout=None):
        return {
            "mountpoint": mountpoint, "mount_uuid": "00000000-0000-0000-0000-000000000099",
            "device": "8:32", "available_bytes": 5000, "available_inodes": 500,
        }

    with pytest.raises(GuestReceiptSampleError, match="A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_MISMATCH"):
        _collector(filesystem_reader=wrong_mount)


def test_guest_sample_rejects_unknown_network():
    def unknown(_fd, _key, _name, expected_peer=None, timeout=None, deadline=None):
        raise ComposeFDProbeError("A22N_COMPOSE_FD_NETWORK_INVALID")

    with pytest.raises(GuestReceiptSampleError, match="A22N_COMPOSE_FD_NETWORK_INVALID"):
        _collector(network_reader=unknown)


@pytest.mark.parametrize("names", [
    [], ["News"], ["bad name"], ["news", "news"], ["news-profile-default", "news-profile-control"],
    [f"n{index}" for index in range(33)],
])
def test_guest_sample_rejects_noncanonical_or_unbounded_network_names(names):
    with pytest.raises(GuestReceiptSampleError, match="A22N_GUEST_SAMPLE_NETWORK_NAMES_INVALID"):
        collect_vm113_guest_receipt_sample(
            network_names=names, expected_filesystems=FILESYSTEMS,
        )


def test_guest_sample_rejects_duplicate_or_extra_filesystem_paths():
    policy = deepcopy(FILESYSTEMS)
    policy[1]["paths"] = ["/srv/max-postiz-e1/docker", "/srv/max-postiz-e1/docker"]
    with pytest.raises(GuestReceiptSampleError, match="A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_INVALID"):
        collect_vm113_guest_receipt_sample(
            network_names=list(NETWORKS), expected_filesystems=policy,
        )


@pytest.mark.parametrize("mountpoint", [
    "/srv/../srv/max-postiz-e1", "/srv/./max-postiz-e1", "/srv/max\n", "/srv/\ud800",
])
def test_guest_sample_rejects_noncanonical_mountpoint(mountpoint):
    policy = deepcopy(FILESYSTEMS)
    policy[1]["mountpoint"] = mountpoint
    with pytest.raises(GuestReceiptSampleError, match="A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_INVALID"):
        collect_vm113_guest_receipt_sample(
            network_names=list(NETWORKS), expected_filesystems=policy,
        )


def test_guest_sample_rejects_noncanonical_docker_data_root():
    def bad_info(_fd, _endpoint, expected_peer=None, timeout=None, deadline=None):
        return {"ID": DAEMON_ID, "DockerRootDir": "/srv/max-postiz-e1/../docker"}, PEER

    with pytest.raises(GuestReceiptSampleError, match="A22N_GUEST_SAMPLE_DOCKER_IDENTITY_INVALID"):
        _collector(docker_json_reader=bad_info)



@pytest.mark.parametrize("oversize", ["networks", "filesystems", "paths_per_fs", "total_paths", "path_bytes"])
def test_oversized_policy_rejects_before_any_runtime_callback(oversize):
    networks = list(NETWORKS)
    filesystems = deepcopy(FILESYSTEMS)
    if oversize == "networks":
        networks = [f"news-{index}" for index in range(5)]
    elif oversize == "filesystems":
        filesystems = filesystems * 3
    elif oversize == "paths_per_fs":
        filesystems[0]["paths"] = [f"/{letter}" for letter in "abcde"]
    elif oversize == "total_paths":
        filesystems = []
        for index in range(3):
            mountpoint = f"/m{index}"
            filesystems.append({
                "paths": [f"{mountpoint}/{letter}" for letter in "abc"],
                "mountpoint": mountpoint,
                "mount_uuid": f"00000000-0000-0000-0000-{index + 100:012d}",
                "device": f"8:{index + 40}",
                "minimum_available_bytes": 1,
                "minimum_available_inodes": 1,
            })
        filesystems.sort(key=lambda row: row["paths"])
    else:
        filesystems = []
        for index in range(2):
            mountpoint = "/" + chr(ord("a") + index) * 2100
            filesystems.append({
                "paths": [mountpoint],
                "mountpoint": mountpoint,
                "mount_uuid": f"00000000-0000-0000-0000-{index + 100:012d}",
                "device": f"8:{index + 40}",
                "minimum_available_bytes": 1,
                "minimum_available_inodes": 1,
            })
        filesystems.sort(key=lambda row: row["paths"])

    expected_code = (
        "A22N_GUEST_SAMPLE_NETWORK_NAMES_INVALID" if oversize == "networks"
        else "A22N_GUEST_SAMPLE_FILESYSTEM_POLICY_INVALID"
    )
    with pytest.raises(GuestReceiptSampleError, match=expected_code):
        sample_module._collect_with_test_dependencies(
            network_names=networks,
            expected_filesystems=filesystems,
            capacity_reader=lambda: pytest.fail("capacity callback must not run for oversized policy"),
            socket_context=lambda _path, **_kwargs: pytest.fail("socket must not be opened for oversized policy"),
            daemon_identity_reader=lambda *_args, **_kwargs: pytest.fail("daemon callback must not run"),
            docker_json_reader=lambda *_args, **_kwargs: pytest.fail("Docker callback must not run"),
            network_reader=lambda *_args, **_kwargs: pytest.fail("network callback must not run"),
            filesystem_reader=lambda *_args, **_kwargs: pytest.fail("filesystem callback must not run"),
        )


def test_sampler_passes_decreasing_remaining_time_to_each_child(monkeypatch):
    clock = [0.0]
    seen_timeouts = []
    seen_deadlines = []
    monkeypatch.setattr(sample_module.time, "monotonic", lambda: clock[0])

    def tick(timeout, deadline):
        seen_timeouts.append(timeout)
        seen_deadlines.append(deadline)
        clock[0] += 0.25

    @contextmanager
    def socket_context(_path, *, deadline=None):
        seen_deadlines.append(deadline)
        yield 7, {"boot_id": BOOT_ID, **PEER, "daemon_id": DAEMON_ID}

    def daemon_identity(_fd, expected_peer=None, timeout=None, deadline=None):
        tick(timeout, deadline)
        return {"daemon_id": DAEMON_ID, **PEER}

    def docker_json(_fd, endpoint, expected_peer=None, timeout=None, deadline=None):
        tick(timeout, deadline)
        return {"ID": DAEMON_ID, "DockerRootDir": DATA_ROOT}, PEER

    def network(_fd, _key, name, expected_peer=None, timeout=None, deadline=None):
        tick(timeout, deadline)
        return {"id": NETWORK_IDS[name]}

    def filesystem(mountpoint, _paths, remaining_timeout=None):
        tick(remaining_timeout(), None)
        row = next(row for row in FILESYSTEMS if row["mountpoint"] == mountpoint)
        return {
            "mountpoint": mountpoint, "mount_uuid": row["mount_uuid"], "device": row["device"],
            "available_bytes": 5000, "available_inodes": 500,
        }

    sample_module._collect_with_test_dependencies(
        network_names=list(NETWORKS), expected_filesystems=deepcopy(FILESYSTEMS),
        capacity_reader=lambda: {"boot_id": BOOT_ID}, socket_context=socket_context,
        daemon_identity_reader=daemon_identity, docker_json_reader=docker_json,
        network_reader=network, filesystem_reader=filesystem,
    )
    assert len(seen_timeouts) > 10
    assert all(0 < timeout <= sample_module.SAMPLE_DEADLINE_SECONDS for timeout in seen_timeouts)
    assert all(left > right for left, right in zip(seen_timeouts, seen_timeouts[1:], strict=False))
    assert all(deadline == sample_module.SAMPLE_DEADLINE_SECONDS
               for deadline in seen_deadlines if deadline is not None)


def test_held_docker_socket_propagates_deadline_to_both_identity_reads(monkeypatch):
    import a22n_compose_fd_probe as probe

    deadlines = []

    class FakePath:
        def __init__(self, _value):
            pass

        def read_text(self, *, encoding):
            assert encoding == "ascii"
            return BOOT_ID

    monkeypatch.setattr(probe, "Path", FakePath)
    monkeypatch.setattr(probe.os, "O_PATH", 0, raising=False)
    monkeypatch.setattr(probe.os, "O_NOFOLLOW", 0, raising=False)
    monkeypatch.setattr(probe.os, "open", lambda *_args: 73)
    monkeypatch.setattr(probe.os, "close", lambda _fd: None)
    monkeypatch.setattr(probe.os, "fstat", lambda _fd: SimpleNamespace(st_mode=0, st_dev=8, st_ino=11))
    monkeypatch.setattr(probe.stat, "S_ISSOCK", lambda _mode: True)
    monkeypatch.setattr(probe, "_daemon_identity", lambda _fd, deadline=None: (
        deadlines.append(deadline) or {"daemon_id": DAEMON_ID}
    ))

    with probe.held_docker_socket(FakePath("/var/run/docker.sock"), deadline=123.5) as (fd, facts):
        assert fd == 73
        assert facts["daemon_id"] == DAEMON_ID
    assert deadlines == [123.5, 123.5]


def test_sample_deadline_exhaustion_fails_before_socket_read(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(sample_module.time, "monotonic", lambda: clock[0])

    def slow_capacity():
        clock[0] = sample_module.SAMPLE_DEADLINE_SECONDS + 1
        return {"boot_id": BOOT_ID}

    with pytest.raises(GuestReceiptSampleError, match="A22N_GUEST_SAMPLE_DEADLINE_EXCEEDED"):
        sample_module._collect_with_test_dependencies(
            network_names=list(NETWORKS), expected_filesystems=deepcopy(FILESYSTEMS),
            capacity_reader=slow_capacity,
            socket_context=lambda _path, **_kwargs: pytest.fail("socket must not open after sample deadline"),
            daemon_identity_reader=lambda *_args, **_kwargs: pytest.fail("daemon callback must not run"),
            docker_json_reader=lambda *_args, **_kwargs: pytest.fail("Docker callback must not run"),
            network_reader=lambda *_args, **_kwargs: pytest.fail("network callback must not run"),
            filesystem_reader=lambda *_args, **_kwargs: pytest.fail("filesystem callback must not run"),
        )


def test_sample_deadline_exhaustion_during_filesystem_sampling_fails_closed(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(sample_module.time, "monotonic", lambda: clock[0])

    @contextmanager
    def socket_context(_path, *, deadline=None):
        yield 7, {"boot_id": BOOT_ID, **PEER, "daemon_id": DAEMON_ID}

    def filesystem_reader(mountpoint, _paths, remaining_timeout=None):
        remaining_timeout()
        row = next(row for row in FILESYSTEMS if row["mountpoint"] == mountpoint)
        clock[0] = sample_module.SAMPLE_DEADLINE_SECONDS + 1
        return {
            "mountpoint": mountpoint, "mount_uuid": row["mount_uuid"], "device": row["device"],
            "available_bytes": 5000, "available_inodes": 500,
        }

    with pytest.raises(GuestReceiptSampleError, match="A22N_GUEST_SAMPLE_DEADLINE_EXCEEDED"):
        _collector(socket_context=socket_context, filesystem_reader=filesystem_reader)


def test_findmnt_receives_bounded_timeout(monkeypatch):
    from guest_capacity import _docker_mount_identity

    captured = {}
    monkeypatch.setattr(sample_module, "_docker_mount_identity", lambda *_args, **_kwargs: None)
    import guest_capacity
    monkeypatch.setattr(guest_capacity.subprocess, "run", lambda *args, **kwargs: (
        captured.update(kwargs) or SimpleNamespace(returncode=0, stdout=b"/srv/max-postiz-e1 00000000-0000-0000-0000-000000000001\n")
    ))
    assert _docker_mount_identity("/srv/max-postiz-e1", timeout=1.25) == (
        "/srv/max-postiz-e1", "00000000-0000-0000-0000-000000000001",
    )
    assert captured["timeout"] == 1.25


def test_mount_measurement_binds_held_fd_path_and_fake_findmnt(monkeypatch):
    mountpoint = "/srv/max-postiz-e1"
    data_path = f"{mountpoint}/docker"
    device = 832
    stable = SimpleNamespace(st_dev=device, st_ino=12)
    fs_stats = SimpleNamespace(f_bavail=400, f_favail=40, f_frsize=4096)
    monkeypatch.setattr(sample_module.os, "open", lambda *_args, **_kwargs: 77)
    monkeypatch.setattr(sample_module.os, "fstat", lambda _fd: stable)
    monkeypatch.setattr(sample_module.os, "stat", lambda _path, **_kwargs: stable)
    monkeypatch.setattr(sample_module.os, "statvfs", lambda _path: fs_stats, raising=False)
    monkeypatch.setattr(sample_module.os, "major", lambda _device: 8, raising=False)
    monkeypatch.setattr(sample_module.os, "minor", lambda _device: 32, raising=False)
    monkeypatch.setattr(sample_module.os, "close", lambda _fd: None)
    monkeypatch.setattr(sample_module.os.path, "islink", lambda _path: False)
    monkeypatch.setattr(sample_module.Path, "resolve", lambda self, strict=False: self)
    monkeypatch.setattr(sample_module, "_docker_mount_identity", lambda path, timeout=5: (
        (mountpoint, FILESYSTEMS[1]["mount_uuid"]) if path in {mountpoint, data_path}
        else ("/other", FILESYSTEMS[1]["mount_uuid"])
    ))

    result = _measure_filesystem(mountpoint, [data_path])
    assert result == {
        "mountpoint": mountpoint,
        "mount_uuid": FILESYSTEMS[1]["mount_uuid"],
        "device": "8:32",
        "available_bytes": 400 * 4096,
        "available_inodes": 40,
    }


def test_mount_measurement_rejects_path_on_different_findmnt_target(monkeypatch):
    mountpoint = "/srv/max-postiz-e1"
    data_path = f"{mountpoint}/docker"
    device = 832
    stable = SimpleNamespace(st_dev=device, st_ino=12)
    monkeypatch.setattr(sample_module.os, "open", lambda *_args, **_kwargs: 77)
    monkeypatch.setattr(sample_module.os, "fstat", lambda _fd: stable)
    monkeypatch.setattr(sample_module.os, "stat", lambda _path, **_kwargs: stable)
    monkeypatch.setattr(sample_module.os, "statvfs", lambda _path: SimpleNamespace(
        f_bavail=400, f_favail=40, f_frsize=4096,
    ), raising=False)
    monkeypatch.setattr(sample_module.os, "major", lambda _device: 8, raising=False)
    monkeypatch.setattr(sample_module.os, "minor", lambda _device: 32, raising=False)
    monkeypatch.setattr(sample_module.os, "close", lambda _fd: None)
    monkeypatch.setattr(sample_module.os.path, "islink", lambda _path: False)
    monkeypatch.setattr(sample_module.Path, "resolve", lambda self, strict=False: self)
    monkeypatch.setattr(sample_module, "_docker_mount_identity", lambda path, timeout=5: (
        (mountpoint, FILESYSTEMS[1]["mount_uuid"]) if path == mountpoint
        else ("/other", FILESYSTEMS[1]["mount_uuid"])
    ))

    with pytest.raises(GuestReceiptSampleError, match="A22N_GUEST_SAMPLE_FILESYSTEM_PATH_MISMATCH"):
        _measure_filesystem(mountpoint, [data_path])


def test_guest_sample_rejects_boot_id_change_between_capacity_and_socket():
    @contextmanager
    def changed_boot(_path, *, deadline=None):
        yield 7, {"boot_id": "00000000-0000-0000-0000-000000000999", **PEER,
                  "daemon_id": DAEMON_ID}

    with pytest.raises(GuestReceiptSampleError, match="A22N_GUEST_SAMPLE_GUEST_IDENTITY_CHANGED"):
        sample_module._collect_with_test_dependencies(
            network_names=list(NETWORKS), expected_filesystems=deepcopy(FILESYSTEMS),
            capacity_reader=lambda: {"boot_id": BOOT_ID},
            socket_context=changed_boot,
            daemon_identity_reader=lambda fd, expected_peer=None, timeout=None, deadline=None: {"daemon_id": DAEMON_ID, **PEER},
            docker_json_reader=lambda fd, endpoint, expected_peer=None, timeout=None, deadline=None: (
                {"ID": DAEMON_ID, "DockerRootDir": DATA_ROOT}, PEER,
            ),
            network_reader=lambda fd, key, name, expected_peer=None, timeout=None, deadline=None: {"id": NETWORK_IDS[name]},
            filesystem_reader=lambda mountpoint, _paths, remaining_timeout=None: {
                "mountpoint": mountpoint,
                "mount_uuid": next(row["mount_uuid"] for row in FILESYSTEMS if row["mountpoint"] == mountpoint),
                "device": next(row["device"] for row in FILESYSTEMS if row["mountpoint"] == mountpoint),
                "available_bytes": 5000,
                "available_inodes": 500,
            },
        )
