from contextlib import nullcontext
import json
from types import SimpleNamespace

import pytest

import storage_mount_identity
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


def test_readonly_bind_pin_requires_kernel_mount_option():
    row = [b"37", b"24", b"8:32", b"/data", b"/scan/postiz", b"ro,relatime"]
    storage_mount_identity._require_readonly_mount(row, {"read_only": True})
    with pytest.raises(ValueError, match="STORAGE_MOUNT_READ_ONLY_REQUIRED"):
        storage_mount_identity._require_readonly_mount(
            [b"37", b"24", b"8:32", b"/data", b"/scan/postiz", b"rw,relatime"],
            {"read_only": True},
        )
    with pytest.raises(ValueError, match="STORAGE_MOUNT_READ_ONLY_PIN_INVALID"):
        storage_mount_identity._require_readonly_mount(row, {"read_only": False})


@pytest.mark.parametrize("observed_change", [
    {}, {"uuid": "f24a0107-5082-4c8b-8c11-b03cd76f95ce"},
    {"fsroot": "/"}, {"target": "/srv"}, {"fstype": "xfs"},
])
def test_ext4_layout_resolves_current_device_only_for_exact_pin(monkeypatch, observed_change):
    monkeypatch.setattr(metrics, "sys", SimpleNamespace(platform="linux"))
    pin = target()
    pin.pop("device")
    pin["uuid"] = "2acef4d0-5613-472d-ae37-ccf4e3ba4906"
    observed = {
        "target": pin["mount_path"], "fsroot": pin["mount_root"], "fstype": "ext4",
        "uuid": pin["uuid"], "maj:min": "8:16", **observed_change,
    }

    def findmnt(args, **kwargs):
        assert args[args.index("--mountpoint") + 1] == pin["mount_path"]
        assert kwargs["timeout"] == 5
        return SimpleNamespace(stdout=json.dumps({"filesystems": [observed]}).encode())

    checked = []
    monkeypatch.setattr(metrics.subprocess, "run", findmnt)
    monkeypatch.setattr(metrics, "_verified_mount", lambda row: nullcontext(checked.append(row)))
    layout = {"schema": "storage-volume-ext4-uuid-layout-v1", "volumes": [pin]}
    if observed_change:
        with pytest.raises(ValueError, match="STORAGE_MOUNT_IDENTITY_MISMATCH"):
            metrics.resolve_pinned_ext4_layout(layout)
        assert not checked
    else:
        assert metrics.resolve_pinned_ext4_layout(layout) == {
            "schema": "storage-volume-layout-v1", "volumes": [{**target(), "device": "8:16"}],
        }
        assert checked == [{**target(), "device": "8:16"}]
