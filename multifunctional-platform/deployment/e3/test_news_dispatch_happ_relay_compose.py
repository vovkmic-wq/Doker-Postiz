"""Offline Compose rendering checks for the optional Happ relay sidecar."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest
import yaml


HERE = Path(__file__).parent
DISPATCH_OVERLAY = HERE / "compose.news-dispatch.yaml"
RELAY_OVERLAY = HERE / "compose.news-dispatch-happ-relay.yaml"
PLATFORM_IMAGE = "sha256:" + "a" * 64


def test_happ_overlay_declares_loopback_sidecar_with_no_network_endpoint():
    compose = yaml.safe_load(RELAY_OVERLAY.read_text(encoding="utf-8"))
    services = compose["services"]
    sender = services["news-dispatch"]
    relay = services["telegram-happ-relay"]

    assert sender["environment"] == {"NEWS_TELEGRAM_PROXY": "http://127.0.0.1:17809"}
    assert relay["image"] == "${EDITORIAL_PLATFORM_IMAGE:?Set the exact pinned 0.15.28 platform image}"
    assert relay["profiles"] == ["news-dispatch"]
    assert relay["user"] == "10001:10001"
    assert relay["command"] == ["news-telegram-happ-relay"]
    assert relay["network_mode"] == "service:news-dispatch"
    assert "networks" not in relay and "ports" not in relay and "expose" not in relay
    assert relay["depends_on"] == {"news-dispatch": {"condition": "service_started"}}
    assert relay["read_only"] is True and relay["restart"] == "no"
    assert relay["cap_drop"] == ["ALL"]
    assert relay["security_opt"] == ["no-new-privileges:true"]
    assert len(relay["volumes"]) == 1
    socket_mount = relay["volumes"][0]
    assert socket_mount["source"] == (
        "${NEWS_DISPATCH_HAPP_SOCKET_DIR:?Set the exact verified Happ socket directory}"
    )
    assert socket_mount["target"] == "/run/happ-telegram"
    assert socket_mount["read_only"] is True
    assert socket_mount["bind"]["create_host_path"] is False
    assert "docker.sock" not in repr(compose).casefold()


def test_happ_overlay_renders_as_shared_loopback_namespace_without_publishing(tmp_path):
    cli = shutil.which("docker-compose.exe" if os.name == "nt" else "docker-compose")
    if not cli:
        pytest.skip("offline rendering needs standalone Docker Compose; no daemon is used")

    root = tmp_path / "instance-root"
    (root / "data" / "telegram-deliveries").mkdir(parents=True)
    (root / ".env.local").write_text("# synthetic placeholder\n", encoding="utf-8")
    data = tmp_path / "instance-data" / "telegram-deliveries"
    data.mkdir(parents=True)
    role_env = tmp_path / "role.env"
    role_env.write_text("DATABASE_URL=postgresql://fixture@postgres/news\nTELEGRAM_BOT_TOKEN=\n",
                        encoding="utf-8")
    socket_dir = tmp_path / "happ-socket"
    socket_dir.mkdir()
    base = tmp_path / "base.yaml"
    base.write_text(
        "name: news-relay-fixture\n"
        "services:\n"
        "  postgres:\n"
        "    image: postgres:17\n"
        "    networks: [private]\n"
        "  news-dispatch:\n"
        f"    image: {PLATFORM_IMAGE}\n"
        "    profiles: [news-dispatch]\n"
        "    networks: [private]\n"
        "networks:\n"
        "  private:\n"
        "    internal: true\n",
        encoding="utf-8",
    )
    env = {
        key: value for key, value in os.environ.items()
        if key in {"PATH", "SystemRoot", "WINDIR", "TEMP", "TMP", "USERPROFILE"}
    }
    env.update({
        "EDITORIAL_ROOT_DIR": str(root),
        "EDITORIAL_PLATFORM_IMAGE": PLATFORM_IMAGE,
        "NEWS_DISPATCH_TARGET_ID": "telegram-fixture",
        "NEWS_DISPATCH_ID": "00000000-0000-4000-8000-000000000001",
        "NEWS_DISPATCH_INSTANCE_ID": "news-template",
        "NEWS_DISPATCH_STORAGE_TRUST_DIR": str(tmp_path / "trust"),
        "EDITORIAL_STORAGE_ADMISSION_HOST_DIR": str(tmp_path / "admission"),
        "STORAGE_ADMISSION_DEVICE": "8:32",
        "STORAGE_ADMISSION_MOUNT_ROOT": "/fixture",
        "STORAGE_ADMISSION_DIRECTORY_INODE": "42",
        "EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256": "e" * 64,
        "EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID": "policy-fixture",
        "EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID": "observer-fixture",
        "NEWS_DISPATCH_TARGET_BINDING_SHA256": "b" * 64,
        "NEWS_DISPATCH_DATABASE_IDENTITY_SHA256": "c" * 64,
        "NEWS_DISPATCH_ROLE_ENV_FILE": str(role_env),
        "NEWS_DISPATCH_JOURNAL_DIR": str(data),
        "NEWS_DISPATCH_HAPP_SOCKET_DIR": str(socket_dir),
    })
    for key in list(env):
        if key.startswith("COMPOSE_") or key in {
            "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY",
        }:
            env.pop(key)

    command = [cli, "--profile", "news-dispatch", "-f", str(base), "-f", str(DISPATCH_OVERLAY),
               "-f", str(RELAY_OVERLAY), "config", "--format", "json"]
    result = subprocess.run(command, cwd=HERE.parents[1], env=env, text=True,
                            capture_output=True, check=False, timeout=30)
    assert result.returncode == 0, "offline Compose config failed: " + result.stderr[-1000:]
    config = json.loads(result.stdout)
    relay = config["services"]["telegram-happ-relay"]
    sender = config["services"]["news-dispatch"]
    assert relay["image"] == PLATFORM_IMAGE
    assert relay["network_mode"] == "service:news-dispatch"
    assert "networks" not in relay and relay.get("ports") in (None, [])
    assert relay["command"] == ["news-telegram-happ-relay"]
    assert relay["user"] == "10001:10001"
    assert relay["volumes"][0]["target"] == "/run/happ-telegram"
    assert relay["volumes"][0]["read_only"] is True
    assert Path(relay["volumes"][0]["source"]).name == "happ-socket"
    assert sender["environment"]["NEWS_TELEGRAM_PROXY"] == "http://127.0.0.1:17809"
    assert sender["networks"] == {"private": None}
    assert sender.get("ports") in (None, [])
    assert config["networks"]["private"]["internal"] is True

    without_relay = subprocess.run(
        [cli, "--profile", "news-dispatch", "-f", str(base), "-f", str(DISPATCH_OVERLAY),
         "config", "--format", "json"],
        cwd=HERE.parents[1], env=env, text=True, capture_output=True, check=False, timeout=30,
    )
    assert without_relay.returncode == 0
    assert "telegram-happ-relay" not in json.loads(without_relay.stdout)["services"]
