"""Static packaging safeguards for the isolated S08 worker image."""

from pathlib import Path


ROOT = Path(__file__).parent


def test_normalizer_image_copies_every_imported_local_profile_module():
    dockerfile = (ROOT / "Dockerfile.normalizer").read_text(encoding="utf-8")
    required = {
        "recipe_normalizer.py",
        "recipe_portion_scale.py",
        "artifact_store.py",
        "recipe_task_contract.py",
        "recept_http.py",
        "recept_asset_store.py",
        "recipe_rules_asset.py",
        "recipe_normalizer_worker.py",
        "recipe_normalizer_runner.py",
        "recipe_conversion_rules_v1.json",
        "recipe_conversion_rules_v2.json",
    }
    copied = {
        line.split()[1].rsplit("/", 1)[-1]
        for line in dockerfile.splitlines()
        if line.startswith("COPY multifunctional-platform/profiles/")
    }
    assert required <= copied


def test_normalizer_image_is_pinned_nonroot_and_contract_complete():
    dockerfile = (ROOT / "Dockerfile.normalizer").read_text(encoding="utf-8")

    assert "ARG EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28" in dockerfile
    assert "p.__version__ == '0.15.28'" in dockerfile
    assert "m.version('max-postiz-agent') == '0.15.28'" in dockerfile
    assert "USER 10001:10001" in dockerfile
    assert 'ENTRYPOINT ["/opt/venv/bin/python", "-m", "recipe_normalizer_runner"]' in dockerfile
    assert "contracts/recipes-v1/specs/integration/ROLE_HANDOFFS.json" in dockerfile
    assert "contracts/recipes-v1/specs/integration/openapi.json" in dockerfile
    assert "contracts/recipes-v1/specs/integration/schemas.json" in dockerfile


def test_shared_profile_api_image_rejects_a_non_01528_base():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")

    assert "ARG EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28" in dockerfile
    assert "p.__version__ == '0.15.28'" in dockerfile
    assert "m.version('max-postiz-agent') == '0.15.28'" in dockerfile
    assert "profile_activation.py" in dockerfile
    assert "profiles_registry_init.py" in dockerfile


def test_normalizer_compose_keeps_claim_state_and_secrets_out_of_image():
    compose = (ROOT / "compose.normalizer.yaml").read_text(encoding="utf-8")

    assert "read_only: true" in compose
    assert "cap_drop: [ALL]" in compose
    assert "no-new-privileges:true" in compose
    assert "s08_claim_journal:/var/lib/s08" in compose
    assert "RECEPT_TOKEN_SECRET_FILE" in compose
    assert "C05_PIN_PUBLIC_KEY_SECRET_FILE" in compose
    assert "docker.sock" not in compose
    assert "ports:" not in compose
    assert "healthcheck:" in compose
    assert "recipe_normalizer_runner, --healthcheck" in compose
    assert "start_period: 20s" in compose
