"""Render the production preparation overlay without contacting a Docker daemon."""

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


E8 = Path(__file__).resolve().parent
PROFILES = E8.parents[1] / "profiles"
OVERLAYS = (
    PROFILES / "compose.news-prepare.yaml",
    PROFILES / "compose.news-prepare-ru.yaml",
    E8 / "compose.news-ru-opencode-rpc.yaml",
    E8 / "compose.news-ru-production-prepare.yaml",
)


@pytest.mark.parametrize("excluded", [None, "lenobl-47news"])
def test_production_compose_keeps_postgres_and_model_boundaries(tmp_path, excluded):
    standalone = shutil.which("docker-compose.exe" if os.name == "nt" else "docker-compose")
    docker = shutil.which("docker.exe" if os.name == "nt" else "docker")
    if not standalone and not docker:
        pytest.skip("Compose CLI is unavailable")
    compose = [standalone] if standalone else [docker, "compose"]
    env = {
        **os.environ,
        "EDITORIAL_INSTANCE_ID": "isolated-production-news-test",
        "EDITORIAL_DATABASE_NAME": "unused_interpolation",
        "EDITORIAL_NEWS_METRICS_SUPERUSER_USER": "unused_interpolation",
        "EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256": "a" * 64,
        "EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID": "test-policy",
        "EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID": "test-observer",
        "STORAGE_ADMISSION_DEVICE": "8:32",
        "STORAGE_ADMISSION_MOUNT_ROOT": "/example/admission",
        "STORAGE_ADMISSION_DIRECTORY_INODE": "42",
        "NEWS_PREPARE_EDITORIAL_DB_NETWORK": "same-instance-editorial",
        "NEWS_PREPARE_CONTROL_DB_NETWORK": "dedicated-control",
        "NEWS_PREPARE_NEWS_DB_NETWORK": "unused-interpolation",
        "MADLAD_RUNTIME_NETWORK": "unused-interpolation",
        "MODEL_BACKEND_NETWORK": "unused-interpolation",
        "NEWS_OPENCODE_RPC_BIND_IP": "172.28.19.2",
        "NEWS_OPENCODE_RPC_SUBNET": "172.28.19.0/28",
        "NEWS_PRODUCTION_MODEL_SUBNET": "172.28.20.0/28",
        "NEWS_PRODUCTION_MODEL_RELAY_DIR": str(tmp_path / "model-relay"),
    }
    exclusion_key = "EDITORIAL_NEWS_PREPARE_EXCLUDED_SOURCE_IDS"
    env.pop(exclusion_key, None)
    if excluded is not None:
        env[exclusion_key] = excluded
    for name in (
        "EDITORIAL_CONTROL_DSN_SECRET_FILE", "EDITORIAL_DATABASE_URL_SECRET_FILE",
        "EDITORIAL_NEWS_METRICS_DSN_SECRET_FILE", "EDITORIAL_NEWS_METRICS_SUPERUSER_DSN_SECRET_FILE",
        "EDITORIAL_NEWS_MIGRATION_DSN_SECRET_FILE", "EDITORIAL_NEWS_RUNTIME_DSN_SECRET_FILE",
        "EDITORIAL_SETTINGS_ROOT", "EDITORIAL_STORAGE_ADMISSION_HOST_DIR",
        "EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_HOST_FILE", "EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_HOST_FILE",
        "MODEL_GATEWAY_POLICY_SECRET_FILE", "MODEL_GATEWAY_TOKEN_SECRET_FILE",
        "NEWS_MODEL_POLICY_SECRET_FILE", "NEWS_MODEL_PROFILE_SECRET_FILE",
    ):
        env[name] = str(tmp_path / name.lower())
    for name, digit in (
        ("A22N_NEWS_OPENCODE_RPC_IMAGE", "a"), ("A22N_OPENCODE_BASE_IMAGE", "b"),
        ("EDITORIAL_BASE", "c"), ("MODEL_GATEWAY_IMAGE", "d"), ("NEWS_PREPARE_IMAGE", "e"),
    ):
        env[name] = "sha256:" + digit * 64

    cmd = [*compose, "--project-name", "e8-production-contract"]
    for path in OVERLAYS:
        cmd += ["-f", str(path)]
    cmd += ["config", "--format", "json"]
    disabled = subprocess.run(cmd, check=True, capture_output=True, encoding="utf-8", env=env)
    assert not json.loads(disabled.stdout).get("services")
    cmd[len(compose):len(compose)] = ["--profile", "news-production-prepare"]
    enabled = subprocess.run(cmd, check=True, capture_output=True, encoding="utf-8", env=env)
    rendered = json.loads(enabled.stdout)
    services = rendered["services"]
    assert set(services) == {"news-prepare", "news-prepare-opencode", "model-gateway"}
    worker, opencode, gateway = (
        services[name] for name in ("news-prepare", "news-prepare-opencode", "model-gateway")
    )
    assert set(worker["networks"]) == {"editorial_db", "control_db", "opencode_rpc"}
    assert set(opencode["networks"]) == {"opencode_rpc", "profile_model"}
    assert set(gateway["networks"]) == {"profile_model"}
    assert rendered["networks"]["editorial_db"]["name"] == "same-instance-editorial"
    assert rendered["networks"]["opencode_rpc"]["internal"] is True
    assert rendered["networks"]["profile_model"]["internal"] is True
    assert not ({"news_db", "madlad_runtime", "model_backend"} & set(rendered["networks"]))
    assert not gateway.get("extra_hosts")
    assert gateway["environment"]["MODEL_GATEWAY_UPSTREAM_SOCKET"] == "/run/model-upstream/llama-router.sock"
    [relay] = gateway["volumes"]
    assert relay["target"] == "/run/model-upstream"
    assert Path(relay["source"]) == tmp_path / "model-relay"
    assert relay["read_only"] is True and not relay["bind"]["create_host_path"]
    assert all(not any(row["target"] == "/run/model-upstream" for row in service["volumes"])
               for service in (worker, opencode))
    assert all(not service.get("ports") and not service.get("build") for service in services.values())
    assert worker["environment"][exclusion_key] == (excluded or "")
    assert all(exclusion_key not in service["environment"] for service in (opencode, gateway))
    assert worker["environment"]["EDITORIAL_NEWS_TRANSLATION_MODE"] == "none"
    assert worker["environment"]["EDITORIAL_STORAGE_ADMISSION_MODE"] == "required"
    assert worker["environment"]["EDITORIAL_NEWS_PREPARE_DATABASE_LAYOUT"] == "shared_instance"
    assert {row["source"] for row in worker["secrets"]} == {
        "editorial_database_url", "control_dsn", "news_runtime_dsn",
        "storage_policy_public_key", "storage_snapshot_public_key",
    }
    assert opencode["environment"]["NEWS_OPENCODE_SCOPE"] == "production-news-prepare"
    assert opencode["environment"]["NEWS_PRODUCTION_MODEL_GATEWAY_TOKEN_FILE"] == "/run/secrets/model_gateway_token"  # noqa: S105 - path
    assert "NEWS_MODEL_GATEWAY_TOKEN_FILE" not in opencode["environment"]
    assert all(not any(marker in key for marker in ("migration", "superuser", "admin"))
               for key in rendered["secrets"])
