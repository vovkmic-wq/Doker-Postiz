"""Pinned C07 input/output boundary checks for the recipe worker adapter."""

import copy
import hashlib
import json

import pytest

from recept_http import ReceptClientError
from recipe_task_contract import (
    validate_c07_active_claim,
    validate_c07_result,
    validate_c07_task,
)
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


def active_claim():
    request, _ = request_fixture()
    recipe_id = request["original"]["recipe_id"]
    identity = {
        "contract_version": "1",
        "task_type": "normalize",
        "policy_version": "policy-preparation-v1",
        "payload": request,
        "recipe_id": recipe_id,
        "workflow_id": "workflow-normalize-1",
    }
    task_hash = hashlib.sha256(
        json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        "state": "active",
        "envelope": {
            "contract_version": "1",
            "job_id": "job-normalize-1",
            "operation_id": "operation-normalize-1",
            "trace_id": "trace-normalize-1",
            "input_hash": task_hash,
            "policy_version": "policy-preparation-v1",
            "task_type": "normalize",
            "recipe_id": recipe_id,
            "workflow_id": "workflow-normalize-1",
            "payload": request,
        },
        "proof": {
            "job_id": "job-normalize-1",
            "queue_epoch": 7,
            "claim_token": "c" * 32,
            "expected_revision": request["original_revision"]["revision"],
        },
        "grant": {
            "resource": {"kind": "recipe", "id": recipe_id},
            "binding_id": "binding-normalize-1",
            "job_id": "job-normalize-1",
            "queue_epoch": 7,
            "operation_id": "operation-normalize-1",
            "input_hash": task_hash,
            "worker_id": "worker-normalizer-1",
            "resource_fence": 11,
            "not_after": "2026-11-26T12:00:00Z",
        },
        "lease_until": "2026-11-26T12:00:00Z",
    }


def test_c07_active_claim_cross_binds_proof_grant_and_task():
    claim = active_claim()
    assert validate_c07_active_claim(claim) is claim


def test_c07_active_claim_requires_workflow_identity():
    claim = active_claim()
    del claim["envelope"]["workflow_id"]
    with pytest.raises(ReceptClientError, match="NORMALIZE_CLAIM_INVALID"):
        validate_c07_active_claim(claim)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("grant", "input_hash"), "b" * 64),
        (("grant", "queue_epoch"), 8),
    ],
)
def test_c07_active_claim_rejects_cross_binding_mismatch(path, value):
    claim = active_claim()
    claim[path[0]][path[1]] = value
    with pytest.raises(ReceptClientError, match="NORMALIZE_CLAIM_BINDING_MISMATCH"):
        validate_c07_active_claim(claim)


def test_c07_active_claim_recomputes_input_hash():
    claim = active_claim()
    claim["envelope"]["input_hash"] = "b" * 64
    claim["grant"]["input_hash"] = "b" * 64
    with pytest.raises(ReceptClientError, match="NORMALIZE_CLAIM_INPUT_HASH_MISMATCH"):
        validate_c07_active_claim(claim)


def test_queue_revision_is_independent_of_recipe_revision():
    claim = active_claim()
    claim["proof"]["expected_revision"] = 5
    assert validate_c07_active_claim(claim) == claim
