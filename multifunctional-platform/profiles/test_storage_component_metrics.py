import os
from contextlib import nullcontext

import pytest

import storage_component_metrics as metrics


def test_scan_failure_emits_no_partial_counters(monkeypatch):
    target = {"mount_path": "/srv/data"}
    monkeypatch.setattr(metrics, "_validated_targets", lambda _: {"data": target})
    measured = {"component_id": "c05_media_raw", "volume_id": "data", "path": "/srv/data/c05"}
    nested = {"component_id": "postiz", "volume_id": "data", "path": "/srv/data/postiz"}

    def measure(path, pinned, max_entries, deadline):
        assert pinned is target
        assert max_entries == 100
        if path == nested["path"]:
            raise ValueError("STORAGE_COMPONENT_MOUNT_BOUNDARY")
        return (4096, 2)

    monkeypatch.setattr(metrics, "_measure_component", measure)
    layout = {"schema": "storage-component-layout-v1", "volumes": [], "components": [measured, nested]}
    assert metrics.collect_component_metrics(layout, max_entries=100, budget_seconds=1) == [
        {**measured, "state": "measured", "bytes": 4096, "inodes": 2},
        {**nested, "state": "unavailable", "bytes": None, "inodes": None},
    ]


def test_component_path_cannot_escape_pinned_mount(monkeypatch):
    monkeypatch.setattr(metrics, "_validated_targets", lambda _: {"data": {"mount_path": "/srv/data"}})
    layout = {
        "schema": "storage-component-layout-v1", "volumes": [],
        "components": [{"component_id": "postiz", "volume_id": "data", "path": "/srv/data-other/postiz"}],
    }
    with pytest.raises(ValueError, match="STORAGE_COMPONENT_OUTSIDE_MOUNT"):
        metrics.collect_component_metrics(layout, max_entries=100, budget_seconds=1)


@pytest.mark.parametrize("policy_root", [None, "/srv/docker/volumes/postiz", "/srv/docker-other/postiz"])
@pytest.mark.parametrize("alias_owner", [False, True])
def test_v2_component_scan_bind_uses_same_device_and_preserves_volume_accounting(monkeypatch, policy_root, alias_owner):
    owner = {
        "volume_id": "docker-data", "mount_path": "/srv/docker", "mount_root": "/",
        "device": "8:32", "consumers": ["docker"],
    }
    kwargs = {}
    if alias_owner:
        owner["mount_path"] = "/volume/docker"
        kwargs["policy_mount_paths"] = {"docker-data": "/srv/docker"}
    monkeypatch.setattr(metrics, "_validated_targets", lambda _layout: {"docker-data": owner})
    measured = {"component_id": "postiz", "volume_id": "docker-data", "path": "/scan/postiz"}
    bound = {
        **measured,
        "scan_mount": {
            "mount_path": "/scan/postiz", "mount_root": "/var/lib/docker/volumes/postiz/_data",
            "device": "8:32",
        },
    }
    if policy_root is not None:
        bound["scan_mount"].update(policy_root=policy_root, read_only=True)
    if alias_owner:
        bound["scan_mount"]["mount_root"] = "/volumes/postiz"
    calls = []
    verified_owner_targets = []

    def verify_owner(target):
        verified_owner_targets.append(target)
        return nullcontext()

    def measure(path, target, max_entries, deadline):
        calls.append((path, target.copy()))
        assert target["volume_id"] == owner["volume_id"]
        assert target["device"] == owner["device"]
        assert target["mount_path"] == "/scan/postiz"
        assert target["mount_root"] == bound["scan_mount"]["mount_root"]
        return 8192, 4

    monkeypatch.setattr(metrics, "_measure_component", measure)
    monkeypatch.setattr(metrics, "_verified_mount", verify_owner)
    layout = {"schema": "storage-component-layout-v2", "volumes": [owner], "components": [bound]}
    if policy_root == "/srv/docker-other/postiz":
        with pytest.raises(ValueError, match="STORAGE_COMPONENT_POLICY_PATH_OUTSIDE_MOUNT"):
            metrics.collect_component_metrics(layout, max_entries=100, budget_seconds=1, **kwargs)
        assert not calls and not verified_owner_targets
        return
    result = metrics.collect_component_metrics(layout, max_entries=100, budget_seconds=1, **kwargs)
    expected_target = {
        **owner, "mount_path": "/scan/postiz", "mount_root": bound["scan_mount"]["mount_root"],
    }
    if policy_root is not None:
        expected_target["read_only"] = True
    assert calls == [("/scan/postiz", expected_target)]
    assert result == [{**measured, "path": policy_root or measured["path"],
                       "state": "measured", "bytes": 8192, "inodes": 4}]
    assert "scan_mount" not in result[0]
    assert verified_owner_targets == [owner]


