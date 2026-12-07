"""Contract checks for the conservative, source-derived storage inventory."""

import json
import hashlib
from pathlib import Path
import re

import jsonschema
import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = Path(__file__).with_name("storage-data-registry.synthetic.json")
SCHEMA_PATH = Path(__file__).with_name("storage-data-registry.schema.json")
PROFILES = {"science_legacy", "news", "recipes", "finance", "trend_media"}
DECLARATION_VERIFIED_TABLE_SOURCES = {
    "profiles/artifact_store.py",
    "profiles/finance_store.py",
    "profiles/job_api_schema.sql",
    "profiles/media_generation_store.py",
    "profiles/news_store.py",
    "profiles/news_translation_policy.py",
    "profiles/recipe_madlad_runtime.py",
    "profiles/recipe_planning_worker.py",
    "profiles/recipe_prepare_relay.py",
    "profiles/recipe_prepare_runner.py",
    "profiles/recipe_review_gateway.py",
    "profiles/recipe_review_wire.py",
    "profiles/recipe_worker_heartbeat.py",
    "profiles/registry.py",
    "profiles/state_store_schema.sql",
    "profiles/trend_store.py",
}
SHORT_MOUNT = re.compile(r"^\s*-\s*((?:\$\{[^}]+\}[^:\s]*|[A-Za-z0-9_./-]+)):(/[^:\s]+)(?::(ro|rw))?\s*$", re.IGNORECASE)
ENV_NAME = re.compile(r"^\$\{([^:}?]+)")


def load_registry():
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(registry, schema)
    return registry


def compose_mount_records(source):
    """Read source, target and read-only status inside Compose volume sections."""
    lines = source.splitlines()
    records = []
    index = 0
    while index < len(lines):
        header = re.match(r"^(\s*)volumes:\s*(?:#.*)?$", lines[index], re.IGNORECASE)
        if not header:
            index += 1
            continue
        section_indent = len(header.group(1))
        index += 1
        section = []
        while index < len(lines):
            line = lines[index]
            indent = len(line) - len(line.lstrip())
            if line.strip() and not line.lstrip().startswith("#") and indent <= section_indent:
                break
            section.append(line)
            index += 1

        cursor = 0
        while cursor < len(section):
            line = section[cursor]
            short = SHORT_MOUNT.match(line)
            if short:
                raw_source, target, mode = short.groups()
                env_name = ENV_NAME.match(raw_source)
                records.append((env_name.group(1) if env_name else raw_source,
                                target, mode is not None and mode.lower() == "ro"))
                cursor += 1
                continue

            long_start = re.match(r"^(\s*)-\s*type:\s*bind\s*$", line, re.IGNORECASE)
            if long_start:
                item_indent = len(long_start.group(1))
                block = []
                cursor += 1
                while cursor < len(section):
                    next_line = section[cursor]
                    next_indent = len(next_line) - len(next_line.lstrip())
                    if (next_line.strip() and not next_line.lstrip().startswith("#")
                            and next_indent <= item_indent and next_line.lstrip().startswith("-")):
                        break
                    block.append(next_line)
                    cursor += 1
                source_line = next((re.match(r"^\s*source:\s*(.*?)\s*$", row, re.IGNORECASE) for row in block
                                    if re.match(r"^\s*source:\s*", row, re.IGNORECASE)), None)
                target_line = next((re.match(r"^\s*target:\s*(.*?)\s*$", row, re.IGNORECASE) for row in block
                                    if re.match(r"^\s*target:\s*", row, re.IGNORECASE)), None)
                if source_line and target_line:
                    raw_source = source_line.group(1).strip("\"'")
                    env_name = ENV_NAME.match(raw_source)
                    read_only_line = next((re.match(r"^\s*read_only:\s*(true|false)\s*$", row, re.IGNORECASE)
                                           for row in block if re.match(r"^\s*read_only:\s*", row, re.IGNORECASE)), None)
                    records.append((env_name.group(1) if env_name else raw_source,
                                    target_line.group(1).strip("\"'"),
                                    bool(read_only_line and read_only_line.group(1).lower() == "true")))
                continue
            cursor += 1
    return records


