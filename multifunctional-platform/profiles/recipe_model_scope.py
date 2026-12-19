"""C03 commit authorization for recipe translation and independent review workers."""

from copy import deepcopy
from recipe_planning import tagged
from state_store_service import StateStoreError, utc_text


def model_command_id(task):
    return tagged("cmd-model-", {k: task[k] for k in ("job_id", "operation_id", "input_hash", "workflow_id")})


def model_continuation(task, result_hash, available_at):
    """Bind the independently inspectable C03 outbox event to this exact worker result."""
    from recipe_planning import continuation

    event = continuation(task, command=model_command_id(task), available_at=available_at)
    event["event_id"] = tagged("event-model-", {"command": model_command_id(task), "result": result_hash})
    return event


def assert_translation_shape(source, candidate):
    """Limit S09's state changes to text leaves, language and the next recipe revision."""
    expected = deepcopy(source)
    expected["language"] = "ru"
    expected["revision"] += 1
    try:
        expected["title"] = candidate["title"]
        expected["equipment"] = list(candidate["equipment"])
        if len(expected["equipment"]) != len(source["equipment"]):
            raise ValueError
        for field, keys in (("ingredients", ("name", "note")), ("steps", ("text",))):
            for row, new in zip(expected[field], candidate[field], strict=True):
                for key in keys:
                    if key in row:
                        row[key] = new[key]
    except (KeyError, TypeError, ValueError) as exc:
        raise StateStoreError("RECIPE_TRANSLATION_FIELDS_INVALID") from exc
    if expected != candidate:
        raise StateStoreError("RECIPE_TRANSLATION_FIELDS_INVALID")


def check_model_scope(cur, request, task, role):
    stage = {"S09": "translate", "S10": "review"}[role]
    change_rows = {(c["kind"], c["id"]): c for c in request["changes"]}
    workflow_key = ("workflow", task["workflow_id"])
    recipe_key = ("recipe", task["recipe_id"])
    expected_keys = {workflow_key, recipe_key} if role == "S09" else {workflow_key}
    if (
        set(change_rows) != expected_keys
        or task["task_type"] != stage
        or task["trace_id"] != request["trace_id"]
        or request["command_id"] != model_command_id(task)
        or request["grant"]["resource"] != {"kind": "recipe", "id": task["recipe_id"]}
    ):
        raise StateStoreError("ACCESS_DENIED", 403)
    # All writers acquire recipe before workflow. Row locks serialize edits with the validity check.
    rows = {}
    for key in (recipe_key, workflow_key):
        cur.execute(
            "SELECT revision,record_hash,record,updated_at FROM s03.resource_head "
            "WHERE kind=%s AND resource_id=%s FOR UPDATE",
            key,
        )
        rows[key] = cur.fetchone()
        if not rows[key]:
            raise StateStoreError("REVISION_CONFLICT")
    old_workflow, workflow = rows[workflow_key], change_rows[workflow_key]["record"]
    record_key, revision_key = (
        ("normalized_english", "normalized_revision") if role == "S09" else ("russian", "russian_revision")
    )
    payload = task["payload"] if role == "S09" else task["payload"]["context"]
    expected = payload[revision_key]
    current = rows[recipe_key]
    if (
        old_workflow["record"]["stage"] != stage
        or old_workflow["record"]["state"] not in {"ready", "running"}
        or workflow["stage"] != stage
        or workflow["policy_hash"] != old_workflow["record"]["policy_hash"]
        or current["record"] != payload[record_key]
        or current["record_hash"].strip() != expected["sha256"]
        or current["revision"] != expected["revision"]
        or expected["recipe_id"] != recipe_key[1]
    ):
        raise StateStoreError("REVISION_CONFLICT")
    if (
        workflow["state"] not in {"succeeded", "rejected"}
        or bool(workflow["blockers"]) != (workflow["state"] == "rejected")
        or len(workflow["evidence"]) != 1
        or workflow["evidence"][0]["sha256"] != workflow["snapshot_hash"]
        or any(
            p["pin"]["scope"] != "preparation" or p["pin"]["reference_id"] != request["command_id"]
            for p in request.get("asset_pin_receipts", [])
        )
    ):
        raise StateStoreError("MODEL_RESULT_EVIDENCE_REQUIRED")
    if role == "S09":
        if workflow["state"] != "succeeded":
            raise StateStoreError("INVALID_INPUT", 400)
        assert_translation_shape(current["record"], change_rows[recipe_key]["record"])
    time = old_workflow["updated_at"]
    expected_event = model_continuation(task, workflow["snapshot_hash"], utc_text(time))
    if request["outbox"] != [expected_event]:
        raise StateStoreError("ACCESS_DENIED", 403)
    plan = task["effect_plan"]
    steps = [entry["step"] for entry in plan]
    if role == "S09":
        required = (
            bool(steps)
            and set(steps) == {"translate_generate"}
            and sorted(e["step_index"] for e in plan) == list(range(len(plan)))
        )
    else:
        required = sorted(steps) == sorted(
            ("review_session_create", "review_message_submit", "review_generate", "language_check")
        )
    if not required or len({e["effect_id"] for e in plan}) != len(plan):
        raise StateStoreError("MODEL_EFFECT_PLAN_INCOMPLETE")
    cur.execute(
        "SELECT * FROM s03.effect_allowance WHERE job_id=%s ORDER BY effect_id FOR SHARE", (task["job_id"],)
    )
    allowances = {r["effect_id"]: r for r in cur.fetchall()}
    if set(allowances) != {e["effect_id"] for e in plan}:
        raise StateStoreError("MODEL_EFFECT_RESULTS_UNCONFIRMED")
    proof = request["grant"]
    for entry in plan:
        row = allowances[entry["effect_id"]]
        if (
            row["state"] != "recorded"
            or row["outcome"].get("state") != "succeeded"
            or not row["outcome"].get("evidence")
            or row["grant_binding_id"] != proof["binding_id"]
            or row["resource_fence"] != proof["resource_fence"]
            or row["task_snapshot"] != task
            or row["parent_input_hash"].strip() != task["input_hash"]
            or any(row[key] != val for key, val in entry.items())
        ):
            raise StateStoreError("MODEL_EFFECT_RESULTS_UNCONFIRMED")