def test_v2_component_scan_bind_rejects_different_device_before_scan(monkeypatch):
    owner = {"mount_path": "/srv/docker", "device": "8:32"}
    monkeypatch.setattr(metrics, "_validated_targets", lambda _layout: {"docker-data": owner})
    layout = {
        "schema": "storage-component-layout-v2", "volumes": [],
        "components": [{
            "component_id": "postiz", "volume_id": "docker-data", "path": "/scan/postiz",
            "scan_mount": {"mount_path": "/scan", "mount_root": "/postiz", "device": "8:48"},
        }],
    }
    monkeypatch.setattr(metrics, "_measure_component", lambda *_args, **_kwargs: pytest.fail("must not scan"))
    with pytest.raises(ValueError, match="STORAGE_COMPONENT_SCAN_DEVICE_MISMATCH"):
        metrics.collect_component_metrics(layout, max_entries=100, budget_seconds=1)


def test_v1_layout_does_not_accept_bind_metadata(monkeypatch):
    owner = {"mount_path": "/srv/docker"}
    monkeypatch.setattr(metrics, "_validated_targets", lambda _layout: {"docker-data": owner})
    layout = {
        "schema": "storage-component-layout-v1", "volumes": [],
        "components": [{
            "component_id": "postiz", "volume_id": "docker-data", "path": "/srv/docker/postiz",
            "scan_mount": {"mount_path": "/scan", "mount_root": "/postiz", "device": "8:32"},
        }],
    }
    with pytest.raises(ValueError, match="STORAGE_COMPONENT_LAYOUT_INVALID"):
        metrics.collect_component_metrics(layout, max_entries=100, budget_seconds=1)


@pytest.mark.skipif(not hasattr(os, "O_PATH"), reason="Linux descriptor traversal")
@pytest.mark.parametrize("mode", ["once", "continuous", "replacement"])
def test_rescan_same_component_only(tmp_path, monkeypatch, mode):
    import time

    root = tmp_path / "data"
    root.mkdir()
    (root / "old").write_bytes(b"x" * 8192)
    monkeypatch.setattr(metrics, "_verified_mount", lambda _: nullcontext((None, b"1")))
    monkeypatch.setattr(metrics, "_mount_id", lambda _: b"1")
    original = os.scandir
    scans = []

    def mutate(fd):
        scans.append(fd)
        if mode == "replacement":
            root.rename(tmp_path / "former")
            root.mkdir()
        elif mode == "continuous" or len(scans) == 1:
            (root / f"new-{len(scans)}").write_bytes(b"a")
            os.utime(root, (1, len(scans)))
        return original(fd)

    visited = {(0, 0)}
    monkeypatch.setattr(metrics.os, "scandir", mutate)
    args = (str(root), {}, 100, time.monotonic() + 10)
    if mode == "once":
        size, count = metrics._measure_component(*args, visited_inodes=visited)
        assert count == 3 and len(visited) == 4
        assert size == sum(path.stat().st_blocks * 512 for path in (root, root / "old", root / "new-1"))
    else:
        with pytest.raises(ValueError, match="STORAGE_COMPONENT_CHANGED"):
            metrics._measure_component(*args, visited_inodes=visited)
        assert visited == {(0, 0)}
    assert len(scans) == (1 if mode == "replacement" else 2)
