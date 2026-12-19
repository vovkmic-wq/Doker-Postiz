"""Check E8's Russian fixture uses the production worker/gateway topology."""

from pathlib import Path
import json
import os
import subprocess

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[3]
E8 = ROOT / "multifunctional-platform" / "deployment" / "e8"
PROFILES = ROOT / "multifunctional-platform" / "profiles"


def _compose_tags(path):
    document = yaml.compose(path.read_text(encoding="utf-8"))
    assert isinstance(document, yaml.MappingNode)
    return {key.value: value for key, value in document.value}


def test_russian_fixture_reuses_production_gateway_and_prepare_worker():
    production = yaml.safe_load((PROFILES / "compose.news-prepare.yaml").read_text(encoding="utf-8"))
    services = production["services"]
    gateway = services["model-gateway"]
    worker = services["news-prepare"]
    sidecar = services["news-prepare-opencode"]
    assert set(gateway["networks"]) == {"profile_model", "model_backend"}
    assert "ports" not in gateway and "ports" not in worker and "ports" not in sidecar
    assert sidecar["network_mode"] == "service:news-prepare"
    assert "news-prepare-schema" in worker["depends_on"]
    assert "model-gateway" in worker["depends_on"]

    ru = _compose_tags(PROFILES / "compose.news-prepare-ru.yaml")
    fixture = _compose_tags(E8 / "compose.news-prepare-fixture.yaml")
    assert {key.value for key, _ in ru["services"].value} == {"news-prepare"}
    assert {key.value for key, _ in fixture["services"].value} == {
        "llama-router", "news-metrics-role-init", "news-prepare", "news-prepare-opencode",
    }

    runner = (E8 / "run_news_model_fixture.sh").read_text(encoding="utf-8")
    assert '"$code/profiles/compose.news-prepare.yaml"' in runner
    assert '"$code/profiles/compose.news-prepare-ru.yaml"' in runner
    assert '"$code/deployment/e8/compose.news-prepare-fixture.yaml"' in runner
    assert "--worker-readback" in runner
    assert 'EDITORIAL_CONTROL_DSN_SECRET_FILE="$out/state/control-reader.dsn"' in runner
    assert 'EDITORIAL_DATABASE_URL_SECRET_FILE="$out/state/hub-prepare.dsn"' in runner
    assert 'dc ps -q news-prepare' in runner and 'dc ps -q model-gateway' in runner
    assert 'docker exec "$client" /opt/venv/bin/python "/code/deployment/e8/soak_${profile}_prepare.py"' in runner
    assert 'EDITORIAL_STORAGE_ADMISSION_MODE: synthetic_test' in (E8 / "compose.news-prepare-fixture.yaml").read_text()


