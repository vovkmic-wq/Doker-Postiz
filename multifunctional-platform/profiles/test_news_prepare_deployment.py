"""Static isolation contract for the per-profile NEWS Compose overlay."""

from pathlib import Path

import yaml


ROOT = Path(__file__).parent


def test_prepare_compose_keeps_gateway_off_database_and_worker_off_sender_routes():
    document = yaml.safe_load((ROOT / "compose.news-prepare.yaml").read_text(encoding="utf-8"))
    services = document["services"]
    worker = services["news-prepare"]
    gateway = services["model-gateway"]
    schema = services["news-prepare-schema"]
    opencode = services["news-prepare-opencode"]

    assert set(gateway["networks"]) == {"profile_model", "model_backend"}
    assert set(schema["networks"]) == {"news_db"}
    assert set(schema["secrets"]) >= {"news_migration_dsn", "news_runtime_dsn"}
    assert "news_migration_dsn" not in worker["secrets"]
    assert "news_runtime_dsn" in worker["secrets"]
    assert "model_backend" not in worker["networks"]
    assert opencode["network_mode"] == "service:news-prepare"
    assert "model_gateway_token" not in worker["secrets"]
    assert "model_gateway_token" in opencode["secrets"] and "model_gateway_token" in gateway["secrets"]
    assert "ports" not in worker and "ports" not in gateway and "ports" not in opencode
    assert "docker.sock" not in repr(document).lower()
    assert worker["read_only"] is True and gateway["read_only"] is True
    assert worker["cap_drop"] == ["ALL"] and gateway["cap_drop"] == ["ALL"]
    assert "EDITORIAL_INSTANCE_ID" in worker["environment"]
    assert worker["environment"]["EDITORIAL_STORAGE_ADMISSION_MODE"] == "required"
    assert worker["environment"]["EDITORIAL_STORAGE_ADMISSION_INPUT_DIR"] == "/run/storage-admission"
    admission_mount = next(value for value in worker["volumes"]
                           if isinstance(value, dict) and value.get("target") == "/run/storage-admission")
    assert admission_mount["source"].startswith("${EDITORIAL_STORAGE_ADMISSION_HOST_DIR:")
    assert admission_mount["read_only"] is True
    assert admission_mount["bind"] == {"create_host_path": False}
    assert "profile_id" not in gateway["environment"]


def test_hub_admin_is_only_mounted_in_opt_in_role_provisioner():
    base = yaml.safe_load((ROOT / "compose.news-prepare.yaml").read_text(encoding="utf-8"))
    overlay = yaml.safe_load((ROOT / "compose.news-prepare-hub-provision.yaml").read_text(encoding="utf-8"))
    assert "news_prepare_hub_admin_dsn" not in repr(base)
    assert set(overlay["services"]) == {"news-prepare-hub-role-init"}
    provision = overlay["services"]["news-prepare-hub-role-init"]
    assert provision["profiles"] == ["provision"]
    assert provision["networks"] == ["editorial_db"]
    assert set(provision["secrets"]) == {"editorial_database_url", "news_prepare_hub_admin_dsn"}
    assert provision["read_only"] is True and provision["restart"] == "no"
    assert "EDITORIAL_DATABASE_URL_SECRET_FILE" in base["secrets"]["editorial_database_url"]["file"]


def test_ru_prepare_overlay_forces_passthrough_and_removes_madlad_network():
    # Compose's !override/!reset tags are meaningful here: ordinary YAML merge
    # would append madlad_runtime back onto the worker or leave it declared.
    document = yaml.compose((ROOT / "compose.news-prepare-ru.yaml").read_text(encoding="utf-8"))

    def mapping(node):
        assert isinstance(node, yaml.MappingNode)
        return {key.value: value for key, value in node.value}

    def scalar(node):
        assert isinstance(node, yaml.ScalarNode)
        return node.value

    root = mapping(document)
    services = mapping(root["services"])
    worker = mapping(services["news-prepare"])
    environment = mapping(worker["environment"])
    assert scalar(environment["EDITORIAL_NEWS_TRANSLATION_MODE"]) == "none"

    worker_networks = worker["networks"]
    assert worker_networks.tag == "!override"
    assert {scalar(network) for network in worker_networks.value} == {
        "editorial_db", "control_db", "news_db", "profile_model",
    }

    network_definitions = mapping(root["networks"])
    madlad_runtime = network_definitions["madlad_runtime"]
    assert madlad_runtime.tag == "!reset" and scalar(madlad_runtime) == "null"


