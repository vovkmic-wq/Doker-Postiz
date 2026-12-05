"""Offline guard for the dedicated E1 runtime Compose merge."""

from __future__ import annotations

import json
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import pytest
import yaml


ROOT = Path(__file__).parent
POSTIZ = ROOT / "compose.postiz-runtime.yaml"
EDITORIAL = ROOT / "compose.editorial-runtime.yaml"
EXPECTED_SERVICES = {
    "editorial-db", "postiz-db", "redis", "elasticsearch", "temporal", "postiz",
    "editorial-api", "editorial-integration",
}


def _synthetic_env_file(path: Path) -> None:
    values = {
        "EDITORIAL_INSTANCE_ID": "e1-offline-check",
        "E1_POSTGRES_IMAGE": "postgres@sha256:" + "a" * 64,
        "E1_REDIS_IMAGE": "redis@sha256:" + "b" * 64,
        "E1_ES_IMAGE": "elasticsearch@sha256:" + "c" * 64,
        "E1_TEMPORAL_IMAGE": "temporal@sha256:" + "d" * 64,
        "EDITORIAL_RUNTIME_IMAGE": "editorial-runtime@sha256:" + "e" * 64,
        "EDITORIAL_RUNTIME_ROOT": str(ROOT.parents[2]).replace("\\", "/"),
        "E1_RUNTIME_LAUNCHER": str(ROOT / "prepare_worker.py").replace("\\", "/"),
        "E1_EDITORIAL_DB_PASSWORD": "synthetic-editorial-db-password",
        "E1_POSTIZ_DB_PASSWORD": "synthetic-postiz-db-password",
        "E1_POSTIZ_JWT_SECRET": "synthetic-postiz-jwt-secret",
        "E1_INTERNAL_KEY": "synthetic-editorial-internal-key",
        "E1_OWNER_ID": "synthetic-owner",
        "E1_ORG_ID": "synthetic-organization",
    }
    path.write_text("\n".join(f"{key}={value}" for key, value in values.items()) + "\n", encoding="utf-8")


def _docker_cli_environment() -> dict[str, str]:
    """Keep host Docker discovery while excluding ambient Compose interpolation."""
    allowed = {
        "PATH", "SYSTEMROOT", "WINDIR", "USERPROFILE", "HOME", "DOCKER_CONFIG",
        "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY",
    }
    return {key: value for key, value in os.environ.items() if key.upper() in allowed}


def test_runtime_compose_sources_are_production_only_and_fail_closed():
    postiz = yaml.safe_load(POSTIZ.read_text(encoding="utf-8"))
    editorial = yaml.safe_load(EDITORIAL.read_text(encoding="utf-8"))
    assert set(postiz["services"]) == {"editorial-db", "postiz-db", "redis", "elasticsearch", "temporal", "postiz"}
    assert set(editorial["services"]) == {"editorial-api", "editorial-integration"}
    assert set(postiz["networks"]) == set(editorial["networks"]) == {"fixture"}
    assert postiz["networks"]["fixture"]["internal"] is True
    assert editorial["networks"]["fixture"]["internal"] is True
    assert postiz["services"]["redis"]["volumes"] == ["redis-data:/data"]
    assert postiz["volumes"]["redis-data"]["name"] == (
        "${EDITORIAL_INSTANCE_ID:?Set the hyphen-only instance ID}_redis"
    )

    api = editorial["services"]["editorial-api"]
    worker = editorial["services"]["editorial-integration"]
    assert api["image"] == (
        "${EDITORIAL_RUNTIME_IMAGE:?Candidate placeholder; runtime preflight must "
        "validate digest and approved receipt for 0.15.28}"
    )
    assert api["entrypoint"] == ["/opt/venv/bin/editorial-agent"]
    assert api["command"] == [
        "--root", "/opt/editorial", "serve", "--host", "0.0.0.0",  # noqa: S104 - internal container bridge only
        "--port", "8092", "--api-only",
    ]
    assert api["networks"]["fixture"]["aliases"] == ["host.docker.internal"]
    assert worker["entrypoint"] == ["/opt/venv/bin/python", "/opt/e1/prepare_worker.py"]
    assert worker["command"] == ["--root", "/opt/editorial", "--interval-seconds", "5"]
    for service in [*postiz["services"].values(), *editorial["services"].values()]:
        assert service["pull_policy"] == "never"
        assert "ports" not in service
        assert service.get("network_mode") != "host"
        for mount in service.get("volumes", []):
            assert "docker.sock" not in str(mount).lower()
    assert postiz["services"]["postiz"]["environment"]["EDITORIAL_INTERNAL_URL"] == (
        "http://host.docker.internal:8092/internal/editorial"
    )
    env = postiz["services"]["postiz"]["environment"]
    assert env["DISABLE_REGISTRATION"] == "true"
    assert api["environment"]["DATABASE_URL"].startswith(
        "postgresql+psycopg://editorial:${E1_EDITORIAL_DB_PASSWORD"
    )
    assert api["depends_on"]["editorial-db"]["condition"] == "service_healthy"
    assert postiz["services"]["editorial-db"]["environment"]["POSTGRES_DB"] == "editorial"
    assert "NOT_SECURED" not in env
    assert "fixture-db" not in json.dumps([postiz, editorial]).lower()
    assert "integration.py" not in json.dumps([postiz, editorial]).lower()
    assert "postgres_host_auth_method" not in json.dumps([postiz, editorial]).lower()
    assert "trust" not in json.dumps([postiz, editorial]).lower()
    assert "build" not in editorial["services"]["editorial-api"]
    assert "extends" not in editorial["services"]["editorial-api"]
    assert "profile-api" not in editorial["services"]
    for service in [*postiz["services"].values(), *editorial["services"].values()]:
        assert service["cpus"] > 0
        assert service["pids_limit"] > 0
        assert service["mem_limit"]
        assert service["memswap_limit"]


