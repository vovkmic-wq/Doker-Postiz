"""C09 independent model review with C03 permits, exact committed native captures and LT."""

import json

from effect_executor import EffectExecutionError, begin_planned_effect
from recipe_language_review import check_language
from recipe_normalizer_worker import _canonical, _sha
from recipe_review_evidence import checked_read, replay_reviewer, review_prompt, technical_gates
from recipe_review_policy import require_review_policy
from recipe_source_rights import review_source_rights
from recipe_translator_worker import validate_claim, validated
from recipe_translation_output import build_translation


STEPS = (
    ("review_session_create", "S13", "session_create_permit"),
    ("review_message_submit", "S13", "message_submit_permit"),
    ("review_generate", "S15", "runtime_permit"),
)
CAPTURES = {
    "review_session_create": {"session_create"},
    "review_message_submit": {"session_submission", "session_response"},
    "review_generate": {"provider_input", "provider_output", "provider_policy"},
}


def gateway_input(task, template, assets, expected_format):
    p = task["payload"]
    context = p["context"]
    prompt = review_prompt(context, template, assets.read, operation_id=task["operation_id"])
    exact = _canonical(context)
    if max(len(prompt), len(exact)) > p["budget"]["max_input_bytes"]:
        raise ValueError("RECIPE_REVIEW_INPUT_BUDGET")
    op = task["operation_id"]
    pr, _ = assets.save(op, "review-prompt", prompt)
    src, _ = assets.save(op, "review-context", exact)
    base = {
        "operation_id": op,
        "job_id": task["job_id"],
        "trace_id": task["trace_id"],
        "pin": p["review_profile"],
        "exact_prompt": pr,
        "exact_input": src,
        "budget": p["budget"],
        "expected_format": expected_format,
        "session_binding_key": "session-" + _sha([op, src, pr])[:40],
        "role": "review",
        "rubric": p["rubric"],
        **{k: context[k] for k in ("english_revision", "russian_revision", "conversion_map")},
    }
    return {**base, "input_hash": _sha(base)}


def review_step_hash(request, step):
    """A distinct immutable hash for create, submit and provider generation."""
    return _sha(
        {
            "request_hash": request["input_hash"],
            "session_binding_key": request["session_binding_key"],
            "step": step["step"],
            "step_index": step["step_index"],
            "operation_id": step["operation_id"],
            "executor_role": step["executor_role"],
            "executor_identity": step["executor_identity"],
        }
    )


def model_steps(task, request):
    plan = task["effect_plan"]
    names = [e["step"] for e in plan]
    if sorted(names) != sorted([x[0] for x in STEPS] + ["language_check"]):
        raise ValueError("RECIPE_REVIEW_PLAN_INCOMPLETE")
    result = []
    for name, role, permit_key in STEPS:
        entry = next(e for e in plan if e["step"] == name)
        if (
            entry["kind"] != "inference"
            or entry["executor_role"] != role
            or entry["input_hash"] != review_step_hash(request, entry)
        ):
            raise ValueError("RECIPE_REVIEW_STEP_HASH_MISMATCH")
        result.append((entry, permit_key))
    return result


def capture_manifest(step, evidence, read):
    candidates = []
    for ref in evidence:
        raw = checked_read(read, ref)
        try:
            manifest = json.loads(raw)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(manifest, dict) or manifest.get("contract") != "recipe-review-capture-v1":
            continue
        if (
            manifest.get("step") != step["step"]
            or manifest.get("operation_id") != step["operation_id"]
            or manifest.get("input_hash") != step["input_hash"]
            or set(manifest["captures"]) != CAPTURES[step["step"]]
            or not all(v in evidence for v in manifest["captures"].values())
        ):
            raise ValueError("RECIPE_REVIEW_CAPTURE_MANIFEST_INVALID")
        candidates.append(manifest["captures"])
    if len(candidates) != 1:
        raise ValueError("RECIPE_REVIEW_CAPTURE_MANIFEST_MISSING")
    return candidates[0]