def compose_mount_pairs(source):
    """Backward-compatible source/target view for inventory checks."""
    return {(source, target) for source, target, _read_only in compose_mount_records(source)}


def assert_s19_s20_storage_contract(registry, compose):
    expected_journals = {
        "recipe-reserve-worker": ("S19", "s19_planning_journal"),
        "recipe-planner": ("S20", "s20_planning_journal"),
    }
    assert set(compose["services"]) == set(expected_journals)
    assert set(compose["volumes"]) == {"s19_planning_journal", "s20_planning_journal"}
    instance_prefix = "${RECIPE_INSTANCE_ID:?Set unique recipe instance ID}_"
    for volume in ("s19_planning_journal", "s20_planning_journal"):
        assert compose["volumes"][volume] == {"name": f"{instance_prefix}{volume}"}

    expected_registry = set()
    for service_name, (role, journal) in expected_journals.items():
        service = compose["services"][service_name]
        assert service["image"] == "max-postiz-recipe-roles:0.15.28"
        assert service["command"] == [
            "recipe_planning_worker", role,
            "${" + role + "_WORKER_ID:?Set authenticated " + role + " worker identity}",
            "${" + role + "_REQUEST_ID:?Set stable " + role + " request ID}",
            "/run/secrets/token", "/var/lib/recipe-role/claims.sqlite",
        ]
        assert service["volumes"] == [f"{journal}:/var/lib/recipe-role"]
        expected_registry.add(f"{journal}:/var/lib/recipe-role")

    recipe_classes = [
        item for item in registry["data_classes"] if item["class_id"] == "recipes.role-evidence"
    ]
    assert len(recipe_classes) == 1
    recipe_class = recipe_classes[0]
    declared = [
        location for location in recipe_class["locations"]
        if location["kind"] == "volume_mount"
        and location["source_file"] == "profiles/compose.recipe-planning.yaml"
    ]
    references = [location["reference"] for location in declared]
    assert len(declared) == len(expected_registry)
    assert len(references) == len(set(references))
    assert set(references) == expected_registry
    assert all(
        location["scope"] == "per_instance"
        and location["source_status"] == "declaration_verified"
        for location in declared
    )


def test_registry_is_partial_and_defaults_to_preservation():
    registry = load_registry()
    assert set(registry["profiles"]) == PROFILES
    assert registry["synthetic_only"] is True
    assert registry["coverage_status"] == "partial"
    assert registry["revision"] == 10
    assert registry["default_policy"] == {
        "unknown_class_action": "preserve",
        "unknown_path_action": "preserve",
        "auto_archive": False,
        "auto_expire": False,
    }
    assert registry["inventory_gaps"]
    assert all(gap["blocks_production_policy"] for gap in registry["inventory_gaps"])


def test_all_profiles_have_common_dedupe_and_protected_state_inventory():
    registry = load_registry()
    profile_coverage = {profile: set() for profile in PROFILES}
    required_states = {
        "active", "sending", "unknown", "quarantine", "disputed",
        "claim", "approval", "dispatch", "receipt", "pinned", "used", "cancelled",
    }
    for data_class in registry["data_classes"]:
        assert data_class["dedupe_keys_hot"] is True
        assert required_states <= set(data_class["protected_states"])
        assert data_class["retention"]["auto_expire"] is False
        assert data_class["retention"]["archive_allowed"] is False
        assert data_class["retention"]["decision"] == "preserve_until_explicit_policy"
        for profile in data_class["profiles"]:
            profile_coverage[profile].add(data_class["class_id"])
        for evidence in data_class["evidence"]:
            assert (ROOT / evidence).is_file(), evidence
    assert all(profile_coverage.values())
    for profile in PROFILES:
        assert "platform.control-plane" in profile_coverage[profile]
    assert profile_coverage["recipes"] >= {
        "platform.s03-ledger", "platform.s04-jobs", "platform.c05-assets"
    }
    assert profile_coverage["science_legacy"] >= {"agent.01528-legacy-state"}
    for profile in PROFILES - {"recipes"}:
        assert "platform.c05-assets" not in profile_coverage[profile]