def test_russian_compose_files_merge_with_profile_network_fences():
    env = os.environ.copy()
    model_bundle = E8 / "verified-model-bundle"
    env.update({
        "COMPOSE_DISABLE_ENV_FILE": "1",
        "LLAMA_INTERNAL_SUBNET": "172.31.51.0/24",
        "LLAMA_ROUTER_CPUS": "4",
        "E8_MODELS_DIR": str(model_bundle),
        "QWEN_ASSETS": "C:/e8-compose/qwen",
        "MINISTRAL_ASSETS": "C:/e8-compose/ministral",
        "EDITORIAL_BASE": "sha256:" + "a" * 64,
        "NEWS_PREPARE_IMAGE": "max-postiz-news-prepare-e8:0.15.28",
        "MODEL_GATEWAY_IMAGE": "max-postiz-news-model-gateway-e8:0.15.28",
        "MODEL_BACKEND_NETWORK": "e8-contract_ai_internal",
        "MADLAD_RUNTIME_NETWORK": "e8-contract_ai_internal",
        "NEWS_PREPARE_EDITORIAL_DB_NETWORK": "e8-contract_editorial_db",
        "NEWS_PREPARE_CONTROL_DB_NETWORK": "e8-contract_control_db",
        "NEWS_PREPARE_NEWS_DB_NETWORK": "e8-contract_news_db",
        "E8_FIXTURE_DATABASE_HOST": "project-db",
        "EDITORIAL_INSTANCE_ID": "e8-news-a1b2c3d4",
        "EDITORIAL_DATABASE_NAME": "e8_news_a1b2c3d4_editorial",
        "EDITORIAL_NEWS_METRICS_SUPERUSER_USER": "postgres",
        "EDITORIAL_PREPARE_TICK_SECONDS": "300",
        "EDITORIAL_SETTINGS_ROOT": "C:/e8-compose/settings",
        "EDITORIAL_STORAGE_ADMISSION_HOST_DIR": "C:/e8-compose/storage",
        "STORAGE_ADMISSION_DEVICE": "8:32",
        "STORAGE_ADMISSION_MOUNT_ROOT": "/srv/max-postiz-e1",
        "STORAGE_ADMISSION_DIRECTORY_INODE": "12345",
        "E8_NEWS_OPENCODE_RUNTIME_HOST_DIR": "C:/e8-compose/opencode-runtime",
        "E8_NEWS_OPENCODE_REQUESTS_HOST_DIR": "C:/e8-compose/opencode-requests",
        "EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_HOST_FILE": "C:/e8-compose/policy.pub",
        "EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_HOST_FILE": "C:/e8-compose/snapshot.pub",
        "EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256": "0" * 64,
        "EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID": "unused-synthetic-policy",
        "EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID": "unused-synthetic-snapshot",
        "EDITORIAL_DATABASE_URL_SECRET_FILE": "C:/e8-compose/hub.dsn",
        "EDITORIAL_CONTROL_DSN_SECRET_FILE": "C:/e8-compose/control.dsn",
        "NEWS_PREPARE_HUB_ADMIN_DSN_SECRET_FILE": "C:/e8-compose/hub-admin.dsn",
        "NEWS_PREPARE_HUB_ADMIN_USER": "hub_provision",
        "NEWS_PREPARE_HUB_DATABASE_NAME": "hub_test",
        "NEWS_PREPARE_HUB_DATABASE_HOST": "project-db",
        "EDITORIAL_NEWS_RUNTIME_DSN_SECRET_FILE": "C:/e8-compose/runtime.dsn",
        "EDITORIAL_NEWS_MIGRATION_DSN_SECRET_FILE": "C:/e8-compose/migration.dsn",
        "EDITORIAL_NEWS_METRICS_DSN_SECRET_FILE": "C:/e8-compose/metrics.dsn",
        "EDITORIAL_NEWS_METRICS_SUPERUSER_DSN_SECRET_FILE": "C:/e8-compose/superuser.dsn",
        "MODEL_GATEWAY_POLICY_SECRET_FILE": "C:/e8-compose/gateway.json",
        "MODEL_GATEWAY_TOKEN_SECRET_FILE": "C:/e8-compose/token",
        "NEWS_MODEL_POLICY_SECRET_FILE": "C:/e8-compose/model-policy.json",
        "NEWS_MODEL_PROFILE_SECRET_FILE": "C:/e8-compose/model-profile.json",
    })
    command = ["docker", "compose", "-p", "e8-contract",
               "-f", str(PROFILES / "compose.news-prepare.yaml"),
               "-f", str(ROOT / "multifunctional-platform" / "deployment" / "e2" / "compose.llama-router.yaml"),
               "-f", str(PROFILES / "compose.news-prepare-ru.yaml"),
               "-f", str(PROFILES / "compose.news-prepare-hub-provision.yaml"),
               "-f", str(E8 / "compose.news-prepare-fixture.yaml"), "config", "--format", "json"]
    try:
        result = subprocess.run(command, check=True, capture_output=True, encoding="utf-8", env=env)
    except FileNotFoundError:
        pytest.skip("Docker Compose CLI is unavailable")
    config = json.loads(result.stdout)
    worker = config["services"]["news-prepare"]
    gateway = config["services"]["model-gateway"]
    assert Path(worker["build"]["context"]).resolve() == ROOT
    assert Path(gateway["build"]["context"]).resolve() == ROOT
    router_files = {volume["target"]: Path(volume["source"])
                    for volume in config["services"]["llama-router"]["volumes"]}
    router = config["services"]["llama-router"]
    assert router["cpus"] == 4.0
    assert router["environment"]["LLAMA_ROUTER_CPUS"] == "4"
    assert router_files["/opt/e2/llama_router_entry.py"] == model_bundle / "llama_router_entry.py"
    assert router_files["/opt/e2/models.lock.json"] == model_bundle / "models.lock.json"
    assert config["networks"]["ai_internal"] == config["networks"]["model_backend"]
    assert config["networks"]["ai_internal"]["external"] is True
    assert set(worker["networks"]) == {"editorial_db", "control_db", "news_db", "profile_model"}
    assert set(gateway["networks"]) == {"profile_model", "model_backend"}
    assert worker["environment"]["EDITORIAL_STORAGE_ADMISSION_MODE"] == "synthetic_test"
    assert worker["environment"]["E8_SYNTHETIC_TRANSPORT"] == "1"
    assert worker["environment"]["EDITORIAL_PREPARE_TICK_SECONDS"] == "300"
    assert "ports" not in worker and "ports" not in gateway
    assert config["services"]["news-prepare-opencode"]["network_mode"] == "service:news-prepare"
    assert "madlad_runtime" not in worker["networks"]
    assert "docker.sock" not in repr(config).lower()
    assert "news_prepare_hub_admin_dsn" not in repr(worker)
    assert "news-prepare-hub-role-init" not in config["services"]
    provisioned = subprocess.run(
        [*command[:4], "--profile", "provision", *command[4:]],
        check=True, capture_output=True, encoding="utf-8", env=env,
    )
    provision = json.loads(provisioned.stdout)["services"]["news-prepare-hub-role-init"]
    assert {row["source"] for row in provision["secrets"]} == {
        "editorial_database_url", "news_prepare_hub_admin_dsn",
    }
    assert any(row["target"] == "/srv/editorial/data/opencode-runtime"
               and row["source"].endswith("opencode-runtime") for row in worker["volumes"])
