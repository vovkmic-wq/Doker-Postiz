"""S09 translation worker. Consume only sealed C04/C03 operations via S14."""

import base64
from datetime import datetime, timezone
from hashlib import sha256

from effect_executor import EffectExecutionError, begin_planned_effect
from max_postiz_agent.translation import MADLAD_ARTIFACT_SHA256, MADLAD_BACKEND_CONTRACT, MADLAD_MODEL
from recipe_normalizer_worker import _canonical, _sha
from recipe_task_contract import _validator
from recipe_translation_output import build_translation, translation_plan


def validated(name, value):
    if not _validator(name).is_valid(value):
        raise ValueError("RECIPE_INVALID_" + name.upper())


def exact_revision(value):
    return {"recipe_id": value["recipe_id"], "revision": value["revision"], "sha256": _sha(value)}


def validate_claim(claim, role, worker):
    validated("CoreActiveClaim", claim)
    stage = {"S09": "translate", "S10": "review"}[role]
    task, grant, proof = claim["envelope"], claim["grant"], claim["proof"]
    identity = {
        k: task[k]
        for k in (
            "contract_version",
            "task_type",
            "policy_version",
            "payload",
            "recipe_id",
            "workflow_id",
            "effect_plan",
        )
    }
    if (
        claim["state"] != "active"
        or task["task_type"] != stage
        or worker != grant["worker_id"]
        or grant["resource"] != {"kind": "recipe", "id": task["recipe_id"]}
        or grant["input_hash"] != _sha(identity)
        or grant["input_hash"] != task["input_hash"]
        or grant["job_id"] != task["job_id"]
        or grant["operation_id"] != task["operation_id"]
        or proof["job_id"] != task["job_id"]
        or proof["queue_epoch"] != grant["queue_epoch"]
    ):
        raise ValueError("RECIPE_MODEL_CLAIM_MISMATCH")
    return task


def segment_request(task, entry, pin, budget, expected_format, exact, piece, i, count):
    """Build the same immutable per-operation input during planning and execution."""
    return {
        "operation_id": entry["operation_id"],
        "job_id": task["job_id"],
        "trace_id": task["trace_id"],
        "pin": pin,
        "exact_prompt": task["payload"]["profile"]["prompt_asset"],
        "exact_input": exact,
        "budget": budget,
        "expected_format": expected_format,
        "role": "translation",
        "segment_id": entry["operation_id"],
        "segment_index": i,
        "segment_count": count,
        "text": piece,
        "source_language": "en",
        "target_language": "ru",
    }


def sealed_requests(task, pin, budget, expected_format, save_input):
    """Check the entire C08 segment and input budget before obtaining the first permit."""
    payload = task["payload"]
    validated("PrepTranslateInput", payload)
    validated("PrepModelPin", pin)
    validated("PrepModelBudget", budget)
    validated("PrepVersion", expected_format)
    profile = payload["profile"]
    if (
        pin["role"] != "translation"
        or pin["model_alias"] != profile["model_alias"]
        or pin["model_alias"] != MADLAD_MODEL
        or pin["backend_contract"] != MADLAD_BACKEND_CONTRACT
        or pin["route_profile"] != profile["route_profile"]
        or any(
            pin[key] != MADLAD_ARTIFACT_SHA256[native]
            for key, native in (
                ("worker_sha256", "worker"),
                ("weights_sha256", "model"),
                ("tokenizer_sha256", "tokenizer"),
                ("config_sha256", "config"),
            )
        )
        or profile["prompt_asset"]["sha256"] != profile["prompt"]["sha256"]
        or payload["original"] != payload["english"]["source"]["original"]
        or payload["english_revision"] != exact_revision(payload["english"])
        or payload["normalized_revision"] != exact_revision(payload["normalized_english"])
        or payload["english"]["language"] != "en"
        or payload["english"]["source"] != payload["normalized_english"]["source"]
        or payload["english"]["revision"] >= payload["normalized_english"]["revision"]
        or any(payload[k]["recipe_id"] != task["recipe_id"] for k in ("english", "normalized_english"))
        or budget["deadline_at"] != payload["deadline_at"]
    ):
        raise ValueError("RECIPE_MODEL_PROFILE_OR_INPUT_MISMATCH")
    fields, count = translation_plan(payload["normalized_english"])
    # CoreJobOutcome can retain at most 64 effect IDs in one fenced C04 completion.
    if count > 64:
        raise ValueError("RECIPE_C04_EFFECT_BUDGET_EXCEEDED")
    parts = [text for _, pieces in fields for text, translate in pieces if translate]
    plan = sorted(task["effect_plan"], key=lambda item: item["step_index"])
    if (
        len(plan) != count
        or len({x["effect_id"] for x in plan}) != count
        or len({x["operation_id"] for x in plan}) != count
        or any(
            row["executor_role"] != "S14"
            or row["step"] != "translate_generate"
            or row["kind"] != "inference"
            or row["step_index"] != i
            for i, row in enumerate(plan)
        )
    ):
        raise ValueError("RECIPE_MODEL_EFFECT_PLAN_MISMATCH")
    requests = []
    for i, (piece, entry) in enumerate(zip(parts, plan, strict=True)):
        raw = _canonical({"model": MADLAD_MODEL, "text": piece, "source": "en", "target": "ru"})
        if len(raw) > budget["max_input_bytes"]:
            raise ValueError("RECIPE_MODEL_INPUT_BUDGET_EXCEEDED")
        exact = save_input(entry["operation_id"], raw)
        if exact["sha256"] != sha256(raw).hexdigest():
            raise ValueError("RECIPE_MODEL_INPUT_ASSET_MISMATCH")
        req = segment_request(task, entry, pin, budget, expected_format, exact, piece, i, count)
        if _sha(req) != entry["input_hash"]:
            raise ValueError("RECIPE_MODEL_SEALED_INPUT_MISMATCH")
        requests.append((entry, {**req, "input_hash": entry["input_hash"]}))
    return requests