def test_runtime_compose_config_renders_offline_with_synthetic_environment():
    docker = shutil.which("docker")
    if not docker:
        pytest.skip("Docker CLI unavailable for offline Compose config render")
    docker_path = Path(docker)
    if os.name == "nt" and docker_path.with_suffix(".exe").exists():
        docker = str(docker_path.with_suffix(".exe"))
    with tempfile.TemporaryDirectory(prefix="e1-config-") as temp_dir:
        env_file = Path(temp_dir) / "synthetic.env"
        _synthetic_env_file(env_file)
        result = subprocess.run(
            [docker, "compose", "--env-file", str(env_file),
             "--project-name", "e1-offline-check",
             "--file", str(POSTIZ), "--file", str(EDITORIAL),
             "config", "--format", "json"],
            cwd=ROOT, env=_docker_cli_environment(), check=False, capture_output=True,
            text=True, timeout=30,
        )
        assert result.returncode == 0, result.stderr
        rendered = json.loads(result.stdout)
        services = rendered["services"]
        assert set(services) == EXPECTED_SERVICES
        assert all(service["pull_policy"] == "never" for service in services.values())
        assert rendered["networks"]["fixture"]["internal"] is True
        assert all(not service.get("ports") for service in services.values())
        assert services["postiz"]["environment"]["EDITORIAL_INTERNAL_URL"] == (
            "http://host.docker.internal:8092/internal/editorial"
        )
        assert services["editorial-api"]["command"][-1] == "--api-only"
        assert services["editorial-integration"]["entrypoint"] == [
            "/opt/venv/bin/python", "/opt/e1/prepare_worker.py",
        ]
        assert "fixture-db" not in services
        assert "editorial-wheel-check" not in services


def test_compose_cli_environment_drops_ambient_interpolation(monkeypatch):
    monkeypatch.setenv("E1_EDITORIAL_DB_PASSWORD", "ambient-must-not-win")
    monkeypatch.setenv("EDITORIAL_RUNTIME_IMAGE", "ambient:latest")
    monkeypatch.setenv("COMPOSE_FILE", "ambient-compose.yaml")
    env = _docker_cli_environment()
    assert env.get("PATH") == os.environ.get("PATH")
    assert "E1_EDITORIAL_DB_PASSWORD" not in env
    assert "EDITORIAL_RUNTIME_IMAGE" not in env
    assert "COMPOSE_FILE" not in env


def test_unpinned_compose_images_are_explicit_candidate_placeholders():
    sources = [yaml.safe_load(path.read_text(encoding="utf-8")) for path in (POSTIZ, EDITORIAL)]
    refs = [service["image"] for source in sources for service in source["services"].values()]
    placeholders = [ref for ref in refs if isinstance(ref, str) and ref.startswith("${")]
    assert placeholders
    assert all("candidate placeholder" in ref.lower() for ref in placeholders)
    assert all("digest" in ref.lower() and "approved receipt" in ref.lower() for ref in placeholders)
    assert "sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9" in refs


