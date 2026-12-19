"""S02 model preparation from the exact completed S08/S09 checkpoint, without any delivery route."""

from datetime import datetime, timedelta, timezone
import json

from max_postiz_agent.translation import MADLAD_MODEL
from recipe_advance_scope import child_ids, rights_refs
from recipe_language_review import language_input, sealed_language
from recipe_normalizer_worker import _canonical, _identity, _sha
from recipe_planning import tagged
from recipe_review_policy import FORMAT, GATES, RUBRIC, require_review_policy
from recipe_reviewer_worker import STEPS, gateway_input, review_step_hash
from recipe_translator_worker import exact_revision, sealed_requests, segment_request, validated
from recipe_translation_output import translation_plan


def command_id(task):
    return _identity("cmd-recipe-advance-", task)


def result_id(task):
    return _identity("result-recipe-advance-", task)


def audit_id(task):
    return tagged("audit-recipe-advance-", command_id(task))


def event_for(child, available):
    return {
        "event_id": tagged("event-", child["operation_id"]),
        "idempotency_key": tagged("idem-", child["operation_id"]),
        "envelope": child,
        "priority": 5,
        "available_at": available,
        "resource": {"kind": "recipe", "id": child["recipe_id"]},
    }


def task_hash(task):
    return _sha(
        {
            k: task[k]
            for k in (
                "contract_version",
                "task_type",
                "policy_version",
                "recipe_id",
                "workflow_id",
                "payload",
                "effect_plan",
            )
            if k in task
        }
    )


def entry(child, index, step, role, actor):
    ident = {"operation": child["operation_id"], "index": index, "step": step}
    return {
        "effect_id": tagged("effect-", ident),
        "operation_id": tagged("op-", ident),
        "step_index": index,
        "kind": "inference",
        "step": step,
        "executor_role": role,
        "executor_identity": actor,
    }


def read_record(client, key, revision=None):
    body = {"resource": key}
    if revision is not None:
        body["revision"] = revision
    reply = client.post("state.read", body)
    if reply.get("state") != "found":
        raise ValueError("RECIPE_ADVANCE_RESOURCE_MISSING")
    row = reply["entry"]
    if (
        row["kind"] != key["kind"]
        or row["id"] != key["id"]
        or row["record_hash"] != _sha(row["record"])
        or (revision is not None and row["revision"] != revision)
    ):
        raise ValueError("RECIPE_ADVANCE_SNAPSHOT_MISMATCH")
    return row


def read_predecessor(client, task, workflow):
    p = task["payload"]
    reply = client.post("jobs.inspect", {"by": "job_id", "job_id": p["predecessor_job_id"]})
    job = reply.get("job", {})
    if (
        reply.get("state") != "found"
        or job.get("state") != "succeeded"
        or job.get("task_type") not in {"normalize", "translate"}
        or p["workflow_id"] != task["workflow_id"]
        or p["predecessor_operation_id"] != job["operation_id"]
        or p["predecessor_input_hash"] != job["input_hash"]
        or job["outcome"]["commit_ids"] != [p["predecessor_commit_id"]]
        or job["resource"] != {"kind": "recipe", "id": task["recipe_id"]}
        or job["task_type"] != workflow["stage"]
        or job["outcome"]["state"] != workflow["state"]
        or workflow["blockers"]
        or _sha(job["outcome"]["result"]) != workflow["snapshot_hash"]
    ):
        raise ValueError("RECIPE_ADVANCE_PREDECESSOR_UNCONFIRMED")
    return job["task_type"], job["outcome"]["result"]


