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
SHORT_MOUNT = re.compile(r"^\s*-\s*(\$\{[^}]+\}|[A-Za-z0-9_.-]+):(/[^:\s]+)(?::(?:ro|rw))?\s*$")
ENV_NAME = re.compile(r"^\$\{([^:}?]+)")


def load_registry():
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(registry, schema)
    return registry


def compose_mount_pairs(source):
    """Read short and long mount declarations only inside Compose volumes sections."""
    lines = source.lower().splitlines()
    pairs = set()
    index = 0
    while index < len(lines):
        header = re.match(r"^(\s*)volumes:\s*(?:#.*)?$", lines[index])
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
                raw_source, target = short.groups()
                env_name = ENV_NAME.match(raw_source)
                pairs.add((env_name.group(1) if env_name else raw_source, target))
                cursor += 1
                continue

            long_start = re.match(r"^(\s*)-\s*type:\s*bind\s*$", line)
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
                source_line = next((re.match(r"^\s*source:\s*(.*?)\s*$", row) for row in block
                                    if re.match(r"^\s*source:\s*", row)), None)
                target_line = next((re.match(r"^\s*target:\s*(.*?)\s*$", row) for row in block
                                    if re.match(r"^\s*target:\s*", row)), None)
                if source_line and target_line:
                    raw_source = source_line.group(1).strip("\"'")
                    env_name = ENV_NAME.match(raw_source)
                    pairs.add((env_name.group(1) if env_name else raw_source,
                               target_line.group(1).strip("\"'")))
                continue
            cursor += 1
    return pairs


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
    assert registry["revision"] == 4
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
    required_states = {"sending", "unknown", "quarantine", "disputed"}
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
            source = source_path.read_text(encoding="utf-8").lower()
            if status == "pinned_artifact_index_only":
                assert location["source_file"] == "docs/reuse-manifest.json"
                assert location["scope"] == "unresolved"
                continue
            if kind == "volume_mount":
                mount = location["reference"].lower()
                binding = re.match(r"^(\$\{[^}]+\}|[^:]+):(/[^:\s]+)", mount)
                assert binding, mount
                raw_source, raw_target = binding.groups()
                source_match = ENV_NAME.match(raw_source)
                alias = source_match.group(1) if source_match else raw_source
                assert (alias, raw_target) in compose_mount_pairs(source), (
                    mount, location["source_file"], compose_mount_pairs(source)
                )
                if status == "unresolved_placeholder":
                    assert location["scope"] == "unresolved"
                    assert alias == "comfyui_root" and raw_target == "/comfy"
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
    validator = jsonschema.Draft202012Validator(schema)
    assert list(validator.iter_errors(bad_complete))
    assert list(validator.iter_errors(bad_expiry))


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
    assert compose_mount_pairs(document) == {("real_volume", "/data"), ("input_dir", "/input")}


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
