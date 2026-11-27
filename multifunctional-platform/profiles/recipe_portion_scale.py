"""Deterministic portion scaling over the pinned recipes-v1 Recipe model."""

from __future__ import annotations

import copy
import hashlib
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from recipe_normalizer import _ROUNDING, _canonical, _decimal, _decimal_text, _pointer_part, _valid_ref
from recipe_task_contract import _validator


CONTRACT = "RecipePortionScale/v1"
_REQUEST_KEYS = {
    "contract", "original", "original_revision", "original_asset", "target_servings",
    "decimal_scale", "rounding",
}


class PortionScaleError(ValueError):
    """Stable, payload-free validation error for recipe scaling."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _revision(recipe: dict[str, Any]) -> dict[str, Any]:
    return {
        "recipe_id": recipe["recipe_id"],
        "revision": recipe["revision"],
        "sha256": hashlib.sha256(_canonical(recipe)).hexdigest(),
    }


def _issue(code: str, field: str) -> dict[str, str]:
    return {"code": code, "field": field}


def _amount_map(*, field: str, amount: dict[str, Any], numerator: Decimal,
                denominator: Decimal, scale: int, rounding: str,
                basis: dict[str, Any]):
    try:
        original = _decimal(amount.get("quantity"))
        factor = numerator / denominator
        exact = original * numerator / denominator
        quantum = Decimal(1).scaleb(-scale)
        scaled = exact.quantize(quantum, rounding=_ROUNDING[rounding])
        original_text = _decimal_text(original)
        scaled_text = _decimal_text(scaled)
        factor_text = _decimal_text(factor.quantize(Decimal("0.000000000001"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, KeyError, PortionScaleError, ValueError):
        return None, _issue("AMOUNT_NOT_SCALABLE", field)
    unit = amount.get("unit", "unspecified")
    lexeme = amount.get("lexeme")
    if not isinstance(lexeme, str) or not lexeme.strip():
        return None, _issue("AMOUNT_LEXEME_INVALID", field)
    converted = {**amount, "quantity": scaled_text}
    return converted, {
        "field": field,
        "original": {"value": original_text, "unit": unit, "source_lexeme": lexeme},
        "converted": {"value": scaled_text, "unit": unit},
        "method": "serving_ratio",
        "factor": factor_text,
        "factor_ratio": {"numerator": _decimal_text(numerator),
                         "denominator": _decimal_text(denominator)},
        "formula": "quantity * target_servings / original_servings",
        "precision": scale,
        "tolerance": _decimal_text(quantum / 2),
        "basis": basis,
    }


def scale_recipe_portions(request: dict[str, Any]) -> dict[str, Any]:
    """Scale only structured ingredient quantities and servings; never units or steps.

    This pure operation accepts the existing `Recipe` schema and returns its new
    immutable revision plus a field-level conversion map. It performs no C03/C04/
    C05 writes, rights grants, translation, approval or publication.
    """
    if not isinstance(request, dict) or set(request) != _REQUEST_KEYS:
        raise PortionScaleError("PORTION_SCALE_INPUT_INVALID")
    if request.get("contract") != CONTRACT:
        raise PortionScaleError("PORTION_SCALE_CONTRACT_UNSUPPORTED")
    original = request["original"]
    revision = request["original_revision"]
    asset = request["original_asset"]
    if (_validator("Recipe").is_valid(original) is False
            or _validator("PrepRecipeRevision").is_valid(revision) is False
            or not _valid_ref(asset)
            or not isinstance(original, dict)
            or not isinstance(revision, dict)
            or revision.get("recipe_id") != original.get("recipe_id")
            or revision.get("revision") != original.get("revision")
            or original.get("source", {}).get("original") != asset
            or hashlib.sha256(_canonical(original)).hexdigest() != revision.get("sha256")):
        raise PortionScaleError("PORTION_SCALE_REVISION_INVALID")
    scale, rounding = request["decimal_scale"], request["rounding"]
    if (type(scale) is not int or not 0 <= scale <= 9
            or not isinstance(rounding, str) or rounding not in _ROUNDING):
        raise PortionScaleError("PORTION_SCALE_POLICY_INVALID")
    try:
        current_servings = _decimal(original.get("servings"))
        target_servings = _decimal(request["target_servings"])
        if current_servings <= 0 or target_servings <= 0:
            raise ValueError
        _decimal_text(current_servings)
        _decimal_text(target_servings)
    except (PortionScaleError, InvalidOperation, TypeError, ValueError, ZeroDivisionError):
        return {"contract": CONTRACT, "status": "editor_required",
                "original_revision": revision,
                "issues": [_issue("SERVINGS_NOT_SCALABLE", "/servings")],
                "conversion_map": []}

    conversions = []
    issues = []
    servings_amount = {"quantity": original["servings"], "unit": "servings",
                       "lexeme": original["servings"]}
    scaled_servings, entry = _amount_map(
        field="/servings", amount=servings_amount, numerator=target_servings,
        denominator=current_servings, scale=scale,
        rounding=rounding, basis=asset,
    )
    if scaled_servings is None:
        return {"contract": CONTRACT, "status": "editor_required",
                "original_revision": revision, "issues": [entry], "conversion_map": []}
    entry["converted"]["value"] = _decimal_text(target_servings)
    conversions.append(entry)

    scaled = copy.deepcopy(original)
    scaled["servings"] = _decimal_text(target_servings)
    for ingredient in scaled["ingredients"]:
        amount = ingredient.get("amount")
        if amount is None:
            continue
        field = f"/ingredients/{_pointer_part(ingredient['ingredient_id'])}/amount"
        if not isinstance(amount, dict) or "quantity" not in amount:
            issues.append(_issue("AMOUNT_NOT_SCALABLE", field))
            continue
        converted, map_entry = _amount_map(
            field=field, amount=amount, numerator=target_servings,
            denominator=current_servings, scale=scale,
            rounding=rounding, basis=asset,
        )
        if converted is None:
            issues.append(map_entry)
        else:
            ingredient["amount"] = converted
            conversions.append(map_entry)

    if issues:
        return {"contract": CONTRACT, "status": "editor_required",
                "original_revision": revision, "issues": issues, "conversion_map": []}
    scaled["revision"] = original["revision"] + 1
    return {"contract": CONTRACT, "status": "scaled", "recipe": scaled,
            "revision": _revision(scaled), "conversion_map": conversions,
            "policy": {"decimal_scale": scale, "rounding": rounding}}
