"""Pinned C07 input/output boundary checks for the recipe worker adapter."""

import copy

import pytest

from recept_http import ReceptClientError
from recipe_task_contract import validate_c07_result, validate_c07_task
from test_recipe_normalizer import request_fixture
import recipe_normalizer


def test_c07_contract_accepts_reference_normalized_output():
    request, evidence = request_fixture()
    validate_c07_task(request)
    result = recipe_normalizer.normalize_recipe(request, conversion_evidence=evidence)
    assert validate_c07_result(result) is result


def test_c07_contract_rejects_invalid_input_before_compute():
    request, _ = request_fixture()
    request["rules"]["fraction_locale"] = "guess"
    with pytest.raises(ReceptClientError, match="NORMALIZE_TASK_INVALID"):
        validate_c07_task(request)


def test_c07_contract_rejects_extra_result_fields():
    request, evidence = request_fixture()
    result = recipe_normalizer.normalize_recipe(request, conversion_evidence=evidence)
    invalid = copy.deepcopy(result)
    invalid["approval"] = {"approved": True}
    with pytest.raises(ReceptClientError, match="NORMALIZE_RESULT_INVALID"):
        validate_c07_result(invalid)
