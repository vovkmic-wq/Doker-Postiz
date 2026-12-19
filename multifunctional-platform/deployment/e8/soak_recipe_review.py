"""Independently reread all four S10 effect receipts and reproduce the committed C09 output."""

import json
from recipe_language_review import language_result, policy_version
from recipe_normalizer_worker import _canonical, _sha
from recipe_review_evidence import checked_read, replay_reviewer
from recipe_review_policy import FORMAT, RUBRIC, require_review_policy
from recipe_reviewer_worker import CAPTURES, capture_manifest, decide
from recipe_translator_worker import validated


def verify_committed_review(
    state, read, store, workflow, translated, normalized, review, profile, candidate, terms
):
    rows = state.execute(
        "SELECT e.task_snapshot,e.step,e.operation_id,e.input_hash,e.outcome,e.resource_fence,e.grant_binding_id,"
        "e.executor_role,e.executor_identity,e.effect_id,e.step_index,e.kind,e.task_snapshot_hash,e.parent_input_hash,"
        "o.envelope,o.acked_at,e.state,e.recorded_at FROM s03.effect_allowance e "
        "JOIN s03.outbox_event o ON o.event_id=e.task_event_id "
        "WHERE e.task_type='review' AND e.resource_kind='recipe' AND e.resource_id=%s "
        "AND e.task_snapshot->>'workflow_id'=%s AND e.task_snapshot#>>'{payload,context,russian_revision,sha256}'=%s",
        (normalized["recipe_id"], workflow, review["russian_revision"]["sha256"]),
    ).fetchall()
    if len(rows) != 4 or len({(r[5], r[6]) for r in rows}) != 1:
        raise ValueError("SOAK_RECIPE_REVIEW_EFFECTS_NOT_UNIQUE")
    task = rows[0][0]
    validated("TaskEnvelope", task)
    p, ctx = task["payload"], task["payload"]["context"]
    require_review_policy(p, FORMAT, read, historical=True)
    plan = {e["effect_id"]: e for e in task["effect_plan"]}
    captures = {}
    lt_raw = None
    session_created_at=None
    for (
        saved,
        step,
        op,
        ihash,
        outcome,
        _,
        _,
        role,
        actor,
        effect,
        index,
        kind,
        snapshot,
        parent,
        original,
        ack,
        status,
        recorded_at,
    ) in rows:
        entry = {
            "effect_id": effect,
            "step": step,
            "operation_id": op,
            "input_hash": ihash,
            "executor_role": role,
            "executor_identity": actor,
            "kind": kind,
            "step_index": index,
        }
        if (
            original != task
            or saved != task
            or snapshot != _sha(task)
            or parent != task["input_hash"]
            or not ack
            or status != "recorded"
            or outcome.get("state") != "succeeded"
            or plan.pop(effect, None) != entry
        ):
            raise ValueError("SOAK_RECIPE_REVIEW_EFFECT_INCOMPLETE")
        if step=="review_session_create":session_created_at=recorded_at.isoformat()
        if step == "review_generate" and (
            review["review_execution"]["trace"]["operation_id"] != op
            or review["review_execution"]["trace"]["input_hash"] != ihash
        ):
            raise ValueError("SOAK_RECIPE_REVIEW_NATIVE_TRACE_MISMATCH")
        if step in CAPTURES:
            captures.update(capture_manifest(entry, outcome["evidence"], read))
        elif step == "language_check" and len(outcome["evidence"]) == 1:
            lt_raw = outcome["evidence"][0]
    if (
        plan
        or captures.pop("provider_output", None) != review["review_execution"]["raw"]
        or lt_raw != review["language"]["raw"]
        or ctx["russian"] != translated["candidate"]
        or ctx["english"] != candidate["recipe"]
        or ctx["translation_execution"] != translated["executions"]
        or ctx["field_mapping"] != translated["field_mapping"]
        or ctx["conversion_map"] != translated["conversion_map"]
        or p["review_profile"] != review["review_execution"]["model"]
        or review["rubric"] != p["rubric"]
    ):
        raise ValueError("SOAK_RECIPE_REVIEW_BINDING_MISMATCH")
    raw_report = checked_read(read, review["report"])
    report = json.loads(raw_report)
    policy = report["language_policy"]
    if (
        raw_report != _canonical(report)
        or policy_version(policy) != p["language_tool_profile"]
        or captures != report["captures"]
        or report["template"] != p["review_prompt"]
    ):
        raise ValueError("SOAK_RECIPE_REVIEW_REPORT_MISMATCH")
    execution = review["review_execution"]
    decision = replay_reviewer(ctx, p["review_prompt"], execution, captures, read, operation_id=task["operation_id"] if p["rubric"] == RUBRIC else None, budget=p["budget"],session_created_at=session_created_at)
    language = language_result(ctx["russian"], policy, review["language"]["input"], lt_raw, read)
    gates, verdict = decide(ctx, translated, normalized, language, decision, profile, candidate, terms, store)
    expected_report = {
        "contract": "recipe-review-result-v1",
        "template": p["review_prompt"],
        "captures": captures,
        "language_policy": policy,
        "model_decision": decision,
        "gates": gates,
        "source": ctx["english_revision"],
        "target": ctx["russian_revision"],
        "verdict": verdict,
    }
    actual_gates = {g["gate"]: (g["status"], g["evidence"], g["findings"]) for g in review["hard_gates"]}
    expected_gates = {k: ("pass" if ok else "fail", review["report"], []) for k, ok in gates.items()}
    if (
        report != expected_report
        or language != review["language"]
        or verdict != review["verdict"]
        or decision["issues"] != review["findings"]
        or len(review["hard_gates"]) != len(gates)
        or actual_gates != expected_gates
    ):
        raise ValueError("SOAK_RECIPE_REVIEW_REPLAY_MISMATCH")
