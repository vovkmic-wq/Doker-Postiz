"""Contract-focused deterministic recipe portion scaling tests."""

from __future__ import annotations

import copy
import hashlib
import pytest

from recipe_portion_scale import CONTRACT, PortionScaleError, scale_recipe_portions
from recipe_normalizer import _canonical
from recipe_task_contract import _validator
from test_recipe_normalizer import request_fixture


def scale_request(*, target="4", scale=3, rounding="half_up"):
    normalize, _rules_asset = request_fixture()
    original = normalize["original"]
    return {
        "contract": CONTRACT,
        "original": original,
        "original_revision": normalize["original_revision"],
        "original_asset": original["source"]["original"],
        "target_servings": target,
        "decimal_scale": scale,
        "rounding": rounding,
    }


def test_scale_portions_changes_only_servings_and_structured_ingredient_quantities():
    request = scale_request()
    request["original"]["ingredients"][0]["amount"] = {
        "quantity": "1.5", "unit": "cup_us_measuring", "lexeme": "1 1/2 cups"
    }
    request["original"]["ingredients"][1]["amount"] = {
        "quantity": "250", "unit": "g", "lexeme": "250 g"
    }
    request["original_revision"]["sha256"] = hashlib.sha256(
        _canonical(request["original"])
    ).hexdigest()
    before = copy.deepcopy(request["original"])

    result = scale_recipe_portions(request)

    assert result["contract"] == CONTRACT and result["status"] == "scaled"
    assert result["recipe"]["servings"] == "4"
    assert [row["amount"]["quantity"] for row in result["recipe"]["ingredients"]] == ["3", "500"]
    assert [row["amount"]["unit"] for row in result["recipe"]["ingredients"]] == [
        "cup_us_measuring", "g"
    ]
    assert result["recipe"]["steps"] == before["steps"]
    assert result["recipe"]["source"] == before["source"]
    assert result["recipe"]["media"] == before["media"]
    assert request["original"] == before
    assert result["revision"]["sha256"] == hashlib.sha256(
        _canonical(result["recipe"])
    ).hexdigest()
    assert not list(_validator("Recipe").iter_errors(result["recipe"]))
    assert result["conversion_map"][0]["field"] == "/servings"
    assert result["conversion_map"][1]["formula"] == (
        "quantity * target_servings / original_servings"
    )


def test_fractional_serving_ratio_uses_decimal_rounding_and_keeps_original_unit():
    request = scale_request(target="3", scale=3)
    amount = request["original"]["ingredients"][0]["amount"]
    amount.update(quantity="1", unit="cup_us_measuring", lexeme="1 U.S. cup")
    request["original_revision"]["sha256"] = hashlib.sha256(
        _canonical(request["original"])
    ).hexdigest()

    result = scale_recipe_portions(request)

    assert result["status"] == "scaled"
    assert result["recipe"]["ingredients"][0]["amount"]["quantity"] == "1.5"
    assert result["recipe"]["ingredients"][0]["amount"]["unit"] == "cup_us_measuring"
    assert result["recipe"]["steps"][0].get("temperature") == request["original"]["steps"][0].get("temperature")


def test_recurring_serving_ratio_is_logged_as_exact_numerator_and_denominator():
    request = scale_request(target="1", scale=3)
    request["original"]["servings"] = "3"
    request["original"]["ingredients"][0]["amount"].update(
        quantity="1", unit="g", lexeme="1 g"
    )
    request["original_revision"]["sha256"] = hashlib.sha256(
        _canonical(request["original"])
    ).hexdigest()

    result = scale_recipe_portions(request)

    assert result["status"] == "scaled"
    assert result["recipe"]["ingredients"][0]["amount"]["quantity"] == "0.333"
    assert result["conversion_map"][1]["factor_ratio"] == {
        "numerator": "1", "denominator": "3"
    }
    assert result["conversion_map"][1]["factor"] == "0.333333333333"


def test_unstructured_quantity_blocks_whole_scale_without_partial_recipe():
    request = scale_request()
    request["original"]["ingredients"][0]["amount"] = {"lexeme": "flour as needed"}
    request["original_revision"]["sha256"] = hashlib.sha256(
        _canonical(request["original"])
    ).hexdigest()
    before = copy.deepcopy(request["original"])

    result = scale_recipe_portions(request)

    assert result["status"] == "editor_required"
    assert result["issues"] == [{
        "code": "AMOUNT_NOT_SCALABLE", "field": "/ingredients/rice/amount"
    }]
    assert "recipe" not in result and result["conversion_map"] == []
    assert request["original"] == before


@pytest.mark.parametrize("target", ["0", "-1", "NaN", "Infinity", "1/2", 4, None])
def test_invalid_target_servings_fails_closed(target):
    request = scale_request(target=target)
    result = scale_recipe_portions(request)
    assert result["status"] == "editor_required"
    assert result["issues"][0]["code"] == "SERVINGS_NOT_SCALABLE"


def test_stale_original_revision_and_unknown_contract_are_rejected():
    request = scale_request()
    request["original_revision"]["sha256"] = "0" * 64
    with pytest.raises(PortionScaleError, match="PORTION_SCALE_REVISION_INVALID"):
        scale_recipe_portions(request)
    request = scale_request()
    request["contract"] = "RecipePortionScale/v0"
    with pytest.raises(PortionScaleError, match="PORTION_SCALE_CONTRACT_UNSUPPORTED"):
        scale_recipe_portions(request)


def test_out_of_range_ingredient_never_produces_null_amount_or_partial_revision():
    request = scale_request(target="4")
    request["original"]["ingredients"][0]["amount"]["quantity"] = "999999999999"
    request["original_revision"]["sha256"] = hashlib.sha256(_canonical(request["original"])).hexdigest()
    result = scale_recipe_portions(request)
    assert result["status"] == "editor_required"
    assert result["issues"] == [{"field": "/ingredients/rice/amount", "code": "AMOUNT_NOT_SCALABLE"}]
    assert "recipe" not in result and result["conversion_map"] == []


def test_unrepresentable_servings_ratio_returns_editor_issue():
    request = scale_request(target="999999999999")
    request["original"]["servings"] = "0.000000000001"
    request["original_revision"]["sha256"] = hashlib.sha256(_canonical(request["original"])).hexdigest()
    result = scale_recipe_portions(request)
    assert result["status"] == "editor_required"
    assert result["issues"] == [{"field": "/servings", "code": "AMOUNT_NOT_SCALABLE"}]
    assert "recipe" not in result and result["conversion_map"] == []
