"""S09 orchestrator regression with independent C03 allowance and S14 transport test doubles."""

import base64
from hashlib import sha256

import pytest
from recipe_normalizer import normalize_recipe
from recipe_normalizer_worker import _canonical, _sha
from recipe_task_contract import _validator
from recipe_translation_output import translation_plan
from recipe_translator_worker import exact_revision, segment_request, translate_claim
from test_recipe_normalizer import request_fixture
from test_recipe_task_contract import active_claim
from test_recipe_translation_output import synthetic_captures


def make_fixture(save_impl=None, read_impl=None):
    blobs = {}

    def save(operation, raw):
        if save_impl is not None:
            return save_impl(operation, raw)
        digest = sha256(raw).hexdigest()
        blobs[digest] = raw
        return {"asset_id": "a-" + digest[:28], "revision": 1, "sha256": digest}

    source, rules = request_fixture()
    original = source["original"]
    original["source"]["original"] = save(
        "", b"Rice. 150 g rice, 300 ml water. Cook the rice in water for 900 seconds in a pan."
    )
    source.update(original_revision=exact_revision(original), original_asset=original["source"]["original"])
    result = normalize_recipe(source, conversion_evidence=rules)
    normalized = result["recipe"]
    conversion = save("", _canonical(result["conversion_map"]))
    prompt = save("", b"translate")
    version = {"version": "fixture", "sha256": prompt["sha256"]}
    pin = synthetic_captures(normalized)[0][0]["model"]
    budget = {
        "deadline_at": "2099-11-27T01:00:00Z",
        "max_input_bytes": 8192,
        "max_output_tokens": 1000,
        "max_raw_bytes": 8192,
    }
    claim = active_claim()
    task = claim["envelope"]
    task.update(
        task_type="translate",
        effect_plan=[],
        payload={
            "english": original,
            "english_revision": exact_revision(original),
            "original": original["source"]["original"],
            "normalized_english": normalized,
            "normalized_revision": exact_revision(normalized),
            "conversion_map": conversion,
            "source_language": "en",
            "target_language": "ru",
            "deadline_at": budget["deadline_at"],
            "profile": {
                "role": "translation",
                "route_profile": pin["route_profile"],
                "model_alias": pin["model_alias"],
                "task_version": "fixture",
                "prompt": version,
                "prompt_asset": prompt,
                "segmentation": version,
            },
        },
    )
    fields, count = translation_plan(normalized)
    pieces = [p for _, segments in fields for p, needed in segments if needed]
    for i, piece in enumerate(pieces):
        entry = {
            "effect_id": f"e-{i}",
            "kind": "inference",
            "step": "translate_generate",
            "step_index": i,
            "operation_id": f"op-{i}",
            "executor_role": "S14",
            "executor_identity": "isolated-s14",
        }
        ref = save(
            entry["operation_id"],
            _canonical({"model": pin["model_alias"], "source": "en", "target": "ru", "text": piece}),
        )
        entry["input_hash"] = _sha(segment_request(task, entry, pin, budget, version, ref, piece, i, count))
        task["effect_plan"].append(entry)

    def rehash():
        task["input_hash"] = _sha(
            {
                k: task[k]
                for k in (
                    "task_type",
                    "contract_version",
                    "policy_version",
                    "payload",
                    "recipe_id",
                    "workflow_id",
                    "effect_plan",
                )
            }
        )
        claim["grant"]["input_hash"] = task["input_hash"]

    rehash()
    assert _validator("CoreActiveClaim").is_valid(claim)
    return (
        claim,
        {
            "pin": pin,
            "budget": budget,
            "expected_format": version,
            "save_input": save,
            "save_raw": save,
            "read_ref": read_impl or (lambda ref: blobs[ref["sha256"]]),
            "worker": claim["grant"]["worker_id"],
        },
        rehash,
    )