@pytest.mark.parametrize(
    "missing_state",
    ["active", "sending", "unknown", "quarantine", "disputed", "claim", "approval",
     "dispatch", "receipt", "pinned", "used", "cancelled"],
)
def test_schema_rejects_registry_missing_any_required_protected_state(missing_state):
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    assert validator.is_valid(registry)
    registry["data_classes"][0]["protected_states"].remove(missing_state)

    errors = list(validator.iter_errors(registry))

    assert any(
        list(error.absolute_path)[-1:] == ["protected_states"]
        for error in errors
    )


def test_source_derived_table_groups_are_present():
    registry = load_registry()
    classes = {row["class_id"]: row for row in registry["data_classes"]}

    def refs(class_id):
        return {loc["reference"] for loc in classes[class_id]["locations"] if loc["kind"] == "table"}

    assert "editorial_control.instances" in refs("platform.control-plane")
    assert "s03.resource_revision" in refs("platform.s03-ledger")
    assert "s04.normalization_job" in refs("platform.s04-jobs")
    assert "editorial_news.observations" in refs("news.editorial-state")
    assert "editorial_finance.facts" in refs("finance.editorial-state")
    assert "editorial_finance.ingest_batches" in refs("finance.editorial-state")
    assert "editorial_trend.selected_topics" in refs("trend.editorial-state")
    assert "editorial_media.generation_jobs" in refs("media.generation-state")

    recipe = classes["recipes.role-evidence"]
    recipe_sqlite = {loc["reference"] for loc in recipe["locations"] if loc["kind"] == "sqlite_table"}
    assert {"claim", "claims", "heartbeat", "sent", "operation", "op", "native"} <= recipe_sqlite
    assert next(loc for loc in recipe["locations"] if loc["kind"] == "sqlite_table" and loc["reference"] == "claims")["scope"] == "per_instance"
    assert any(
        loc["kind"] == "volume_mount" and loc["reference"] == "s02_journal:/var/lib/recipe-role"
        for loc in recipe["locations"]
    )
    assert {
        "s19_planning_journal:/var/lib/recipe-role",
        "s20_planning_journal:/var/lib/recipe-role",
    } <= {
        loc["reference"] for loc in recipe["locations"] if loc["kind"] == "volume_mount"
    }
    assert recipe["inventory_state"] == "partial_runtime"
    assert any(gap["gap_id"] == "recipes.planning-worker-journal-placement" for gap in registry["inventory_gaps"])

    compose_path = ROOT / "profiles/compose.recipe-planning.yaml"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    assert_s19_s20_storage_contract(registry, compose)

    c05 = classes["platform.c05-assets"]
    sqlite_refs = {loc["reference"] for loc in c05["locations"] if loc["kind"] == "sqlite_table"}
    assert {"uploads", "chunks", "assets", "asset_pins", "purge_audit"} <= sqlite_refs
    assert any(loc["reference"] == "/var/lib/s06/manifest.sqlite3" for loc in c05["locations"])


def test_declared_table_names_are_visible_in_their_source_evidence():
    registry = load_registry()
    create_table = re.compile(
        r"\bCREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+([\w.\"]+)",
        flags=re.IGNORECASE,
    )
    for data_class in registry["data_classes"]:
        table_locations = [
            location for location in data_class["locations"]
            if location["kind"] in {"table", "sqlite_table"}
        ]
        if not table_locations:
            continue
        for location in table_locations:
            source_path = ROOT / location["source_file"]
            assert source_path.is_file(), location["source_file"]
            if location["source_status"] == "pinned_source_declaration_index":
                assert data_class["class_id"] == "agent.01528-legacy-state"
                assert data_class["inventory_state"] == "partial_runtime"
                assert location["source_file"] == "profiles/legacy-0.15.28-table-index.json"
                index = json.loads(source_path.read_text(encoding="utf-8"))
                assert index["package_version"] == "0.15.28"
                assert index["wheel_sha256"] == (
                    "95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446"
                )
                entry = next(
                    item for item in index["table_entries"]
                    if item["table"] == location["reference"]
                )
                assert entry["declaration_kind"] in {"create_table", "orm_tablename", "sqlalchemy_tablename"}
                continue
            if location["source_status"] == "pinned_artifact_index_only":
                # Source archive is externally pinned; this checkout has only the manifest.
                assert data_class["class_id"] == "agent.01528-legacy-state"
                assert data_class["inventory_state"] == "partial_runtime"
                assert location["source_file"] == "docs/reuse-manifest.json"
                continue
            source = source_path.read_text(encoding="utf-8")
            declared = {
                match.group(1).replace('"', "").lower()
                for match in create_table.finditer(source)
            }
            reference = location["reference"].replace('"', "").lower()
            assert reference in declared, (
                data_class["class_id"], reference, location["source_file"], sorted(declared)
            )


