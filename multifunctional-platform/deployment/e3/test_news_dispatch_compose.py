"""Offline rendering contract for the opt-in NEWS dispatch role."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).parent
PLATFORM_ROOT = HERE.parents[1]
EXAMPLES = PLATFORM_ROOT / "profiles" / "examples"
OVERLAY = HERE / "compose.news-dispatch.yaml"
sys.path.insert(0, str(PLATFORM_ROOT / "profiles"))

import pytest  # noqa: E402
import yaml  # noqa: E402
from instance_plan import render_instance_compose  # noqa: E402


PLATFORM_IMAGE = "sha256:" + "a" * 64
POSTGRES_IMAGE = "docker.io/library/postgres:17@sha256:" + "d" * 64


def test_dispatch_overlay_is_opt_in_and_only_uses_the_instance_private_network():
    compose = yaml.safe_load(OVERLAY.read_text(encoding="utf-8"))
    service = compose["services"]["news-dispatch"]

    assert service["profiles"] == ["news-dispatch"]
    assert service["image"] == "${EDITORIAL_PLATFORM_IMAGE:?Set the exact pinned 0.15.28 platform image}"
    assert service["pull_policy"] == "never"
    assert service["user"] == "10001:10001"
    assert service["command"] == [
        "news-dispatch", "--root", "/srv/editorial", "--target-id",
        "${NEWS_DISPATCH_TARGET_ID:?Set the exact approved Telegram target ID}",
        "--binding-hash",
        "${NEWS_DISPATCH_TARGET_BINDING_SHA256:?Set the externally approved target binding SHA-256}",
        "--database-identity-sha256",
        "${NEWS_DISPATCH_DATABASE_IDENTITY_SHA256:?Set the externally approved PostgreSQL identity SHA-256}",
    ]
    assert service["networks"] == ["private"]
    assert "ports" not in service and "expose" not in service
    assert service["restart"] == "no"
    assert service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert service["security_opt"] == ["no-new-privileges:true"]
    config_mount, role_env_mount, journal_mount = service["volumes"]
    assert config_mount["target"] == "/srv/editorial" and config_mount["read_only"] is True
    assert config_mount["bind"]["create_host_path"] is False
    assert role_env_mount["target"] == "/srv/editorial/.env.local"
    assert role_env_mount["read_only"] is True
    assert role_env_mount["bind"]["create_host_path"] is False
    assert journal_mount["target"] == "/srv/editorial/data/telegram-deliveries"
    assert journal_mount["read_only"] is False
    assert journal_mount["bind"]["create_host_path"] is False
    assert not any("happ" in str(value).casefold() for value in service.get("environment", {}))


def test_dispatch_overlay_renders_against_generated_instance_without_external_routes(tmp_path):
    compose_cli = shutil.which("docker-compose.exe" if os.name == "nt" else "docker-compose")
    if not compose_cli:
        pytest.skip("offline Compose rendering requires the standalone Compose CLI; no daemon is used")

    instance_root = tmp_path / "instance-root"
    instance_root.mkdir()
    (instance_root / "data" / "telegram-deliveries").mkdir(parents=True)
    (instance_root / ".env.local").write_text("# synthetic mountpoint\n", encoding="utf-8")
    data_root = tmp_path / "instance-data"
    (data_root / "news-template" / "telegram-deliveries").mkdir(parents=True)
    secret_root = tmp_path / "ignored-test-secrets"
    secret_root.mkdir()
    secret_files = {}
    for name in (
        "postgres_password", "database_url", "internal_key", "owner_user_id",
        "owner_organization_id", "dispatch_role_env",
    ):
        path = secret_root / name
        value = (
            "DATABASE_URL=postgresql://fixture_user:fixture_password@postgres/news_template_editorial\n"
            "TELEGRAM_BOT_TOKEN=\n"
            if name == "dispatch_role_env" else "synthetic-only\n"
        )
        path.write_text(value, encoding="utf-8")
        secret_files[name] = path

    base = tmp_path / "instance.yaml"
    base.write_text(render_instance_compose(EXAMPLES, "news-template", PLATFORM_IMAGE,
                                            POSTGRES_IMAGE), encoding="utf-8")
    env = {
        key: value for key, value in os.environ.items()
        if key in {"PATH", "SystemRoot", "WINDIR", "TEMP", "TMP", "USERPROFILE"}
    }
    env.update({
        "EDITORIAL_ROOT_DIR": str(instance_root),
        "EDITORIAL_INSTANCE_DATA_ROOT": str(data_root),
        "EDITORIAL_INSTANCE_SECRET_ROOT": str(secret_root),
        "EDITORIAL_INSTANCE_ID": "news-template",
        "EDITORIAL_CONTROL_NETWORK_NAME": "control-owner-fixture",
        "EDITORIAL_POSTGRES_PASSWORD_FILE": str(secret_files["postgres_password"]),
        "EDITORIAL_DATABASE_URL_FILE": str(secret_files["database_url"]),
        "EDITORIAL_INTERNAL_KEY_FILE": str(secret_files["internal_key"]),
        "EDITORIAL_OWNER_USER_ID_FILE": str(secret_files["owner_user_id"]),
        "EDITORIAL_OWNER_ORGANIZATION_ID_FILE": str(secret_files["owner_organization_id"]),
        "EDITORIAL_PLATFORM_IMAGE": PLATFORM_IMAGE,
        "NEWS_DISPATCH_TARGET_ID": "telegram-news-fixture",
        "NEWS_DISPATCH_TARGET_BINDING_SHA256": "b" * 64,
        "NEWS_DISPATCH_DATABASE_IDENTITY_SHA256": "c" * 64,
        "NEWS_DISPATCH_ROLE_ENV_FILE": str(secret_files["dispatch_role_env"]),
        "NEWS_DISPATCH_JOURNAL_DIR": str(data_root / "news-template" / "telegram-deliveries"),
    })
    for key in list(env):
        if key.startswith("COMPOSE_") or key in {
            "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY",
        }:
            env.pop(key)

    result = subprocess.run(
        [compose_cli, "--profile", "news-dispatch", "-f", str(base), "-f", str(OVERLAY),
         "config", "--format", "json"],
        cwd=PLATFORM_ROOT, env=env, text=True, capture_output=True, check=False, timeout=30,
    )
    assert result.returncode == 0, "offline Compose config failed: " + result.stderr[-1000:]
    config = json.loads(result.stdout)
    service = config["services"]["news-dispatch"]
    assert service["image"] == PLATFORM_IMAGE
    assert service["command"] == [
        "news-dispatch", "--root", "/srv/editorial", "--target-id", "telegram-news-fixture",
        "--binding-hash", "b" * 64, "--database-identity-sha256", "c" * 64,
    ]
    assert service["networks"] == {"private": None}
    assert service.get("ports") in (None, [])
    mounts = {mount["target"]: mount for mount in service["volumes"]}
    assert mounts["/srv/editorial"]["read_only"] is True
    assert mounts["/srv/editorial/.env.local"]["read_only"] is True
    assert mounts["/srv/editorial/data/telegram-deliveries"].get("read_only", False) is False
    journal_source = Path(mounts["/srv/editorial/data/telegram-deliveries"]["source"])
    assert journal_source.parts[-2:] == ("news-template", "telegram-deliveries")
    assert set(config["services"]["profile-api"]["networks"]) == {"private", "control", "bff"}
    assert config["networks"]["control"]["name"] == "control-owner-fixture"
    assert config["networks"]["bff"]["name"] == "editorial-api-news-template"
    assert "TELEGRAM_BOT_TOKEN" not in service.get("environment", {})
    assert Path(mounts["/srv/editorial/.env.local"]["source"]).name == "dispatch_role_env"

    default_result = subprocess.run(
        [compose_cli, "-f", str(base), "-f", str(OVERLAY), "config", "--format", "json"],
        cwd=PLATFORM_ROOT, env=env, text=True, capture_output=True, check=False, timeout=30,
    )
    assert default_result.returncode == 0
    assert "news-dispatch" not in json.loads(default_result.stdout)["services"]