def prepare_child(client, assets, task, wf):
    current = wf["record"]
    stage, result = read_predecessor(client, task, current)
    next_stage = {"normalize": "translate", "translate": "review"}[stage]
    child = child_ids(task, next_stage)
    policy_rec = read_record(client, {"kind": "policy", "id": task["policy_version"]})["record"]
    encoded = assets.read(policy_rec["definition"])
    policy = json.loads(encoded)
    if (
        policy_rec["state"] != "enabled"
        or policy_rec["policy_id"] != task["policy_version"]
        or policy_rec["policy_hash"] != current["policy_hash"]
        or current["policy_hash"] != _sha(policy)
        or encoded != _canonical(policy)
        or policy.get("scope") != "synthetic-recipes-prepare"
        or policy.get("stages") != ["translate", "review"]
    ):
        raise ValueError("RECIPE_ADVANCE_POLICY_NOT_ENABLED")
    key = {"kind": "recipe", "id": task["recipe_id"]}
    recipe = read_record(client, key)["record"]
    prior_revision = (
        result["recipe"]["revision"] - 1 if stage == "normalize" else result["english_revision"]["revision"]
    )
    english = read_record(client, key, prior_revision)["record"]
    origin = exact_revision(english) if stage == "normalize" else result["english_revision"]
    if (
        origin != exact_revision(english)
        or english["source"] != recipe["source"]
        or english["source"]["source_id"] not in policy["source_ids"]
    ):
        raise ValueError("RECIPE_ADVANCE_SOURCE_CHANGED")
    # The exact S07/C06 text grant and captured licence must permit this source before issuing S09 inference.
    from recipe_source_rights import evidence_statement

    proof_ref, terms_ref = rights_refs(english, policy)
    proof_bytes = assets.read(proof_ref)
    terms_bytes = assets.read(terms_ref)
    statement = json.loads(proof_bytes)
    rights = statement["rights"]
    url = english["source"]["url"]
    if (
        not terms_bytes
        or proof_bytes != evidence_statement(english["source"]["original"], url, "text", url, rights)
        or rights["terms"] != terms_ref
        or rights["subject"] != "text"
        or rights["decision"] != "verified"
        or not {"translate", "reproduce"}.issubset(rights["scope"])
        or rights["restrictions"]
        or rights["license_url"] != policy["source_grants"][english["source"]["source_id"]]["license_url"]
    ):
        raise ValueError("RECIPE_ADVANCE_TEXT_RIGHTS_UNCONFIRMED")
    conf = policy[next_stage]
    seconds = conf["timeout_seconds"]
    if type(seconds) is not int or seconds <= 0 or seconds > 3600:
        raise ValueError("RECIPE_ADVANCE_DEADLINE_INVALID")
    deadline = datetime.fromisoformat(wf["updated_at"].replace("Z", "+00:00")) + timedelta(seconds=seconds)
    if datetime.now(timezone.utc) >= deadline:
        raise ValueError("RECIPE_ADVANCE_DEADLINE_EXPIRED")
    budget = {
        **conf["budget"],
        "deadline_at": deadline.isoformat(timespec="microseconds").replace("+00:00", "Z"),
    }
    validated("PrepModelBudget", budget)
    effects = []
    if stage == "normalize":
        validated("PrepNormalizeOutput", result)
        if result["status"] != "normalized" or result["recipe"] != recipe:
            raise ValueError("RECIPE_ADVANCE_NORMALIZATION_MISMATCH")
        (conversion,) = [
            ref
            for ref in current["evidence"]
            if assets.read(ref) == _canonical(result["conversion_map"]) + b"\n"
        ]
        child["payload"] = {
            "english": english,
            "english_revision": origin,
            "original": english["source"]["original"],
            "normalized_english": recipe,
            "normalized_revision": exact_revision(recipe),
            "conversion_map": conversion,
            "source_language": "en",
            "target_language": "ru",
            "profile": conf["profile"],
            "deadline_at": budget["deadline_at"],
        }
        fields, count = translation_plan(recipe)
        if count > 64:
            raise ValueError("RECIPE_C04_EFFECT_BUDGET_EXCEEDED")
        pieces = [piece for _, segs in fields for piece, needed in segs if needed]

        def save(op, raw):
            return assets.save(op, "input", raw)[0]

        for i, piece in enumerate(pieces):
            e = entry(child, i, "translate_generate", "S14", conf["executor"])
            ref = save(
                e["operation_id"],
                _canonical({"model": MADLAD_MODEL, "text": piece, "source": "en", "target": "ru"}),
            )
            e["input_hash"] = _sha(
                segment_request(child, e, conf["pin"], budget, conf["format"], ref, piece, i, count)
            )
            effects.append(e)
        child["effect_plan"] = effects
        sealed_requests(child, conf["pin"], budget, conf["format"], save)
    else:
        validated("PrepTranslateOutput", result)
        if result["candidate"] != recipe or result["candidate_revision"] != exact_revision(recipe):
            raise ValueError("RECIPE_ADVANCE_TRANSLATION_MISMATCH")
        rights = english["source"]["rights_evidence"]
        if not rights or english["media"] or recipe["media"]:
            raise ValueError("RECIPE_ADVANCE_TEXT_RIGHTS_REQUIRED")
        for ref in rights:
            assets.read(ref)
        child["payload"] = {
            "context": {
                "english": english,
                "english_revision": origin,
                "russian": recipe,
                "russian_revision": exact_revision(recipe),
                "original": english["source"]["original"],
                "conversion_map": result["conversion_map"],
                "field_mapping": result["field_mapping"],
                "rights_evidence": rights,
                "media_evidence": [],
                "translation_execution": result["executions"],
            },
            "rubric": RUBRIC,
            "hard_gates_profile": GATES,
            "review_profile": conf["pin"],
            "review_prompt": conf["prompt"],
            "language_tool_profile": conf["language"],
            "budget": budget,
        }
        require_review_policy(child["payload"], FORMAT, assets.read)
        gateway = gateway_input(child, conf["prompt"], assets, FORMAT)
        for i, (step, role) in enumerate([(s, r) for s, r, _ in STEPS] + [("language_check", "S10")]):
            e = entry(child, i, step, role, conf["actors"][role])
            if step == "language_check":
                input_ref, _ = assets.save(e["operation_id"], "lt-input", _canonical(language_input(recipe)))
                e["input_hash"] = _sha(sealed_language(e, child, input_ref))
            else:
                e["input_hash"] = review_step_hash(gateway, e)
            effects.append(e)
        child["effect_plan"] = effects
    child["input_hash"] = task_hash(child)
    validated("TaskEnvelope", child)
    return event_for(child, wf["updated_at"])


