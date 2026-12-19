"""C03 scope validation for the two no-send transitions owned by S02."""

from datetime import timedelta
from recipe_planning import tagged
from state_store_service import StateStoreError, digest, utc_text


def advance_id(prefix, task):
    return tagged(prefix, {k: task[k] for k in ("job_id", "operation_id", "input_hash", "workflow_id")})


def child_ids(task, next_stage):
    suffix = tagged(
        "",
        {
            "source_job": task["job_id"],
            "source_operation": task["operation_id"],
            "source_hash": task["input_hash"],
        },
    )
    prefix = "model-" + next_stage + "-"
    return {
        "job_id": "job-" + prefix + suffix,
        "operation_id": "op-" + prefix + suffix,
        "trace_id": task["trace_id"],
        "workflow_id": task["workflow_id"],
        "recipe_id": task["recipe_id"],
        "policy_version": task["policy_version"],
        "contract_version": "1",
        "task_type": next_stage,
    }


def rights_refs(english, policy):
    """Find the exact rights statement authorised for this source and its licence snapshot."""
    source = english["source"]
    grant = policy.get("source_grants", {}).get(source["source_id"], {})
    hashes = set(grant.get("evidence_hashes", []))
    refs = source["rights_evidence"]
    proof = [r for r in refs if r["sha256"] in hashes]
    terms = [r for r in refs if r["sha256"] == grant.get("license_terms_sha256")]
    if (
        source["source_id"] not in policy["source_ids"]
        or grant.get("status") != "verified"
        or "full_translation" not in grant.get("allowed_uses", [])
        or len(proof) != 1
        or len(terms) != 1
        or proof[0] == terms[0]
        or len(refs) != 2
    ):
        raise StateStoreError("ADVANCE_TEXT_RIGHTS_UNCONFIRMED")
    return proof[0], terms[0]