def test_e8_ru_fixture_overlay_enables_only_synthetic_worker_admission():
    fixture_path = ROOT.parent / "deployment" / "e8" / "compose.news-prepare-fixture.yaml"
    document = yaml.compose(fixture_path.read_text(encoding="utf-8"))

    def mapping(node):
        assert isinstance(node, yaml.MappingNode)
        return {key.value: value for key, value in node.value}

    def scalar(node):
        assert isinstance(node, yaml.ScalarNode)
        return node.value

    root = mapping(document)
    services = mapping(root["services"])
    worker = mapping(services["news-prepare"])
    environment = mapping(worker["environment"])
    assert scalar(environment["EDITORIAL_STORAGE_ADMISSION_MODE"]) == "synthetic_test"
    assert scalar(environment["EDITORIAL_STORAGE_ADMISSION_INPUT_DIR"]) == "/run/storage-admission"
    assert scalar(environment["E8_SYNTHETIC_TRANSPORT"]) == "1"
    networks = worker["networks"]
    assert networks.tag == "!override"
    assert {scalar(value) for value in networks.value} == {
        "editorial_db", "control_db", "news_db", "profile_model",
    }
    assert "sender" not in repr(document).lower()
    assert "ports" not in repr(document).lower()


def test_news_prepare_images_pin_both_module_and_distribution_to_01528():
    for filename in ("Dockerfile.news-prepare", "Dockerfile.model-gateway"):
        text = (ROOT / filename).read_text(encoding="utf-8")
        assert "p.__version__ == '0.15.28'" in text
        assert "m.version('max-postiz-agent') == '0.15.28'" in text


def test_news_prepare_image_packages_all_russian_prompts_and_rss_adapter():
    dockerfile = (ROOT / "Dockerfile.news-prepare").read_text(encoding="utf-8")
    assert "COPY multifunctional-platform/profiles/legacy_collector_adapter.py ./" in dockerfile
    names = {path.name for path in (ROOT / "prompts").glob("NEWS_RU_*.md")}
    assert {"NEWS_RU_DRAFT_V18.md", "NEWS_RU_VERIFY_V18.md"} <= names
    for name in names:
        assert f"COPY multifunctional-platform/profiles/prompts/{name} ./prompts/" in dockerfile
        assert f"/opt/news-prepare/prompts/{name}" in dockerfile


def test_news_prepare_image_contains_post_soak_language_acceptance_harness():
    dockerfile = (ROOT / "Dockerfile.news-prepare").read_text(encoding="utf-8")
    assert "deployment/e8/check_news_russian_language.py" in dockerfile


def test_news_prepare_image_packages_signed_admission_mount_identity():
    dockerfile = (ROOT / "Dockerfile.news-prepare").read_text(encoding="utf-8")
    copy = "COPY multifunctional-platform/profiles/storage_mount_identity.py ./"
    probe = 'RUN /opt/venv/bin/python -c "import news_prepare_runner;'
    assert dockerfile.index(copy) < dockerfile.index("USER 10001:10001") < dockerfile.index(probe)
    assert "import storage_mount_identity" in next(line for line in dockerfile.splitlines() if probe in line)


def test_news_images_verify_runtime_imports_after_copying_private_bundle_files():
    for filename, module in (("Dockerfile.news-prepare", "news_prepare_runner"),
                             ("Dockerfile.model-gateway", "model_gateway_service")):
        dockerfile = (ROOT / filename).read_text(encoding="utf-8")
        permission_step = dockerfile.index("RUN chmod 0444")
        runtime_user = dockerfile.index("USER 10001:10001")
        import_step = dockerfile.index(f"RUN /opt/venv/bin/python -c \"import {module}")
        assert dockerfile.index("USER root") < permission_step < runtime_user < import_step