def advance(claim, *, client, assets, worker):
    """Advance once, or reread the exact C03 outbox and complete the original C04 claim."""
    from recipe_normalizer_worker import RecipeNormalizerWorker
    from state_store_service import _command_hash

    validated("CoreActiveClaim", claim)
    task, grant, proof = claim["envelope"], claim["grant"], claim["proof"]
    key = {"kind": "workflow", "id": task["workflow_id"]}
    if (
        client.role != "S02"
        or task["task_type"] != "advance-workflow"
        or grant["resource"] != key
        or grant["worker_id"] != worker
        or grant["job_id"] != task["job_id"]
        or proof["job_id"] != task["job_id"]
        or grant["operation_id"] != task["operation_id"]
        or grant["input_hash"] != task["input_hash"]
        or proof["queue_epoch"] != grant["queue_epoch"]
        or task_hash(task) != task["input_hash"]
    ):
        raise ValueError("RECIPE_ADVANCE_CLAIM_MISMATCH")
    command = command_id(task)
    prior = client.post("state.inspect_command", {"command_id": command})
    if prior["state"] == "missing":
        wf = read_record(client, key)
        from recipe_sealed_inputs import CapturedInputs
        captured = CapturedInputs(assets)
        event = prepare_child(client, captured, task, wf)
        child = event["envelope"]
        manifest = captured.persist(child)
        changed = {
            **wf["record"],
            "evidence": [*wf["record"]["evidence"], manifest],
            "stage": child["task_type"],
            "state": "ready",
            "snapshot_hash": child["input_hash"],
        }
        write = {
            "command_id": command,
            "trace_id": task["trace_id"],
            "actor": {"kind": "service", "role": "S02", "identity": worker},
            "grant": {
                k: grant[k]
                for k in (
                    "resource",
                    "binding_id",
                    "job_id",
                    "queue_epoch",
                    "operation_id",
                    "input_hash",
                    "resource_fence",
                )
            },
            "changes": [{**key, "record": changed, "expected_revision": wf["revision"]}],
            "outbox": [event],
            "asset_pin_receipts": assets.pins([child["payload"], manifest, *captured.refs.values()], command),
        }
        write["command_hash"] = _command_hash(write)
        receipt = client.post("state.write", write)
        RecipeNormalizerWorker._check_commit_receipt(
            receipt, write, {("workflow", key["id"]): (wf["revision"] + 1, _sha(changed))}
        )
    elif prior["state"] == "applied":
        receipt = prior["receipt"]
        (ev_id,) = receipt["outbox_event_ids"]
        actual = client.post("state.inspect_outbox", {"event_id": ev_id})
        if actual["state"] != "found":
            raise ValueError("RECIPE_ADVANCE_CHILD_UNAVAILABLE")
        event = actual["entry"]["job"]
        child = event["envelope"]
        allowed = child_ids(task, child["task_type"])
        if (
            receipt["command_id"] != command
            or child["task_type"] not in {"translate", "review"}
            or event["event_id"] != tagged("event-", child["operation_id"])
            or any(child[k] != v for k, v in allowed.items())
            or task_hash(child) != child["input_hash"]
        ):
            raise ValueError("RECIPE_ADVANCE_CHILD_MISMATCH")
    else:
        raise ValueError("RECIPE_ADVANCE_PREVIOUS_COMMIT_UNKNOWN")
    if receipt["audit_id"] != audit_id(task):
        raise ValueError("RECIPE_ADVANCE_AUDIT_MISMATCH")
    result = {"status": "advanced", "next_event_ids": [event["event_id"]], "audit_id": receipt["audit_id"]}
    outcome = {
        "state": "succeeded",
        "result": result,
        "evidence": [],
        "commit_ids": [command],
        "effect_ids": [],
    }
    rid = result_id(task)
    read = client.post("jobs.inspect", {"by": "job_id", "job_id": task["job_id"]})
    job = read.get("job", {})
    if job.get("state") == "succeeded" and job.get("outcome") == outcome and job.get("result_id") == rid:
        return event
    if (
        read["state"] != "found"
        or job["state"] != "running"
        or job["revision"] != proof["expected_revision"]
        or job["lease"]["binding_id"] != grant["binding_id"]
        or job["lease"]["worker_id"] != worker
    ):
        raise ValueError("RECIPE_ADVANCE_COMPLETION_REQUIRES_RECONCILIATION")
    finish = client.post("jobs.complete", {"proof": proof, "result_id": rid, "outcome": outcome})
    if finish["state"] != "final" or finish["result_id"] != rid:
        raise ValueError("RECIPE_ADVANCE_COMPLETION_REQUIRES_RECONCILIATION")
    return event