def check_advance_scope(cur, write, task, policies):
    if task["task_type"] != "advance-workflow" or len(write["changes"]) != 1 or len(write["outbox"]) != 1:
        raise StateStoreError("ACCESS_DENIED", 403)
    parent = task["payload"]
    workflow = {"kind": "workflow", "id": task["workflow_id"]}
    change, event = write["changes"][0], write["outbox"][0]
    if (
        write["grant"]["resource"] != workflow
        or write["command_id"] != advance_id("cmd-recipe-advance-", task)
        or write["trace_id"] != task["trace_id"]
        or (change["kind"], change["id"]) != ("workflow", workflow["id"])
        or parent["workflow_id"] != workflow["id"]
    ):
        raise StateStoreError("ACCESS_DENIED", 403)
    if any(
        pin["pin"]["reference_id"] != write["command_id"] or pin["pin"]["scope"] != "preparation"
        for pin in write.get("asset_pin_receipts", [])
    ):
        raise StateStoreError("ASSET_PIN_REQUIRED")
    cur.execute(
        "SELECT h.revision,h.record,h.updated_at,r.command_id,c.principal_role FROM s03.resource_head h "
        "JOIN s03.resource_revision r USING(kind,resource_id,revision) JOIN s03.command_receipt c USING(command_id) "
        "WHERE h.kind='workflow' AND h.resource_id=%s FOR UPDATE OF h",
        (workflow["id"],),
    )
    head = cur.fetchone()
    if (
        not head
        or head["command_id"] != parent["predecessor_commit_id"]
        or head["revision"] != change["expected_revision"]
    ):
        raise StateStoreError("ADVANCE_PREDECESSOR_CHANGED")
    old = head["record"]
    previous = {"normalize": ("S08", "translate"), "translate": ("S09", "review")}.get(old["stage"])
    if (
        not previous
        or head["principal_role"] != previous[0]
        or old["state"] != "succeeded"
        or old["blockers"]
    ):
        raise StateStoreError("ADVANCE_PREDECESSOR_UNCONFIRMED")
    stage = previous[1]
    cur.execute(
        "SELECT record FROM s03.resource_head WHERE kind='policy' AND resource_id=%s FOR SHARE",
        (task["policy_version"],),
    )
    row = cur.fetchone()
    config = (policies or {}).get(old["policy_hash"])
    if (
        not row
        or not config
        or row["record"]["state"] != "enabled"
        or row["record"]["policy_hash"] != old["policy_hash"]
        or row["record"]["definition"]["sha256"] != digest(config)
        or old["policy_hash"] != digest(config)
        or config["scope"] != "synthetic-recipes-prepare"
        or config["stages"] != ["translate", "review"]
    ):
        raise StateStoreError("ADVANCE_POLICY_UNAVAILABLE")
    cur.execute(
        "SELECT envelope,ack_job_id,ack_input_hash FROM s03.outbox_event "
        "WHERE envelope->>'job_id'=%s AND kind='recipe' AND resource_id=%s AND acked_at IS NOT NULL",
        (parent["predecessor_job_id"], task["recipe_id"]),
    )
    predecessors = cur.fetchall()
    if len(predecessors) != 1:
        raise StateStoreError("ADVANCE_PREDECESSOR_UNCONFIRMED")
    prior = predecessors[0]["envelope"]
    if (
        prior["operation_id"] != parent["predecessor_operation_id"]
        or prior["input_hash"] != parent["predecessor_input_hash"]
        or prior["workflow_id"] != workflow["id"]
        or prior["task_type"] != old["stage"]
        or prior["policy_version"] != task["policy_version"]
        or predecessors[0]["ack_input_hash"].strip() != prior["input_hash"]
        or predecessors[0]["ack_job_id"] != prior["job_id"]
    ):
        raise StateStoreError("ADVANCE_PREDECESSOR_UNCONFIRMED")
    child = event["envelope"]
    child_id = child_ids(task, stage)
    evidence = change["record"]["evidence"]
    if len(evidence) != len(old["evidence"]) + 1 or evidence[:-1] != old["evidence"] or evidence[-1] in old["evidence"]:
        raise StateStoreError("ADVANCE_INPUT_MANIFEST_REQUIRED")
    expected_wf = {**old, "evidence":evidence, "stage": stage, "state": "ready", "snapshot_hash": child["input_hash"]}
    ident = {
        k: child[k]
        for k in (
            "contract_version",
            "task_type",
            "policy_version",
            "recipe_id",
            "workflow_id",
            "effect_plan",
            "payload",
        )
    }
    if (
        change["record"] != expected_wf
        or any(child.get(k) != v for k, v in child_id.items())
        or event["resource"] != {"kind": "recipe", "id": task["recipe_id"]}
        or event["event_id"] != tagged("event-", child["operation_id"])
        or event["idempotency_key"] != tagged("idem-", child["operation_id"])
        or event["priority"] != 5
        or event["available_at"] != utc_text(head["updated_at"])
        or digest(ident) != child["input_hash"]
    ):
        raise StateStoreError("ADVANCE_CHILD_MISMATCH")
    cur.execute(
        "SELECT record,revision,record_hash FROM s03.resource_head WHERE kind='recipe' AND resource_id=%s FOR SHARE",
        (task["recipe_id"],),
    )
    current = cur.fetchone()
    if not current:
        raise StateStoreError("REVISION_CONFLICT")
    recipe = current["record"]
    rev = {
        "recipe_id": task["recipe_id"],
        "revision": current["revision"],
        "sha256": current["record_hash"].strip(),
    }
    if recipe["source"]["source_id"] not in config["source_ids"] or recipe["media"]:
        raise StateStoreError("ADVANCE_SOURCE_NOT_ALLOWED")
    rights_refs(recipe, config)
    conf = config[stage]
    deadline = head["updated_at"] + timedelta(seconds=conf["timeout_seconds"])
    cur.execute("SELECT clock_timestamp() AS now")
    if not 0 < conf["timeout_seconds"] <= 3600 or cur.fetchone()["now"] >= deadline:
        raise StateStoreError("ADVANCE_DEADLINE_EXPIRED")
    budget = {**conf["budget"], "deadline_at": utc_text(deadline)}
    payload = child["payload"]
    if stage == "translate":
        if (
            payload["english"] != prior["payload"]["original"]
            or payload["english_revision"] != prior["payload"]["original_revision"]
            or payload["original"] != prior["payload"]["original_asset"]
            or payload["normalized_english"] != recipe
            or payload["normalized_revision"] != rev
            or payload["conversion_map"] not in old["evidence"]
            or payload["profile"] != conf["profile"]
            or payload["deadline_at"] != budget["deadline_at"]
        ):
            raise StateStoreError("ADVANCE_TRANSLATION_INPUT_MISMATCH")
        steps = [(e["step"], e["executor_role"], e["executor_identity"]) for e in child["effect_plan"]]
        if not 0 < len(steps) <= 64 or any(
            t != ("translate_generate", "S14", conf["executor"]) for t in steps
        ):
            raise StateStoreError("ADVANCE_EFFECT_PLAN_MISMATCH")
    else:
        from recipe_review_policy import RUBRIC, GATES

        ctx, before = payload["context"], prior["payload"]
        if (
            ctx["english"] != before["english"]
            or ctx["english_revision"] != before["english_revision"]
            or ctx["original"] != before["original"]
            or ctx["conversion_map"] != before["conversion_map"]
            or ctx["russian"] != recipe
            or ctx["russian_revision"] != rev
            or ctx["media_evidence"]
            or ctx["rights_evidence"] != before["english"]["source"]["rights_evidence"]
            or not ctx["rights_evidence"]
            or payload["rubric"] != RUBRIC
            or payload["hard_gates_profile"] != GATES
            or payload["review_profile"] != conf["pin"]
            or payload["review_prompt"] != conf["prompt"]
            or payload["language_tool_profile"] != conf["language"]
            or payload["budget"] != budget
        ):
            raise StateStoreError("ADVANCE_REVIEW_INPUT_MISMATCH")
        steps = [
            ("review_session_create", "S13"),
            ("review_message_submit", "S13"),
            ("review_generate", "S15"),
            ("language_check", "S10"),
        ]
        if [(e["step"], e["executor_role"]) for e in child["effect_plan"]] != steps or any(
            e["executor_identity"] != conf["actors"][e["executor_role"]] for e in child["effect_plan"]
        ):
            raise StateStoreError("ADVANCE_EFFECT_PLAN_MISMATCH")
    for i, e in enumerate(child["effect_plan"]):
        basis = {"operation": child["operation_id"], "index": i, "step": e["step"]}
        if (
            e["step_index"] != i
            or e["operation_id"] != tagged("op-", basis)
            or e["effect_id"] != tagged("effect-", basis)
            or e["kind"] != "inference"
        ):
            raise StateStoreError("ADVANCE_EFFECT_PLAN_MISMATCH")
