"""Pure deterministic Recipe unit normalizer for the C07 contract."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP
from pathlib import Path
from typing import Any


RULES_PATH = Path(__file__).with_name("recipe_conversion_rules_v1.json")
RULES_BUNDLE_SHA256 = "2fb4e658114a21205e295f22cd7230542d977e01cda6535fa19c5f0ecc02eb7f"
RULES_V2_PATH = Path(__file__).with_name("recipe_conversion_rules_v2.json")
RULES_V2_BUNDLE_SHA256 = "e462c970409ecc3f36832eb03d6205f3e9eff1f132e4446b1d55b9b44cdb534a"
LEGACY_RULES_VERSION = "recipe-metric-core-v1"
RULES_DEFAULT_VERSION = "recipe-cooking-measures-v2"
_ROUNDING = {
    "half_even": ROUND_HALF_EVEN,
    "half_up": ROUND_HALF_UP,
    "down": ROUND_DOWN,
}
_REF_KEYS = {"asset_id", "revision", "sha256"}
_SHA = re.compile(r"^[0-9a-f]{64}$")
_FIELD = re.compile(
    r"^/(?:title|description|servings|times|ingredients|steps|equipment|notes)(?:/[^/]{1,128}){0,4}$"
)


class RecipeNormalizationError(ValueError):
    """Stable error code for invalid or unpinned C07 inputs."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _canonical(value: Any) -> bytes:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError):
        raise RecipeNormalizationError("INVALID_INPUT") from None


def rules_path_for(version: str) -> Path:
    if version == LEGACY_RULES_VERSION:
        return RULES_PATH
    if version == RULES_DEFAULT_VERSION:
        return RULES_V2_PATH
    raise RecipeNormalizationError("HASH_MISMATCH")


def rules_sha256_for(version: str) -> str:
    if version == LEGACY_RULES_VERSION:
        return RULES_BUNDLE_SHA256
    if version == RULES_DEFAULT_VERSION:
        return RULES_V2_BUNDLE_SHA256
    raise RecipeNormalizationError("HASH_MISMATCH")


def _load_rules(version: str = LEGACY_RULES_VERSION) -> tuple[dict[str, Any], str, str, str]:
    try:
        path = rules_path_for(version)
        expected_sha = rules_sha256_for(version)
        raw = path.read_bytes()
        bundle = json.loads(raw)
        if _canonical(bundle) + b"\n" != raw:
            raise ValueError("non-canonical registry")
        if hashlib.sha256(raw).hexdigest() != expected_sha:
            raise ValueError("unpinned registry")
        units = bundle["unit_standard"]
        rounding = bundle["rounding"]
        if units.get("version") != version:
            raise ValueError("registry version mismatch")
        expected_unit_keys = {"version", "units"}
        if set(units) != expected_unit_keys or set(rounding) != {
            "version",
            "half_even",
            "half_up",
            "down",
        }:
            raise ValueError("invalid registry shape")
        if version == RULES_DEFAULT_VERSION:
            _validate_source_snapshots(bundle.get("source_snapshots"))
        return (
            bundle,
            hashlib.sha256(raw).hexdigest(),
            hashlib.sha256(_canonical(units)).hexdigest(),
            hashlib.sha256(_canonical(rounding)).hexdigest(),
        )
    except (OSError, ValueError, KeyError, TypeError):
        raise RecipeNormalizationError("HASH_MISMATCH") from None


def _validate_source_snapshots(sources: Any) -> None:
    if not isinstance(sources, list) or not sources:
        raise ValueError("source evidence missing")
    seen: set[str] = set()
    for source in sources:
        if not isinstance(source, dict) or set(source) != {
            "source_id",
            "url",
            "sha256",
            "locator",
            "facts",
        }:
            raise ValueError("invalid source evidence")
        if (
            not isinstance(source["source_id"], str)
            or not source["source_id"]
            or source["source_id"] in seen
            or not isinstance(source["url"], str)
            or not source["url"].startswith("https://")
            or not isinstance(source["sha256"], str)
            or not _SHA.fullmatch(source["sha256"])
            or not isinstance(source["locator"], str)
            or not source["locator"]
            or not isinstance(source["facts"], list)
            or not source["facts"]
            or any(not isinstance(fact, str) or not fact for fact in source["facts"])
        ):
            raise ValueError("invalid source evidence")
        seen.add(source["source_id"])


def _valid_ref(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == _REF_KEYS
        and isinstance(value.get("asset_id"), str)
        and bool(value["asset_id"])
        and isinstance(value.get("revision"), int)
        and not isinstance(value.get("revision"), bool)
        and value["revision"] >= 1
        and isinstance(value.get("sha256"), str)
        and bool(_SHA.fullmatch(value["sha256"]))
    )


