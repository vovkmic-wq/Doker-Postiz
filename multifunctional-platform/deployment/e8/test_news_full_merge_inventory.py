"""Offline render of the real NEWS RU source set; never starts Docker services."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap

import yaml

import pytest

from a22n_candidate_manifest_refresh import CURRENT_RUNTIME_FILE_INPUTS, build_candidate


PLATFORM = Path(__file__).parents[2]
PROFILES = PLATFORM / "profiles"
DEPLOYMENT = PLATFORM / "deployment"

COMPOSE_SOURCE_PATHS = (
    "deployment/e1/compose.postiz-runtime.yaml",
    "deployment/e1/compose.editorial-runtime.yaml",
    "profiles/compose.news-poll-worker.yaml",
    "profiles/compose.news-prepare.yaml",
    "deployment/e2/compose.llama-router.yaml",
    "deployment/e8/compose.a22n-llama-router.yaml",
    "profiles/compose.news-prepare-ru.yaml",
    "deployment/e8/compose.news-ru-private-model-peer.yaml",
    "deployment/e8/compose.news-ru-e3-profile-api.yaml",
    "deployment/e8/compose.news-ru-e3-postiz-image.yaml",
    "deployment/e8/compose.news-ru-opencode-rpc.yaml",
)
GENERATOR_INPUT_PATHS = (
    "profiles/instance_plan.py",
    "profiles/compose.control-plane.yaml",
    "profiles/registry.py",
    "profiles/validate_profiles.py",
    "profiles/profile.schema.json",
    "profiles/recipe_editorial_plan.py",
    "profiles/recipe_task_contract.py",
    "profiles/recept_http.py",
)
CONTRACT_ARTIFACT_PATHS = (
    "contracts/recipes-v1/specs/integration/schemas.json",
    "contracts/recipes-v1/specs/integration/openapi.json",
    "contracts/recipes-v1/specs/integration/ROLE_HANDOFFS.json",
)
PROFILE_EXAMPLE_PATHS = (
    "profiles/examples/finance.json",
    "profiles/examples/news-ru-no-translation.json",
    "profiles/examples/recipes.json",
    "profiles/examples/science.json",
    "profiles/examples/trend-media.json",
)
RUNTIME_FILE_INPUT_PATHS = (
    "deployment/e8/a22n-runtime-image.lock.schema.json",
    "deployment/e8/a22n-runtime-image.lock.json",
    "deployment/e8/a22n_runtime_image_pin.py",
    "deployment/e8/run_news_model_fixture.sh",
    "deployment/e8/compose.a22n-llama-router.yaml",
    "deployment/e1/prepare_worker.py",
    "deployment/e8/Dockerfile.news-opencode-rpc",
    "deployment/e8/serve_news_opencode.py",
    "profiles/news_model_editor.py",
    "profiles/prompts/NEWS_RU_VERIFY.md",
    "profiles/prompts/NEWS_RU_DRAFT.md",
    "profiles/prompts/NEWS_RU_DRAFT_V2.md",
    "profiles/prompts/NEWS_RU_DRAFT_V3.md",
    "profiles/prompts/NEWS_RU_DRAFT_V4.md",
    "profiles/Dockerfile.news-prepare",
    "profiles/model_gateway_service.py",
    "profiles/news_opencode_native.py",
    "profiles/news_opencode_native_rpc.py",
    "profiles/news_prepare_runner.py",
    "profiles/news_ru_draft.py",
    "profiles/news_review_evidence.py",
)
SOURCE_CONTRACT_INPUT_PATHS = (
    "deployment/postiz-max/editorial.controller.ts",
    "deployment/postiz-max/compose.profiles-ui.yaml",
)
IMAGE_EVIDENCE_PATHS = ("deployment/e3/README.md",)
ENVIRONMENT_INPUT_PATHS = (
    "pyproject.toml",
    "requirements.lock",
    "requirements-dev.lock",
)
PINNED_COMPOSE_VERSION = "5.5.1"
E3_POSTIZ_IMAGE_TAG = "max-postiz-linux:0.15.28-postiz2.26.0-e3-vm100-oyhqll-test-only"
E3_POSTIZ_IMAGE_ID = "sha256:7d3c7ad67d9399845b8956621c0c5f56be777b8a6d82136cd83be0bc476f7082"
E3_POSTIZ_PACKAGE_COMMIT = "a0d19d2c5e048fd5ebc763c724904184ef1768f4"
E3_POSTIZ_ARCHIVE_SHA256 = "4938e6c7abe44591fb0fe459e87330ace69a34697287c76c5950d6aec101bace"
E3_POSTIZ_READY_SHA256 = "74ec72cec23a2b93525177607777ad76ec5ea0f25a05c4287396022f5b3f76f3"
_TEST_CANDIDATE_MANIFEST_PATH: Path | None = None


def test_single_project_render_is_only_fixture_and_production_projects_stay_separate():
    manifest_path = DEPLOYMENT / "e8" / "a22n-canonical-input-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    boundary = manifest["offline_full_merge_probe"]["scope_boundary"]

    assert manifest["status"] == "incomplete"
    assert manifest["production_acceptance_compose_inputs"]["status"] == "not_established"
    assert boundary["production_architecture_status"] == "required_not_established"
    assert boundary["production_projects"] == "separate_compose_projects"
    assert boundary["production_start_order"] == ["control_plane_owner", "news_profile"]
    assert boundary["control_plane"]["network_policy"].endswith(
        "NEWS references it as external=true"
    )
    assert boundary["control_plane"]["network_identity"] == "not_established"
    assert boundary["control_plane"]["owner_receipt_sha256"] is None
    assert boundary["news_project"]["profile_services"] == [
        "profile-api", "news-poll-worker", "news-prepare",
    ]
    assert boundary["news_project"]["external_control_network_services"] == ["profile-api"]
    assert boundary["news_project"]["contains_postiz"] is False
    assert boundary["news_project"]["contains_opencode"] is False
    assert boundary["news_project"]["contains_control_database"] is False
    assert boundary["single_project_render_classification"] == "synthetic_model_fixture_only"
    assert boundary["single_project_render_is_production_acceptance"] is False
    assert boundary["external_network_execution_support"] == (
        "offline validator implemented; runtime execution remains fail-closed"
    )
    pair_manifest = boundary["two_project_offline_manifest"]
    assert pair_manifest["path"] == "deployment/e8/news-control-plane-compose-manifest.json"
    assert pair_manifest["status"] == "offline_topology_validated_runtime_unverified"
    assert pair_manifest["runtime_authorized"] is False
    probe = manifest["offline_full_merge_probe"]
    assert probe["external_networks_scope"] == "historical_single_project_fixture_diagnostic_only"
    assert probe["network_membership_graph"]["scope"] == (
        "historical_single_project_fixture_diagnostic_only"
    )
    assert probe["network_membership_graph"]["control_network_compose_status_diagnostic_only"] is True
    assert probe["provenance"]["generated_artifacts_scope"] == (
        "snapshot_regression_provenance_only_not_production_pins"
    )
    assert probe["provenance"]["compose_linux_amd64_artifact_url"] == (
        "https://github.com/docker/compose/releases/download/v5.5.1/docker-compose-linux-x86_64"
    )
    assert probe["provenance"]["compose_linux_amd64_artifact_sha256"] == (
        "db1889184726840f75c4f9c001048430d4f25b3be3cb084d3ddd762bc0aed576"
    )
    assert [
        (row["id"], row["path"], row["producer"], row["sha256"])
        for row in probe["provenance"]["generated_compose_artifacts"]
    ] == [
        (
            "control", "generated/control.yaml",
            "profiles/instance_plan.py::render_control_plane_compose",
            "6714774d420b78b7c1b0bc3d9a648139df5766204744a54ee77351fdcc5b8c88",
        ),
        (
            "instance", "generated/instance.yaml",
            "profiles/instance_plan.py::render_instance_compose(news-ru-template)",
            "6824f40f0b3a0cbd326247ecb33a983aa729447584af234ee9ba5c0d28abd1f6",
        ),
        (
            "role", "generated/role.yaml",
            "profiles/instance_plan.py::render_role_provision_compose(news-ru-template)",
            "4b25a7e6ae81013066f54eed18934972253603a5b737b77a87dfe0a6a830d763",
        ),
    ]
    assert probe["render_scope_note"]
PINNED_PYTHON = {
    "implementation": "cpython",
    "version": "3.12.0",
    "platform": "win32",
    "machine": "AMD64",
}
PINNED_PYTHON_PACKAGES = {
    "httpx": "0.28.1",
    "jsonschema": "4.26.0",
    "pytest": "9.1.1",
    "PyYAML": "6.0.3",
}

EXPECTED_DEFAULT_SERVICES = {
    "editorial-db-init",
    "elasticsearch", "llama-router", "model-gateway", "news-metrics-role-init",
    "news-poll-worker", "news-prepare", "news-prepare-opencode", "news-prepare-schema",
    "platform-image-check", "postgres", "postiz", "postiz-db", "profile-api",
    "profile-control-init", "profile-control-postgres", "redis", "temporal",
}
EXPECTED_EXTERNAL_NETWORKS = {
    "bff", "control", "control_db", "editorial", "editorial_db", "news_db",
}
EXPECTED_NETWORKS = {
    "ai_internal", "bff", "control", "control_db", "editorial", "opencode_rpc",
    "editorial_db", "fixture", "news_db", "private", "profile_model",
}
EXPECTED_SERVICE_NETWORKS = {
    "editorial-db-init": {"private"},
    "elasticsearch": {"fixture"},
    "llama-router": {"ai_internal"},
    "model-gateway": {"ai_internal", "profile_model"},
    "news-metrics-role-init": {"news_db"},
    "news-poll-worker": {"editorial"},
    "news-prepare": {"control_db", "editorial_db", "news_db", "opencode_rpc"},
    "news-prepare-opencode": {"opencode_rpc", "profile_model"},
    "news-prepare-schema": {"news_db"},
    "platform-image-check": set(),
    "postgres": {"private"},
    "postiz": {"bff", "fixture"},
    "postiz-db": {"fixture"},
    "profile-api": {"bff", "control", "private"},
    "profile-control-init": {"control"},
    "profile-control-postgres": {"control"},
    "redis": {"fixture"},
    "temporal": {"fixture"},
}
EXPECTED_NETWORK_DIRECT_SERVICES = {
    "ai_internal": {"llama-router", "model-gateway"},
    "bff": {"postiz", "profile-api"},
    "control": {"profile-api", "profile-control-init", "profile-control-postgres"},
    "control_db": {"news-prepare"},
    "editorial": {"news-poll-worker"},
    "editorial_db": {"news-prepare"},
    "fixture": {"elasticsearch", "postiz", "postiz-db", "redis", "temporal"},
    "news_db": {"news-metrics-role-init", "news-prepare", "news-prepare-schema"},
    "private": {"editorial-db-init", "postgres", "profile-api"},
    "opencode_rpc": {"news-prepare", "news-prepare-opencode"},
    "profile_model": {"model-gateway", "news-prepare-opencode"},
}
EXPECTED_NETWORK_INHERITED_SERVICES = {
    "ai_internal": set(),
    "bff": set(),
    "control": set(),
    "control_db": set(),
    "editorial": set(),
    "editorial_db": set(),
    "fixture": set(),
    "news_db": set(),
    "private": set(),
    "opencode_rpc": set(),
    "profile_model": set(),
}
EXPECTED_E1_CANDIDATE_SERVICES = {
    "editorial-api", "editorial-db", "editorial-integration", "elasticsearch",
    "postiz", "postiz-db", "redis", "temporal",
}


def test_a22n_fixture_compose_input_hashes_match_current_sources():
    manifest_path = DEPLOYMENT / "e8" / "a22n-canonical-input-manifest.json"
    historical = json.loads(_read_stable(manifest_path))
    repository_root = PLATFORM.parent
    candidate = build_candidate(_read_stable(manifest_path), repository_root)
    receipt = _reviewed_candidate_render_receipt(candidate)
    reviewed_sources = {
        f"multifunctional-platform/{row['path']}": row["sha256"] for row in receipt.source_records
    }
    for record in historical["fixture_compose_inputs_in_merge_order"]:
        source = repository_root / record["path"]
        assert source.is_file(), f"fixture Compose source is missing: {record['path']}"
        expected = reviewed_sources.get(record["path"], record["sha256"])
        assert _sha256(_read_stable(source)) == expected, f"fixture Compose source hash is stale: {record['path']}"


def _read_stable(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise AssertionError(f"provenance input is not a regular file: {path}")
    before = path.stat()
    content = path.read_bytes()
    after = path.stat()
    def identity(value):
        return (
            value.st_dev, value.st_ino, value.st_mode, value.st_size,
            value.st_mtime_ns, value.st_ctime_ns,
        )
    if identity(before) != identity(after) or len(content) != after.st_size:
        raise AssertionError(f"provenance input changed during snapshot: {path}")
    return content


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _capture_inputs(snapshot_root: Path, *, runtime_paths=RUNTIME_FILE_INPUT_PATHS) -> dict[str, bytes]:
    relative_paths = set(
        COMPOSE_SOURCE_PATHS + GENERATOR_INPUT_PATHS + CONTRACT_ARTIFACT_PATHS
        + PROFILE_EXAMPLE_PATHS + runtime_paths
        + SOURCE_CONTRACT_INPUT_PATHS + IMAGE_EVIDENCE_PATHS
        + ENVIRONMENT_INPUT_PATHS
    )
    captured = {}
    for relative in sorted(relative_paths):
        source = (
            PLATFORM.parent / relative
            if relative in ENVIRONMENT_INPUT_PATHS + SOURCE_CONTRACT_INPUT_PATHS
            else PLATFORM / relative
        )
        content = _read_stable(source)
        target = (
            snapshot_root / relative
            if relative in ENVIRONMENT_INPUT_PATHS + SOURCE_CONTRACT_INPUT_PATHS
            else snapshot_root / "multifunctional-platform" / relative
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        captured[relative] = content
    return captured


def _snapshot_path(snapshot_root: Path, relative: str) -> Path:
    if relative in ENVIRONMENT_INPUT_PATHS + SOURCE_CONTRACT_INPUT_PATHS:
        return snapshot_root / relative
    return snapshot_root / "multifunctional-platform" / relative


def _candidate_sources(snapshot_root: Path, captured: dict[str, bytes], *,
                       runtime_paths=RUNTIME_FILE_INPUT_PATHS) -> tuple[list[Path], dict]:
    snapshot_platform = snapshot_root / "multifunctional-platform"
    expected_compose_sources = []
    for relative in COMPOSE_SOURCE_PATHS:
        digest = _sha256(captured[relative])
        expected_compose_sources.append({"path": relative, "sha256": digest})

    generator_script = textwrap.dedent("""
        import hashlib, json, sys
        from pathlib import Path
        platform = Path(sys.argv[1]).resolve()
        sys.path.insert(0, str(platform / "profiles"))
        import instance_plan, registry, validate_profiles
        import recipe_editorial_plan, recipe_task_contract, recept_http
        modules = {
            "instance_plan": instance_plan,
            "registry": registry,
            "validate_profiles": validate_profiles,
            "recipe_editorial_plan": recipe_editorial_plan,
            "recipe_task_contract": recipe_task_contract,
            "recept_http": recept_http,
        }
        for name, module in modules.items():
            if not Path(module.__file__).resolve().is_relative_to(platform):
                raise RuntimeError(f"SNAPSHOT_IMPORT_ESCAPE:{name}")
        out = platform / "generated"
        out.mkdir(parents=True, exist_ok=True)
        profile_source_dir = platform / "profiles" / "examples"
        profile_dir = out / "canonical_profile_templates"
        profile_dir.mkdir()
        for filename in ("finance.json", "recipes.json", "science.json", "trend-media.json"):
            (profile_dir / filename).write_bytes((profile_source_dir / filename).read_bytes())
        news_template = json.loads(
            (profile_source_dir / "news-ru-no-translation.json").read_text(encoding="utf-8")
        )
        news_template["instance_id"] = "news-ru-template"
        news_template["sources"] = []
        (profile_dir / "news-ru.json").write_text(
            json.dumps(news_template, ensure_ascii=False), encoding="utf-8",
        )
        platform_image = "sha256:" + "1" * 64
        postgres_image = "docker.io/library/postgres:16.15@sha256:" + "2" * 64
        artifacts = {
            "control": instance_plan.render_control_plane_compose(platform_image, postgres_image),
            "instance": instance_plan.render_instance_compose(
                profile_dir, "news-ru-template", platform_image, postgres_image
            ),
            "role": instance_plan.render_role_provision_compose(
                "news-ru-template", platform_image
            ),
        }
        records = []
        for name, content in artifacts.items():
            encoded = content.encode("utf-8")
            target = out / f"{name}.yaml"
            target.write_bytes(encoded)
            records.append({"id": name, "path": f"generated/{name}.yaml",
                            "sha256": hashlib.sha256(encoded).hexdigest()})
        print(json.dumps(records, sort_keys=True))
    """)
    generated_env = _controlled_environment(snapshot_root)
    result = subprocess.run(
        [sys.executable, "-I", "-c", generator_script, str(snapshot_platform)],
        cwd=snapshot_root, env=generated_env, capture_output=True, text=True,
        timeout=60, check=False,
    )
    if result.returncode:
        raise AssertionError(f"snapshot generation failed: {result.stderr}")
    generated_records = json.loads(result.stdout)
    generated_paths = [snapshot_platform / record["path"] for record in generated_records]
    compose_paths = [snapshot_platform / relative for relative in COMPOSE_SOURCE_PATHS]
    return generated_paths + compose_paths, {
        "compose_sources": [
            {"path": relative, "sha256": _sha256(captured[relative])}
            for relative in COMPOSE_SOURCE_PATHS
        ],
        "generator_inputs": [
            {"path": relative, "sha256": _sha256(captured[relative])}
            for relative in GENERATOR_INPUT_PATHS
        ],
        "contract_artifacts": [
            {"path": relative, "sha256": _sha256(captured[relative])}
            for relative in CONTRACT_ARTIFACT_PATHS
        ],
        "profile_examples": [
            {"path": relative, "sha256": _sha256(captured[relative])}
            for relative in PROFILE_EXAMPLE_PATHS
        ],
        "runtime_file_inputs": [
            {"path": relative, "sha256": _sha256(captured[relative])}
            for relative in runtime_paths
        ],
        "source_contract_inputs": [
            {"path": relative, "sha256": _sha256(captured[relative])}
            for relative in SOURCE_CONTRACT_INPUT_PATHS
        ],
        "image_evidence_inputs": [
            {"path": relative, "sha256": _sha256(captured[relative])}
            for relative in IMAGE_EVIDENCE_PATHS
        ],
        "environment_inputs": [
            {"path": relative, "sha256": _sha256(captured[relative])}
            for relative in ENVIRONMENT_INPUT_PATHS
        ],
        "generated_artifacts": generated_records,
    }


def _synthetic_environment(paths: list[Path], temp: Path, snapshot_platform: Path) -> dict[str, str]:
    names = set()
    for path in paths:
        names.update(re.findall(r"\$\{([A-Z][A-Z0-9_]*)", path.read_text(encoding="utf-8")))
    values = {}
    for name in names:
        if name == "EDITORIAL_INSTANCE_ID":
            value = "news-ru-template"
        elif name == "EDITORIAL_PROFILE":
            value = "news"
        elif name == "EDITORIAL_API_NETWORK":
            value = "editorial-api-news-ru-template"
        elif name == "LLAMA_INTERNAL_SUBNET":
            value = "172.31.10.0/28"
        elif name == "NEWS_OPENCODE_RPC_SUBNET":
            value = "172.31.11.0/28"
        elif name == "NEWS_OPENCODE_RPC_BIND_IP":
            value = "172.31.11.2"
        elif name.endswith(("_CPUS", "_TICK_SECONDS", "_PORT")):
            value = "2"
        elif name.endswith("_CPU_LIMIT"):
            value = "1.0"
        elif name.endswith("_MEMORY_LIMIT"):
            value = "512m"
        elif name.endswith("_PIDS_LIMIT"):
            value = "128"
        elif name == "EDITORIAL_SOURCE_CONFIG":
            value = str(snapshot_platform / "profiles" / "examples").replace("\\", "/")
        elif name == "A22N_LLAMA_ROUTER_IMAGE":
            runtime_lock = json.loads(
                (snapshot_platform / "deployment/e8/a22n-runtime-image.lock.json").read_bytes()
            )
            value = "max-postiz-a22n-llama-router-e8:" + runtime_lock["target_descriptor_ids"]["llama_router"][7:]
        elif name in {"A22N_NEWS_PREPARE_IMAGE", "NEWS_PREPARE_IMAGE"}:
            runtime_lock = json.loads(
                (snapshot_platform / "deployment/e8/a22n-runtime-image.lock.json").read_bytes()
            )
            value = "max-postiz-news-prepare-e8:" + runtime_lock["target_descriptor_ids"]["news_prepare"][7:]
        elif name in {"A22N_MODEL_GATEWAY_IMAGE", "MODEL_GATEWAY_IMAGE"}:
            runtime_lock = json.loads(
                (snapshot_platform / "deployment/e8/a22n-runtime-image.lock.json").read_bytes()
            )
            value = "max-postiz-news-model-gateway-e8:" + runtime_lock["target_descriptor_ids"]["model_gateway"][7:]
        elif name == "A22N_NEWS_OPENCODE_RPC_IMAGE":
            value = "max-postiz-news-opencode-rpc:candidate"
        elif name == "A22N_OPENCODE_BASE_IMAGE":
            runtime_lock = json.loads(
                (snapshot_platform / "deployment/e8/a22n-runtime-image.lock.json").read_bytes()
            )
            value = runtime_lock["target_descriptor_ids"]["opencode_editorial_base"]
        elif name == "EDITORIAL_BASE":
            runtime_lock = json.loads(
                (snapshot_platform / "deployment/e8/a22n-runtime-image.lock.json").read_bytes()
            )
            value = "max-postiz-e8-editorial-base:" + runtime_lock["target_descriptor_ids"]["opencode_editorial_base"][7:]
        elif name in {"EDITORIAL_PLATFORM_IMAGE", "EDITORIAL_RUNTIME_IMAGE"}:
            value = "sha256:" + "1" * 64
        elif name in {"EDITORIAL_POSTGRES_IMAGE", "E1_POSTGRES_IMAGE"}:
            value = "docker.io/library/postgres:16.15@sha256:" + "2" * 64
        elif name == "E1_REDIS_IMAGE":
            value = "redis@sha256:" + "3" * 64
        elif name == "E1_ES_IMAGE":
            value = "elasticsearch@sha256:" + "4" * 64
        elif name == "E1_TEMPORAL_IMAGE":
            value = "temporal@sha256:" + "5" * 64
        elif name.endswith("_NETWORK") or name.endswith("_NETWORK_NAME"):
            value = "news-ru-template-" + name.lower().replace("_network", "")
        elif any(token in name for token in ("FILE", "DIR", "ROOT", "ASSETS")):
            value = str(temp / (name.lower() + ".fixture")).replace("\\", "/")
        elif name.endswith("_SHA256"):
            value = "a" * 64
        elif "PASSWORD" in name or "TOKEN" in name or "SECRET" in name or "KEY" in name:
            value = "synthetic-" + name.lower()
        elif "DSN" in name or name.endswith("_URL"):
            value = "postgresql://synthetic:synthetic@postgres/synthetic"
        elif "ID" in name:
            value = "synthetic-id"
        else:
            value = "synthetic-value"
        values[name] = value
    values.update({
        "EDITORIAL_INSTANCE_DATA_ROOT": str(temp / "data").replace("\\", "/"),
        "EDITORIAL_INSTANCE_SECRET_ROOT": str(temp / "secrets").replace("\\", "/"),
        "E1_RUNTIME_LAUNCHER": str(
            snapshot_platform / "deployment" / "e1" / "prepare_worker.py"
        ).replace("\\", "/"),
        "EDITORIAL_INTERNAL_PORT": "18092",
        "A22N_NEWS_PREPARE_IMAGE": "max-postiz-news-prepare-e8:" + json.loads(
            (snapshot_platform / "deployment/e8/a22n-runtime-image.lock.json").read_bytes()
        )["target_descriptor_ids"]["news_prepare"][7:],
        "A22N_MODEL_GATEWAY_IMAGE": "max-postiz-news-model-gateway-e8:" + json.loads(
            (snapshot_platform / "deployment/e8/a22n-runtime-image.lock.json").read_bytes()
        )["target_descriptor_ids"]["model_gateway"][7:],
    })
    return values


def _compose_plugin_bytes() -> bytes:
    executable = shutil.which("docker-compose")
    if not executable:
        raise AssertionError("pinned standalone docker-compose executable is unavailable")
    candidate = Path(executable)
    if os.name == "nt" and candidate.with_suffix(".exe").exists():
        candidate = candidate.with_suffix(".exe")
    return _read_stable(candidate)


def _snapshot_compose_executable(snapshot_root: Path, content: bytes) -> Path:
    executable = snapshot_root / "tool" / ("docker-compose.exe" if os.name == "nt" else "docker-compose")
    executable.parent.mkdir(parents=True, exist_ok=True)
    executable.write_bytes(content)
    if os.name != "nt":
        executable.chmod(0o755)
    if _sha256(_read_stable(executable)) != _sha256(content):
        raise AssertionError("Compose executable snapshot changed while copying")
    return executable


def _controlled_environment(temp: Path) -> dict[str, str]:
    environment = {
        key: value for key, value in os.environ.items()
        if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR"}
    }
    isolated_home = temp / "isolated-home"
    isolated_home.mkdir(parents=True, exist_ok=True)
    environment.update({
        "HOME": str(isolated_home),
        "USERPROFILE": str(isolated_home),
        "TEMP": str(temp),
        "TMP": str(temp),
    })
    return environment


def _normalized_config_hash(config: object, snapshot_root: Path) -> str:
    root_variants = {
        str(snapshot_root), str(snapshot_root).replace("\\", "/"),
        str(snapshot_root).replace("/", "\\"),
    }

    def normalize(value):
        if isinstance(value, dict):
            return {key: normalize(item) for key, item in value.items()}
        if isinstance(value, list):
            return [normalize(item) for item in value]
        if isinstance(value, str):
            result = value
            for root in sorted(root_variants, key=len, reverse=True):
                if result == root:
                    result = "<SNAPSHOT_ROOT>"
                    break
                suffixes = ("/", "\\")
                match = next((suffix for suffix in suffixes if result.startswith(root + suffix)), None)
                if match is not None:
                    result = "<SNAPSHOT_ROOT>" + result[len(root):].replace("\\", "/")
                    break
                if root in result:
                    raise AssertionError("temporary root appeared outside a path prefix")
            return result
        return value

    canonical = json.dumps(
        normalize(config), ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    return _sha256(canonical)


def _assert_hash_record(record: dict, content: bytes, kind: str) -> None:
    actual = _sha256(content)
    assert record["sha256"] == actual, f"{kind} SHA-256 drift: {record.get('path', record.get('id'))}"


def _assert_e3_postiz_image(image_ref: str, evidence_document: str) -> None:
    assert image_ref == E3_POSTIZ_IMAGE_ID, "E8 Postiz image ID differs from the E3 test evidence"
    for evidence in (
        E3_POSTIZ_IMAGE_TAG, E3_POSTIZ_IMAGE_ID, E3_POSTIZ_PACKAGE_COMMIT,
        E3_POSTIZ_ARCHIVE_SHA256, E3_POSTIZ_READY_SHA256,
    ):
        assert evidence in evidence_document, f"E3 Postiz README evidence missing {evidence}"


def _network_ownership_graph(config: dict, external_records: list[dict]) -> list[dict]:
    """Normalize rendered service/network edges without claiming live ownership."""
    external_by_key = {row["key"]: row for row in external_records}
    direct: dict[str, list[str]] = {name: [] for name in config["networks"]}
    inherited: dict[str, list[str]] = {name: [] for name in config["networks"]}
    services = config["services"]
    for service_name, service in services.items():
        mode = service.get("network_mode")
        if isinstance(mode, str) and mode.startswith("service:"):
            target = mode.removeprefix("service:")
            if target not in services or not services[target].get("networks"):
                raise AssertionError("network namespace target has no rendered attachments")
            for key in services[target]["networks"]:
                inherited[key].append(service_name)
            continue
        for key in service.get("networks", {}):
            if key not in direct:
                raise AssertionError("service references an undeclared rendered network")
            direct[key].append(service_name)

    graph = []
    for key, definition in sorted(config["networks"].items()):
        external = definition.get("external") is True
        row = external_by_key.get(key)
        if external != (row is not None):
            raise AssertionError("external network ownership inventory drift")
        graph.append({
            "key": key,
            "resolved_name": definition.get("name", key),
            "driver": definition.get("driver", "bridge"),
            "internal": definition.get("internal", False),
            "external": external,
            "options": definition.get("driver_opts", {}),
            "ipam": definition.get("ipam", {}),
            "direct_services": sorted(direct[key]),
            "namespace_inherited_services": sorted(inherited[key]),
            "owner_status": (
                "external_owner_unverified" if external
                else "compose_project_declared_not_runtime_verified"
            ),
            "external_name_source": row["name_source"] if row else None,
            "runtime_identity_status": "not_inspected",
            "required_runtime_evidence": [
                "exact network ID/name/driver/internal/options/IPAM",
                "exact service endpoint IDs and attached network IDs",
                "project or external-owner identity and ownership labels",
            ],
        })
    return graph


def _verify_input_provenance(provenance: dict, captured: dict[str, bytes], *,
                             alternate_hashes: dict[str, str] | None = None,
                             runtime_paths=RUNTIME_FILE_INPUT_PATHS) -> None:
    groups = {
        "generator_inputs": GENERATOR_INPUT_PATHS,
        "contract_artifacts": CONTRACT_ARTIFACT_PATHS,
        "profile_examples": PROFILE_EXAMPLE_PATHS,
        "runtime_file_inputs": runtime_paths,
        "source_contract_inputs": SOURCE_CONTRACT_INPUT_PATHS,
        "image_evidence_inputs": IMAGE_EVIDENCE_PATHS,
        "environment_inputs": ENVIRONMENT_INPUT_PATHS,
    }
    for group, expected_paths in groups.items():
        records = provenance[group]
        assert [record["path"] for record in records] == list(expected_paths), (
            f"{group} inventory drift"
        )
        for record in records:
            if alternate_hashes and record["path"] in alternate_hashes:
                record = {**record, "sha256": alternate_hashes[record["path"]]}
            _assert_hash_record(record, captured[record["path"]], group)

    compose_inputs = provenance["compose_inputs_in_order"]
    assert len(compose_inputs) == 3 + len(COMPOSE_SOURCE_PATHS)
    assert [item.get("id") for item in compose_inputs[:3]] == ["control", "instance", "role"]
    source_records = compose_inputs[3:]
    assert [record.get("path") for record in source_records] == list(COMPOSE_SOURCE_PATHS)
    for record in source_records:
        _assert_hash_record(record, captured[record["path"]], "compose source")


def _verify_vm113_bundle_provenance(manifest, captured, *, pinned_source, compose_binary, version):
    probe = manifest["vm113_source_bundle_probe"]
    assert probe["scope"] == "offline-linux-render-only"
    # This is the last repository-pinned VM113 value; no newer live render
    # receipt supports replacing it in the offline manifest.
    assert probe["effective_config_sha256"] == (
        "639bec1a80c192abfb0bbf503cf9fc3637e6bb990735410cc05bd82c6e9b196e"
    )
    assert _sha256(pinned_source) == probe["pinned_source_archive_sha256"], "pinned source ZIP drift"
    _assert_compose_receipt(version, _sha256(compose_binary), probe)
    alternatives = probe["input_sha256"]
    assert set(alternatives) == {
        "deployment/postiz-max/editorial.controller.ts", "pyproject.toml", "requirements-dev.lock",
        "profiles/Dockerfile.news-prepare", "profiles/prompts/NEWS_RU_VERIFY.md",
    }, "VM113 alternate input inventory drift"
    _verify_input_provenance(
        manifest["offline_full_merge_probe"]["provenance"], captured, alternate_hashes=alternatives,
    )


def _verify_runtime_environment(provenance: dict) -> None:
    actual_python = _runtime_identity()
    assert provenance["python"] == actual_python
    actual_packages = {
        name: importlib.metadata.version(name) for name in PINNED_PYTHON_PACKAGES
    }
    assert actual_packages == PINNED_PYTHON_PACKAGES
    assert provenance["python_packages"] == actual_packages


def _runtime_identity() -> dict[str, str]:
    return {
        "implementation": sys.implementation.name,
        "version": platform.python_version(),
        "platform": sys.platform,
        "machine": platform.machine(),
    }


def _require_supported_host() -> None:
    if _runtime_identity() != PINNED_PYTHON:
        pytest.skip(
            "pinned offline receipt has Windows CPython 3.12.0 AMD64 evidence only; "
            "this skip is not Linux/macOS acceptance"
        )


def _assert_compose_receipt(version: str, digest: str, provenance: dict) -> None:
    assert version == provenance["compose_cli_version"], "pinned Compose CLI version drift"
    assert digest == provenance["compose_plugin_sha256"], "pinned Compose executable SHA-256 drift"


def _preflight_toolchain(tmp_path: Path) -> tuple[dict, dict, bytes, str]:
    _require_supported_host()
    manifest_path = _TEST_CANDIDATE_MANIFEST_PATH or (
        DEPLOYMENT / "e8" / "a22n-canonical-input-manifest.json"
    )
    manifest_bytes = _read_stable(manifest_path)
    manifest = (json.loads(manifest_bytes) if _TEST_CANDIDATE_MANIFEST_PATH
                else build_candidate(manifest_bytes, PLATFORM.parent))
    provenance = manifest["offline_full_merge_probe"]["provenance"]
    compose_plugin = _compose_plugin_bytes()
    executable = _snapshot_compose_executable(tmp_path / "toolchain-preflight", compose_plugin)
    environment = _controlled_environment(tmp_path / "toolchain-preflight")
    version = _compose_version(str(executable), environment, tmp_path)
    _assert_compose_receipt(version, _sha256(compose_plugin), provenance)
    _verify_runtime_environment(provenance)
    return manifest, provenance, compose_plugin, version


def _assert_no_remote_compose_includes(sources: list[Path]) -> None:
    class ComposeLoader(yaml.SafeLoader):
        pass

    def compose_tag(loader, node):
        if isinstance(node, yaml.MappingNode):
            return loader.construct_mapping(node, deep=True)
        if isinstance(node, yaml.SequenceNode):
            return loader.construct_sequence(node, deep=True)
        return loader.construct_scalar(node)

    ComposeLoader.add_constructor("!reset", compose_tag)
    ComposeLoader.add_constructor("!override", compose_tag)
    for path in sources:
        document = yaml.load(
            path.read_text(encoding="utf-8"),
            Loader=ComposeLoader,  # noqa: S506 - SafeLoader subclass with fixed tags only.
        ) or {}
        assert "include" not in document, f"Compose include is not allowed: {path.name}"
        for service_name, service in document.get("services", {}).items():
            assert "extends" not in service, (
                f"Compose extends is not allowed: {path.name}:{service_name}"
            )


def _compose_version(docker: str, environment: dict[str, str], cwd: Path) -> str:
    result = subprocess.run(
        [docker, "--version", "--short"], cwd=cwd, env=environment,
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


class _CandidateRenderReceipt:
    def __init__(self, source_records, normalized_digest, excluded_source_id=None):
        self.source_records = source_records
        self.normalized_digest = normalized_digest
        self.excluded_source_id = excluded_source_id


def _reviewed_candidate_render_receipt(manifest, *, exclude_47news=False):
    receipt = json.loads(_read_stable(DEPLOYMENT / "e8/a22n-v6-candidate-render-receipt.json"))
    provenance = manifest["offline_full_merge_probe"]["provenance"]
    assert provenance["effective_config_sha256"] == receipt["historical_effective_config_sha256"]
    sources = [{"path": row["path"], "sha256": row["sha256"]} for row in provenance["compose_inputs_in_order"][3:]]
    if sources == receipt["v6_and_47news_default"]["compose_sources"]:
        key = "v6_and_47news_explicit" if exclude_47news else "v6_and_47news_default"
        excluded = "lenobl-47news" if exclude_47news else None
    else:
        assert sources == receipt["v6_only"]["compose_sources"], "unreviewed candidate Compose input"
        key, excluded = "v6_only", None
    return _CandidateRenderReceipt(sources, receipt[key]["effective_config_sha256"], excluded)


_TEST_CANDIDATE_RENDER_RECEIPT = None


def test_synthetic_single_project_model_fixture_renders_but_is_not_production(tmp_path):
    """The merged render is diagnostic fixture evidence, not the two-project production topology."""
    manifest, provenance, compose_plugin, _ = _preflight_toolchain(tmp_path)
    probe = manifest["offline_full_merge_probe"]
    with tempfile.TemporaryDirectory(prefix="news-full-compose-") as temp_dir:
        temp = Path(temp_dir)
        overlay = DEPLOYMENT / "e8" / "compose.news-ru-private-model-peer.yaml"
        assert manifest["status"] == "incomplete"
        assert manifest["production_acceptance_compose_inputs"]["status"] == "not_established"
        assert probe["status"] == "rendered_candidate_only_not_production_acceptance"
        candidate_e1 = manifest["candidate_e1_runtime_inputs"]
        assert candidate_e1["default_service_count"] == 8
        assert set(candidate_e1["default_services"]) == EXPECTED_E1_CANDIDATE_SERVICES
        assert "only the Postiz service image" in candidate_e1["postiz_image_pin_scope"]
        postiz_evidence = probe["postiz_image_evidence"]
        assert postiz_evidence == {
            "evidence_path": "deployment/e3/README.md",
            "tag": E3_POSTIZ_IMAGE_TAG,
            "image_id": E3_POSTIZ_IMAGE_ID,
            "package_commit": E3_POSTIZ_PACKAGE_COMMIT,
            "archive_sha256": E3_POSTIZ_ARCHIVE_SHA256,
            "ready_receipt_sha256": E3_POSTIZ_READY_SHA256,
            "scope": "VM100 isolated E3 test-only image; README source evidence only, not a verified image receipt or production image set",
            "compose_ref": "image_id",
        }
        _verify_runtime_environment(provenance)
        runtime_paths = CURRENT_RUNTIME_FILE_INPUTS
        captured = _capture_inputs(temp, runtime_paths=runtime_paths)
        _verify_input_provenance(provenance, captured, runtime_paths=runtime_paths)
        assert "manifest_sha256" not in provenance
        for relative, content in captured.items():
            assert _read_stable(_snapshot_path(temp, relative)) == content
        compose_plugin = _compose_plugin_bytes()
        assert _sha256(compose_plugin) == provenance["compose_plugin_sha256"]
        sources, actual_inputs = _candidate_sources(temp, captured, runtime_paths=runtime_paths)
        snapshot_platform = temp / "multifunctional-platform"
        generated_docs = {}
        for record in actual_inputs["generated_artifacts"]:
            artifact_path = snapshot_platform / record["path"]
            artifact_bytes = _read_stable(artifact_path)
            assert _sha256(artifact_bytes) == record["sha256"]
            generated_docs[record["id"]] = yaml.safe_load(artifact_bytes)
        manifest_generated = probe["provenance"]["generated_compose_artifacts"]
        assert [
            (row["id"], row["path"], row["sha256"])
            for row in manifest_generated
        ] == [
            (row["id"], row["path"], row["sha256"])
            for row in actual_inputs["generated_artifacts"]
        ]
        control_doc = generated_docs["control"]
        instance_doc = generated_docs["instance"]
        assert control_doc["name"] == "editorial-profile-control"
        assert instance_doc["name"] == "news-ru-template"
        assert control_doc["name"] != instance_doc["name"]
        assert set(control_doc["services"]) == {
            "platform-image-check", "profile-control-postgres", "profile-control-init",
        }
        # platform-image-check is the one-shot control-project preflight, not a NEWS role.
        control_network_members = {
            name for name, service in control_doc["services"].items()
            if "control" in service.get("networks", [])
        }
        assert control_network_members == {"profile-control-postgres", "profile-control-init"}
        assert set(instance_doc["services"]) >= {"postgres", "editorial-db-init", "profile-api"}
        def network_names(service):
            networks = service.get("networks", [])
            return set(networks) if isinstance(networks, dict) else set(networks)

        instance_control_members = {
            name for name, service in instance_doc["services"].items()
            if "control" in network_names(service)
        }
        assert instance_control_members == {"profile-api"}
        assert not {
            "postgres", "editorial-db-init", "news-poll-worker", "news-prepare",
            "postiz", "news-prepare-opencode",
        } & instance_control_members
        assert not {
            "profile-control-postgres", "profile-control-init", "profile-control-role-init",
            "postiz", "postiz-db", "news-prepare-opencode",
        } & set(instance_doc["services"])
        owner_control = control_doc["networks"]["control"]
        assert owner_control["internal"] is True
        assert owner_control["name"] == "${EDITORIAL_CONTROL_NETWORK_NAME:?Set a stable private network name}"
        assert "external" not in owner_control or owner_control["external"] is False
        news_control = instance_doc["networks"]["control"]
        assert news_control["external"] is True
        assert news_control["name"] == (
            "${EDITORIAL_CONTROL_NETWORK_NAME:?Start the separate profile control plane first}"
        )
        assert not {"driver", "internal", "ipam", "options"} & set(news_control)
        assert manifest["offline_full_merge_probe"]["scope_boundary"][
            "single_project_render_classification"
        ] == "synthetic_model_fixture_only"
        compose_inputs = [
            {
                "kind": "generated",
                "id": record["id"],
                "producer": {
                    "control": "profiles/instance_plan.py::render_control_plane_compose",
                    "instance": "profiles/instance_plan.py::render_instance_compose(news-ru-template)",
                    "role": "profiles/instance_plan.py::render_role_provision_compose(news-ru-template)",
                }[record["id"]],
                "sha256": record["sha256"],
            }
            for record in actual_inputs["generated_artifacts"]
        ] + [
            {"kind": "source", **record}
            for record in actual_inputs["compose_sources"]
        ]
        assert provenance["compose_inputs_in_order"] == compose_inputs
        assert "Historical pre-overlay source estimate" in manifest[
            "production_acceptance_compose_inputs"
        ]["note"]
        assert str(overlay.relative_to(PLATFORM)).replace("\\", "/") in {
            item.get("path") for item in provenance["compose_inputs_in_order"]
        }
        e3_api_overlay = DEPLOYMENT / "e8" / "compose.news-ru-e3-profile-api.yaml"
        assert str(e3_api_overlay.relative_to(PLATFORM)).replace("\\", "/") in {
            item.get("path") for item in provenance["compose_inputs_in_order"]
        }
        _assert_no_remote_compose_includes(sources)
        envfile = temp / "synthetic.env"
        values = _synthetic_environment(sources, temp, snapshot_platform)
        receipt = _TEST_CANDIDATE_RENDER_RECEIPT or _reviewed_candidate_render_receipt(manifest)
        exclusion_key = "EDITORIAL_NEWS_PREPARE_EXCLUDED_SOURCE_IDS"
        assert actual_inputs["compose_sources"] == receipt.source_records
        values.pop(exclusion_key, None)
        if receipt.excluded_source_id is not None:
            values[exclusion_key] = receipt.excluded_source_id
        envfile.write_text(
            "".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8",
        )
        compose = str(_snapshot_compose_executable(temp, compose_plugin))
        environment = _controlled_environment(temp)
        assert _compose_version(compose, environment, snapshot_platform) == PINNED_COMPOSE_VERSION
        command = [compose, "--env-file", str(envfile), "--project-name",
                   "news-full-inventory-audit", "--project-directory",
                   str(snapshot_platform / "deployment" / "e2")]
        for path in sources:
            command.extend(("--file", str(path)))
        command.extend(("config", "--format", "json"))
        rendered = subprocess.run(
            command, cwd=snapshot_platform, env=environment, capture_output=True,
            text=True, timeout=60, check=False,
        )
        assert rendered.returncode == 0, rendered.stderr
        config = json.loads(rendered.stdout)
        effective_hash = _normalized_config_hash(config, temp)
        assert effective_hash == receipt.normalized_digest
        worker_env = config["services"]["news-prepare"]["environment"]
        if exclusion_key in worker_env:
            assert worker_env[exclusion_key] == (receipt.excluded_source_id or "")
        else:
            assert receipt.excluded_source_id is None
        assert all(exclusion_key not in service.get("environment", {})
                   for name, service in config["services"].items() if name != "news-prepare")
        assert all(
            record["sha256"] == _sha256((snapshot_platform / record["path"]).read_bytes())
            for record in actual_inputs["generated_artifacts"]
        )
        assert _sha256(_read_stable(Path(compose))) == provenance["compose_plugin_sha256"]
        for relative, content in captured.items():
            assert _read_stable(_snapshot_path(temp, relative)) == content

    services = config["services"]
    assert set(services) == EXPECTED_DEFAULT_SERVICES
    assert probe["default_service_count"] == len(services)
    assert set(probe["default_services"]) == set(services)
    optional = set(probe["service_roles"]) - set(probe["default_services"])
    assert optional == set(probe["optional_profile_services"]["provision"])
    assert set(probe["resulting_network_keys"]) == set(config["networks"])
    assert {row["key"] for row in probe["external_networks"]} == {
        name for name, definition in config["networks"].items()
        if definition.get("external") is True
    }
    assert probe["published_ports"] == []
    assert not any(service.get("ports") for service in services.values())
    assert {
        name: set(service.get("networks", {}))
        for name, service in services.items()
    } == EXPECTED_SERVICE_NETWORKS
    rendered_network_graph = _network_ownership_graph(config, probe["external_networks"])
    assert {
        name: set(row["direct_services"])
        for name, row in ((entry["key"], entry) for entry in rendered_network_graph)
    } == EXPECTED_NETWORK_DIRECT_SERVICES
    assert {
        name: set(row["namespace_inherited_services"])
        for name, row in ((entry["key"], entry) for entry in rendered_network_graph)
    } == EXPECTED_NETWORK_INHERITED_SERVICES
    assert probe["network_membership_graph"] == {
        "status": "offline_render_only_not_runtime_ownership_evidence",
        "scope": "historical_single_project_fixture_diagnostic_only",
        "direct_services_by_network": {
            name: sorted(values) for name, values in EXPECTED_NETWORK_DIRECT_SERVICES.items()
        },
        "namespace_inherited_services_by_network": {
            name: sorted(values) for name, values in EXPECTED_NETWORK_INHERITED_SERVICES.items()
        },
        "sidecar_inherits_database_routes": False,
        "sidecar_risk": (
            "Rendered direct memberships isolate the sidecar from DB/control networks; live owner identity, "
            "IP assignment, endpoint connectivity and deny-path probes are unverified."
        ),
        "control_network_owner": "shared_control_plane_project",
        "control_network_local_copy_allowed": False,
        "control_network_compose_status": "historical_single_project_coalescing_not_executable",
        "control_network_compose_status_diagnostic_only": True,
    }
    assert {
        name for name, service in services.items() if service.get("network_mode") is not None
    } == {"platform-image-check"}
    assert services["platform-image-check"]["network_mode"] == "none"
    assert all(
        not service.get("extra_hosts") and not service.get("links")
        and not service.get("external_links")
        for service in services.values()
    )
    assert "compose.news-prepare-fixture.yaml" not in {path.name for path in sources}
    assert "fixture-db" not in services

    # This render identifies why the source fragments are not yet a safe final merge.
    assert "editorial-api" not in services
    assert "editorial-db" not in services
    assert "editorial-integration" not in services
    assert "editorial-state" not in config.get("volumes", {})
    assert "editorial-db-data" not in config.get("volumes", {})
    assert config["volumes"]["redis-data"]["name"] == "news-ru-template_redis"
    assert [(row["type"], row["source"], row["target"]) for row in services["redis"]["volumes"]] == [
        ("volume", "redis-data", "/data"),
    ]
    assert services["postgres"]["environment"]["POSTGRES_DB"] == "news_ru_template_editorial"
    assert services["profile-api"]["depends_on"].get("editorial-db-init")
    assert services["postiz"]["depends_on"]["profile-api"]["condition"] == "service_healthy"
    assert services["postiz"]["environment"]["EDITORIAL_INTERNAL_URL"] == (
        "http://profile-api:18092/internal/editorial"
    )
    _assert_e3_postiz_image(
        services["postiz"]["image"],
        captured["deployment/e3/README.md"].decode("utf-8"),
    )
    postiz = services["postiz"]
    assert set(postiz["networks"]) == {"fixture", "bff"}
    assert "private" not in postiz["networks"]
    assert postiz["environment"]["EDITORIAL_INTERNAL_KEY_FILE"] == "/run/secrets/editorial_internal_key"
    assert "EDITORIAL_INTERNAL_KEY" not in postiz["environment"]
    assert any(secret.get("source") == "editorial_internal_key" for secret in postiz["secrets"])
    profile_api = services["profile-api"]
    assert {"private", "control", "bff"} == set(profile_api["networks"])
    assert config["networks"]["bff"] == {
        "name": "editorial-api-news-ru-template", "external": True,
        "ipam": {},
    }
    assert profile_api["environment"]["EDITORIAL_DATABASE_URL_FILE"] == "/run/secrets/editorial_database_url"
    assert any(secret.get("source") == "editorial_database_url" for secret in profile_api["secrets"])
    assert "bff" in services["profile-api"]["networks"]
    assert "news-prepare" in services
    assert services["news-prepare"]["environment"]["EDITORIAL_NEWS_TRANSLATION_MODE"] == "none"
    assert services["news-prepare"]["depends_on"]["news-prepare-opencode"]["condition"] == "service_started"
    assert services["news-prepare-opencode"].get("network_mode") is None
    assert set(services["news-prepare-opencode"]["networks"]) == {"opencode_rpc", "profile_model"}
    assert services["news-prepare-opencode"]["networks"]["opencode_rpc"]["ipv4_address"] == "172.31.11.2"
    assert set(services["news-prepare"]["networks"]) == {
        "editorial_db", "control_db", "news_db", "opencode_rpc",
    }
    assert "profile_model" not in services["news-prepare"]["networks"]
    assert services["news-prepare"]["environment"]["EDITORIAL_OPENCODE_TRANSPORT"] == "service_dns"
    assert services["news-prepare"]["environment"]["OPENCODE_BASE_URL"] == (
        "http://news-prepare-opencode:4108"
    )
    assert services["news-prepare-opencode"]["environment"]["NEWS_OPENCODE_RPC_BIND_IP"] == "172.31.11.2"
    assert services["news-prepare-opencode"]["environment"]["NEWS_OPENCODE_RPC_SUBNET"] == "172.31.11.0/28"
    assert services["news-prepare-opencode"].get("ports", []) == []
    assert services["news-prepare-opencode"]["expose"] == ["4108"]
    assert services["news-prepare-opencode"]["image"] == "max-postiz-news-opencode-rpc:candidate"
    runtime_lock = json.loads(captured["deployment/e8/a22n-runtime-image.lock.json"])
    assert services["news-prepare-opencode"]["build"]["args"]["OPENCODE_RUNTIME_BASE"] == (
        runtime_lock["target_descriptor_ids"]["opencode_editorial_base"]
    )
    assert "news_opencode_rpc" not in runtime_lock["target_descriptor_ids"]
    assert any("OpenCode RPC image ID and build receipt" in pin
               for pin in manifest["missing_production_pins"])
    rpc_dockerfile = captured["deployment/e8/Dockerfile.news-opencode-rpc"].decode("utf-8")
    wrapper_sha = _sha256(captured["deployment/e8/serve_news_opencode.py"])
    assert wrapper_sha in rpc_dockerfile
    assert "783e0feeaa56dd80899f5402c0de47c4c5d6c0ec587bf6940a7437a06cc1f397" in rpc_dockerfile
    worker_mounts = {row["target"]: row for row in services["news-prepare"]["volumes"]}
    sidecar_mounts = {row["target"]: row for row in services["news-prepare-opencode"]["volumes"]}
    assert worker_mounts["/srv/editorial/data/opencode-access"]["read_only"] is True
    assert "/srv/editorial/data/opencode-session" not in worker_mounts
    assert "/srv/editorial/data/opencode-requests" in worker_mounts
    assert "/srv/editorial/data/opencode-requests" not in sidecar_mounts
    assert sidecar_mounts["/runtime"]["source"] == "news_opencode_runtime"
    assert sidecar_mounts["/opt/opencode-access"]["source"] == "news_opencode_access"
    assert "/srv/editorial/data/opencode-session" not in sidecar_mounts
    assert "/srv/editorial/data/opencode-session:uid=10001,gid=10001,mode=0700,size=16m" in (
        services["news-prepare-opencode"]["tmpfs"]
    )
    assert "madlad_runtime" not in services["news-prepare"].get("networks", {})
    assert services["model-gateway"]["depends_on"]["llama-router"]["condition"] == "service_healthy"
    assert "model_backend" not in config.get("networks", {})
    assert config["networks"]["ai_internal"].get("internal") is True
    assert config["networks"]["profile_model"].get("internal") is True
    assert set(config["networks"]) == EXPECTED_NETWORKS
    assert set(services["model-gateway"]["networks"]) == {"profile_model", "ai_internal"}
    assert set(services["llama-router"]["networks"]) == {"ai_internal"}
    assert "profile_model" not in services["news-prepare"]["networks"]
    assert "ai_internal" not in services["news-prepare"]["networks"]
    assert set(services["news-prepare-opencode"]["networks"]) == {"opencode_rpc", "profile_model"}
    ai_internal_peers = {
        name for name, service in services.items()
        if "ai_internal" in service.get("networks", {})
    }
    assert ai_internal_peers == {"llama-router", "model-gateway"}
    assert not any(service.get("ports") for service in services.values())
    external_networks = {
        name for name, definition in config.get("networks", {}).items()
        if definition.get("external") is True
    }
    assert external_networks == EXPECTED_EXTERNAL_NETWORKS
    external_records = {row["key"]: row for row in probe["external_networks"]}
    assert set(external_records) == EXPECTED_EXTERNAL_NETWORKS
    assert all(
        row["scope"] == "historical_single_project_fixture_diagnostic_only"
        for row in external_records.values()
    )
    assert all(
        isinstance(row.get("unresolved"), str) and row["unresolved"].strip()
        for row in external_records.values()
    )
    assert config["networks"]["control"].get("external") is True
    assert config["networks"]["control"].get("internal") is True
    assert "external" in external_records["control"]["unresolved"]
    assert probe["status"] == "rendered_candidate_only_not_production_acceptance"

    # Bind this candidate URL to the checked-in Postiz BFF contract.
    controller = captured["deployment/postiz-max/editorial.controller.ts"].decode("utf-8")
    profiles_ui = captured["deployment/postiz-max/compose.profiles-ui.yaml"].decode("utf-8")
    assert "@Get('/profile-instances')" in controller
    assert "@Get('/profile-target-bindings')" in controller
    assert "'profile-api'" in controller and "port !== '18092'" in controller
    assert "EDITORIAL_INTERNAL_URL: http://profile-api:18092/internal/editorial" in profiles_ui


def test_provenance_hash_and_compose_references_fail_closed(tmp_path, monkeypatch):
    with pytest.raises(AssertionError, match="SHA-256 drift"):
        _assert_hash_record({"path": "compose.yaml", "sha256": "0" * 64}, b"changed", "source")

    compose_file = tmp_path / "compose.yaml"
    compose_file.write_text("include: [https://example.invalid/compose.yaml]\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="Compose include is not allowed"):
        _assert_no_remote_compose_includes([compose_file])
    compose_file.write_text("services:\n  app:\n    extends:\n      file: https://example.invalid/service.yaml\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="Compose extends is not allowed"):
        _assert_no_remote_compose_includes([compose_file])

    for key in (
        "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY",
        "COMPOSE_FILE", "COMPOSE_PROJECT_NAME", "COMPOSE_PROFILES", "COMPOSE_ENV_FILES",
    ):
        monkeypatch.setenv(key, "ambient-sentinel")
    environment = _controlled_environment(tmp_path / "isolated")
    assert not {
        key for key in environment
        if key.upper().startswith("COMPOSE_")
        or key.upper() in {"DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY"}
    }
    assert "ambient-sentinel" not in environment.values()

    manifest = json.loads(_read_stable(
        DEPLOYMENT / "e8" / "a22n-canonical-input-manifest.json"
    ))
    snapshot_root = tmp_path / "snapshot"
    captured = _capture_inputs(snapshot_root)
    captured[GENERATOR_INPUT_PATHS[0]] += b"drift"
    with pytest.raises(AssertionError, match="SHA-256 drift"):
        _verify_input_provenance(manifest["offline_full_merge_probe"]["provenance"], captured)
    prompt_captured = _capture_inputs(tmp_path / "draft-prompt-snapshot")
    prompt_captured["profiles/prompts/NEWS_RU_DRAFT.md"] += b"drift"
    with pytest.raises(AssertionError, match="SHA-256 drift"):
        _verify_input_provenance(
            manifest["offline_full_merge_probe"]["provenance"], prompt_captured
        )
    prompt_v2_captured = _capture_inputs(tmp_path / "draft-v2-prompt-snapshot")
    prompt_v2_captured["profiles/prompts/NEWS_RU_DRAFT_V2.md"] += b"drift"
    with pytest.raises(AssertionError, match="SHA-256 drift"):
        _verify_input_provenance(
            manifest["offline_full_merge_probe"]["provenance"], prompt_v2_captured
        )
    prompt_v3_captured = _capture_inputs(tmp_path / "draft-v3-prompt-snapshot")
    prompt_v3_captured["profiles/prompts/NEWS_RU_DRAFT_V3.md"] += b"drift"
    with pytest.raises(AssertionError, match="SHA-256 drift"):
        _verify_input_provenance(
            manifest["offline_full_merge_probe"]["provenance"], prompt_v3_captured
        )
    prompt_v4_captured = _capture_inputs(tmp_path / "draft-v4-prompt-snapshot")
    prompt_v4_captured["profiles/prompts/NEWS_RU_DRAFT_V4.md"] += b"drift"
    with pytest.raises(AssertionError, match="SHA-256 drift"):
        _verify_input_provenance(
            manifest["offline_full_merge_probe"]["provenance"], prompt_v4_captured
        )


def test_snapshot_config_hash_normalizes_only_snapshot_root(tmp_path):
    one = {"volumes": {"data": {"source": str(tmp_path / "run-a" / "data")}}}
    two = {"volumes": {"data": {"source": str(tmp_path / "run-b" / "data")}}}
    assert _normalized_config_hash(one, tmp_path / "run-a") == _normalized_config_hash(
        two, tmp_path / "run-b"
    )
    changed = {"volumes": {"other": {"source": str(tmp_path / "run-b" / "data")}}}
    assert _normalized_config_hash(one, tmp_path / "run-a") != _normalized_config_hash(
        changed, tmp_path / "run-b"
    )
    with pytest.raises(AssertionError, match="outside a path prefix"):
        _normalized_config_hash({"value": f"prefix-{tmp_path / 'run-a'}"}, tmp_path / "run-a")


def test_vm113_bundle_provenance_checks_only_declared_alternate_bytes():
    manifest = json.loads(_read_stable(DEPLOYMENT / "e8/a22n-canonical-input-manifest.json"))
    probe = manifest["vm113_source_bundle_probe"]
    provenance = manifest["offline_full_merge_probe"]["provenance"]
    # This unit proof uses a synthetic source archive and per-file contents.
    # Archived digests describe the historical VM113 bundle, not this checkout.
    input_rows = [
        row for group in ("generator_inputs", "contract_artifacts", "profile_examples", "runtime_file_inputs",
                          "source_contract_inputs", "image_evidence_inputs", "environment_inputs")
        for row in provenance[group]
    ] + provenance["compose_inputs_in_order"][3:]
    captured = {row["path"]: f"synthetic base bytes for {row['path']}".encode() for row in input_rows}
    for row in input_rows:
        row["sha256"] = _sha256(captured[row["path"]])
    pinned_source = b"synthetic pinned ZIP"
    binary = b"synthetic pinned Linux Compose executable"
    probe["pinned_source_archive_sha256"] = _sha256(pinned_source)
    probe["compose_plugin_sha256"] = _sha256(binary)
    for path in probe["input_sha256"]:
        captured[path] = b"bundle bytes for " + path.encode()
        probe["input_sha256"][path] = _sha256(captured[path])
    arguments = dict(pinned_source=pinned_source, compose_binary=binary, version="5.5.1")
    _verify_vm113_bundle_provenance(manifest, captured, **arguments)
    with pytest.raises(AssertionError, match="pinned source ZIP drift"):
        _verify_vm113_bundle_provenance(manifest, captured, **{**arguments, "pinned_source": b"other"})
    with pytest.raises(AssertionError, match="SHA-256 drift"):
        _verify_vm113_bundle_provenance(manifest, {**captured, "pyproject.toml": b"other"}, **arguments)
    with pytest.raises(AssertionError, match="SHA-256 drift"):
        _verify_vm113_bundle_provenance(manifest, {**captured, "profiles/registry.py": b"other"}, **arguments)
    with pytest.raises(AssertionError, match="SHA-256 drift"):
        _verify_vm113_bundle_provenance(
            manifest, {**captured, "profiles/prompts/NEWS_RU_VERIFY.md": b"other"}, **arguments,
        )


def test_unpinned_platform_skips_before_snapshot_or_cli(monkeypatch, tmp_path):
    monkeypatch.setattr(
        sys.modules[__name__], "_runtime_identity",
        lambda: {**PINNED_PYTHON, "platform": "linux"},
    )
    monkeypatch.setattr(
        sys.modules[__name__], "_compose_plugin_bytes",
        lambda: pytest.fail("unsupported platform reached Compose preflight"),
    )
    with pytest.raises(pytest.skip.Exception, match="not Linux/macOS acceptance"):
        _preflight_toolchain(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("version", "digest", "message"),
    [
        ("5.5.2", "a" * 64, "version drift"),
        ("5.5.1", "b" * 64, "SHA-256 drift"),
    ],
)
def test_pinned_host_compose_receipt_drift_fails(version, digest, message):
    provenance = {
        "compose_cli_version": PINNED_COMPOSE_VERSION,
        "compose_plugin_sha256": "a" * 64,
    }
    with pytest.raises(AssertionError, match=message):
        _assert_compose_receipt(version, digest, provenance)


def test_e8_postiz_image_rejects_e1_test_only_image_drift():
    with pytest.raises(AssertionError, match="differs from the E3 test evidence"):
        _assert_e3_postiz_image(
            "sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9",
            "",
        )
