"""Contracts for the shared, allowlisted multi-role application image."""

from pathlib import Path
import sys
from types import SimpleNamespace

import platform_entry
import yaml


ROOT = Path(__file__).parent


def test_news_dispatch_role_loads_the_packaged_worker(monkeypatch):
    from max_postiz_agent import news_dispatch_worker

    calls = []
    monkeypatch.setattr(news_dispatch_worker, "main", lambda: calls.append(list(sys.argv)) or 0)
    assert platform_entry.main(["news-dispatch", "--help"]) == 0
    assert calls == [["platform:news-dispatch", "--help"]]


def test_role_dispatch_is_allowlisted_and_forwards_cli_arguments(monkeypatch):
    received = {}

    def run():
        received["argv"] = list(sys.argv)
        return 7

    monkeypatch.setattr(platform_entry.importlib, "import_module",
                        lambda name: SimpleNamespace(main=run))
    assert platform_entry.dispatch("finance-ingest", ["/input/batch.json"]) == 7
    assert received["argv"] == ["platform:finance-ingest", "/input/batch.json"]


def test_media_roles_run_through_the_normal_entrypoint(monkeypatch):
    received = []

    def run():
        received.append(list(sys.argv))
        return 0

    monkeypatch.setattr(platform_entry.importlib, "import_module",
                        lambda name: SimpleNamespace(main=run))
    assert platform_entry.main(["media-generation"]) == 0
    assert platform_entry.main(["media-video-generation"]) == 0
    assert platform_entry.main(["media-qa-service"]) == 0
    assert received == [
        ["platform:media-generation"],
        ["platform:media-video-generation"],
        ["platform:media-qa-service"],
    ]


def test_recipe_normalizer_healthcheck_runs_through_shared_entrypoint(monkeypatch):
    import recipe_normalizer_runner

    calls = []
    monkeypatch.setattr(
        recipe_normalizer_runner, "_healthcheck", lambda: calls.append(True) or 0
    )

    assert platform_entry.main(["recipe-normalizer", "--healthcheck"]) == 0
    assert calls == [True]


def test_media_roles_use_the_real_modules_through_the_common_launcher(monkeypatch, tmp_path):
    assert platform_entry.main(["media-generation", "--healthcheck"]) == 0
    assert platform_entry.main(["media-video-generation", "--healthcheck"]) == 0

    token_file = tmp_path / "qa-token"
    token_file.write_text("synthetic-test-token", encoding="utf-8")
    monkeypatch.setenv("MEDIA_QA_TOKEN_FILE", str(token_file))
    observed = {}

    def fake_uvicorn_run(app, **kwargs):
        observed["paths"] = {route.path for route in app.routes}
        observed["kwargs"] = kwargs

    monkeypatch.setitem(sys.modules, "uvicorn", SimpleNamespace(run=fake_uvicorn_run))
    assert platform_entry.main(["media-qa-service"]) == 0
    assert {"/health/ready", "/v1/media/qa", "/v1/media/video-qa"} <= observed["paths"]
    assert observed["kwargs"]["host"] == "0.0.0.0"  # noqa: S104
    assert observed["kwargs"]["port"] == 8098


def test_media_compose_uses_allowlisted_entrypoint_roles_without_host_ports_or_socket():
    compose = yaml.safe_load((ROOT / "compose.media-generation.yaml").read_text(encoding="utf-8"))
    qa = compose["services"]["media-qa-service"]
    worker = compose["services"]["media-generation-worker"]
    video_worker = compose["services"]["media-video-generation-worker"]
    qa_dockerfile = (ROOT / "Dockerfile.media-qa-service").read_text(encoding="utf-8")
    worker_dockerfile = (ROOT / "Dockerfile.media-generation").read_text(encoding="utf-8")
    video_worker_dockerfile = (ROOT / "Dockerfile.media-video-generation").read_text(encoding="utf-8")
    assert 'CMD ["media-qa-service"]' in qa_dockerfile
    assert 'CMD ["media-generation"]' in worker_dockerfile
    assert 'CMD ["media-video-generation"]' in video_worker_dockerfile
    assert "ENTRYPOINT" not in qa_dockerfile
    assert "ENTRYPOINT" not in worker_dockerfile
    assert "ENTRYPOINT" not in video_worker_dockerfile
    assert "/opt/editorial/profiles" in qa_dockerfile
    assert "/opt/editorial/profiles" in worker_dockerfile
    assert "COPY multifunctional-platform/profiles/platform_entry.py ./" in qa_dockerfile
    assert "COPY multifunctional-platform/profiles/platform_entry.py ./" in worker_dockerfile
    assert "COPY multifunctional-platform/profiles/platform_entry.py ./" in video_worker_dockerfile
    for filename, dockerfile in (("media-generation", worker_dockerfile),
                                  ("media-video-generation", video_worker_dockerfile)):
        for module in ("storage_admission.py", "storage_governance.py",
                       "storage_governance_runtime.py"):
            assert f"COPY multifunctional-platform/profiles/{module} ./" in dockerfile
        service = compose["services"][filename + "-worker"]
        assert service["environment"]["EDITORIAL_STORAGE_ADMISSION_MODE"] == "required"
        admission_mounts = [mount for mount in service["volumes"]
                            if isinstance(mount, dict) and mount.get("target") == "/run/storage-admission"]
        assert len(admission_mounts) == 1
        assert admission_mounts[0]["type"] == "bind"
        assert admission_mounts[0]["read_only"] is True
        assert admission_mounts[0]["bind"] == {"create_host_path": False}
    assert "ports" not in qa and "ports" not in worker and "ports" not in video_worker
    for service in (qa, worker, video_worker):
        assert all("docker.sock" not in str(mount) for mount in service.get("volumes", []))


def test_news_role_receives_explicit_arguments_without_global_module_lookup(monkeypatch):
    received = {}

    def run(arguments):
        received["arguments"] = arguments
        return 0

    monkeypatch.setattr(platform_entry.importlib, "import_module",
                        lambda name: SimpleNamespace(main=run))
    assert platform_entry.dispatch("news-poll", ["--once"]) == 0
    assert received["arguments"] == ["--once"]


def test_news_prepare_role_uses_the_shared_entrypoint_without_sender_arguments(monkeypatch):
    received = {}

    def run():
        received["argv"] = list(sys.argv)
        return 0

    def import_module(name):
        received["module"] = name
        return SimpleNamespace(main=run)

    monkeypatch.setattr(platform_entry.importlib, "import_module",
                        import_module)
    assert platform_entry.main(["news-prepare", "--once"]) == 0
    assert received == {"module": "news_prepare_runner", "argv": ["platform:news-prepare", "--once"]}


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
        "news-prepare", "news-dispatch", "news-poll-admission-issuer",
        "news-telegram-happ-relay",
        "finance-ingest", "recipe-normalizer",
        "media-qa", "media-qa-service", "media-generation", "media-video-generation",
        "max-bridge", "max-browser", "artifact-store", "state-store",
    }
