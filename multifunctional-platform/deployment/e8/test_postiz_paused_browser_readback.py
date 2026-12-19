from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


SPEC = importlib.util.spec_from_file_location(
    "postiz_paused_browser_readback", Path(__file__).with_name("postiz_paused_browser_readback.py"))
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def sample():
    config = {
        "instance_id": "e3-news", "profile": "news", "state": "paused",
        "approval": {"mode": "manual"}, "sources": [],
        "publication": {"targets": []},
    }
    record = {"instance_id": "e3-news", "revision": "revision-news-1", "config": config}
    activation = {"instance_id": "e3-news", "state": "paused", "source_ids": [],
                  "profile_revision": "revision-news-1"}
    return record, activation, [], config


def test_browser_hash_accepts_only_matching_paused_profile():
    revision, config = MODULE.profile_hashes("e3-news", *sample())
    assert len(revision) == 64
    assert len(config) == 64


def test_news_ru_readback_allows_two_configured_sources_with_polling_paused():
    record, activation, bindings, config = sample()
    for row in (record, activation, config):
        row["instance_id"] = MODULE.NEWS_INSTANCE
    config["sources"] = [{"id": "rss-a"}, {"id": "rss-b"}]
    assert len(MODULE.profile_hashes(MODULE.NEWS_INSTANCE, record, activation, bindings, config)[1]) == 64
    activation["source_ids"] = ["rss-a"]
    with pytest.raises(ValueError, match="E8_ACTIVATION_NOT_PAUSED_OR_STALE"):
        MODULE.profile_hashes(MODULE.NEWS_INSTANCE, record, activation, bindings, config)


@pytest.mark.parametrize("change", ["active", "approval", "sources", "targets", "activation",
                                     "stale", "bindings", "ui_config"])
def test_browser_hash_rejects_unsafe_or_stale_state(change):
    record, activation, bindings, rendered = sample()
    if change == "active":
        record["config"]["state"] = "active"
    elif change == "approval":
        record["config"]["approval"]["mode"] = "automatic"
    elif change == "sources":
        record["config"]["sources"].append({"id": "synthetic"})
    elif change == "targets":
        record["config"]["publication"]["targets"].append({"id": "synthetic"})
    elif change == "activation":
        activation["state"] = "active"
    elif change == "stale":
        activation["profile_revision"] = "stale"
    elif change == "bindings":
        bindings.append({"platform": "max", "target_id": "synthetic"})
    else:
        rendered = {**rendered, "state": "active"}
    with pytest.raises(ValueError):
        MODULE.profile_hashes("e3-news", record, activation, bindings, rendered)


def test_login_file_requires_synthetic_invalid_domain_and_private_mode(tmp_path, monkeypatch):
    login = tmp_path / "login.json"
    login.write_text(json.dumps({"email": "e3@example.invalid", "password": "long-synthetic-pass"}),
                     encoding="utf-8")
    login.chmod(0o600)
    monkeypatch.setenv("E8_TEST_LOGIN_FILE", str(login))
    assert MODULE.read_login() == ("e3@example.invalid", "long-synthetic-pass")


def test_login_file_rejects_non_synthetic_domain(tmp_path, monkeypatch):
    login = tmp_path / "login.json"
    login.write_text(json.dumps({"email": "owner@example.com", "password": "long-synthetic-pass"}),
                     encoding="utf-8")
    login.chmod(0o600)
    monkeypatch.setenv("E8_TEST_LOGIN_FILE", str(login))
    with pytest.raises(ValueError, match="E8_SYNTHETIC_LOGIN_REQUIRED"):
        MODULE.read_login()


def test_probe_never_reads_or_serializes_browser_cookie_values():
    source = Path(MODULE.__file__).read_text(encoding="utf-8")
    assert "document.cookie" not in source
    assert "context.cookies(" not in source
    assert "storage_state(" not in source
    assert "cookie_values_read\": False" in source
