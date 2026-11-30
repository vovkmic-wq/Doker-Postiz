"""Regression checks for private Compose model-policy inputs in E8 fixtures."""

import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "profiles"))

from seed_news_model_acceptance import _write_fixture_hub_dsn, _write_json_secret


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


def test_hub_dsn_is_created_only_for_container_reachable_disposable_database(tmp_path, monkeypatch):
    class Settings:
        app = {"database_url_env": "DATABASE_URL"}

    monkeypatch.setenv("E8_SYNTHETIC_TRANSPORT", "1")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://fixture:secret@project-db/e8_news_hub_fixture")
    path = _write_fixture_hub_dsn(Settings(), tmp_path)

    assert path.read_text(encoding="utf-8") == "postgresql://fixture:secret@project-db/e8_news_hub_fixture"
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("database_url", [
    "postgresql://fixture:secret@project-db/production",
    "postgresql://fixture:secret@127.0.0.1/e8_news_hub_fixture",
])
def test_hub_dsn_rejects_production_or_unreachable_database(tmp_path, monkeypatch, database_url):
    class Settings:
        app = {"database_url_env": "DATABASE_URL"}

    monkeypatch.setenv("E8_SYNTHETIC_TRANSPORT", "1")
    monkeypatch.setenv("DATABASE_URL", database_url)
    with pytest.raises(ValueError, match="SOAK_HUB_DATABASE_NOT_DISPOSABLE_OR_NOT_CONTAINER_REACHABLE"):
        _write_fixture_hub_dsn(Settings(), tmp_path)
    assert not (tmp_path / "hub.dsn").exists()


def test_hub_dsn_allows_loopback_only_with_explicit_synthetic_namespace_marker(tmp_path, monkeypatch):
    class Settings:
        app = {"database_url_env": "DATABASE_URL"}

    monkeypatch.setenv("E8_SYNTHETIC_TRANSPORT", "1")
    monkeypatch.setenv("E8_DATABASE_LOOPBACK_FIXTURE", "1")
    monkeypatch.setenv("DATABASE_URL", "postgresql://fixture:secret@127.0.0.1/e8_news_hub_fixture")
    path = _write_fixture_hub_dsn(Settings(), tmp_path)
    assert path.is_file()
