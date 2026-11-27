from __future__ import annotations

import json
import os

import pytest

from make_synthetic_upload_png import create, png_bytes
from postiz_synthetic_upload import _find_record, _read_login, _upload_path


def test_synthetic_png_is_valid_and_never_overwrites(tmp_path):
    destination = tmp_path / "probe.png"
    receipt = create(destination.resolve())
    assert destination.read_bytes() == png_bytes()
    assert receipt["width"] == receipt["height"] == 2
    if os.name == "posix":
        assert receipt["mode"] == "0600"
    with pytest.raises(ValueError, match="E8_PNG_DESTINATION_NOT_ABSENT"):
        create(destination.resolve())


def test_login_requires_ignored_synthetic_owner_and_private_file(tmp_path, monkeypatch):
    path = tmp_path / "login.json"
    path.write_text(json.dumps({"email": "e3-news@example.invalid", "password": "synthetic-passphrase"}))
    os.chmod(path, 0o600)
    monkeypatch.setenv("E8_TEST_LOGIN_FILE", str(path))
    assert _read_login() == ("e3-news@example.invalid", "synthetic-passphrase")
    path.write_text(json.dumps({"email": "owner@example.com", "password": "synthetic-passphrase"}))
    with pytest.raises(ValueError, match="E8_SYNTHETIC_LOGIN_REQUIRED"):
        _read_login()


@pytest.mark.parametrize(
    "value",
    [
        None,
        "http://host.invalid/api/media/file.png",
        "http://host.invalid/uploads/../private.png",
        "http://u:p@host.invalid/uploads/2026/probe.png",
        "http://host.invalid/uploads/probe.png?token=x",
    ],
)
def test_upload_readback_accepts_only_safe_local_upload_path_shape(value):
    with pytest.raises(ValueError, match="E8_UPLOAD_PATH_INVALID"):
        _upload_path(value)


def test_media_readback_requires_exact_unique_name():
    record = {"id": "synthetic-id", "originalName": "e8-synthetic-1.png"}
    assert _find_record({"results": [record]}, "e8-synthetic-1.png") == record
    assert _find_record({"results": []}, "e8-synthetic-1.png") is None
    with pytest.raises(ValueError, match="E8_MEDIA_READBACK_DUPLICATE"):
        _find_record({"results": [record, record]}, "e8-synthetic-1.png")
