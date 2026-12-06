"""Regression checks for private Compose model-policy inputs in E8 fixtures."""

import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "profiles"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import seed_news_model_acceptance as seed_module
from seed_news_model_acceptance import _initialize_russian_hub, _write_fixture_hub_dsn, _write_json_secret
from soak_hub_setup import create_tree as real_create_tree


@pytest.mark.parametrize("version, occupied, error", [
    ("0.15.27", False, ValueError),
    ("0.15.28", True, FileExistsError),
])
def test_ru_seed_checks_tree_before_polling(tmp_path, monkeypatch, version, occupied, error):
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n', encoding="utf-8")
    destination = tmp_path / "settings"
    if occupied:
        destination.mkdir()
    monkeypatch.setattr(seed_module, "poll_one", lambda *args, **kwargs: pytest.fail("poll started"))

    with pytest.raises(error):
        seed_module.seed(tmp_path, tmp_path, destination, news_russian=True)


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


def test_ru_hub_uses_registered_synthetic_topics_before_initialization(tmp_path, monkeypatch):
    topics = {"include": ["лунная геодезия", "полярные орбиты"], "exclude": ["повтор"],
              "languages": ["ru"], "places": ["Санкт-Петербург"]}
    config = {"instance_id": "e8-news-test", "profile": "news", "state": "paused",
              "pipeline": {"translation": "none"}, "topics": topics}
    events = []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(seed_module.psycopg, "connect", lambda _dsn: Connection())

    def get_current(_db, _instance):
        events.append(("read_profile", None))
        return {"config": config, "revision": "sha256:" + "a" * 64}

    monkeypatch.setattr(seed_module, "get_current_profile", get_current)

    repo_root = Path(__file__).resolve().parents[3]

    def create_tree(_source, _destination, _profile, _app_path, **kwargs):
        events.append(("create_tree", kwargs.get("news_topics")))
        assert kwargs["pinned_news_russian"] is True
        return real_create_tree(
            repo_root, tmp_path / "settings", "news", repo_root / "config/app.example.json",
            **kwargs,
        )

    def write_dsn(_settings, _state):
        events.append(("write_dsn", None))
        return tmp_path / "hub.dsn"

    def initialize(settings, _dsn, _inboxes):
        events.append(("initialize_hub", settings.channel("main")))

    monkeypatch.setattr(seed_module, "create_tree", create_tree)
    monkeypatch.setattr(seed_module, "_write_fixture_hub_dsn", write_dsn)
    monkeypatch.setattr(seed_module, "initialize_hub", initialize)
    pair = {"control_dsn_file": tmp_path / "control.dsn"}
    pair["control_dsn_file"].write_text("postgresql://fixture@localhost/control_test", encoding="utf-8")

    settings, hub_dsn, revision = _initialize_russian_hub(
        repo_root, tmp_path, tmp_path / "settings", pair, "e8-news-test",
    )

    assert settings.channel("main")["include_topics"] == topics["include"]
    assert settings.channel("main")["exclude_topics"] == topics["exclude"]
    assert hub_dsn == tmp_path / "hub.dsn"
    assert revision == "sha256:" + "a" * 64
    assert [event[0] for event in events] == [
        "read_profile", "create_tree", "write_dsn", "initialize_hub",
    ]
    assert events[1][1] == {key: topics[key] for key in ("include", "exclude", "languages")}
    assert events[3][1]["include_topics"] == topics["include"]
    assert events[3][1]["exclude_topics"] == topics["exclude"]
