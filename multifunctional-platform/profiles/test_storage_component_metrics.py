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
