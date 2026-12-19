"""S08 C04 claim executor with fenced C03 commit and durable continuation."""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from recept_http import ReceptOutcomeUnknown
from recipe_task_contract import validate_c07_active_claim, validate_c07_result


class RecipeWorkerError(RuntimeError):
    """Stable non-secret S08 worker failure."""


def _canonical(value: Any) -> bytes:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError):
        raise RecipeWorkerError("WORKER_CANONICAL_INPUT_INVALID") from None


def _sha(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _identity(prefix: str, envelope: dict[str, Any]) -> str:
    basis = _canonical(
        {
            "job_id": envelope["job_id"],
            "operation_id": envelope["operation_id"],
            "input_hash": envelope["input_hash"],
            "workflow_id": envelope["workflow_id"],
        }
    )
    return prefix + hashlib.sha256(basis).hexdigest()[:40]


class RecipeNormalizerWorker:
    """Run one already-active S08 claim; never claims or sends external posts."""

    def __init__(self, *, state_jobs_client, rules_adapter, worker_id: str):
        if not isinstance(worker_id, str) or not worker_id:
            raise RecipeWorkerError("WORKER_ID_INVALID")
        self.client = state_jobs_client
        self.rules_adapter = rules_adapter
        self.worker_id = worker_id

    def execute_active_claim(self, claim: dict[str, Any]) -> dict[str, Any]:
        claim = validate_c07_active_claim(claim)
        envelope = claim["envelope"]
        grant = claim["grant"]
        if grant["worker_id"] != self.worker_id:
            raise RecipeWorkerError("CLAIM_WORKER_ID_MISMATCH")

        command_id = _identity("cmd-s08-", envelope)
        recipe_key = {"kind": "recipe", "id": envelope["recipe_id"]}
        workflow_key = {"kind": "workflow", "id": envelope["workflow_id"]}
        command_inspection = self.client.post("state.inspect_command", {"command_id": command_id})
        if command_inspection.get("state") not in {"applied", "missing"}:
            raise RecipeWorkerError("C03_COMMAND_STATE_INVALID")
        workflow_reply = self.client.post("state.read", {"resource": workflow_key})
        workflow_entry = self._found_entry(workflow_reply, workflow_key)
        if workflow_entry["record"]["stage"] != "normalize":
            raise RecipeWorkerError("WORKFLOW_STAGE_MISMATCH")

        if command_inspection["state"] == "applied":
            return self._recover_and_complete(
                claim, command_id, recipe_key, workflow_key, workflow_entry
            )
        # A durable terminal workflow with this command ID means C03 committed
        # before a crash. Recover the exact result asset and finish the same C04
        # claim; never recompute under the newer worker code or issue another write.
        if workflow_entry["record"]["state"] in {"succeeded", "rejected"}:
            return self._recover_and_complete(
                claim, command_id, recipe_key, workflow_key, workflow_entry
            )
        if workflow_entry["record"]["state"] not in {"ready", "running"}:
            raise RecipeWorkerError("WORKFLOW_NOT_CLAIMABLE")

        recipe_entry = self._read_current_recipe(recipe_key, envelope["payload"])
        persisted = self.rules_adapter.normalize_and_persist(envelope["payload"])
        result = validate_c07_result(persisted.get("result"))
        evidence = self._evidence(result, persisted)
        write_request, expected_resources = self._build_write(
            claim=claim,
            recipe_entry=recipe_entry,
            workflow_entry=workflow_entry,
            persisted=persisted,
            evidence=evidence,
            command_id=command_id,
        )
        receipt = self.client.post("state.write", write_request)
        self._check_commit_receipt(receipt, write_request, expected_resources)
        return self._complete(claim, command_id, result, evidence, receipt)

    def _read_current_recipe(
        self, resource: dict[str, str], payload: dict[str, Any]
    ) -> dict[str, Any]:
        reply = self.client.post("state.read", {"resource": resource})
        entry = self._found_entry(reply, resource)
        expected = payload["original_revision"]
        if (
            entry["revision"] != expected["revision"]
            or entry["record_hash"] != expected["sha256"]
            or entry["record"] != payload["original"]
            or payload["original"]["source"]["original"] != payload["original_asset"]
        ):
            raise RecipeWorkerError("RECIPE_SNAPSHOT_CHANGED")
        return entry

    @staticmethod
    def _found_entry(reply: dict[str, Any], resource: dict[str, str]) -> dict[str, Any]:
        if not isinstance(reply, dict) or reply.get("state") != "found":
            raise RecipeWorkerError("STATE_RESOURCE_MISSING")
        entry = reply.get("entry")
        if (
            not isinstance(entry, dict)
            or entry.get("kind") != resource["kind"]
            or entry.get("id") != resource["id"]
        ):
            raise RecipeWorkerError("STATE_RESOURCE_MISMATCH")
        return entry

    def _evidence(self, result: dict[str, Any], persisted: dict[str, Any]) -> list[dict[str, Any]]:
        refs = [result["conversion_evidence"], persisted.get("result_asset")]
        if result["status"] == "normalized":
            refs.append(persisted.get("asset"))
        if any(not isinstance(ref, dict) for ref in refs):
            raise RecipeWorkerError("C05_RESULT_EVIDENCE_MISSING")
        unique: dict[tuple[str, int, str], dict[str, Any]] = {}
        for ref in refs:
            key = (ref["asset_id"], ref["revision"], ref["sha256"])
            unique[key] = ref
        return list(unique.values())

    def _build_write(
        self,
        *,
        claim: dict[str, Any],
        recipe_entry: dict[str, Any],
        workflow_entry: dict[str, Any],
        persisted: dict[str, Any],
        evidence: list[dict[str, Any]],
        command_id: str,
    ) -> tuple[dict[str, Any], dict[tuple[str, str], tuple[int, str]]]:
        envelope = claim["envelope"]
        workflow = workflow_entry["record"]
        result = persisted["result"]
        result_hash = _sha(result)
        normalized = result["status"] == "normalized"
        workflow_record = {
            "stage": "normalize",
            "state": "succeeded" if normalized else "rejected",
            "snapshot_hash": result_hash,
            "policy_hash": workflow["policy_hash"],
            "evidence": evidence,
            "blockers": [] if normalized else sorted({issue["code"] for issue in result["issues"]}),
        }
        changes = []
        expected_resources: dict[tuple[str, str], tuple[int, str]] = {}
        if normalized:
            recipe = result["recipe"]
            recipe_hash = _sha(recipe)
            changes.append(
                {
                    "kind": "recipe",
                    "id": recipe["recipe_id"],
                    "expected_revision": recipe_entry["revision"],
                    "record": recipe,
                }
            )
            expected_resources[("recipe", recipe["recipe_id"])] = (
                recipe["revision"],
                recipe_hash,
            )
        changes.append(
            {
                "kind": "workflow",
                "id": envelope["workflow_id"],
                "expected_revision": workflow_entry["revision"],
                "record": workflow_record,
            }
        )
        expected_resources[("workflow", envelope["workflow_id"])] = (
            workflow_entry["revision"] + 1,
            _sha(workflow_record),
        )
        outbox = []
        event_id = None
        if normalized:
            advance_payload = {
                "workflow_id": envelope["workflow_id"],
                "predecessor_job_id": envelope["job_id"],
                "predecessor_operation_id": envelope["operation_id"],
                "predecessor_input_hash": envelope["input_hash"],
                "predecessor_commit_id": command_id,
            }
            advance_hash = _sha(
                {
                    "contract_version": "1",
                    "task_type": "advance-workflow",
                    "policy_version": envelope["policy_version"],
                    "payload": advance_payload,
                    "recipe_id": envelope["recipe_id"],
                    "workflow_id": envelope["workflow_id"],
                }
            )
            advance_id = hashlib.sha256(
                _canonical({"command_id": command_id, "task_type": "advance-workflow"})
            ).hexdigest()[:40]
            event_id = "event-s08-" + advance_id
            advance_envelope = {
                "contract_version": "1",
                "job_id": "job-s08-" + advance_id,
                "operation_id": "op-s08-" + advance_id,
                "trace_id": envelope["trace_id"],
                "input_hash": advance_hash,
                "policy_version": envelope["policy_version"],
                "task_type": "advance-workflow",
                "recipe_id": envelope["recipe_id"],
                "workflow_id": envelope["workflow_id"],
                "payload": advance_payload,
            }
            outbox = [
                {
                    "event_id": event_id,
                    "idempotency_key": "s08-advance-" + advance_id,
                    "resource": {"kind": "workflow", "id": envelope["workflow_id"]},
                    "envelope": advance_envelope,
                    "available_at": workflow_entry["updated_at"],
                    "priority": 5,
                }
            ]

        grant = claim["grant"]
        request = {
            "command_id": command_id,
            "command_hash": "0" * 64,
            "trace_id": envelope["trace_id"],
            "actor": {"kind": "service", "role": "S08", "identity": self.worker_id},
            "changes": changes,
            "outbox": outbox,
            "grant": {
                "resource": grant["resource"],
                "binding_id": grant["binding_id"],
                "job_id": grant["job_id"],
                "queue_epoch": grant["queue_epoch"],
                "operation_id": grant["operation_id"],
                "input_hash": grant["input_hash"],
                "resource_fence": grant["resource_fence"],
            },
            "asset_pin_receipts": persisted["asset_pin_receipts"],
        }
        hash_input = json.loads(_canonical(request))
        hash_input.pop("command_hash")
        for pin in hash_input["asset_pin_receipts"]:
            pin.pop("signature", None)
        request["command_hash"] = _sha(hash_input)
        if bool(event_id) != normalized:
            raise RecipeWorkerError("OUTBOX_CONTINUATION_INVALID")
        return request, expected_resources

    @staticmethod
    def _check_commit_receipt(
        receipt: dict[str, Any],
        request: dict[str, Any],
        expected_resources: dict[tuple[str, str], tuple[int, str]],
    ) -> None:
        if (
            receipt.get("command_id") != request["command_id"]
            or receipt.get("command_hash") != request["command_hash"]
        ):
            raise ReceptOutcomeUnknown("state.write")
        actual = {
            (row["resource"]["kind"], row["resource"]["id"]): (
                row["revision"],
                row["record_hash"],
            )
            for row in receipt.get("resources", [])
        }
        if actual != expected_resources:
            raise ReceptOutcomeUnknown("state.write")
        expected_events = [item["event_id"] for item in request["outbox"]]
        if receipt.get("outbox_event_ids") != expected_events:
            raise ReceptOutcomeUnknown("state.write")

    def _complete(
        self,
        claim: dict[str, Any],
        command_id: str,
        result: dict[str, Any],
        evidence: list[dict[str, Any]],
        receipt: dict[str, Any],
    ) -> dict[str, Any]:
        proof = claim["proof"]
        result_id = _identity("result-s08-", claim["envelope"])
        outcome = {
            "state": "succeeded" if result["status"] == "normalized" else "rejected",
            "result": result,
            "evidence": evidence,
            "commit_ids": [command_id],
            "effect_ids": [],
            **(
                {}
                if result["status"] == "normalized"
                else {
                    "error": {
                        "code": "EDITOR_REQUIRED",
                        "category": "validation",
                        "message": "Recipe normalization requires editorial resolution.",
                        "recovery": "fix_input",
                    }
                }
            ),
        }
        inspected = self.client.post(
            "jobs.inspect", {"by": "job_id", "job_id": claim["envelope"]["job_id"]}
        )
        job = inspected.get("job") if inspected.get("state") == "found" else None
        if not isinstance(job, dict):
            raise RecipeWorkerError("C04_COMPLETION_STATE_UNAVAILABLE")
        if job.get("state") == outcome["state"]:
            if job.get("result_id") != result_id or job.get("outcome") != outcome:
                raise RecipeWorkerError("C04_TERMINAL_RESULT_MISMATCH")
            finish = {"state": "reconciled", "job": job, "result_id": result_id}
            return {"commit": receipt, "completion": finish, "result": result}
        grant = claim["grant"]
        lease = job.get("lease")
        if (
            job.get("state") != "running"
            or job.get("job_id") != claim["envelope"]["job_id"]
            or job.get("operation_id") != claim["envelope"]["operation_id"]
            or job.get("input_hash") != claim["envelope"]["input_hash"]
            or job.get("revision") != proof["expected_revision"]
            or job.get("task_type") != "normalize"
            or job.get("resource") != grant["resource"]
            or not isinstance(lease, dict)
            or lease.get("worker_id") != self.worker_id
            or lease.get("queue_epoch") != grant["queue_epoch"]
            or lease.get("binding_id") != grant["binding_id"]
        ):
            # In particular, `finishing` is not resent: a terminal completion
            # may already be crossing C04's durable barrier.
            raise RecipeWorkerError("C04_COMPLETION_REQUIRES_RECONCILIATION")
        finish = self.client.post(
            "jobs.complete",
            {"proof": proof, "result_id": result_id, "outcome": outcome,
             "asset_pin_receipts": self.rules_adapter.pin_result_evidence(evidence, result_id)},
        )
        return {"commit": receipt, "completion": finish, "result": result}

    def _recover_and_complete(
        self,
        claim: dict[str, Any],
        command_id: str,
        recipe_key: dict[str, str],
        workflow_key: dict[str, str],
        workflow_entry: dict[str, Any],
    ) -> dict[str, Any]:
        inspected = self.client.post("state.inspect_command", {"command_id": command_id})
        if inspected.get("state") != "applied":
            raise RecipeWorkerError("TERMINAL_WORKFLOW_WITHOUT_COMMIT_RECEIPT")
        receipt = inspected["receipt"]
        if receipt.get("command_id") != command_id:
            raise RecipeWorkerError("RECOVERY_COMMAND_RECEIPT_MISMATCH")
        evidence = workflow_entry["record"]["evidence"]
        result_assets = []
        for ref in evidence:
            head = self.rules_adapter.store.head(self.rules_adapter.principal, {"asset": ref})
            if head.get("metadata", {}).get("kind") == "quality_evidence":
                result_assets.append((ref, head))
        if len(result_assets) != 1:
            raise RecipeWorkerError("NORMALIZATION_RESULT_ASSET_NOT_UNIQUE")
        result_ref, head = result_assets[0]
        raw = self._read_asset_bytes(result_ref, head)
        try:
            result = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise RecipeWorkerError("NORMALIZATION_RESULT_ASSET_INVALID") from None
        validate_c07_result(result)
        if (
            raw != _canonical(result) + b"\n"
            or _sha(result) != workflow_entry["record"]["snapshot_hash"]
        ):
            raise RecipeWorkerError("NORMALIZATION_RESULT_SNAPSHOT_MISMATCH")
        recipe_reply = self.client.post("state.read", {"resource": recipe_key})
        current_recipe = self._found_entry(recipe_reply, recipe_key)
        if result["status"] == "normalized":
            if current_recipe["record"] != result["recipe"]:
                raise RecipeWorkerError("RECOVERED_RECIPE_SNAPSHOT_MISMATCH")
        else:
            if workflow_entry["record"]["state"] != "rejected":
                raise RecipeWorkerError("RECOVERED_WORKFLOW_STATE_MISMATCH")
            if current_recipe["record"] != claim["envelope"]["payload"]["original"]:
                raise RecipeWorkerError("RECOVERED_RECIPE_SNAPSHOT_MISMATCH")
        expected_resources = {
            (row["resource"]["kind"], row["resource"]["id"]): (
                row["revision"],
                row["record_hash"],
            )
            for row in receipt.get("resources", [])
        }
        if ("workflow", workflow_key["id"]) not in expected_resources:
            raise RecipeWorkerError("RECOVERY_COMMIT_RESOURCE_MISSING")
        if (
            result["status"] == "normalized"
            and ("recipe", recipe_key["id"]) not in expected_resources
        ):
            raise RecipeWorkerError("RECOVERY_RECIPE_COMMIT_MISSING")
        if expected_resources[("workflow", workflow_key["id"])][1] != _sha(
            workflow_entry["record"]
        ):
            raise RecipeWorkerError("RECOVERY_WORKFLOW_RECEIPT_MISMATCH")
        if result["status"] == "normalized" and expected_resources[
            (
                "recipe",
                recipe_key["id"],
            )
        ][1] != _sha(current_recipe["record"]):
            raise RecipeWorkerError("RECOVERY_RECIPE_RECEIPT_MISMATCH")
        self._check_recovery_events(receipt, result, claim, command_id)
        return self._complete(claim, command_id, result, evidence, receipt)

    @staticmethod
    def _check_recovery_events(
        receipt: dict[str, Any], result: dict[str, Any], claim: dict[str, Any], command_id: str
    ) -> None:
        if result["status"] == "editor_required":
            if receipt.get("outbox_event_ids"):
                raise RecipeWorkerError("RECOVERY_UNEXPECTED_OUTBOX")
            return
        advance_id = hashlib.sha256(
            _canonical({"command_id": command_id, "task_type": "advance-workflow"})
        ).hexdigest()[:40]
        if receipt.get("outbox_event_ids") != ["event-s08-" + advance_id]:
            raise RecipeWorkerError("RECOVERY_OUTBOX_MISMATCH")

    def _read_asset_bytes(self, ref: dict[str, Any], head: dict[str, Any]) -> bytes:
        byte_length = head.get("byte_length")
        if not isinstance(byte_length, int) or byte_length < 0:
            raise RecipeWorkerError("NORMALIZATION_RESULT_ASSET_LENGTH_INVALID")
        offset = 0
        chunks = []
        while offset < byte_length:
            response = self.rules_adapter.store.read_chunk(
                self.rules_adapter.principal,
                {
                    "asset": ref,
                    "offset": offset,
                    "max_bytes": min(1024 * 1024, byte_length - offset),
                },
            )
            try:
                chunk = base64.b64decode(response["data_base64"], validate=True)
            except Exception:
                raise RecipeWorkerError("NORMALIZATION_RESULT_ASSET_CHUNK_INVALID") from None
            if not chunk or len(chunk) > byte_length - offset:
                raise RecipeWorkerError("NORMALIZATION_RESULT_ASSET_CHUNK_INVALID")
            chunks.append(chunk)
            offset += len(chunk)
        raw = b"".join(chunks)
        if hashlib.sha256(raw).hexdigest() != ref["sha256"]:
            raise RecipeWorkerError("NORMALIZATION_RESULT_ASSET_HASH_MISMATCH")
        return raw