def translate_claim(claim, *, worker, client, pin, budget, expected_format, save_input, save_raw, read_ref):
    """Run at most one S14 call per admitted C03 effect and retain captured bytes in C05."""
    task = validate_claim(claim, "S09", worker)
    payload = task["payload"]
    if client.role != "S09":
        raise ValueError("RECIPE_TRANSLATOR_PRINCIPAL_MISMATCH")
    for ref in (payload["profile"]["prompt_asset"], payload["original"], payload["conversion_map"]):
        if sha256(read_ref(ref)).hexdigest() != ref["sha256"]:
            raise ValueError("RECIPE_TRANSLATION_SOURCE_ASSET_MISMATCH")
    requests = sealed_requests(task, pin, budget, expected_format, save_input)
    evidence = []
    for entry, req in requests:
        if datetime.now(timezone.utc) >= datetime.fromisoformat(budget["deadline_at"].replace("Z", "+00:00")):
            raise ValueError("RECIPE_TRANSLATION_DEADLINE_REACHED")
        try:
            permit, _ = begin_planned_effect(
                state_client=client, issuer_role="S09", claim=claim, effect_id=entry["effect_id"]
            )
        except EffectExecutionError as exc:
            if exc.code != "EFFECT_ALREADY_SPENT":
                raise
            observation = client.post(
                "translation.status", {key: req[key] for key in ("operation_id", "input_hash")}
            )
        else:
            if (
                permit["grant_binding_id"] != claim["grant"]["binding_id"]
                or permit["resource_fence"] != claim["grant"]["resource_fence"]
            ):
                raise ValueError("RECIPE_TRANSLATION_GRANT_MISMATCH")
            runtime_input = {**req, "execution_permit": permit}
            validated("PrepTranslationRuntimeRequest", runtime_input)
            observation = client.post("translation.infer", runtime_input)
        validated("PrepNativeObservation", observation)
        if any(req[k] != observation[k] for k in ("operation_id", "input_hash", "role")):
            raise ValueError("RECIPE_TRANSLATION_OBSERVATION_MISMATCH")
        capture = observation.get("raw")
        raw_ref = None
        if capture:
            raw = base64.b64decode(capture["bytes_b64"], validate=True)
            if (
                len(raw) != capture["bytes"]
                or len(raw) > budget["max_raw_bytes"]
                or sha256(raw).hexdigest() != capture["sha256"]
            ):
                raise ValueError("RECIPE_MODEL_RAW_MISMATCH")
            raw_ref = save_raw(entry["operation_id"], raw)
            if raw_ref["sha256"] != capture["sha256"]:
                raise ValueError("RECIPE_MODEL_RAW_ASSET_MISMATCH")
        if observation["state"] != "succeeded":
            raise ValueError("RECIPE_TRANSLATION_" + observation["state"].upper())
        trace = observation["trace"]
        if (
            observation["actual_pin"] != pin
            or trace["raw_sha256"] != raw_ref["sha256"]
            or trace["finish_reason"] != "stop"
            or trace["operation_id"] != req["operation_id"]
            or trace["input_hash"] != req["input_hash"]
            or observation["journal"].get("native_request_id") != trace["native_request_id"]
        ):
            raise ValueError("RECIPE_TRANSLATION_TRACE_MISMATCH")
        inspected = client.post(
            "state.inspect_effect", {key: entry[key] for key in ("effect_id", "operation_id")}
        )
        effect = inspected.get("effect", {})
        if (
            inspected.get("state") != "found"
            or effect.get("state") != "recorded"
            or any(
                effect.get(k) != v
                for k, v in entry.items()
                if k not in {"executor_role", "executor_identity"}
            )
            or effect.get("resource") != claim["grant"]["resource"]
            or effect.get("job_id") != task["job_id"]
            or effect.get("grant_binding_id") != claim["grant"]["binding_id"]
            or effect.get("resource_fence") != claim["grant"]["resource_fence"]
            or effect.get("outcome", {}).get("state") != "succeeded"
            or not any(ref.get("sha256") == raw_ref["sha256"] for ref in effect["outcome"]["evidence"])
        ):
            raise ValueError("RECIPE_MODEL_EFFECT_RESULT_UNCONFIRMED")
        evidence.append(
            {
                "model": pin,
                "trace": trace,
                "prompt": req["exact_prompt"],
                "exact_input": req["exact_input"],
                "raw": raw_ref,
            }
        )
    return build_translation(
        payload["english"], payload["normalized_english"], payload["conversion_map"], evidence, read_ref
    )
