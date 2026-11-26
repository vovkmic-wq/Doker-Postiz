"""Contracts for the shared, allowlisted multi-role application image."""

from pathlib import Path
import sys
from types import SimpleNamespace

import platform_entry
import yaml


ROOT = Path(__file__).parent


def test_role_dispatch_is_allowlisted_and_forwards_cli_arguments(monkeypatch):
    received = {}

    def run():
        received["argv"] = list(sys.argv)
        return 7

    monkeypatch.setattr(platform_entry.importlib, "import_module",
                        lambda name: SimpleNamespace(main=run))
    assert platform_entry.dispatch("finance-ingest", ["/input/batch.json"]) == 7
    assert received["argv"] == ["platform:finance-ingest", "/input/batch.json"]


def test_news_role_receives_explicit_arguments_without_global_module_lookup(monkeypatch):
    received = {}

    def run(arguments):
        received["arguments"] = arguments
        return 0

    monkeypatch.setattr(platform_entry.importlib, "import_module",
                        lambda name: SimpleNamespace(main=run))
    assert platform_entry.dispatch("news-poll", ["--once"]) == 0
    assert received["arguments"] == ["--once"]


def test_unknown_role_is_rejected_before_import(monkeypatch, capsys):
    monkeypatch.setattr(platform_entry.importlib, "import_module",
                        lambda _name: (_ for _ in ()).throw(AssertionError("imported")))
    assert platform_entry.dispatch("arbitrary-python-module") == 64
    assert capsys.readouterr().err.strip() == "PLATFORM_ROLE_UNKNOWN"


def test_version_check_requires_module_and_distribution_to_match_01528(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "max_postiz_agent", SimpleNamespace(__version__="0.15.28"))
    monkeypatch.setattr(platform_entry.importlib.metadata, "version", lambda _name: "0.15.28")
    assert platform_entry.dispatch("version-check") == 0
    assert '"application_version": "0.15.28"' in capsys.readouterr().out

    monkeypatch.setattr(platform_entry.importlib.metadata, "version", lambda _name: "0.15.22")
    assert platform_entry.dispatch("version-check") == 78
    assert capsys.readouterr().err.strip() == "PLATFORM_BASE_VERSION_MISMATCH"


def test_platform_image_is_pinned_and_contains_only_non_test_runtime_inputs():
    dockerfile = (ROOT / "Dockerfile.platform").read_text(encoding="utf-8")
    ignore = (ROOT / "Dockerfile.platform.dockerignore").read_text(encoding="utf-8")
    guard = "m.version('max-postiz-agent') == '0.15.28'"
    assert "p.__version__ == '0.15.28'" in dockerfile
    assert guard in dockerfile
    assert dockerfile.index(guard) < dockerfile.index("COPY ")
    assert '"platform_entry"' in dockerfile
    assert "test_*.py" in ignore
    assert "data/" not in ignore
    assert "!multifunctional-platform/profiles/*.py" in ignore
    assert "!multifunctional-platform/contracts/recipes-v1/specs/integration/*.json" in ignore


def test_platform_image_compose_runs_only_the_offline_version_check():
    compose = yaml.safe_load((ROOT / "compose.platform-image.yaml").read_text(encoding="utf-8"))
    service = compose["services"]["editorial-platform-image-check"]
    assert service["image"] == "max-postiz-editorial-platform:0.15.28"
    assert service["command"] == ["version-check"]
    assert service["network_mode"] == "none"
    assert service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert "ports" not in service and "volumes" not in service


def test_shared_image_exposes_only_the_documented_role_names():
    assert set(platform_entry.ROLE_MODULES) == {
        "profile-api", "profile-control-init", "profile-control-role-init", "editorial-db-init", "news-poll",
        "finance-ingest", "recipe-normalizer",
        "media-qa", "max-bridge", "max-browser", "artifact-store", "state-store",
    }