def test_prepare_launcher_runs_active_prepare_without_dispatch(monkeypatch, tmp_path):
    from max_postiz_agent import hourly_reserve
    from max_postiz_agent.article_cycle import HourlyArticleCycle
    from max_postiz_agent.server_state import default_settings
    from types import SimpleNamespace

    spec = importlib.util.spec_from_file_location("e1_prepare_worker", ROOT / "prepare_worker.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    class SyntheticStore:
        phases = []

        def read(self):
            settings = default_settings()
            settings["reserve"].update(enabled=True, batch=1)
            return {"paused": False, "settings": settings, "runtime": {}, "revision": 7}

        def assert_running(self):
            return None

        def progress(self, *_args, **kwargs):
            self.phases.append(kwargs)

    class SyntheticReserveStore:
        claims = []

        def disqualify_semantic_ready(self, *_args, **_kwargs):
            return False

        def active_preparation(self):
            return None

        def preparation_only_unknown(self, *_args, **_kwargs):
            return None

        def begin_preparation(self, **kwargs):
            claim = {"id": "synthetic-claim", "control_revision": kwargs["expected_revision"]}
            self.claims.append({"claim": claim, "state": "started"})
            return claim

        def finish_preparation(self, claim, state, *_args):
            self.claims.append({"claim": claim, "state": state})

    class OneIterationStop:
        stopped = False

        def is_set(self):
            return self.stopped

        def wait(self, _seconds):
            self.stopped = True

    store = SyntheticStore()
    core = SimpleNamespace(settings=SimpleNamespace(root=tmp_path))
    cycle = HourlyArticleCycle(core, reserve_mode=True)
    cycle._policy = lambda: {"approval_mode": "automatic", "target_id": "synthetic-target"}
    cycle._load = lambda: {"records": []}
    cycle._record = lambda _ledger, _record_id: {"id": "synthetic-record", "state": "quality_ready"}
    reserve = SyntheticReserveStore()
    preparation = {"selected": 0, "prepared": 0}
    preparer_state = hourly_reserve.PreparationState(store)
    preparer = hourly_reserve.ReserveServerCycle(
        core, state=preparer_state, cycle=cycle,
        reserve_store=reserve,
    )
    preparer._read_records = lambda **_kwargs: 0 if _kwargs.get("count") else []
    def select_article(*_args, **_kwargs):
        preparation["selected"] += 1
        return {"url": "https://synthetic.invalid/item"}

    def prepare_article(_article, reserve_claim):
        preparation["prepared"] += 1
        return {"id": "synthetic-record", "claim": reserve_claim}

    def finish_candidate(claim, _record):
        reserve.finish_preparation(claim, "quality_ready")
        return "quality_ready"

    preparer._select = select_article
    cycle.prepare = prepare_article
    preparer._finish_candidate = finish_candidate
    calls = {"prepare_once": 0, "run_once": 0, "schedule": 0, "publish": 0}
    preparation_results = []
    original_prepare_once = hourly_reserve.ReserveServerCycle.prepare_once

    def prepare_once(instance):
        calls["prepare_once"] += 1
        result = original_prepare_once(instance)
        preparation_results.append(result)
        return result

    def forbidden(name):
        def fail(*_args, **_kwargs):
            calls[name] += 1
            raise AssertionError(f"prepare-only adapter reached {name}")
        return fail

    monkeypatch.setattr(hourly_reserve.ReserveServerCycle, "prepare_once", prepare_once)
    monkeypatch.setattr(hourly_reserve.ReserveServerCycle, "run_once", forbidden("run_once"))
    monkeypatch.setattr(hourly_reserve.ReserveServerCycle, "_schedule", forbidden("schedule"))
    monkeypatch.setattr(HourlyArticleCycle, "publish", forbidden("publish"))
    module._run_preparation_loop(preparer, store, OneIterationStop())
    assert calls == {"prepare_once": 1, "run_once": 0, "schedule": 0, "publish": 0}
    assert [entry["state"] for entry in reserve.claims] == ["started", "quality_ready"]
    assert preparation == {"selected": 1, "prepared": 1}
    assert preparation_results == [{
        "phase": "reserve_refilled", "refilling": True,
        "completed": ["quality_ready"], "last_error": None, "next_run_at": None,
    }]
