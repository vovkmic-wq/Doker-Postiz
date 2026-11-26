"""Synthetic C07 Recipe normalization checks against the integration contract."""

import copy
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

import recipe_normalizer
from recipe_normalizer import RecipeNormalizationError, normalize_recipe


ROOT = Path(__file__).parents[1]
CONTRACTS = ROOT / "contracts" / "recipes-v1" / "specs" / "integration"
VECTORS = json.loads((CONTRACTS / "vectors.json").read_text(encoding="utf-8"))
SCHEMA_DOCUMENT = json.loads((CONTRACTS / "schemas.json").read_text(encoding="utf-8"))
OUTPUT_VALIDATOR = Draft202012Validator(
    {**SCHEMA_DOCUMENT, "$ref": "#/$defs/PrepNormalizeOutput"},
    format_checker=FormatChecker(),
)


def request_fixture():
    value = next(
        case["value"]
        for case in VECTORS["schema_cases"]
        if case["id"] == "normalizer-input" and case["schema"] == "PrepNormalizeInput"
    )
    request = copy.deepcopy(value)
    bundle, bundle_sha, units_sha, rounding_sha = recipe_normalizer._load_rules()
    request["rules"]["unit_standard"] = {
        "version": bundle["unit_standard"]["version"],
        "sha256": units_sha,
    }
    request["rules"]["rounding_rules"] = {
        "version": bundle["rounding"]["version"],
        "sha256": rounding_sha,
    }
    evidence = {"asset_id": "conversion-rules-v1", "revision": 1, "sha256": bundle_sha}
    return request, evidence


def update_recipe_revision(request):
    canonical = json.dumps(
        request["original"], ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    request["original_revision"]["sha256"] = hashlib.sha256(canonical).hexdigest()
    request["original_revision"]["revision"] = request["original"]["revision"]


def test_metric_recipe_normalizes_deterministically_and_matches_contract():
    request, evidence = request_fixture()
    first = normalize_recipe(request, conversion_evidence=evidence)
    second = normalize_recipe(request, conversion_evidence=evidence)
    assert first == second
    assert first["status"] == "normalized"
    assert first["recipe"]["servings"] == request["original"]["servings"]
    assert first["recipe"]["steps"] == request["original"]["steps"]
    assert first["recipe"]["ingredients"] == request["original"]["ingredients"]
    assert first["revision"]["revision"] == request["original"]["revision"] + 1
    assert not list(OUTPUT_VALIDATOR.iter_errors(first))


def test_fahrenheit_conversion_records_formula_factor_tolerance_and_basis():
    request, evidence = request_fixture()
    request["original"]["steps"][0]["temperature"] = {
        "quantity": "350",
        "unit": "degF",
        "lexeme": "350 " + chr(176) + "F",
    }
    update_recipe_revision(request)
    result = normalize_recipe(request, conversion_evidence=evidence)
    assert result["status"] == "normalized"
    assert result["recipe"]["steps"][0]["temperature"]["quantity"] == "176.67"
    assert result["recipe"]["steps"][0]["temperature"]["unit"] == "degC"
    entry = next(
        item for item in result["conversion_map"] if item["field"] == "/steps/step-1/temperature"
    )
    assert entry["method"] == "affine_temperature"
    assert entry["formula"] == "(value - 32) * 5 / 9"
    assert entry["factor"] == "5"
    assert entry["tolerance"] == "0.005"
    assert entry["basis"] == evidence
    assert not list(OUTPUT_VALIDATOR.iter_errors(result))


def test_fahrenheit_conversion_uses_exact_ratio_at_large_values():
    request, evidence = request_fixture()
    request["original"]["steps"][0]["temperature"] = {
        "quantity": "999999999999",
        "unit": "degF",
        "lexeme": "999999999999 F",
    }
    update_recipe_revision(request)
    result = normalize_recipe(request, conversion_evidence=evidence)
    assert result["status"] == "normalized"
    assert result["recipe"]["steps"][0]["temperature"]["quantity"] == "555555555537.22"
    assert not list(OUTPUT_VALIDATOR.iter_errors(result))


def test_mass_and_volume_unit_factors_are_decimal_and_preserve_other_fields():
    request, evidence = request_fixture()
    request["original"]["ingredients"][0]["amount"] = {
        "quantity": "0.5",
        "unit": "kg",
        "lexeme": "0.5 kg",
    }
    request["original"]["ingredients"][1]["amount"] = {
        "quantity": "0.5",
        "unit": "l",
        "lexeme": "0.5 l",
    }
    update_recipe_revision(request)
    result = normalize_recipe(request, conversion_evidence=evidence)
    assert result["recipe"]["ingredients"][0]["amount"] == {
        "quantity": "500",
        "unit": "g",
        "lexeme": "0.5 kg",
    }
    assert result["recipe"]["ingredients"][1]["amount"] == {
        "quantity": "500",
        "unit": "ml",
        "lexeme": "0.5 l",
    }
    assert not list(OUTPUT_VALIDATOR.iter_errors(result))


def test_unverified_cup_is_editor_required_and_original_is_unchanged():
    request, evidence = request_fixture()
    request["original"]["ingredients"][0]["amount"] = {
        "quantity": "1",
        "unit": "cup",
        "lexeme": "1 cup flour",
    }
    update_recipe_revision(request)
    before = copy.deepcopy(request["original"])
    result = normalize_recipe(request, conversion_evidence=evidence)
    assert result["status"] == "editor_required"
    assert result["issues"][0]["code"] == "UNIT_AMBIGUOUS"
    assert request["original"] == before
    assert not list(OUTPUT_VALIDATOR.iter_errors(result))


def test_changed_source_or_unpinned_registry_fails_closed():
    request, evidence = request_fixture()
    request["original"]["title"] = "Changed without new revision"
    try:
        normalize_recipe(request, conversion_evidence=evidence)
    except RecipeNormalizationError as error:
        assert error.code == "HASH_MISMATCH"
    else:
        raise AssertionError("changed recipe snapshot must be rejected")

    request, evidence = request_fixture()
    request["rules"]["unit_standard"]["sha256"] = "0" * 64
    try:
        normalize_recipe(request, conversion_evidence=evidence)
    except RecipeNormalizationError as error:
        assert error.code == "HASH_MISMATCH"
    else:
        raise AssertionError("unapproved unit registry must be rejected")


def test_boolean_decimal_scale_is_not_an_integer():
    request, evidence = request_fixture()
    request["rules"]["decimal_scale"] = True
    try:
        normalize_recipe(request, conversion_evidence=evidence)
    except RecipeNormalizationError as error:
        assert error.code == "INVALID_INPUT"
    else:
        raise AssertionError("JSON boolean must not pass integer validation")


def test_modified_local_conversion_registry_fails_hash_gate(tmp_path, monkeypatch):
    changed = tmp_path / "changed-rules.json"
    changed.write_bytes(recipe_normalizer.RULES_PATH.read_bytes() + b" ")
    monkeypatch.setattr(recipe_normalizer, "RULES_PATH", changed)
    try:
        recipe_normalizer._load_rules()
    except RecipeNormalizationError as error:
        assert error.code == "HASH_MISMATCH"
    else:
        raise AssertionError("modified registry must not be accepted")