def _decimal(value: Any) -> Decimal:
    if not isinstance(value, str) or not re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", value):
        raise RecipeNormalizationError("NUMBER_PARSE_FAILED")
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise RecipeNormalizationError("NUMBER_PARSE_FAILED") from None
    if not number.is_finite():
        raise RecipeNormalizationError("NUMBER_PARSE_FAILED")
    return number


def _decimal_text(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in {"", "-0"}:
        return "0"
    if len(text.lstrip("-")) > 12 and "." not in text:
        raise RecipeNormalizationError("CONVERSION_OUT_OF_RANGE")
    whole, dot, fraction = text.partition(".")
    if len(whole.lstrip("-")) > 12 or len(fraction) > 12:
        raise RecipeNormalizationError("CONVERSION_OUT_OF_RANGE")
    return text


def _pointer_part(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def _issue(code: str, field: str) -> dict[str, Any]:
    value = {
        "code": code,
        "field": field,
        "message": {
            "NUMBER_PARSE_FAILED": "The source amount is missing or cannot be parsed exactly.",
            "UNIT_AMBIGUOUS": "The unit has no verified conversion in the pinned registry.",
            "DENSITY_UNVERIFIED": "Mass conversion requires verified product and state density evidence.",
            "CONVERSION_OUT_OF_RANGE": "The converted amount exceeds the supported decimal range.",
        }[code],
        "evidence": [],
    }
    if not _FIELD.fullmatch(field):
        raise RecipeNormalizationError("INVALID_INPUT")
    return value


def _convert_amount(
    amount: Any,
    field: str,
    *,
    units: dict[str, Any],
    scale: int,
    rounding: str,
    basis: dict[str, Any],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if not isinstance(amount, dict) or set(amount) - {"quantity", "unit", "lexeme"}:
        return None, _issue("NUMBER_PARSE_FAILED", field)
    try:
        original_value = _decimal(amount.get("quantity"))
    except RecipeNormalizationError:
        return None, _issue("NUMBER_PARSE_FAILED", field)
    unit = amount.get("unit")
    if not isinstance(unit, str) or not unit:
        return None, _issue("UNIT_AMBIGUOUS", field)
    rule = units.get(unit)
    if rule is None:
        return None, _issue("UNIT_AMBIGUOUS", field)

    method = rule["method"]
    factor = Decimal(rule["factor"]) if "factor" in rule else Decimal(1)
    offset = Decimal(rule.get("offset", "0"))
    if method == "identity":
        converted_value = original_value
        precision = max(0, -original_value.as_tuple().exponent)
        tolerance = Decimal(0)
        formula = "value"
    else:
        quantum = Decimal(1).scaleb(-scale)
        exact = (original_value + offset) * factor
        if method == "affine_temperature":
            exact /= Decimal(9)
        try:
            converted_value = exact.quantize(quantum, rounding=_ROUNDING[rounding])
        except (InvalidOperation, KeyError):
            return None, _issue("CONVERSION_OUT_OF_RANGE", field)
        precision = scale
        tolerance = quantum / Decimal(2)
        formula = "(value - 32) * 5 / 9" if method == "affine_temperature" else "value * factor"

    try:
        converted_text = _decimal_text(converted_value)
    except RecipeNormalizationError:
        return None, _issue("CONVERSION_OUT_OF_RANGE", field)
    lexeme = amount.get("lexeme")
    if not isinstance(lexeme, str) or not lexeme or len(lexeme) > 128:
        return None, _issue("NUMBER_PARSE_FAILED", field)

    converted_amount = {**amount, "quantity": converted_text, "unit": rule["target"]}
    entry: dict[str, Any] = {
        "field": field,
        "original": {"value": _decimal_text(original_value), "unit": unit, "source_lexeme": lexeme},
        "converted": {"value": converted_text, "unit": rule["target"]},
        "method": method,
        "formula": formula,
        "precision": precision,
        "tolerance": _decimal_text(tolerance),
        "basis": basis,
    }
    if "factor" in rule:
        entry["factor"] = rule["factor"]
    if "offset" in rule:
        entry["offset"] = rule["offset"]
    return converted_amount, entry


def normalize_recipe(
    request: dict[str, Any], *, conversion_evidence: dict[str, Any]
) -> dict[str, Any]:
    """Compute a C07 result without I/O; unsupported units fail to editor review.

    The caller must persist the exact conversion-rules bytes in C05 and pass that
    immutable asset reference as ``conversion_evidence``. This function never
    reads C03/C04/C05, claims work, changes rights, approves, or publishes.
    """
    if not isinstance(request, dict) or set(request) != {
        "original",
        "original_revision",
        "original_asset",
        "rules",
    }:
        raise RecipeNormalizationError("INVALID_INPUT")
    original = request["original"]
    revision = request["original_revision"]
    original_asset = request["original_asset"]
    rules = request["rules"]
    if (
        not isinstance(original, dict)
        or not isinstance(revision, dict)
        or set(revision) != {"recipe_id", "revision", "sha256"}
        or not _valid_ref(original_asset)
        or not _valid_ref(conversion_evidence)
        or not isinstance(revision.get("revision"), int)
        or isinstance(revision.get("revision"), bool)
        or revision["revision"] < 1
        or not isinstance(revision.get("sha256"), str)
        or not _SHA.fullmatch(revision["sha256"])
        or revision.get("recipe_id") != original.get("recipe_id")
        or revision.get("revision") != original.get("revision")
        or not isinstance(original.get("source"), dict)
        or original_asset != original["source"].get("original")
        or not isinstance(rules, dict)
        or set(rules)
        != {"unit_standard", "rounding_rules", "fraction_locale", "decimal_scale", "rounding"}
    ):
        raise RecipeNormalizationError("INVALID_INPUT")

    actual_recipe_sha = hashlib.sha256(_canonical(original)).hexdigest()
    if actual_recipe_sha != revision["sha256"]:
        raise RecipeNormalizationError("HASH_MISMATCH")
    if (
        not isinstance(rules["decimal_scale"], int)
        or isinstance(rules["decimal_scale"], bool)
        or not 0 <= rules["decimal_scale"] <= 12
        or not isinstance(rules["fraction_locale"], str)
        or rules["fraction_locale"] not in {"en-US", "en-GB", "source-declared"}
    ):
        raise RecipeNormalizationError("INVALID_INPUT")
    if not isinstance(rules["rounding"], str) or rules["rounding"] not in _ROUNDING:
        raise RecipeNormalizationError("INVALID_INPUT")
    version = (
        rules["unit_standard"].get("version") if isinstance(rules["unit_standard"], dict) else None
    )
    if not isinstance(version, str):
        raise RecipeNormalizationError("INVALID_INPUT")
    bundle, bundle_sha, units_sha, rounding_sha = _load_rules(version)
    expected_unit = {"version": bundle["unit_standard"]["version"], "sha256": units_sha}
    expected_rounding = {"version": bundle["rounding"]["version"], "sha256": rounding_sha}
    if rules["unit_standard"] != expected_unit or rules["rounding_rules"] != expected_rounding:
        raise RecipeNormalizationError("HASH_MISMATCH")
    if conversion_evidence["sha256"] != bundle_sha:
        raise RecipeNormalizationError("HASH_MISMATCH")
    if original.get("language") != "en":
        raise RecipeNormalizationError("INVALID_INPUT")

    recipe = copy.deepcopy(original)
    conversions: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    units = bundle["unit_standard"]["units"]
    scale = rules["decimal_scale"]
    rounding = rules["rounding"]

    for ingredient in recipe.get("ingredients", []):
        if "amount" not in ingredient:
            continue
        field = f"/ingredients/{_pointer_part(ingredient['ingredient_id'])}/amount"
        converted, entry_or_issue = _convert_amount(
            ingredient["amount"],
            field,
            units=units,
            scale=scale,
            rounding=rounding,
            basis=conversion_evidence,
        )
        if entry_or_issue and "code" in entry_or_issue:
            issues.append(entry_or_issue)
        elif converted is not None and entry_or_issue is not None:
            ingredient["amount"] = converted
            conversions.append(entry_or_issue)

    for step in recipe.get("steps", []):
        if "temperature" not in step:
            continue
        field = f"/steps/{_pointer_part(step['step_id'])}/temperature"
        converted, entry_or_issue = _convert_amount(
            step["temperature"],
            field,
            units=units,
            scale=scale,
            rounding=rounding,
            basis=conversion_evidence,
        )
        if entry_or_issue and "code" in entry_or_issue:
            issues.append(entry_or_issue)
        elif converted is not None and entry_or_issue is not None:
            step["temperature"] = converted
            conversions.append(entry_or_issue)

    if issues:
        issues.sort(key=lambda item: (item.get("field", ""), item["code"]))
        return {
            "status": "editor_required",
            "original_revision": revision,
            "rules": rules,
            "issues": issues,
            "conversion_evidence": conversion_evidence,
        }

    recipe["revision"] = original["revision"] + 1
    recipe_sha = hashlib.sha256(_canonical(recipe)).hexdigest()
    return {
        "status": "normalized",
        "recipe": recipe,
        "revision": {
            "recipe_id": recipe["recipe_id"],
            "revision": recipe["revision"],
            "sha256": recipe_sha,
        },
        "rules": rules,
        "conversion_map": conversions,
        "conversion_evidence": conversion_evidence,
    }
