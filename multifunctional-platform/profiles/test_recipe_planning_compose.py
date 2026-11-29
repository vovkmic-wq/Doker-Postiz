"""Contract checks for isolated one-shot recipe planning containers."""

from pathlib import Path, PurePosixPath

import yaml


ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "profiles" / "compose.recipe-planning.yaml"


def test_s19_s20_compose_roles_are_isolated_one_shot_jobs_with_durable_journals():
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    services = compose["services"]
    assert set(services) == {"recipe-reserve-worker", "recipe-planner"}
    expected = {
        "recipe-reserve-worker": (
            "S19", "s19_token", "s19_planning_journal", "S19_WORKER_ID", "S19_REQUEST_ID",
        ),
        "recipe-planner": (
            "S20", "s20_token", "s20_planning_journal", "S20_WORKER_ID", "S20_REQUEST_ID",
        ),
    }
    for name, (role, token, volume, worker, request) in expected.items():
        service = services[name]
        assert service["image"] == "max-postiz-recipe-roles:0.15.28"
        assert service["pull_policy"] == "never"
        assert service["restart"] == "no"
        assert service["init"] is True
        assert service["read_only"] is True
        assert service["user"] == "10001:10001"
        assert service["cap_drop"] == ["ALL"]
        assert service["security_opt"] == ["no-new-privileges:true"]
        tmpfs = str(PurePosixPath("/", "tmp")) + ":uid=10001,gid=10001,mode=1777,size=32m"
        assert service["tmpfs"] == [tmpfs]
        assert service["networks"] == ["recept"]
        assert "entrypoint" not in service
        assert service["command"] == [
            "recipe_planning_worker", role, f"${{{worker}:?Set authenticated {role} worker identity}}",
            f"${{{request}:?Set stable {role} request ID}}", "/run/secrets/token",
            "/var/lib/recipe-role/claims.sqlite",
        ]
        assert service["secrets"] == [{"source": token, "target": "token"}]
        assert service["volumes"] == [f"{volume}:/var/lib/recipe-role"]
    assert compose["networks"]["recept"]["external"] is True
    expected_network = "recipe-${RECIPE_INSTANCE_ID:?Set unique recipe instance ID}-recept"
    assert compose["networks"]["recept"]["name"] == expected_network
    role_compose = yaml.safe_load((ROOT / "profiles" / "compose.recipe-roles.yaml").read_text(encoding="utf-8"))
    assert role_compose["networks"]["recept"]["name"] == expected_network
    assert "RECIPE_RECEPT_NETWORK" not in COMPOSE.read_text(encoding="utf-8")
    assert set(compose["volumes"]) == {"s19_planning_journal", "s20_planning_journal"}
    assert compose["volumes"]["s19_planning_journal"]["name"].startswith("${RECIPE_INSTANCE_ID")
    assert compose["volumes"]["s20_planning_journal"]["name"].startswith("${RECIPE_INSTANCE_ID")
    assert set(compose["secrets"]) == {"s19_token", "s20_token"}
    assert all("ports" not in service for service in services.values())


def test_recipe_role_image_includes_the_planning_module_in_ignored_build_context():
    dockerfile = (ROOT / "profiles" / "Dockerfile.recipe-roles").read_text(encoding="utf-8")
    dockerignore = (ROOT / "profiles" / "Dockerfile.recipe-roles.dockerignore").read_text(encoding="utf-8")
    assert "COPY multifunctional-platform/profiles/recipe_planning_worker.py ./" in dockerfile
    assert "!multifunctional-platform/profiles/recipe_planning_worker.py" in dockerignore
    runbook = (ROOT / "deployment" / "e5" / "README.md").read_text(encoding="utf-8")
    assert "run_recipe_planning_job.py" in runbook
    assert "docker compose run --build --rm" in runbook
    assert "--no-deps" in runbook
    assert "--env-file <private-env> recipe-reserve-worker" in runbook
    assert "Для S20 укажите `recipe-planner`" in runbook
    assert "ensure_recipe_recept_network.py" in runbook
    assert "--require-api-peers" in runbook


def test_api_compose_services_bind_the_exact_instance_label():
    expected = "${EDITORIAL_INSTANCE_ID:?Set the isolated editorial instance ID}"
    for filename, service in (
        ("compose.state-store.yaml", "state-store"),
        ("compose.artifact-store.yaml", "artifact-store"),
        ("compose.job-api.yaml", "job-api"),
    ):
        config = yaml.safe_load((ROOT / "profiles" / filename).read_text(encoding="utf-8"))
        assert config["services"][service]["labels"]["io.maxpostiz.instance"] == expected
