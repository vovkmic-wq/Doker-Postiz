"""Regression checks for private Compose model-policy inputs in E8 fixtures."""

import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "profiles"))

from seed_news_model_acceptance import _write_json_secret


def test_json_secret_is_private_canonical_and_non_overwritable(tmp_path: Path):
    payload = {"z": 2, "text": "русский", "a": 1}
    path = _write_json_secret(tmp_path, "news-model-profile.json", payload)

    assert json.loads(path.read_text(encoding="utf-8")) == payload
    assert path.read_text(encoding="utf-8") == '{"a":1,"text":"русский","z":2}'
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        _write_json_secret(tmp_path, "news-model-profile.json", {"changed": True})
    assert json.loads(path.read_text(encoding="utf-8")) == payload
