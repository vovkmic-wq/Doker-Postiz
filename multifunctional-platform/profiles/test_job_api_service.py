"""C04 accepts only exact C07 output and signed, result-scoped C05 pins."""

import copy

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from artifact_store import VolumeAssetStore
from job_api_service import Jobs, JobError, same_submission
from recipe_normalizer_worker import RecipeNormalizerWorker
from recipe_rules_asset import C05RecipeRulesAdapter
from test_recipe_normalizer_worker import PREPARATION, SyntheticCore, prepare_claim


def test_c04_verifies_actual_s08_output_pins_and_rejects_body_or_signature_changes(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    signer = Ed25519PrivateKey.generate()
    adapter = C05RecipeRulesAdapter(
        store,
        principal=PREPARATION,
        signer=signer.sign,
        verifier=signer.public_key().verify,
        key_id="test-key",
    )
    claim = prepare_claim(store)
    peer = SyntheticCore(claim)
    RecipeNormalizerWorker(
        state_jobs_client=peer, rules_adapter=adapter, worker_id=claim["grant"]["worker_id"]
    ).execute_active_claim(claim)
    body = peer.completions[0]
    jobs = Jobs(None, None, b"synthetic", {"test-key": signer.public_key()})
    row = {"submission": {"envelope": claim["envelope"]}}
    jobs.check_result(body, row)
    substitutions = [
        (
            lambda req: req["asset_pin_receipts"][0]["pin"].update(reference_id="other-result"),
            "ASSET_PIN_INVALID",
        ),
        (lambda req: req["asset_pin_receipts"][0].update(signature="AA"), "ASSET_PIN_INVALID"),
        (lambda req: req.pop("asset_pin_receipts"), "ASSET_PIN_MISSING"),
        (lambda req: req["outcome"]["result"]["recipe"].update(servings="99"), "RESULT_ASSET_MISSING"),
        (lambda req: req["outcome"].update(commit_ids=["wrong-command"]), "RESULT_IDENTITY_CONFLICT"),
    ]
    for mutate, reason in substitutions:
        altered = copy.deepcopy(body)
        mutate(altered)
        with pytest.raises(JobError, match=reason):
            jobs.check_result(altered, row)


def test_outbox_timestamp_comparison_accepts_only_equivalent_instants():
    a = {"available_at": "2026-11-27T06:00:00Z", "priority": 2}
    assert same_submission(a, {**a, "available_at": "2026-11-27T06:00:00.000000Z"})
    assert not same_submission(a, {**a, "available_at": "2026-11-27T06:00:01Z"})
    assert not same_submission(a, {**a, "priority": 3})