CREATE_TABLE = re.compile(
    r"\bCREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+([\w.\"]+)",
    flags=re.IGNORECASE,
)


def assert_table_source_inventory_matches(registry):
    indexed_by_source = {}
    for data_class in registry["data_classes"]:
        for location in data_class["locations"]:
            if (
                location["kind"] in {"table", "sqlite_table"}
                and location["source_status"] == "declaration_verified"
            ):
                indexed_by_source.setdefault(location["source_file"], set()).add(
                    location["reference"].replace('"', "").lower()
                )

    assert set(indexed_by_source) == DECLARATION_VERIFIED_TABLE_SOURCES
    for source_file in sorted(DECLARATION_VERIFIED_TABLE_SOURCES):
        indexed_tables = indexed_by_source[source_file]
        source = (ROOT / source_file).read_text(encoding="utf-8")
        declared_tables = {
            match.group(1).replace('"', "").lower()
            for match in CREATE_TABLE.finditer(source)
        }
        assert declared_tables == indexed_tables, (
            source_file,
            "missing_from_registry", sorted(declared_tables - indexed_tables),
            "not_declared", sorted(indexed_tables - declared_tables),
        )


def test_registry_covers_every_table_in_the_independently_pinned_source_set():
    assert_table_source_inventory_matches(load_registry())


@pytest.mark.parametrize("omission", ["source", "sqlite_table"])
def test_table_inventory_check_detects_missing_source_or_sqlite_declaration(omission):
    registry = load_registry()
    if omission == "source":
        registry["data_classes"] = [
            data_class for data_class in registry["data_classes"]
            if not any(
                location.get("source_file") == "profiles/registry.py"
                and location.get("kind") in {"table", "sqlite_table"}
                for location in data_class["locations"]
            )
        ]
    else:
        registry["data_classes"] = [
            {
                **data_class,
                "locations": [
                    location for location in data_class["locations"]
                    if not (
                        location.get("source_file") == "profiles/artifact_store.py"
                        and location.get("kind") == "sqlite_table"
                        and location.get("reference") == "assets"
                    )
                ],
            }
            for data_class in registry["data_classes"]
        ]

    with pytest.raises(AssertionError):
        assert_table_source_inventory_matches(registry)


def test_legacy_table_index_is_pinned_and_excludes_non_table_capability():
    index_path = ROOT / "profiles/legacy-0.15.28-table-index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    assert index["schema"] == "legacy-table-source-index-v1"
    assert index["synthetic_only"] is True
    assert index["package_version"] == "0.15.28"
    assert index["source_git_commit"] == "a9913ae6113a6e6a04e4348e26b3de98b7bb7d0f"
    names = {entry["table"] for entry in index["table_entries"]}
    assert len(names) == len(index["table_entries"]) == 39
    excluded = {item["name"]: item["reason"] for item in index["excluded_names"]}
    assert "max_schedule_journal" not in names
    assert "not a declared local DB table" in excluded["max_schedule_journal"]

    source_root = ROOT.parent / "data/platform-e0/build-source-20261125"
    if source_root.is_dir():
        for entry in index["table_entries"]:
            source = source_root / entry["source_path"]
            lines = source.read_text(encoding="utf-8").splitlines()
            assert hashlib.sha256(source.read_bytes()).hexdigest() == entry["source_file_sha256"]
            assert lines[entry["line"] - 1].strip() == entry["declaration"]


