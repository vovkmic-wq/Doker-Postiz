from __future__ import annotations

import importlib.util
import os
import sys
import tarfile
from pathlib import Path

import pytest


SPEC = importlib.util.spec_from_file_location("volume_checkpoint", Path(__file__).with_name("volume_checkpoint.py"))
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def test_archive_restore_preserves_bytes_mode_and_scope(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    nested = source / "locked-dir"
    nested.mkdir()
    (nested / "marker.txt").write_text("synthetic", encoding="utf-8")
    os.chmod(nested / "marker.txt", 0o640)
    os.chmod(nested, 0o500)
    archive = tmp_path / "fixture.tar"
    restored = tmp_path / "restored"
    restored.mkdir()
    MODULE.make_archive(source, archive)
    MODULE.restore_archive(archive, restored)
    assert MODULE.inventory(source) == MODULE.inventory(restored)


@pytest.mark.parametrize("name", ["../escape", "/absolute", "a/../../escape"])
def test_archive_rejects_unsafe_paths(tmp_path, name):
    archive_path = tmp_path / "unsafe.tar"
    with tarfile.open(archive_path, "w") as archive:
        info = tarfile.TarInfo(name)
        info.size = 0
        archive.addfile(info)
    with tarfile.open(archive_path) as archive:
        with pytest.raises(ValueError, match="E8_UPLOAD_ARCHIVE_MEMBER_INVALID"):
            MODULE.safe_members(archive)


def test_inventory_rejects_symlink(tmp_path):
    if sys.platform == "win32":
        pytest.skip("Windows symlink creation requires developer mode")
    root = tmp_path / "volume"
    root.mkdir()
    (root / "link").symlink_to("missing")
    with pytest.raises(ValueError, match="E8_UPLOAD_VOLUME_SPECIAL_FILE"):
        MODULE.inventory(root)
