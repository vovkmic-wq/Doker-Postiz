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


def request_fixture(version=recipe_normalizer.LEGACY_RULES_VERSION):
    value = next(
        case["value"]
        for case in VECTORS["schema_cases"]
        if case["id"] == "normalizer-input" and case["schema"] == "PrepNormalizeInput"
    )
    request = copy.deepcopy(value)
    bundle, bundle_sha, units_sha, rounding_sha = recipe_normalizer._load_rules(version)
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


def test_versioned_mass_and_volume_standards_convert_only_explicit_units():
    cases = [
        ("oz_av", "1", "28.35", "g"),
        ("fl_oz_us", "1", "29.57", "ml"),
        ("cup_us_measuring", "1", "236.59", "ml"),
        ("fl_oz_imperial", "1", "28.41", "ml"),
        ("cup_metric_250", "1", "250", "ml"),
    ]
    for unit, quantity, expected, target in cases:
        request, evidence = request_fixture(recipe_normalizer.RULES_DEFAULT_VERSION)
        request["original"]["ingredients"][0]["amount"] = {
            "quantity": quantity,
            "unit": unit,
            "lexeme": f"{quantity} {unit}",
        }
        update_recipe_revision(request)
        result = normalize_recipe(request, conversion_evidence=evidence)
        assert result["status"] == "normalized", unit
        assert result["recipe"]["ingredients"][0]["amount"]["quantity"] == expected, unit
        assert result["recipe"]["ingredients"][0]["amount"]["unit"] == target, unit
        assert not list(OUTPUT_VALIDATOR.iter_errors(result))


def test_generic_cup_and_ounce_remain_ambiguous_in_cooking_registry():
    for unit in ("cup", "oz", "fl_oz"):
        request, evidence = request_fixture(recipe_normalizer.RULES_DEFAULT_VERSION)
        request["original"]["ingredients"][0]["amount"] = {
            "quantity": "1",
            "unit": unit,
            "lexeme": f"1 {unit}",
        }
        update_recipe_revision(request)
        result = normalize_recipe(request, conversion_evidence=evidence)
        assert result["status"] == "editor_required", unit
        assert result["issues"][0]["code"] == "UNIT_AMBIGUOUS"
        assert not list(OUTPUT_VALIDATOR.iter_errors(result))


def test_fraction_lexeme_is_preserved_but_structured_quantity_drives_conversion():
    request, evidence = request_fixture(recipe_normalizer.RULES_DEFAULT_VERSION)
    request["original"]["ingredients"][0]["amount"] = {
        "quantity": "1.5",
        "unit": "cup_us_measuring",
        "lexeme": "1 1/2 U.S. measuring cups",
    }
    update_recipe_revision(request)

    result = normalize_recipe(request, conversion_evidence=evidence)

    amount = result["recipe"]["ingredients"][0]["amount"]
    assert amount["quantity"] == "354.88"
    assert amount["unit"] == "ml"
    assert amount["lexeme"] == "1 1/2 U.S. measuring cups"
    assert not list(OUTPUT_VALIDATOR.iter_errors(result))


def test_lexeme_without_structured_quantity_is_not_guessed_and_locale_is_pinned():
    request, evidence = request_fixture(recipe_normalizer.RULES_DEFAULT_VERSION)
    request["original"]["ingredients"][0]["amount"] = {
        "unit": "cup_us_measuring",
        "lexeme": "1,5 U.S. measuring cups",
    }
    update_recipe_revision(request)
    result = normalize_recipe(request, conversion_evidence=evidence)
    assert result["status"] == "editor_required"
    assert result["issues"][0]["code"] == "NUMBER_PARSE_FAILED"

    for locale in ("guess-from-lexeme", []):
        request, evidence = request_fixture(recipe_normalizer.RULES_DEFAULT_VERSION)
        request["rules"]["fraction_locale"] = locale
        try:
            normalize_recipe(request, conversion_evidence=evidence)
        except RecipeNormalizationError as error:
            assert error.code == "INVALID_INPUT"
        else:
            raise AssertionError("invalid fraction locale must fail closed")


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