def test_known_mounts_and_paths_match_exact_compose_evidence():
    registry = load_registry()
    postiz = next(item for item in registry["data_classes"] if item["class_id"] == "postiz.dependencies")
    assert {
        row["reference"] for row in postiz["locations"]
        if row.get("source_file") == "deployment/e1/compose.postiz-runtime.yaml"
        and row.get("source_status") == "declaration_verified"
        and row["scope"] == "unresolved"
    } == {
        "postiz-db-data:/var/lib/postgresql/data",
        "redis-data:/data",
        "elasticsearch-data:/usr/share/elasticsearch/data",
        "postiz-uploads:/uploads",
    }
    for data_class in registry["data_classes"]:
        for location in data_class["locations"]:
            kind = location["kind"]
            status = location.get("source_status")
            if kind not in {"path_template", "volume_mount"}:
                continue
            if status is None:
                assert data_class["class_id"] == "platform.backup-and-runtime"
                assert location["scope"] == "unresolved"
                continue

            source_path = ROOT / location["source_file"]
            assert source_path.is_file(), location["source_file"]
            source_text = source_path.read_text(encoding="utf-8")
            source = source_text.lower()
            if status == "pinned_artifact_index_only":
                assert location["source_file"] == "docs/reuse-manifest.json"
                assert location["scope"] == "unresolved"
                continue
            if kind == "volume_mount":
                mount = location["reference"]
                binding = re.match(r"^((?:\$\{[^}]+\}[^:]*|[^:]+)):(/[^:\s]+)", mount)
                assert binding, mount
                raw_source, raw_target = binding.groups()
                source_match = ENV_NAME.match(raw_source)
                alias = source_match.group(1) if source_match else raw_source
                assert (alias, raw_target) in compose_mount_pairs(source_text), (
                    mount, location["source_file"], compose_mount_pairs(source_text)
                )
                if status == "unresolved_placeholder":
                    assert location["scope"] == "unresolved"
                    assert alias == "COMFYUI_ROOT" and raw_target == "/comfy"
            else:
                reference = location["reference"].lower()
                if status == "unresolved_placeholder":
                    assert location["scope"] == "unresolved"
                    continue
                if reference.startswith("/var/lib/s06/"):
                    component = reference.rstrip("*").rstrip("/").rsplit("/", maxsplit=1)[-1]
                    path_property = {
                        "manifest.sqlite3": "self.db_path",
                        "staging": "self.stage",
                        "objects": "self.objects",
                    }[component]
                    assert path_property in source and f'"{component}"' in source
                else:
                    declared_path = reference.rstrip("*").rstrip("/")
                    assert declared_path in source, (reference, location["source_file"])

    staging = next(row for row in registry["data_classes"] if row["class_id"] == "finance.ingest-staging")
    assert "one-shot staging input" in staging["purpose"].lower()
    assert staging["profiles"] == ["finance"]


def test_registry_schema_rejects_claiming_complete_or_automatic_cleanup():
    registry = load_registry()
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    bad_complete = dict(registry, coverage_status="complete")
    bad_expiry = json.loads(json.dumps(registry))
    bad_expiry["data_classes"][0]["retention"]["auto_expire"] = True
    bad_duplicate_location = json.loads(json.dumps(registry))
    artifact_class = next(row for row in bad_duplicate_location["data_classes"]
                          if row["class_id"] == "platform.model-artifacts")
    artifact_class["locations"].append(dict(artifact_class["locations"][0]))
    validator = jsonschema.Draft202012Validator(schema)
    assert list(validator.iter_errors(bad_complete))
    assert list(validator.iter_errors(bad_expiry))
    assert list(validator.iter_errors(bad_duplicate_location))


def test_compose_mount_parser_ignores_non_volume_source_target_text():
    document = """services:
  worker:
    environment:
      - decoy:/not-a-mount
    volumes:
      - real_volume:/data
      - type: bind
        source: ${INPUT_DIR:?Set input}
        target: /input
  networks:
    internal: true
"""
    assert compose_mount_pairs(document) == {("real_volume", "/data"), ("INPUT_DIR", "/input")}


