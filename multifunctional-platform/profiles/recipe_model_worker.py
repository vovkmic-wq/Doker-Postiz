"""Shared C05 persistence and C03/C04 commit for typed recipe model outputs."""

import json

from recipe_model_scope import model_command_id, model_continuation
from recipe_normalizer_worker import RecipeNormalizerWorker, _canonical, _identity, _sha
from recipe_translator_worker import validate_claim, validated
from state_store_service import _command_hash


class ModelAssets:
    """Use the existing C05 signed pin and chunk adapters for model captures."""

    def __init__(self, adapter, trace):
        self.adapter, self.trace = adapter, trace

    def save(self, operation, kind, content, *, reference=None):
        op = "model-" + _sha([operation, kind])[:40]
        return self.adapter._persist_asset(
            raw=content,
            operation_id=op,
            trace_id=self.trace,
            kind="quality_evidence",
            media_type="text/plain",
            rights_evidence=[],
            pin_reference_id=reference or op,
        )

    def read(self, ref):
        owner = RecipeNormalizerWorker(state_jobs_client=None, rules_adapter=self.adapter, worker_id="reader")
        head = self.adapter.store.head(self.adapter.principal, {"asset": ref})
        if not 0 < head["byte_length"] <= 8_000_000:
            raise ValueError("MODEL_ASSET_SIZE_INVALID")
        return owner._read_asset_bytes(ref, head)

    def pins(self, doc, reference):
        refs = {}

        def visit(node):
            if isinstance(node, dict):
                if set(node) == {"asset_id", "revision", "sha256"}:
                    refs[(node["asset_id"], node["revision"], node["sha256"])] = node
                else:
                    for value in node.values():
                        visit(value)
            elif isinstance(node, list):
                for value in node:
                    visit(value)

        visit(doc)
        return self.adapter.pin_result_evidence(list(refs.values()), reference)


def execute_claim(claim, *, client, assets, role, worker, invoke):
    task = validate_claim(claim, role, worker)
    if client.role != role:
        raise ValueError("MODEL_WORKER_IDENTITY_MISMATCH")
    command = model_command_id(task)
    result_id = _identity("result-model-", task)
    wf_key = {"kind": "workflow", "id": task["workflow_id"]}
    recipe_key = {"kind": "recipe", "id": task["recipe_id"]}

    def read(key):
        return RecipeNormalizerWorker._found_entry(client.post("state.read", {"resource": key}), key)

    workflow = read(wf_key)
    recipe = read(recipe_key)
    inspected = client.post("state.inspect_command", {"command_id": command})
    translate = role == "S09"
    if inspected["state"] == "applied":
        receipt = inspected["receipt"]
        committed = {
            (r["resource"]["kind"], r["resource"]["id"]): (r["revision"], r["record_hash"])
            for r in receipt["resources"]
        }
        if receipt["command_id"] != command or committed.get(("workflow", wf_key["id"])) != (
            workflow["revision"],
            _sha(workflow["record"]),
        ):
            raise ValueError("MODEL_WORKFLOW_SUPERSEDED")
        (ref,) = workflow["record"]["evidence"]
        raw = assets.read(ref)
        result = json.loads(raw)
        if (
            raw != _canonical(result)
            or ref["sha256"] != workflow["record"]["snapshot_hash"]
            or workflow["record"]["stage"] != task["task_type"]
            or (
                translate
                and (
                    committed.get(("recipe", recipe_key["id"]))
                    != (recipe["revision"], _sha(recipe["record"]))
                    or recipe["record"] != result["candidate"]
                )
            )
            or (not translate and recipe["record"] != task["payload"]["context"]["russian"])
        ):
            raise ValueError("MODEL_RESULT_SNAPSHOT_MISMATCH")
    else:
        if inspected["state"] != "missing":
            raise ValueError("MODEL_COMMIT_UNKNOWN")
        source = task["payload"]["normalized_english"] if translate else task["payload"]["context"]["russian"]
        if (
            workflow["record"]["state"] not in {"ready", "running"}
            or workflow["record"]["stage"] != task["task_type"]
            or recipe["record"] != source
            or recipe["record_hash"] != _sha(source)
            or recipe["revision"] != source["revision"]
        ):
            raise ValueError("MODEL_WORKFLOW_OR_RECIPE_NOT_CURRENT")
        result = invoke()
        validated("PrepTranslateOutput" if translate else "PrepReviewOutput", result)
        ref, pin = assets.save(command, "result", _canonical(result), reference=command)
        if ref["sha256"] != _sha(result):
            raise ValueError("MODEL_RESULT_SNAPSHOT_MISMATCH")
        accepted = translate or result["verdict"] == "approved"
        row = {
            "stage": task["task_type"],
            "state": "succeeded" if accepted else "rejected",
            "blockers": [] if accepted else ["REVIEW_" + result["verdict"].upper()],
            "snapshot_hash": ref["sha256"],
            "policy_hash": workflow["record"]["policy_hash"],
            "evidence": [ref],
        }
        changes = [{**wf_key, "expected_revision": workflow["revision"], "record": row}]
        if translate:
            changes.append(
                {**recipe_key, "expected_revision": recipe["revision"], "record": result["candidate"]}
            )
        event = model_continuation(task, ref["sha256"], workflow["updated_at"])
        write = {
            "command_id": command,
            "trace_id": task["trace_id"],
            "actor": {"kind": "service", "role": role, "identity": worker},
            "grant": {
                k: claim["grant"][k]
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
            "changes": changes,
            "outbox": [event],
            "asset_pin_receipts": [pin],
        }
        write["command_hash"] = _command_hash(write)
        receipt = client.post("state.write", write)
        expected = {(c["kind"], c["id"]): (c["expected_revision"] + 1, _sha(c["record"])) for c in changes}
        RecipeNormalizerWorker._check_commit_receipt(receipt, write, expected)
    validated("PrepTranslateOutput" if translate else "PrepReviewOutput", result)
    accepted = translate or result["verdict"] == "approved"
    outcome = {
        "state": "succeeded" if accepted else "rejected",
        "result": result,
        "evidence": [ref],
        "commit_ids": [command],
        "effect_ids": [e["effect_id"] for e in task["effect_plan"]],
    }
    if not accepted:
        outcome["error"] = {
            "code": "REVIEW_" + result["verdict"].upper(),
            "category": "validation",
            "message": "Review retained for editorial resolution.",
            "recovery": "fix_input",
        }
    job = client.post("jobs.inspect", {"by": "job_id", "job_id": task["job_id"]})
    if job["state"] != "found":
        raise ValueError("MODEL_COMPLETION_REQUIRES_RECONCILIATION")
    actual = job["job"]
    if (
        actual["state"] == outcome["state"]
        and actual.get("result_id") == result_id
        and actual.get("outcome") == outcome
    ):
        return {
            "commit": receipt,
            "result": result,
            "completion": {"state": "reconciled", "result_id": result_id},
        }
    if (
        actual["state"] != "running"
        or actual["revision"] != claim["proof"]["expected_revision"]
        or actual.get("lease", {}).get("binding_id") != claim["grant"]["binding_id"]
        or actual.get("input_hash") != task["input_hash"]
        or actual.get("resource") != claim["grant"]["resource"]
    ):
        raise ValueError("MODEL_COMPLETION_REQUIRES_RECONCILIATION")
    completed = client.post(
        "jobs.complete",
        {
            "proof": claim["proof"],
            "result_id": result_id,
            "outcome": outcome,
            "asset_pin_receipts": assets.pins(outcome, result_id),
        },
    )
    return {"commit": receipt, "result": result, "completion": completed}
