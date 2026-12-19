"""Check normalizer write authorization against the real worker's C03 request."""
from copy import deepcopy

import pytest

from recipe_normalizer_worker import RecipeNormalizerWorker
import state_store_service as service
from test_recipe_normalizer_worker import SyntheticCore, build_adapter, prepare_claim


@pytest.fixture()
def normalizer_write(tmp_path):
    store, adapter = build_adapter(tmp_path)
    claim = prepare_claim(store, target_servings="4")
    core = SyntheticCore(claim)
    requests = []
    original = core.post

    def capture(operation, body):
        if operation == "state.write":
            requests.append(deepcopy(body))
        return original(operation, body)

    core.post = capture
    RecipeNormalizerWorker(state_jobs_client=core, rules_adapter=adapter,
                           worker_id="worker-normalizer-1").execute_active_claim(claim)
    request, = requests
    return request, claim["envelope"]


def test_current_normalizer_writes_only_the_bound_recipe_and_continuation(normalizer_write):
    request, task = normalizer_write
    service._check_normalizer_scope(request, task)


@pytest.mark.parametrize("field", ["workflow_id", "predecessor_job_id", "predecessor_operation_id",
                                   "predecessor_input_hash", "predecessor_commit_id"])
def test_foreign_continuation_rejected_even_if_its_hash_is_recomputed(normalizer_write, field):
    request, task = normalizer_write
    envelope = request["outbox"][0]["envelope"]
    envelope["payload"][field] = "other"
    identity = {k: envelope[k] for k in ("contract_version", "task_type", "policy_version",
                                         "payload", "recipe_id", "workflow_id")}
    envelope["input_hash"] = service.digest(identity)
    with pytest.raises(service.StateStoreError, match="ACCESS_DENIED"):
        service._check_normalizer_scope(request, task)


@pytest.mark.parametrize("field", ["resource", "workflow", "recipe", "revision", "effect"])
def test_grant_scope_limits_the_mutations(normalizer_write, field):
    request, task = normalizer_write
    if field == "resource":
        request["grant"]["resource"]["id"] = "other"
    elif field == "effect":
        request["outbox"][0]["envelope"]["effect_plan"] = []
    else:
        item = next(c for c in request["changes"] if c["kind"] == ("recipe" if field == "revision" else field))
        if field == "revision":
            item["expected_revision"] += 1
        else:
            item["id"] = "other"
    with pytest.raises(service.StateStoreError, match="ACCESS_DENIED"):
        service._check_normalizer_scope(request, task)


def test_pin_validation_does_not_silently_truncate_asset_refs():
    refs = [{"asset_id": str(i), "revision": 1, "sha256": "a"*64} for i in range(65)]
    with pytest.raises(service.StateStoreError, match="INVALID_INPUT"):
        service._asset_keys(refs)
