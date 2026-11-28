"""Contract checks for the conservative, source-derived storage inventory."""

import json
from pathlib import Path

import jsonschema


ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = Path(__file__).with_name("storage-data-registry.synthetic.json")
SCHEMA_PATH = Path(__file__).with_name("storage-data-registry.schema.json")
PROFILES = {"science_legacy", "news", "recipes", "finance", "trend_media"}


def load_registry():
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(registry, schema)
    return registry


def test_registry_is_partial_and_defaults_to_preservation():
    registry = load_registry()
    assert set(registry["profiles"]) == PROFILES
    assert registry["synthetic_only"] is True
    assert registry["coverage_status"] == "partial"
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
    assert "editorial_trend.selected_topics" in refs("trend.editorial-state")
    assert "editorial_media.generation_jobs" in refs("media.generation-state")

    c05 = classes["platform.c05-assets"]
    sqlite_refs = {loc["reference"] for loc in c05["locations"] if loc["kind"] == "sqlite_table"}
    assert {"uploads", "chunks", "assets", "asset_pins", "purge_audit"} <= sqlite_refs
    assert any(loc["reference"] == "/var/lib/s06/manifest.sqlite3" for loc in c05["locations"])


def test_registry_schema_rejects_claiming_complete_or_automatic_cleanup():
    registry = load_registry()
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    bad_complete = dict(registry, coverage_status="complete")
    bad_expiry = json.loads(json.dumps(registry))
    bad_expiry["data_classes"][0]["retention"]["auto_expire"] = True
    validator = jsonschema.Draft202012Validator(schema)
    assert list(validator.iter_errors(bad_complete))
    assert list(validator.iter_errors(bad_expiry))