class SyntheticServices:
    role = "S09"

    def __init__(self, claim):
        self.grant = claim["grant"]
        self.plans = {p["operation_id"]: p for p in claim["envelope"]["effect_plan"]}
        self.responses = {}
        self.calls = []
        self.confirm = True

    def post(self, action, request):
        self.calls.append(action)
        op = request["operation_id"]
        entry = self.plans[op]
        if action == "state.begin_effect":
            if op in self.responses:
                return {"state": "spent"}
            return {
                "state": "prepared",
                "permit": {
                    **{
                        k: entry[k]
                        for k in (
                            "effect_id",
                            "operation_id",
                            "input_hash",
                            "executor_identity",
                            "executor_role",
                        )
                    },
                    "grant_binding_id": self.grant["binding_id"],
                    "resource_fence": self.grant["resource_fence"],
                    "not_after": "2099-11-27T01:00:00Z",
                    "permit_token": "z" * 43,
                },
            }
        if action == "translation.status":
            return self.responses[op]
        if action == "state.inspect_effect":
            raw = self.responses[op]["raw"]
            return {
                "state": "found",
                "effect": {
                    **entry,
                    "job_id": self.grant["job_id"],
                    "resource": self.grant["resource"],
                    "grant_binding_id": self.grant["binding_id"],
                    "resource_fence": self.grant["resource_fence"],
                    "state": "recorded",
                    "outcome": {
                        "state": "succeeded" if self.confirm else "unknown",
                        "evidence": [{"sha256": raw["sha256"]}],
                    },
                },
            }
        assert action == "translation.infer" and op not in self.responses
        from max_postiz_agent.translation import MADLAD_ARTIFACT_SHA256, MADLAD_BACKEND_CONTRACT, MADLAD_MODEL

        raw = _canonical(
            {
                "model": MADLAD_MODEL,
                "text": "Тестовый перевод",
                "complete": True,
                "metrics": {
                    "request_id": "native-" + op,
                    "backend_contract": MADLAD_BACKEND_CONTRACT,
                    "artifact_sha256": MADLAD_ARTIFACT_SHA256,
                },
            }
        )
        digest = sha256(raw).hexdigest()
        now = "2026-11-27T01:00:00Z"
        result = {
            "role": "translation",
            "state": "succeeded",
            "operation_id": op,
            "input_hash": entry["input_hash"],
            "actual_pin": request["pin"],
            "journal": {
                "recorded_at": now,
                "journal_record_hash": "a" * 64,
                "native_request_id": "native-" + op,
            },
            "trace": {
                "operation_id": op,
                "input_hash": entry["input_hash"],
                "native_request_id": "native-" + op,
                "finish_reason": "stop",
                "completed_at": now,
                "raw_sha256": digest,
            },
            "raw": {
                "bytes_b64": base64.b64encode(raw).decode(),
                "sha256": digest,
                "bytes": len(raw),
                "mime": "application/json",
            },
        }
        self.responses[op] = result
        return result


def test_s09_full_plan_once_then_only_exact_status_and_no_unknown_promotion():
    claim, opts, _ = make_fixture()
    client = SyntheticServices(claim)
    first = translate_claim(claim, client=client, **opts)
    assert first["complete"]
    count = len(first["executions"])
    assert client.calls.count("translation.infer") == count
    client.calls.clear()
    assert translate_claim(claim, client=client, **opts) == first
    assert "translation.infer" not in client.calls and client.calls.count("translation.status") == count
    client.confirm = False
    with pytest.raises(ValueError, match="EFFECT_RESULT_UNCONFIRMED"):
        translate_claim(claim, client=client, **opts)


def test_changed_last_segment_rejected_before_any_runtime_call():
    claim, opts, rehash = make_fixture()
    claim["envelope"]["effect_plan"][-1]["input_hash"] = "0" * 64
    rehash()
    client = SyntheticServices(claim)
    with pytest.raises(ValueError, match="SEALED_INPUT_MISMATCH"):
        translate_claim(claim, client=client, **opts)
    assert not client.calls
