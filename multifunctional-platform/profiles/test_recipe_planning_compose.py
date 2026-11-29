"""Contract checks for isolated one-shot recipe planning containers."""

from pathlib import Path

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
        assert service["read_only"] is True
        assert service["user"] == "10001:10001"
        assert service["cap_drop"] == ["ALL"]
        assert service["security_opt"] == ["no-new-privileges:true"]
        assert service["command"] == [
            "recipe_planning_worker", role, f"${{{worker}:?Set authenticated {role} worker identity}}",
            f"${{{request}:?Set stable {role} request ID}}", "/run/secrets/token",
            "/var/lib/recipe-role/claims.sqlite",
        ]
        assert service["secrets"] == [{"source": token, "target": "token"}]
        assert service["volumes"] == [f"{volume}:/var/lib/recipe-role"]
    assert compose["networks"]["recept"]["external"] is True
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
    assert "run --build --rm recipe-reserve-worker" in runbook
    assert "или `recipe-planner`" in runbook
