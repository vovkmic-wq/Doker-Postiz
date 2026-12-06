from __future__ import annotations

import pytest
from pathlib import Path

from check_stack_isolation import validate_no_published_ports, validate_upload_volume


def row(*, name="e3ui-news-postiz-uploads", owner="e3-news", writable=True):
    mounts = {
        "/uploads": {
            "Type": "volume",
            "Name": name,
            "RW": writable,
        }
    }
    labels = {"org.maxpostiz.e3.instance": owner}
    return mounts, labels


def test_e3_uploads_volume_is_bound_to_exact_profile():
    mounts, labels = row()
    assert validate_upload_volume("news", "e3ui-news", mounts, labels) == "e3ui-news-postiz-uploads"


def test_e3_allows_container_exposed_ports_without_host_bindings():
    validate_no_published_ports(
        {"ports": {"5000/tcp": None}, "port_bindings": None, "publish_all": False},
        "news",
        "postiz",
    )


@pytest.mark.parametrize("field", ["ports", "port_bindings", "publish_all"])
def test_e3_rejects_live_configured_and_automatic_port_publication(field):
    container = {"ports": {}, "port_bindings": {}, "publish_all": False}
    container[field] = (
        True if field == "publish_all" else {"5000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "15000"}]}
    )
    with pytest.raises(ValueError, match="E3_PUBLISHED_PORT news postiz"):
        validate_no_published_ports(container, "news", "postiz")


@pytest.mark.parametrize(
    ("volume_name", "owner", "writable"),
    [
        ("e3ui-recipes-postiz-uploads", "e3-news", True),
        ("e3ui-news-postiz-uploads", "e3-recipes", True),
        ("e3ui-news-postiz-uploads", "e3-news", False),
    ],
)
def test_e3_uploads_volume_rejects_cross_profile_or_readonly_mount(volume_name, owner, writable):
    mounts, labels = row(name=volume_name, owner=owner, writable=writable)
    with pytest.raises(ValueError, match="E3_UPLOADS_VOLUME"):
        validate_upload_volume("news", "e3ui-news", mounts, labels)


def test_overlay_resets_tmpfs_and_disables_initial_copyup():
    overlay = Path(__file__).with_name("compose.uploads-fixture.yaml")
    text = overlay.read_text(encoding="utf-8")
    assert "tmpfs: !reset []" in text
    assert "target: /uploads" in text
    assert "nocopy: true" in text
    assert 'restart: "no"' in text
    assert "${E3_UPLOAD_VOLUME:?" in text
    assert "${E3_UPLOAD_INSTANCE:?" in text


def test_paused_restore_overlay_requires_external_profile_volume_and_no_restart():
    overlay = Path(__file__).parents[1] / "e8" / "compose.paused-restore.yaml"
    text = overlay.read_text(encoding="utf-8")
    assert 'restart: "no"' in text
    assert 'name: ${E8_RESTORE_VOLUME:?' in text
    assert "external: true" in text
    assert "nocopy: true" in text