def test_compose_mount_parser_tracks_model_artifact_subpaths():
    document = """services:
  model:
    volumes:
      - ${MODEL_ASSETS:?Set model assets}/model.gguf:/artifacts/model.gguf:ro
"""
    assert compose_mount_pairs(document) == {("MODEL_ASSETS", "/artifacts/model.gguf")}
    case_mutation = document.replace("MODEL_ASSETS", "Model_assets").replace(
        "/artifacts/model.gguf", "/artifacts/MODEL.gguf"
    )
    assert compose_mount_pairs(case_mutation) == {("Model_assets", "/artifacts/MODEL.gguf")}
    assert compose_mount_pairs(case_mutation) != compose_mount_pairs(document)


def test_compose_mount_records_preserve_read_only_modes_and_duplicates():
    document = """services:
  worker:
    volumes:
      - ${MODEL_ASSETS:?Set model assets}/model.gguf:/artifacts/model.gguf:ro
      - ${STATE_DIR:?Set state}:/data/runtime:rw
      - outputs:/outputs
      - type: bind
        source: ${CONFIG:?Set config}
        target: /config/model.json
        read_only: true
"""
    records = compose_mount_records(document)
    assert records == [
        ("MODEL_ASSETS", "/artifacts/model.gguf", True),
        ("STATE_DIR", "/data/runtime", False),
        ("outputs", "/outputs", False),
        ("CONFIG", "/config/model.json", True),
    ]
    duplicate = document.replace(
        "      - outputs:/outputs\n", "      - outputs:/outputs\n      - outputs:/outputs\n"
    )
    assert compose_mount_records(duplicate).count(("outputs", "/outputs", False)) == 2


def test_pinned_model_artifact_mounts_are_in_storage_inventory():
    registry = load_registry()
    expected_by_file = {
        "deployment/e2/compose.llama.yaml": {
            ("QWEN_ASSETS", "/artifacts/model.gguf", True),
            ("MINISTRAL_ASSETS", "/artifacts/model.gguf", True),
            ("HY_ASSETS", "/artifacts/model.gguf", True),
        },
        "deployment/e2/compose.llama-router.yaml": {
            ("./llama_router_entry.py", "/opt/e2/llama_router_entry.py", True),
            ("./models.lock.json", "/opt/e2/models.lock.json", True),
            ("QWEN_ASSETS", "/models/qwen35-9b.gguf", True),
            ("MINISTRAL_ASSETS", "/models/qwen25-coder-7b.gguf", True),
        },
        "deployment/e2/compose.models.yaml": {
            ("MADLAD_ASSET_DIR", "/artifacts", True),
            ("MADLAD_CONFIG", "/config/madlad.json", True),
            ("MADLAD_STATE_DIR", "/data/runtime", False),
        },
        "deployment/e7/comfy-cpu/compose.comfy-cpu.yaml": {
            ("COMFYUI_ROOT", "/opt/comfy/models", True),
            ("comfy_test_outputs", "/outputs", False),
        },
    }
    declared_by_file = {}
    for source_file, expected in expected_by_file.items():
        source = (ROOT / source_file).read_text(encoding="utf-8")
        declarations = compose_mount_records(source)
        assert len(declarations) == len(set(declarations)), (source_file, declarations)
        assert set(declarations) == expected, (source_file, declarations)
        declared_by_file[source_file] = expected

    class_files = {
        "platform.model-artifacts": {
            "deployment/e2/compose.llama.yaml",
            "deployment/e2/compose.llama-router.yaml",
            "deployment/e2/compose.models.yaml",
        },
        "platform.model-runtime-state": {"deployment/e2/compose.models.yaml"},
        "trend_media.model-fixture-artifacts": {
            "deployment/e7/comfy-cpu/compose.comfy-cpu.yaml",
        },
        "trend_media.fixture-output": {
            "deployment/e7/comfy-cpu/compose.comfy-cpu.yaml",
        },
    }
    registered = []
    for class_id, source_files in class_files.items():
        item = next(row for row in registry["data_classes"] if row["class_id"] == class_id)
        assert all(row["source_file"] in source_files for row in item["locations"])
        if class_id == "platform.model-artifacts":
            assert item["profiles"] == sorted(PROFILES)
            assert all(row["scope"] == "unresolved" for row in item["locations"])
            assert all(row["access_mode"] == "read_only" for row in item["locations"])
        elif class_id == "platform.model-runtime-state":
            assert item["profiles"] == sorted(PROFILES)
            assert all(row["scope"] == "unresolved" for row in item["locations"])
            assert all(row["access_mode"] == "read_write" for row in item["locations"])
        else:
            assert item["profiles"] == ["trend_media"]
            assert all(row["scope"] == "fixture_only" for row in item["locations"])
            expected_access = "read_write" if class_id == "trend_media.fixture-output" else "read_only"
            assert all(row["access_mode"] == expected_access for row in item["locations"])

        for location in item["locations"]:
            binding = re.match(r"^((?:\$\{[^}]+\}[^:]*|[^:]+)):(/[^:\s]+)",
                               location["reference"])
            assert binding
            raw_source, target = binding.groups()
            env = ENV_NAME.match(raw_source)
            source_alias = env.group(1) if env else raw_source
            registered.append((location["source_file"], source_alias, target,
                               location["access_mode"] == "read_only"))

    excluded_non_model_mounts = {
        ("deployment/e2/compose.llama-router.yaml", "./llama_router_entry.py"),
        ("deployment/e2/compose.llama-router.yaml", "./models.lock.json"),
    }
    expected_registered = [
        (source_file, alias, target, read_only)
        for source_file, declarations in declared_by_file.items()
        for alias, target, read_only in declarations
        if (source_file, alias) not in excluded_non_model_mounts
    ]
    assert len(registered) == len(set(registered))
    assert sorted(registered) == sorted(expected_registered)


