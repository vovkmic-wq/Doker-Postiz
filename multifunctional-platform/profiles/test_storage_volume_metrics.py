from types import SimpleNamespace

import pytest

import storage_volume_metrics as metrics


def target():
    return {
        "volume_id": "shared", "mount_path": "/srv/editorial", "mount_root": "/editorial",
        "device": "8:32", "consumers": ["postgres", "c05"],
    }


def test_volume_layout_preserves_shared_consumers_and_rejects_second_alias(monkeypatch):
    monkeypatch.setattr(metrics, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(metrics, "_measure", lambda row: row)
    declared = target()
    layout = {"schema": "storage-volume-layout-v1", "volumes": [declared]}
    assert metrics.collect_volume_metrics(layout) == [declared]
    layout["volumes"].append({**declared, "volume_id": "archive", "mount_path": "/srv/archive"})
    with pytest.raises(ValueError, match="STORAGE_MOUNT_LAYOUT_DUPLICATE"):
        metrics.collect_volume_metrics(layout)


@pytest.mark.parametrize("value", ["//srv/editorial", "/srv/editorial/", "/srv/../editorial", "srv/editorial"])
def test_volume_layout_rejects_noncanonical_mounts(monkeypatch, value):
    monkeypatch.setattr(metrics, "sys", SimpleNamespace(platform="linux"))
    layout = {"schema": "storage-volume-layout-v1", "volumes": [{**target(), "mount_path": value}]}
    with pytest.raises(ValueError, match="STORAGE_MOUNT_LAYOUT_INVALID"):
        metrics.collect_volume_metrics(layout)


def test_mountinfo_decodes_kernel_escapes_once():
    assert metrics._mount_path(rb"/srv/editorial\040data") == "/srv/editorial data"
    assert metrics._mount_path(rb"/srv/editorial\134040data") == r"/srv/editorial\040data"
