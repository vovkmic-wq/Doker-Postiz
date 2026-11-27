"""Static checks for the isolated Postiz direct-process candidate."""

from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
CONFIG = (HERE / "pm2.idle.config.cjs").read_text(encoding="utf-8")
START = (HERE / "start-production.sh").read_text(encoding="utf-8")
DOCKERFILE = (HERE / "Dockerfile").read_text(encoding="utf-8")
BUILDER = (HERE / "build_candidate.py").read_text(encoding="utf-8")


def test_pm2_configuration_runs_the_three_production_programs_directly() -> None:
    for name in ("backend", "orchestrator", "frontend"):
        assert f'name: "{name}"' in CONFIG
    assert "./dist/apps/backend/src/main.js" in CONFIG
    assert "./dist/apps/orchestrator/src/main.js" in CONFIG
    assert 'script: "./node_modules/.bin/next"' in CONFIG
    assert 'args: "start -p 4200"' in CONFIG
    assert CONFIG.count('node_args: "--experimental-require-module"') == 2
    assert 'require("/app/node_modules/dotenv").config({ path: "/app/.env" });' in CONFIG


def test_startup_keeps_nginx_and_pm2_runtime_but_has_no_pnpm_or_schema_push() -> None:
    assert "nginx" in START
    assert "/app/node_modules/.bin/pm2-runtime" in START
    assert "pnpm" not in START.lower()
    assert "prisma" not in START.lower()
    assert "kill -TERM" in START and "nginx -s quit" in START


def test_candidate_dockerfile_is_additive_and_starts_only_candidate_wrapper() -> None:
    assert "FROM max-postiz-linux:0.15.28-e3-28f80a792983" in DOCKERFILE
    assert "COPY" in DOCKERFILE
    assert "CMD [\"/bin/sh\", \"/adapter/idle-candidate/start-production.sh\"]" in DOCKERFILE
    assert "ENTRYPOINT" not in DOCKERFILE


def test_builder_pins_base_digest_and_disables_build_network() -> None:
    assert 'BASE_IMAGE_ID = "sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9"' in BUILDER
    assert '"--pull=false", "--network=none"' in BUILDER
    assert 'CANDIDATE_TAG = "max-postiz-linux:0.15.28-e3-idle-candidate"' in BUILDER


def test_direct_entrypoints_do_not_spawn_package_manager() -> None:
    scripts = re.findall(r"script:\s*\"([^\"]+)\"", CONFIG)
    assert scripts == [
        "./dist/apps/backend/src/main.js",
        "./dist/apps/orchestrator/src/main.js",
        "./node_modules/.bin/next",
    ]
    assert all("pnpm" not in script.lower() for script in scripts)