@pytest.mark.parametrize("mutation", [
    "swap-role-journals", "share-journal", "host-bind", "extra-mount",
    "external-volume", "registry-reference", "registry-scope",
    "duplicate-registry-entry", "duplicate-registry-class",
])
def test_s19_s20_journal_registry_and_compose_reject_contract_drift(mutation):
    registry = load_registry()
    compose = yaml.safe_load(
        (ROOT / "profiles/compose.recipe-planning.yaml").read_text(encoding="utf-8")
    )
    if mutation == "swap-role-journals":
        compose["services"]["recipe-reserve-worker"]["volumes"] = [
            "s20_planning_journal:/var/lib/recipe-role"
        ]
    elif mutation == "share-journal":
        compose["services"]["recipe-planner"]["volumes"] = [
            "s19_planning_journal:/var/lib/recipe-role"
        ]
    elif mutation == "host-bind":
        compose["services"]["recipe-planner"]["volumes"] = [
            "${HOST_JOURNAL_DIR:?Set host path}:/var/lib/recipe-role"
        ]
    elif mutation == "extra-mount":
        compose["services"]["recipe-planner"]["volumes"].append("extra:/extra")
    elif mutation == "external-volume":
        compose["volumes"]["s20_planning_journal"]["external"] = True
    elif mutation in {"registry-reference", "registry-scope", "duplicate-registry-entry"}:
        location = next(
            row for row in registry["data_classes"]
            if row["class_id"] == "recipes.role-evidence"
            for row in row["locations"]
            if row["source_file"] == "profiles/compose.recipe-planning.yaml"
            and row["reference"].startswith("s20_")
        )
        if mutation == "registry-reference":
            location["reference"] = "s19_planning_journal:/var/lib/recipe-role"
        elif mutation == "registry-scope":
            location["scope"] = "shared"
        else:
            registry["data_classes"][
                next(i for i, item in enumerate(registry["data_classes"])
                     if item["class_id"] == "recipes.role-evidence")
            ]["locations"].append(dict(location))
    elif mutation == "duplicate-registry-class":
        recipe_class = next(
            item for item in registry["data_classes"] if item["class_id"] == "recipes.role-evidence"
        )
        registry["data_classes"].append(dict(recipe_class))
    with pytest.raises(AssertionError):
        assert_s19_s20_storage_contract(registry, compose)
