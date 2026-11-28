"""Check RU E8 gateway wiring without starting a model or container."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[3]
E8 = ROOT / "multifunctional-platform" / "deployment" / "e8"
ROUTER_COMPOSE = ROOT / "multifunctional-platform" / "deployment" / "e2" / "compose.llama-router.yaml"


def test_russian_fixture_gateway_and_worker_network_contract():
    env = os.environ.copy()
    env.update({
        "LLAMA_INTERNAL_SUBNET": "172.31.50.0/24",
        "QWEN_ASSETS": "C:/e8-contract/qwen",
        "MINISTRAL_ASSETS": "C:/e8-contract/ministral",
        "E8_NEWS_MODEL_GATEWAY_IMAGE": "max-postiz-news-model-gateway-e8:0.15.28",
        "E8_EDITORIAL_BASE": "sha256:" + "a" * 64,
        "E8_NEWS_PROFILE_MODEL_NETWORK": "e8-news-contract-profile-model",
        "E8_NEWS_GATEWAY_POLICY_FILE": "C:/e8-contract/policy.json",
        "E8_NEWS_GATEWAY_TOKEN_FILE": "C:/e8-contract/token",
    })
    command = [
        "docker", "compose", "-p", "e8-news-contract", "-f", str(ROUTER_COMPOSE), "-f",
        str(E8 / "compose.news-russian-gateway.yaml"), "config", "--format", "json",
    ]
    try:
        result = subprocess.run(command, check=True, capture_output=True, text=True, env=env)
    except FileNotFoundError:
        pytest.skip("Docker Compose CLI is unavailable")
    config = json.loads(result.stdout)
    gateway = config["services"]["news-model-gateway"]
    assert set(gateway["networks"]) == {"ai_internal", "profile_model"}
    assert "ports" not in gateway
    assert gateway["build"]["args"]["EDITORIAL_BASE"] == env["E8_EDITORIAL_BASE"]
    assert gateway["build"]["network"] == "none"
    assert config["networks"]["ai_internal"]["internal"] is True
    assert config["networks"]["profile_model"]["internal"] is True

    runner = (E8 / "run_news_model_fixture.sh").read_text(encoding="utf-8")
    assert 'client_network_args=(--network "$db_network")' in runner
    assert 'printf \'%s\' "$token" >"$out/state/neighbor-token"' in runner
    assert 'docker network connect "$profile_network" "$client"' in runner
    assert "--neighbor-token-file /case/neighbor-token" in runner
    assert "assert networks(client)=={db,profile}" in runner
    assert "assert networks(gateway)=={profile,backend}" in runner