def native_review(claim, request, client, assets):
    task = claim["envelope"]
    steps = model_steps(task, request)
    permits = {}
    for entry, key in steps:
        try:
            permit, _ = begin_planned_effect(
                state_client=client, issuer_role="S10", claim=claim, effect_id=entry["effect_id"]
            )
        except EffectExecutionError as exc:
            if exc.code != "EFFECT_ALREADY_SPENT":
                raise
            break
        if (
            permit["grant_binding_id"] != claim["grant"]["binding_id"]
            or permit["resource_fence"] != claim["grant"]["resource_fence"]
        ):
            raise ValueError("RECIPE_REVIEW_GRANT_MISMATCH")
        permits[key] = permit
    if len(permits) == len(steps):
        body = {**request, **permits}
        validated("PrepGatewayRequest", body)
        observed = client.post("model.infer", body)
    else:
        observed = client.post("model.status", {k: request[k] for k in ("operation_id", "input_hash")})
    validated("PrepGatewayObservation", observed)
    if observed["state"] != "succeeded" or any(
        observed[k] != request[k] for k in ("operation_id", "input_hash", "role")
    ):
        raise ValueError("RECIPE_REVIEW_GATEWAY_RESULT_UNCONFIRMED")
    execution = observed["execution"]
    if (
        execution["model"] != request["pin"]
        or execution["prompt"] != request["exact_prompt"]
        or execution["exact_input"] != request["exact_input"]
        or execution["trace"]["operation_id"] != steps[-1][0]["operation_id"]
        or execution["trace"]["input_hash"] != steps[-1][0]["input_hash"]
        or observed["journal"].get("native_session_id") != execution["trace"].get("native_session_id")
    ):
        raise ValueError("RECIPE_REVIEW_GATEWAY_CONTEXT_MISMATCH")
    combined = {}
    session_created_at=None
    for entry, _ in steps:
        inspected = client.post("state.inspect_effect", {k: entry[k] for k in ("effect_id", "operation_id")})
        effect = inspected.get("effect", {})
        if (
            inspected.get("state") != "found"
            or effect.get("state") != "recorded"
            or any(
                effect.get(k) != entry[k]
                for k in ("effect_id", "step", "step_index", "operation_id", "input_hash", "kind")
            )
            or effect.get("grant_binding_id") != claim["grant"]["binding_id"]
            or effect.get("job_id") != task["job_id"]
            or effect.get("resource") != claim["grant"]["resource"]
            or effect.get("resource_fence") != claim["grant"]["resource_fence"]
            or effect.get("outcome", {}).get("state") != "succeeded"
        ):
            raise ValueError("RECIPE_REVIEW_EFFECT_UNCONFIRMED")
        if entry["step"]=="review_session_create":session_created_at=effect["recorded_at"]
        combined.update(capture_manifest(entry, effect["outcome"]["evidence"], assets.read))
    if combined.pop("provider_output") != execution["raw"]:
        raise ValueError("RECIPE_REVIEW_PROVIDER_CAPTURE_MISMATCH")
    return execution, combined, session_created_at


def decide(context, translated, normalized, language, decision, profile, candidate, current_terms, store):
    if (
        context["english"] != candidate["recipe"]
        or context["russian"] != translated["candidate"]
        or context["original"] != candidate["original"]
        or candidate["media"]
        or context["media_evidence"]
        or set(_sha(v) for v in context["rights_evidence"])
        != {_sha(candidate["text_rights"][k]) for k in ("proof", "terms")}
    ):
        raise ValueError("RECIPE_REVIEW_RIGHTS_SOURCE_MISMATCH")
    rights = review_source_rights(profile, candidate, current_terms, store)
    gates = technical_gates(
        normalized,
        context["russian"],
        language,
        decision,
        rights["items"]["text"]["decision"] == "evidence_checked",
    )
    return gates, "approved" if decision["verified"] and all(gates.values()) else "rejected"


def review_claim(
    claim,
    *,
    client,
    worker,
    assets,
    executor,
    expected_format,
    language_policy,
    language_url,
    normalized,
    profile,
    candidate,
    current_terms,
    store,
    transport=None,
):
    task = validate_claim(claim, "S10", worker)
    p = task["payload"]
    validated("PrepReviewInput", p)
    require_review_policy(p, expected_format, assets.read)
    ctx = p["context"]
    translated = build_translation(
        ctx["english"], normalized, ctx["conversion_map"], ctx["translation_execution"], assets.read
    )
    if (
        translated["candidate"] != ctx["russian"]
        or translated["field_mapping"] != ctx["field_mapping"]
        or translated["candidate_revision"] != ctx["russian_revision"]
    ):
        raise ValueError("RECIPE_REVIEW_TRANSLATION_REPLAY_MISMATCH")
    req = gateway_input(task, p["review_prompt"], assets, expected_format)
    model_steps(task, req)
    execution, captures, created = native_review(claim, req, client, assets)
    decision = replay_reviewer(ctx, p["review_prompt"], execution, captures, assets.read, operation_id=task["operation_id"], budget=p["budget"],session_created_at=created)
    language = check_language(
        claim,
        worker=worker,
        client=client,
        executor=executor,
        assets=assets,
        policy=language_policy,
        url=language_url,
        transport=transport,
    )
    gates, verdict = decide(
        ctx, translated, normalized, language, decision, profile, candidate, current_terms, store
    )
    op = task["operation_id"]
    report = {
        "contract": "recipe-review-result-v1",
        "template": p["review_prompt"],
        "captures": captures,
        "language_policy": language_policy,
        "model_decision": decision,
        "gates": gates,
        "source": ctx["english_revision"],
        "target": ctx["russian_revision"],
        "verdict": verdict,
    }
    report_ref, _ = assets.save(op, "review-report", _canonical(report))
    output = {
        "english_revision": ctx["english_revision"],
        "russian_revision": ctx["russian_revision"],
        "rubric": p["rubric"],
        "verdict": verdict,
        "review_execution": execution,
        "language": language,
        "hard_gates": [
            {"gate": name, "status": "pass" if passed else "fail", "evidence": report_ref, "findings": []}
            for name, passed in gates.items()
        ],
        "findings": decision["issues"],
        "report": report_ref,
    }
    validated("PrepReviewOutput", output)
    return output
