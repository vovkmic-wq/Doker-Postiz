"""Contract-bound PostgreSQL state-store API (C03) for Recept recipes-v1."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from jsonschema import Draft202012Validator, FormatChecker

CONTRACT_VERSION = "1"
CONTRACT_SHA256 = "908e707339326297f98cfa92bd94468536afebf163a1b04cdf71cd37c48e65e9"
MAX_BODY_BYTES = 16 * 1024 * 1024
MAX_SAFE_INTEGER = 9007199254740991
SERVICE_SUBJECT = re.compile(r"^[a-z][a-z0-9._:-]{0,127}$")
SUPPORTED = {
    "state.ack_outbox", "state.begin_effect", "state.bind_claim", "state.inspect_binding",
    "state.inspect_command", "state.inspect_job_effects", "state.inspect_outbox", "state.renew_claim",
    "state.revoke_claim", "state.inspect_effect", "state.record_effect", "state.reconcile_effect",
    "state.use_effect",
    "state.list", "state.read", "state.read_audit", "state.read_outbox",
    "state.write",
}
ROLE_KINDS = {
    "S01": {"command", "pause", "settings", "approval", "recipe"},
    "S02": {"workflow", "policy", "approval"},
    "S07": {"source", "recipe", "workflow"},
    "S08": {"recipe", "workflow"},
    "S09": {"recipe", "workflow"},
    "S10": {"recipe", "workflow"},
    "S11": {"recipe", "correction", "workflow"},
    "S18": {"recipe", "workflow"},
    "S19": {"reserve", "workflow"},
    "S20": {"slot", "reserve", "quota", "holiday", "workflow"},
    "S21": {"delivery", "slot", "workflow"},
    "S27": {"reader_request"},
    "S28": {"campaign", "workflow"},
}
PERSON_KINDS = {
    "viewer": set(),
    "editor": {"command", "recipe", "approval"},
    "owner": {"settings", "campaign"},
    "operator": {"pause"},
}
TASK_EFFECTS = {
    "collect": ("S07", {"collect_fetch"}),
    "translate": ("S09", {"translate_generate"}),
    "review": ("S10", {"review_session_create", "review_message_submit", "review_generate", "language_check"}),
    "correct": ("S11", {"correction_session_create", "correction_message_submit", "correction_generate"}),
    "prepare-media": ("S18", {"media_fetch"}),
    "project-delivery": ("S21", {"postiz_draft", "postiz_queue"}),
    "publish": ("S21", {"max_send", "telegram_send"}),
}


class StateStoreError(RuntimeError):
    def __init__(self, code: str, status: int = 409):
        super().__init__(code)
        self.code = code
        self.status = status


def canonical(value: Any) -> bytes:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        raise StateStoreError("INVALID_INPUT", 400) from None


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def utc_text(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _encode_cursor(value: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(canonical(value)).decode("ascii").rstrip("=")


def _decode_cursor(value: str, *, kind: str) -> dict[str, Any]:
    try:
        parsed = json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))
    except (ValueError, json.JSONDecodeError):
        raise StateStoreError("INVALID_INPUT", 400) from None
    if not isinstance(parsed, dict) or parsed.get("kind") != kind:
        raise StateStoreError("INVALID_INPUT", 400)
    return parsed


def _encode_signed_cursor(value: dict[str, Any], key: bytes, *, namespace: str) -> str:
    payload = canonical(value)
    signature = hmac.new(key, namespace.encode() + b"\0" + payload, hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(canonical({"payload": value, "signature": signature})).decode().rstrip("=")


def _decode_signed_cursor(value: str, key: bytes, *, kind: str, namespace: str) -> dict[str, Any]:
    try:
        wrapper = json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))
        payload = wrapper["payload"]
        signature = wrapper["signature"]
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise StateStoreError("INVALID_INPUT", 400) from None
    expected = hmac.new(key, namespace.encode() + b"\0" + canonical(payload), hashlib.sha256).hexdigest()
    if (not isinstance(payload, dict) or not hmac.compare_digest(signature, expected)
            or payload.get("kind") != kind):
        raise StateStoreError("INVALID_INPUT", 400)
    return payload


def _load_contract(directory: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    names = ("ROLE_HANDOFFS.json", "openapi.json", "schemas.json")
    expected = {
        "ROLE_HANDOFFS.json": "3bb1bb2b368aa2b7e1263eccd83220f99b296073361cbe993056f7d3384762ab",
        "openapi.json": "f92c96f36e8165adeb38169ca698d762517513c506a51b350172d0077019c4dd",
        "schemas.json": "616047ed9866cf73aa02f209147df331b6f14d29a01a45305a80c8c90122905c",
    }
    try:
        data = {name: (directory / name).read_bytes() for name in names}
        if any(hashlib.sha256(data[name]).hexdigest() != expected[name] for name in names):
            raise ValueError
        handoffs, openapi, schemas = (json.loads(data[name]) for name in names)
    except (OSError, ValueError, json.JSONDecodeError):
        raise RuntimeError("S03_CONTRACT_HASH_MISMATCH") from None
    if (handoffs.get("contract_sha256") != CONTRACT_SHA256
            or openapi.get("x-contract-sha256") != CONTRACT_SHA256
            or openapi.get("info", {}).get("version") != "1.3.2"):
        raise RuntimeError("S03_CONTRACT_DIGEST_MISMATCH")
    return handoffs, openapi, schemas


def _load_credentials(value: Any, handoffs: dict[str, Any], *, allow_schedule_reader=False) -> dict[str, dict[str, str]]:
    if not isinstance(value, list) or not value:
        raise RuntimeError("S03_CREDENTIALS_INVALID")
    result: dict[str, dict[str, str]] = {}
    for item in value:
        if not isinstance(item, dict) or set(item) not in (
                {"token_sha256", "role", "subject"}, {"token_sha256", "role", "subject", "access"}):
            raise RuntimeError("S03_CREDENTIALS_INVALID")
        token_hash, role, subject = (item.get(k) for k in ("token_sha256", "role", "subject"))
        if (not isinstance(token_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", token_hash)
                or role not in handoffs.get("roles", {}) or role == "S03"
                or not isinstance(subject, str) or not SERVICE_SUBJECT.fullmatch(subject)
                or token_hash in result):
            raise RuntimeError("S03_CREDENTIALS_INVALID")
        if "access" in item and (not allow_schedule_reader or role != "S01" or item["access"] != "recipe-schedule-read"):
            raise RuntimeError("S03_CREDENTIALS_INVALID")
        result[token_hash] = {"role": role, "subject": subject}
        if "access" in item:
            result[token_hash]["access"] = item["access"]
    return result


def _load_pin_keys(value: Any) -> dict[str, Any]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if not isinstance(value, dict) or set(value) != {"keys"} or not isinstance(value["keys"], dict):
        raise RuntimeError("S03_PIN_KEYS_INVALID")
    result = {}
    for key_id, pem in value["keys"].items():
        if not isinstance(key_id, str) or not isinstance(pem, str):
            raise RuntimeError("S03_PIN_KEYS_INVALID")
        try:
            key = serialization.load_pem_public_key(pem.encode("ascii"))
        except (ValueError, UnicodeEncodeError):
            raise RuntimeError("S03_PIN_KEYS_INVALID") from None
        if not isinstance(key, Ed25519PublicKey):
            raise RuntimeError("S03_PIN_KEYS_INVALID")
        result[key_id] = key
    if not result:
        raise RuntimeError("S03_PIN_KEYS_INVALID")
    return result


def _record_to_entry(row: dict[str, Any]) -> dict[str, Any]:
    return {"kind": row["kind"], "id": row["resource_id"], "revision": row["revision"],
            "record_hash": row["record_hash"].strip(), "updated_at": utc_text(row["updated_at"]),
            "record": row["record"]}


def _binding_reply(row: dict[str, Any] | None, now: datetime) -> dict[str, Any]:
    if not row:
        return {"state": "missing"}
    if row["state"] == "revoked":
        return {"state": "revoked", "barrier": row["barrier"]}
    grant = {"resource": {"kind": row["kind"], "id": row["resource_id"]},
             "binding_id": row["binding_id"], "job_id": row["job_id"],
             "queue_epoch": row["queue_epoch"], "operation_id": row["operation_id"],
             "input_hash": row["input_hash"].strip(), "worker_id": row["worker_id"],
             "resource_fence": row["resource_fence"], "not_after": utc_text(row["not_after"])}
    return {"state": "expired" if row["not_after"] <= now else "active", "grant": grant}


def _effect_view(row: dict[str, Any]) -> dict[str, Any]:
    common = {"effect_id": row["effect_id"], "kind": row["kind"],
              "operation_id": row["operation_id"], "input_hash": row["input_hash"].strip(),
              "executor_role": row["executor_role"], "executor_identity": row["executor_identity"],
              "job_id": row["job_id"], "step": row["step"], "step_index": row["step_index"],
              "resource": {"kind": row["resource_kind"], "id": row["resource_id"]},
              "grant_binding_id": row["grant_binding_id"], "resource_fence": row["resource_fence"]}
    if row["state"] == "prepared":
        return {"state": "prepared", **common, "created_at": utc_text(row["created_at"]),
                "not_after": utc_text(row["permit_not_after"])}
    if row["state"] == "consumed":
        return {"state": "consumed", **common, "consumed_at": utc_text(row["consumed_at"])}
    common.pop("executor_role")
    common.pop("executor_identity")
    if row["state"] == "recorded":
        return {"state": "recorded", **common, "outcome": row["outcome"],
                "recorded_at": utc_text(row["recorded_at"])}
    return {"state": "reconciled", **common, "decision": row["decision"],
            "evidence": row["evidence"], "audit_id": row["audit_id"]}


def _terminal_effect_reply(reply):
    effect = reply.get("effect")
    if isinstance(effect, dict) and effect.get("state") in {"recorded", "reconciled"}:
        trimmed = {k:v for k,v in effect.items() if k not in {"executor_identity", "executor_role"}}
        return {**reply, "effect":trimmed}
    return reply


def _proof_matches(row: dict[str, Any], proof: dict[str, Any]) -> bool:
    return (row["kind"] == proof["resource"]["kind"]
            and row["resource_id"] == proof["resource"]["id"]
            and row["binding_id"] == proof["binding_id"]
            and row["job_id"] == proof["job_id"]
            and row["queue_epoch"] == proof["queue_epoch"]
            and row["operation_id"] == proof["operation_id"]
            and hmac.compare_digest(row["input_hash"].strip(), proof["input_hash"])
            and row["resource_fence"] == proof["resource_fence"])


def _bound_task(cur, proof):
    """Load the immutable, acknowledged C03 outbox task behind a worker grant."""
    resource = proof["resource"]
    cur.execute("SELECT event_id,kind,resource_id,envelope,acked_at,ack_job_id,ack_input_hash "
                "FROM s03.outbox_event "
                "WHERE envelope->>'job_id'=%s FOR SHARE", (proof["job_id"],))
    task_rows = cur.fetchall()
    if len(task_rows) != 1:
        raise StateStoreError("TASK_SNAPSHOT_UNAVAILABLE", 409)
    task_row = task_rows[0]
    task = task_row["envelope"]
    try:
        _validate_schema(task, "TaskEnvelope")
    except Exception as exc:
        raise StateStoreError("TASK_SNAPSHOT_INVALID", 409) from exc
    if (not task_row["acked_at"] or task_row["ack_job_id"] != proof["job_id"]
            or task_row["ack_input_hash"].strip() != proof["input_hash"]
            or task.get("operation_id") != proof["operation_id"]
            or task.get("input_hash") != proof["input_hash"]
            or task_row["kind"] != resource["kind"]
            or task_row["resource_id"] != resource["id"]):
        raise StateStoreError("TASK_SNAPSHOT_MISMATCH", 409)
    task_identity = {key: task[key] for key in
                     ("contract_version", "task_type", "policy_version", "payload")}
    for key in ("recipe_id", "workflow_id", "effect_plan"):
        if key in task:
            task_identity[key] = task[key]
    if digest(task_identity) != task["input_hash"]:
        raise StateStoreError("TASK_SNAPSHOT_HASH_MISMATCH", 409)
    return task_row


def _authorize_worker_write(cur, request, principal, model_policies=None):
    """Serialize supported worker commits with revocation and validate their exact task scope."""
    if principal["role"] not in {"S02", "S08", "S09", "S10", "S19", "S20"}:
        raise StateStoreError("CLAIM_BARRIER_UNAVAILABLE", 503)
    proof = request.get("grant")
    if not proof:
        raise StateStoreError("STALE_CLAIM", 409)
    resource = proof["resource"]
    cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (resource["kind"] + ":" + resource["id"],))
    cur.execute("SELECT * FROM s03.claim_binding WHERE binding_id=%s FOR UPDATE", (proof["binding_id"],))
    row = cur.fetchone()
    if not row or not _proof_matches(row, proof) or row["state"] != "active":
        raise StateStoreError("STALE_CLAIM", 409)
    if row["worker_id"] != principal["subject"]:
        raise StateStoreError("ACCESS_DENIED", 403)
    cur.execute("SELECT fence FROM s03.resource_fence WHERE kind=%s AND resource_id=%s FOR UPDATE",
                (resource["kind"], resource["id"]))
    fence = cur.fetchone()
    if not fence or fence["fence"] != proof["resource_fence"]:
        raise StateStoreError("STALE_CLAIM", 409)
    task = _bound_task(cur, proof)["envelope"]
    if principal["role"] == "S02":
        from recipe_advance_scope import check_advance_scope
        check_advance_scope(cur, request, task, model_policies)
        return row["not_after"]
    if principal["role"] in {"S19", "S20"}:
        _check_planning_scope(cur, request, task, principal["role"])
        return row["not_after"]
    if principal["role"] in {"S09", "S10"}:
        from recipe_model_scope import check_model_scope
        check_model_scope(cur, request, task, principal["role"])
        return row["not_after"]
    _check_normalizer_scope(request, task)
    # Rejections only mutate the workflow; their predecessor recipe must still be current too.
    cur.execute("SELECT revision,record_hash,record FROM s03.resource_head "
                "WHERE kind=%s AND resource_id=%s FOR UPDATE", (resource["kind"], resource["id"]))
    recipe = cur.fetchone()
    revision = task["payload"]["original_revision"]
    if (not recipe or revision["recipe_id"] != resource["id"] or recipe["revision"] != revision["revision"]
            or recipe["record_hash"].strip() != revision["sha256"] or recipe["record"] != task["payload"]["original"]):
        raise StateStoreError("REVISION_CONFLICT", 409)
    return row["not_after"]


def _check_planning_scope(cur, request, task, role):
    """Recompute the exact S19/S20 mutations while authoritative heads cannot change."""
    from recipe_planning import PlanningError, changes_for_task, continuation, instant, planning_command_id, reserve_key

    refill = role == "S19"
    payload = task["payload"]
    field = "reserve_id" if refill else "calendar_id"
    kind = "reserve" if refill else "slot"
    if (task["task_type"] != ("refill-reserve" if refill else "plan") or request["outbox"] != [continuation(task)]
            or request["command_id"] != planning_command_id(task)
            or request["trace_id"] != task["trace_id"] or "effect_plan" in task
            or request["grant"]["resource"] != {"kind": kind, "id": payload.get(field)}):
        raise StateStoreError("ACCESS_DENIED", 403)
    # Scope is a single instance database. This also serializes ordinary pause/unknown
    # updates that do not take a planner-specific advisory lock.
    cur.execute("LOCK TABLE s03.resource_head IN SHARE ROW EXCLUSIVE MODE")
    ready = payload.get("ready" if refill else "ready_recipes", [])
    if len(ready) != 1:
        raise StateStoreError("SINGLE_READY_SNAPSHOT_REQUIRED")
    snap = ready[0]
    rev = snap["recipe_revision"]
    cur.execute("SELECT revision,record_hash FROM s03.resource_head WHERE kind='recipe' AND resource_id=%s",
                (rev["recipe_id"],))
    recipe = cur.fetchone()
    if not recipe or recipe["revision"] != rev["revision"] or recipe["record_hash"].strip() != rev["sha256"]:
        raise StateStoreError("REVISION_CONFLICT")
    cur.execute("SELECT clock_timestamp() AS now")
    now = cur.fetchone()["now"]
    if instant(payload["as_of"]) > now or not instant(snap["not_before"]) <= now < instant(snap["expires_at"]):
        raise StateStoreError("SNAPSHOT_INELIGIBLE")
    cur.execute("SELECT revision,record FROM s03.resource_head WHERE kind='reserve' AND resource_id=%s",
                (reserve_key(rev["recipe_id"]),))
    reserved = cur.fetchone()
    try:
        changes = changes_for_task(task, reserved)
    except (ValueError, KeyError) as exc:
        raise StateStoreError(str(exc) if isinstance(exc, PlanningError) else "PLAN_INPUT_INVALID") from None
    pins = request.get("asset_pin_receipts", [])
    if any(r["pin"]["scope"] != "preparation" or r["pin"]["reference_id"] != request["command_id"] for r in pins):
        raise StateStoreError("ASSET_PIN_REQUIRED")
    if changes != request["changes"]:
        raise StateStoreError("ACCESS_DENIED", 403)
    if refill:
        cur.execute("SELECT record->>'state' AS state,count(*) AS n FROM s03.resource_head "
                    "WHERE kind='reserve' GROUP BY record->>'state'")
        counts = {r["state"]: r["n"] for r in cur.fetchall()}
        limits = payload["limits"]
        for key, state in {"ready": "ready", "assigned": "reserved", "preparing": "building", "unknown": "unknown"}.items():
            if counts.get(state, 0) != payload["counts"][key]:
                raise StateStoreError("RESERVE_COUNTS_STALE")
        if (counts.get("ready", 0) > limits["refill_at"]
                or sum(counts.get(k, 0) for k in ("ready", "reserved", "building", "unknown")) >= limits["maximum"]):
            raise StateStoreError("RESERVE_FULL")
        return
    if payload["calendar_id"] != "recipe-calendar":
        raise StateStoreError("CALENDAR_SCOPE_INVALID")
    slot = changes[1]["record"]
    targets = [c["record"]["targets"][0] for c in changes[1:]]
    at = instant(slot["schedule_at"])
    if at <= now:
        raise StateStoreError("SLOT_IN_PAST")
    cur.execute("SELECT count(DISTINCT command_id) AS n FROM s03.resource_revision WHERE kind='slot'")
    if cur.fetchone()["n"] != payload["expected_revision"]:
        raise StateStoreError("REVISION_CONFLICT")
    cur.execute("SELECT record FROM s03.resource_head WHERE kind='pause'")
    for row in cur.fetchall():
        pause = row["record"]
        if pause["paused"] and (pause["scope"]["kind"] == "edition" or
                               pause["scope"].get("target") in targets):
            raise StateStoreError("DESTINATION_PAUSED")
    cur.execute("SELECT EXISTS(SELECT 1 FROM s03.resource_head WHERE kind='delivery' AND "
                "%s::jsonb @> jsonb_build_array(record->'target') AND (record->>'state' IN "
                "('unknown','sending','published_unverified') OR (record->>'state'='verified' AND "
                "((record->>'delivered_at') IS NULL OR (record->>'delivered_at')::timestamptz + %s * interval '1 second' > %s)))) AS blocked",
                (_jsonb(targets), payload["min_recipe_gap_seconds"], at))
    if cur.fetchone()["blocked"]:
        raise StateStoreError("DELIVERY_UNKNOWN_OR_GAP")
    cur.execute("SELECT count(DISTINCT record->>'logical_id') AS n FROM s03.resource_head WHERE kind='slot' "
                "AND record->>'publication_type'='recipe' AND record->>'state'<>'released' AND "
                "((record->>'schedule_at')::timestamptz AT TIME ZONE %s)::date=%s::date",
                (slot["timezone"], payload["plan_day"]))
    if cur.fetchone()["n"] >= payload["logical_recipe_plan"]:
        raise StateStoreError("RECIPE_DAY_FULL")
    cur.execute("SELECT EXISTS(SELECT 1 FROM s03.resource_head WHERE kind='slot' "
                "AND record->>'state'<>'released' AND (record->>'logical_id'=%s OR "
                "(EXISTS(SELECT 1 FROM jsonb_array_elements(record->'targets') t WHERE %s::jsonb @> jsonb_build_array(t)) AND "
                "(record->>'state'='occupied_unknown' OR abs(extract(epoch FROM ((record->>'schedule_at')::timestamptz-%s)))<%s)))) AS blocked",
                (slot["logical_id"], _jsonb(targets), at, payload["min_recipe_gap_seconds"]))
    if cur.fetchone()["blocked"]:
        raise StateStoreError("SLOT_OCCUPIED_OR_UNKNOWN")


def _check_normalizer_scope(request, task):
    if (task["task_type"] != "normalize" or request["trace_id"] != task["trace_id"]
            or request["grant"]["resource"] != {"kind": "recipe", "id": task.get("recipe_id")}):
        raise StateStoreError("ACCESS_DENIED", 403)
    workflows = [c for c in request["changes"] if c["kind"] == "workflow"]
    recipes = [c for c in request["changes"] if c["kind"] == "recipe"]
    if (len(workflows) != 1 or workflows[0]["id"] != task["workflow_id"]
            or workflows[0]["record"]["stage"] != "normalize"):
        raise StateStoreError("ACCESS_DENIED", 403)
    outcome = workflows[0]["record"]["state"]
    if outcome == "rejected" and not recipes and not request["outbox"]:
        return
    if (outcome != "succeeded" or len(recipes) != 1 or recipes[0]["id"] != task["recipe_id"]
            or recipes[0]["record"]["recipe_id"] != task["recipe_id"]
            or recipes[0]["expected_revision"] != task["payload"]["original_revision"]["revision"]
            or len(request["outbox"]) != 1):
        raise StateStoreError("ACCESS_DENIED", 403)
    event = request["outbox"][0]
    envelope = event["envelope"]
    predecessor = {"workflow_id": task["workflow_id"], "predecessor_job_id": task["job_id"],
                   "predecessor_operation_id": task["operation_id"], "predecessor_input_hash": task["input_hash"],
                   "predecessor_commit_id": request["command_id"]}
    identity = {"contract_version": task["contract_version"], "task_type": "advance-workflow",
                "policy_version": task["policy_version"], "recipe_id": task["recipe_id"],
                "workflow_id": task["workflow_id"], "payload": predecessor}
    if (event["resource"] != {"kind": "workflow", "id": task["workflow_id"]}
            or envelope["trace_id"] != task["trace_id"] or "effect_plan" in envelope
            or any(envelope.get(k) != v for k, v in identity.items())
            or envelope["input_hash"] != digest(identity)):
        raise StateStoreError("ACCESS_DENIED", 403)


def _advance_resource_fence(cur: Any, resource: dict[str, str]) -> int:
    cur.execute("SELECT fence FROM s03.resource_fence WHERE kind=%s AND resource_id=%s FOR UPDATE",
                (resource["kind"], resource["id"]))
    row = cur.fetchone()
    if row and row["fence"] >= MAX_SAFE_INTEGER:
        raise StateStoreError("FENCE_EXHAUSTED", 503)
    if not row:
        cur.execute("INSERT INTO s03.resource_fence(kind,resource_id,fence) VALUES(%s,%s,1) RETURNING fence",
                    (resource["kind"], resource["id"]))
    else:
        cur.execute("UPDATE s03.resource_fence SET fence=fence+1 WHERE kind=%s AND resource_id=%s RETURNING fence",
                    (resource["kind"], resource["id"]))
    return cur.fetchone()["fence"]


def _record_claim_event(cur: Any, *, action: str, request: dict[str, Any],
                        reply: dict[str, Any], principal: dict[str, str]) -> None:
    binding = request.get("binding") or request
    resource = binding["resource"]
    resource_fence = binding.get("resource_fence")
    if resource_fence is None:
        resource_fence = reply.get("grant", reply.get("barrier", {})).get("resource_fence")
    cur.execute("INSERT INTO s03.claim_event(binding_id,kind,resource_id,job_id,queue_epoch,resource_fence,action,actor_role,actor_subject,request_hash,request,reply) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (binding["binding_id"], resource["kind"], resource["id"], binding["job_id"],
                 binding["queue_epoch"], resource_fence, action, principal["role"],
                 principal["subject"], digest(request), _jsonb(request), _jsonb(reply)))


class PostgresStateStore:
    """Transactional C03 repository. DDL is installed only by explicit migration."""

    def __init__(self, connection_factory: Callable[[], Any], pin_keys: dict[str, Any] | None = None,
                 permit_key: bytes | None = None, model_policies=None,
                 storage_admission_env: Mapping[str, str] | None = None):
        self.connection_factory = connection_factory
        self.pin_keys = pin_keys or {}
        self.permit_key = permit_key
        self.model_policies = model_policies or {}
        self.storage_admission_env = storage_admission_env

    def _admit_new_send(self) -> dict[str, Any]:
        """Evaluate signed capacity immediately before durable send-attempt consume."""
        from storage_admission import check_storage_admission, valid_durable_admission_receipt

        env = self.storage_admission_env if self.storage_admission_env is not None else os.environ
        if env.get("EDITORIAL_STORAGE_ADMISSION_MODE") != "required":
            raise StateStoreError("STORAGE_ADMISSION_CONFIGURATION_REQUIRED", 429)
        instance_id = env.get("EDITORIAL_INSTANCE_ID", "")
        profile = env.get("EDITORIAL_PROFILE", "")
        decision = check_storage_admission(
            "new_send", instance_id=instance_id, profile=profile, env=env,
        )
        receipt_valid = valid_durable_admission_receipt(
            decision, operation="new_send", instance_id=instance_id, profile=profile)
        if not receipt_valid:
            reason = (decision.get("reason_code") if isinstance(decision, dict)
                      and decision.get("allowed") is False else None)
            if not isinstance(reason, str) or not re.fullmatch(
                    r"STORAGE_ADMISSION_[A-Z0-9_]{1,80}", reason):
                reason = "STORAGE_ADMISSION_RECEIPT_INVALID"
            raise StateStoreError(reason, 429)
        if decision.get("allowed") is not True:
            raise StateStoreError(decision["reason_code"], 429)
        return decision

    def ready(self) -> bool:
        """Return whether the required C03 schema version is installed."""
        with self.connection_factory() as conn, conn.cursor() as cur:
            cur.execute("SELECT version FROM s03.schema_version WHERE version = 4")
            return cur.fetchone() is not None

    def bind_claim(self, request: dict[str, Any], principal: dict[str, str]) -> dict[str, Any]:
        """Durably bind one job epoch to a fenced resource lease.

        An identical request ID/binding replays its receipt; conflicting reuse,
        active claims, or reused epochs raise ``StateStoreError``.
        """
        resource = request["resource"]
        binding_id = request["binding_id"]
        request_hash = digest(request)
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        (resource["kind"] + ":" + resource["id"],))
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        ("binding:" + binding_id,))
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        ("job-epoch:" + request["job_id"] + ":" + str(request["queue_epoch"]),))
            cur.execute("SELECT clock_timestamp() AS now")
            now = cur.fetchone()["now"]
            cur.execute("SELECT * FROM s03.claim_binding WHERE binding_id=%s FOR UPDATE", (binding_id,))
            prior = cur.fetchone()
            if prior:
                if prior["request_hash"].strip() != request_hash:
                    raise StateStoreError("INPUT_CONFLICT", 409)
                return _binding_reply(prior, now)
            cur.execute("SELECT 1 FROM s03.claim_binding WHERE kind=%s AND resource_id=%s AND state='active' AND not_after>%s FOR UPDATE",
                        (resource["kind"], resource["id"], now))
            if cur.fetchone():
                raise StateStoreError("CLAIM_ALREADY_ACTIVE", 409)
            cur.execute("SELECT 1 FROM s03.claim_binding WHERE job_id=%s AND queue_epoch=%s",
                        (request["job_id"], request["queue_epoch"]))
            if cur.fetchone():
                raise StateStoreError("CLAIM_EPOCH_REUSED", 409)
            fence = _advance_resource_fence(cur, resource)
            not_after = now + timedelta(seconds=request["lease_seconds"])
            cur.execute("INSERT INTO s03.claim_binding(binding_id,kind,resource_id,job_id,queue_epoch,operation_id,input_hash,worker_id,resource_fence,not_after,request_hash) "
                        "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                        (binding_id, resource["kind"], resource["id"], request["job_id"],
                         request["queue_epoch"], request["operation_id"], request["input_hash"],
                         request["worker_id"], fence, not_after, request_hash))
            reply = _binding_reply(cur.fetchone(), now)
            _record_claim_event(cur, action="bind", request=request, reply=reply, principal=principal)
            return reply

    def inspect_binding(self, resource: dict[str, str], binding_id: str) -> dict[str, Any]:
        """Read a claim binding for the exact resource; return ``missing`` if absent."""
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT * FROM s03.claim_binding WHERE binding_id=%s AND kind=%s AND resource_id=%s",
                        (binding_id, resource["kind"], resource["id"]))
            row = cur.fetchone()
            cur.execute("SELECT clock_timestamp() AS now")
            now = cur.fetchone()["now"]
        return _binding_reply(row, now) if row else {"state": "missing"}

    def renew_claim(self, request: dict[str, Any], principal: dict[str, str]) -> dict[str, Any]:
        """Extend an active, current-fence claim once for the supplied renewal ID.

        Exact request replay returns the existing binding; stale or conflicting
        claims raise ``StateStoreError``.
        """
        proof = request["binding"]
        resource = proof["resource"]
        request_hash = digest(request)
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        (resource["kind"] + ":" + resource["id"],))
            cur.execute("SELECT * FROM s03.claim_binding WHERE binding_id=%s FOR UPDATE",
                        (proof["binding_id"],))
            binding = cur.fetchone()
            if not binding or not _proof_matches(binding, proof):
                raise StateStoreError("CLAIM_NOT_FOUND", 404)
            cur.execute("SELECT request_hash FROM s03.claim_renewal WHERE binding_id=%s AND renewal_id=%s",
                        (proof["binding_id"], request["renewal_id"]))
            prior = cur.fetchone()
            if prior:
                if prior["request_hash"].strip() != request_hash:
                    raise StateStoreError("INPUT_CONFLICT", 409)
                cur.execute("SELECT clock_timestamp() AS now")
                return _binding_reply(binding, cur.fetchone()["now"])
            cur.execute("SELECT clock_timestamp() AS now")
            now = cur.fetchone()["now"]
            if binding["state"] != "active" or binding["not_after"] <= now:
                raise StateStoreError("CLAIM_NOT_ACTIVE", 409)
            cur.execute("SELECT fence FROM s03.resource_fence WHERE kind=%s AND resource_id=%s FOR UPDATE",
                        (resource["kind"], resource["id"]))
            current_fence = cur.fetchone()
            if not current_fence or current_fence["fence"] != binding["resource_fence"]:
                raise StateStoreError("STALE_FENCE", 409)
            not_after = now + timedelta(seconds=request["lease_seconds"])
            cur.execute("UPDATE s03.claim_binding SET not_after=%s WHERE binding_id=%s RETURNING *",
                        (not_after, proof["binding_id"]))
            updated = cur.fetchone()
            reply = _binding_reply(updated, now)
            cur.execute("INSERT INTO s03.claim_renewal(binding_id,renewal_id,request_hash) VALUES(%s,%s,%s)",
                        (proof["binding_id"], request["renewal_id"], request_hash))
            _record_claim_event(cur, action="renew", request=request, reply=reply, principal=principal)
            return reply

    def revoke_claim(self, request: dict[str, Any], principal: dict[str, str]) -> dict[str, Any]:
        """Revoke a claim, advance its resource fence, and persist the barrier receipt."""
        proof = request["binding"]
        resource = proof["resource"]
        request_hash = digest(request)
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        (resource["kind"] + ":" + resource["id"],))
            cur.execute("SELECT * FROM s03.claim_binding WHERE binding_id=%s FOR UPDATE",
                        (proof["binding_id"],))
            binding = cur.fetchone()
            if not binding or not _proof_matches(binding, proof):
                raise StateStoreError("CLAIM_NOT_FOUND", 404)
            cur.execute("SELECT request_hash,reply FROM s03.claim_revocation WHERE binding_id=%s AND revocation_id=%s",
                        (proof["binding_id"], request["revocation_id"]))
            prior = cur.fetchone()
            if prior:
                if prior["request_hash"].strip() != request_hash:
                    raise StateStoreError("INPUT_CONFLICT", 409)
                return prior["reply"]
            if binding["state"] == "revoked":
                raise StateStoreError("CLAIM_ALREADY_REVOKED", 409)
            cur.execute("SELECT fence FROM s03.resource_fence WHERE kind=%s AND resource_id=%s FOR UPDATE",
                        (resource["kind"], resource["id"]))
            current_fence = cur.fetchone()
            if not current_fence or current_fence["fence"] != binding["resource_fence"]:
                raise StateStoreError("STALE_FENCE", 409)
            cur.execute("SELECT clock_timestamp() AS now")
            now = cur.fetchone()["now"]
            new_fence = _advance_resource_fence(cur, resource)
            barrier = {"resource": resource, "binding_id": proof["binding_id"],
                       "resource_fence": new_fence, "blocked_at": utc_text(now)}
            reply = {"state": "revoked", "barrier": barrier}
            cur.execute("UPDATE s03.claim_binding SET state='revoked',revocation_id=%s,revoked_at=%s,barrier=%s WHERE binding_id=%s",
                        (request["revocation_id"], now, _jsonb(barrier), proof["binding_id"]))
            cur.execute("INSERT INTO s03.claim_revocation(binding_id,revocation_id,request_hash,reply) VALUES(%s,%s,%s,%s)",
                        (proof["binding_id"], request["revocation_id"], request_hash, _jsonb(reply)))
            _record_claim_event(cur, action="revoke", request=request, reply=reply, principal=principal)
            return reply

    def begin_effect(self, request: dict[str, Any], principal: dict[str, str]) -> dict[str, Any]:
        """Create or inspect a single-use effect allowance under the active claim.

        Durable effect identity and step uniqueness prevent conflicting reuse;
        missing permit signing material or invalid/stale claims raise
        ``StateStoreError``.
        """
        if not self.permit_key:
            raise StateStoreError("PERMIT_KEY_UNAVAILABLE", 503)
        proof = request["grant"]
        resource = proof["resource"]
        request_hash = digest(request)
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        (resource["kind"] + ":" + resource["id"],))
            cur.execute("SELECT * FROM s03.claim_binding WHERE binding_id=%s FOR UPDATE",
                        (proof["binding_id"],))
            binding = cur.fetchone()
            if not binding or not _proof_matches(binding, proof):
                raise StateStoreError("CLAIM_NOT_FOUND", 404)
            cur.execute("SELECT * FROM s03.effect_allowance WHERE effect_id=%s OR "
                        "(job_id=%s AND step=%s AND step_index=%s) FOR UPDATE",
                        (request["effect_id"], proof["job_id"], request["step"], request["step_index"]))
            prior_rows = cur.fetchall()
            if prior_rows:
                if len(prior_rows) != 1 or prior_rows[0]["request_hash"].strip() != request_hash:
                    raise StateStoreError("INPUT_CONFLICT", 409)
                prior = prior_rows[0]
                requester = TASK_EFFECTS.get(prior["task_type"])
                if (not requester or requester[0] != principal["role"]
                        or binding["worker_id"] != principal["subject"]):
                    raise StateStoreError("ACCESS_DENIED", 403)
                if prior["state"] != "prepared":
                    return {"state": "spent", "effect": _effect_view(prior)}
            cur.execute("SELECT clock_timestamp() AS now")
            now = cur.fetchone()["now"]
            if (binding["state"] != "active" or binding["not_after"] <= now
                    or binding["worker_id"] != principal["subject"]):
                raise StateStoreError("STALE_CLAIM", 409)
            cur.execute("SELECT fence FROM s03.resource_fence WHERE kind=%s AND resource_id=%s FOR UPDATE",
                        (resource["kind"], resource["id"]))
            current_fence = cur.fetchone()
            if not current_fence or current_fence["fence"] != binding["resource_fence"]:
                raise StateStoreError("STALE_CLAIM", 409)

            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        ("effect-step:" + proof["job_id"] + ":" + request["step"] + ":" +
                         str(request["step_index"]),))
            cur.execute("SELECT * FROM s03.effect_allowance WHERE effect_id=%s OR "
                        "(job_id=%s AND step=%s AND step_index=%s) FOR UPDATE",
                        (request["effect_id"], proof["job_id"], request["step"], request["step_index"]))
            prior_rows = cur.fetchall()
            if prior_rows:
                if len(prior_rows) != 1 or prior_rows[0]["request_hash"].strip() != request_hash:
                    raise StateStoreError("INPUT_CONFLICT", 409)

            task_row = _bound_task(cur, proof)
            task = task_row["envelope"]
            requester = TASK_EFFECTS.get(task.get("task_type"))
            if not requester or requester[0] != principal["role"] or request["step"] not in requester[1]:
                raise StateStoreError("EFFECT_STEP_FORBIDDEN", 403)
            planned = [item for item in task.get("effect_plan", []) if isinstance(item, dict) and
                       item == {"effect_id": request["effect_id"], "kind": request["kind"],
                                "step": request["step"], "step_index": request["step_index"],
                                "operation_id": request["operation_id"], "input_hash": request["input_hash"],
                                "executor_role": request["executor_role"],
                                "executor_identity": request["executor_identity"]}]
            if len(planned) != 1:
                raise StateStoreError("EFFECT_PLAN_UNAVAILABLE", 409)
            if request["executor_role"] == principal["role"] and request["executor_identity"] != principal["subject"]:
                raise StateStoreError("EFFECT_EXECUTOR_MISMATCH", 403)

            if prior_rows:
                prior = prior_rows[0]
                if prior["permit_not_after"] <= now:
                    raise StateStoreError("EFFECT_EXPIRED", 409)
                token = self._permit_token(prior)
                if not hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(),
                                           prior["permit_token_hash"].strip()):
                    raise StateStoreError("PERMIT_KEY_MISMATCH", 503)
                return {"state": "prepared", "permit": self._effect_permit(prior, token)}

            not_after = min(binding["not_after"], now + timedelta(seconds=30))
            row_data = {"effect_id": request["effect_id"], "request_hash": request_hash,
                        "grant_binding_id": binding["binding_id"], "resource_fence": binding["resource_fence"],
                        "executor_role": request["executor_role"], "executor_identity": request["executor_identity"]}
            permit_token = self._permit_token(row_data)
            cur.execute("INSERT INTO s03.effect_allowance(effect_id,job_id,task_type,task_event_id,task_snapshot_hash,task_snapshot,kind,step,step_index,"
                        "resource_kind,resource_id,parent_operation_id,parent_input_hash,operation_id,input_hash,"
                        "grant_binding_id,queue_epoch,resource_fence,executor_role,executor_identity,request_hash,"
                        "permit_not_after,permit_token_hash,state) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'prepared') RETURNING *",
                        (request["effect_id"], proof["job_id"], task["task_type"], task_row["event_id"],
                         digest(task), _jsonb(task), request["kind"], request["step"], request["step_index"],
                         resource["kind"], resource["id"], proof["operation_id"],
                         proof["input_hash"], request["operation_id"], request["input_hash"], proof["binding_id"],
                         proof["queue_epoch"], proof["resource_fence"], request["executor_role"],
                         request["executor_identity"], request_hash, not_after,
                         hashlib.sha256(permit_token.encode()).hexdigest()))
            row = cur.fetchone()
            reply = {"state": "prepared", "permit": self._effect_permit(row, permit_token)}
            self._record_effect_event(cur, row, "begin", request, reply, principal)
            return reply

    def _permit_token(self, row: dict[str, Any]) -> str:
        from base64 import urlsafe_b64encode
        if not self.permit_key:
            raise StateStoreError("PERMIT_KEY_UNAVAILABLE", 503)
        message = canonical({"effect_id": row["effect_id"], "request_hash": row["request_hash"],
                             "binding_id": row["grant_binding_id"], "resource_fence": row["resource_fence"],
                             "executor_role": row["executor_role"], "executor_identity": row["executor_identity"]})
        return urlsafe_b64encode(hmac.new(self.permit_key, message, hashlib.sha256).digest()).decode().rstrip("=")

    @staticmethod
    def _effect_permit(row: dict[str, Any], token: str) -> dict[str, Any]:
        return {"effect_id": row["effect_id"], "operation_id": row["operation_id"],
                "input_hash": row["input_hash"].strip(), "grant_binding_id": row["grant_binding_id"],
                "resource_fence": row["resource_fence"], "executor_role": row["executor_role"],
                "executor_identity": row["executor_identity"], "permit_token": token,
                "not_after": utc_text(row["permit_not_after"])}

    @staticmethod
    def _record_effect_event(cur: Any, row: dict[str, Any], action: str, request: dict[str, Any],
                             reply: dict[str, Any], principal: dict[str, str]) -> None:
        safe_request = json.loads(canonical(request))
        safe_reply = json.loads(canonical(reply))
        if isinstance(safe_request.get("permit"), dict):
            safe_request["permit"].pop("permit_token", None)
        if isinstance(safe_reply.get("permit"), dict):
            token = safe_reply["permit"].pop("permit_token", None)
            if token:
                safe_reply["permit"]["permit_token_sha256"] = hashlib.sha256(token.encode()).hexdigest()
        cur.execute("INSERT INTO s03.effect_event(effect_id,action,actor_role,actor_subject,request_hash,request,reply) "
                    "VALUES(%s,%s,%s,%s,%s,%s,%s)",
                    (row["effect_id"], action, principal["role"], principal["subject"], digest(request),
                     _jsonb(safe_request), _jsonb(safe_reply)))

    def inspect_effect(self, effect_id: str, operation_id: str) -> dict[str, Any]:
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT * FROM s03.effect_allowance WHERE effect_id=%s AND operation_id=%s",
                        (effect_id, operation_id))
            row = cur.fetchone()
        return {"state": "found", "effect": _effect_view(row)} if row else {"state": "missing"}

    def inspect_job_effects(self, request: dict[str, Any]) -> dict[str, Any]:
        scope = {"job_id": request["job_id"], "operation_id": request["operation_id"],
                 "input_hash": request["input_hash"]}
        after = 0
        if request.get("cursor"):
            if not self.permit_key:
                raise StateStoreError("PERMIT_KEY_UNAVAILABLE", 503)
            decoded = _decode_signed_cursor(request["cursor"], self.permit_key,
                                            kind="job-effects", namespace="job-effects-v1")
            if (any(decoded.get(key) != value for key, value in scope.items())
                    or type(decoded.get("watermark")) is not int
                    or type(decoded.get("after")) is not int
                    or decoded["watermark"] < 0 or decoded["after"] < 0
                    or decoded["after"] > decoded["watermark"]):
                raise StateStoreError("INVALID_INPUT", 400)
            watermark, after = decoded["watermark"], decoded["after"]
        else:
            with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
                cur.execute("SELECT COALESCE(MAX(e.sequence),0) AS watermark "
                            "FROM s03.effect_event e JOIN s03.effect_allowance a USING(effect_id) "
                            "WHERE a.job_id=%s AND a.parent_operation_id=%s AND a.parent_input_hash=%s "
                            "AND e.action='begin'", (request["job_id"], request["operation_id"],
                                                       request["input_hash"]))
                watermark = cur.fetchone()["watermark"]
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT a.*,b.sequence AS begin_sequence FROM s03.effect_allowance a "
                        "JOIN LATERAL (SELECT MIN(sequence) AS sequence FROM s03.effect_event "
                        "WHERE effect_id=a.effect_id AND action='begin') b ON b.sequence IS NOT NULL "
                        "WHERE a.job_id=%s AND a.parent_operation_id=%s AND a.parent_input_hash=%s "
                        "AND b.sequence<=%s AND b.sequence>%s ORDER BY b.sequence LIMIT %s",
                        (request["job_id"], request["operation_id"], request["input_hash"],
                         watermark, after, request["limit"] + 1))
            rows = cur.fetchall()
        next_cursor = None
        if len(rows) > request["limit"]:
            rows = rows[:request["limit"]]
            if not self.permit_key:
                raise StateStoreError("PERMIT_KEY_UNAVAILABLE", 503)
            next_cursor = _encode_signed_cursor({"kind": "job-effects", **scope,
                                                 "watermark": watermark,
                                                 "after": rows[-1]["begin_sequence"]}, self.permit_key,
                                                namespace="job-effects-v1")
        reply = {"effects": [_effect_view(row) for row in rows]}
        if next_cursor:
            reply["next_cursor"] = next_cursor
        return reply

    def record_effect(self, request: dict[str, Any], principal: dict[str, str]) -> dict[str, Any]:
        effect_id, result_id = request["effect_id"], request["result_id"]
        request_hash = digest(request)
        refs = {(item["asset_id"], item["revision"], item["sha256"])
                for item in request["outcome"]["evidence"]}
        verified = _verify_pin_receipts(request.get("asset_pin_receipts", []), self.pin_keys)
        if not refs.issubset(verified):
            raise StateStoreError("ASSET_PIN_REQUIRED", 409)
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT * FROM s03.effect_allowance WHERE effect_id=%s", (effect_id,))
            snapshot = cur.fetchone()
            if not snapshot:
                raise StateStoreError("EFFECT_NOT_FOUND", 404)
            resource_key = snapshot["resource_kind"] + ":" + snapshot["resource_id"]
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        ("effect-result:" + result_id,))
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (resource_key,))
            cur.execute("SELECT * FROM s03.effect_allowance WHERE effect_id=%s FOR UPDATE", (effect_id,))
            row = cur.fetchone()
            if (not row or row["operation_id"] != request["operation_id"]
                    or row["input_hash"].strip() != request["input_hash"]):
                raise StateStoreError("INPUT_CONFLICT", 409)
            if principal["role"] != row["executor_role"] or principal["subject"] != row["executor_identity"]:
                raise StateStoreError("EFFECT_EXECUTOR_MISMATCH", 403)
            cur.execute("SELECT effect_id,request_hash,reply FROM s03.effect_event "
                        "WHERE request->>'result_id'=%s ORDER BY sequence DESC LIMIT 1 FOR SHARE",
                        (result_id,))
            prior = cur.fetchone()
            if prior:
                if prior["effect_id"] != effect_id or prior["request_hash"].strip() != request_hash:
                    raise StateStoreError("INPUT_CONFLICT", 409)
                return _terminal_effect_reply(prior["reply"])
            if row["state"] not in {"consumed", "recorded", "reconciled"}:
                raise StateStoreError("EFFECT_NOT_CONSUMED", 409)
            cur.execute("SELECT * FROM s03.claim_binding WHERE binding_id=%s FOR UPDATE",
                        (row["grant_binding_id"],))
            binding = cur.fetchone()
            cur.execute("SELECT fence FROM s03.resource_fence WHERE kind=%s AND resource_id=%s FOR UPDATE",
                        (row["resource_kind"], row["resource_id"]))
            current_fence = cur.fetchone()
            cur.execute("SELECT clock_timestamp() AS now")
            now = cur.fetchone()["now"]
            active = (binding and binding["state"] == "active" and binding["not_after"] > now
                      and current_fence and current_fence["fence"] == row["resource_fence"]
                      and binding["resource_fence"] == row["resource_fence"])
            audit_id = "audit-effect-" + uuid.uuid4().hex
            if row["state"] == "consumed" and active:
                cur.execute("UPDATE s03.effect_allowance SET state='recorded',outcome=%s,result_id=%s,recorded_at=%s "
                            "WHERE effect_id=%s RETURNING *",
                            (_jsonb(request["outcome"]), result_id, now, effect_id))
                updated = cur.fetchone()
                reply = {"state": "applied", "effect": _effect_view(updated), "audit_id": audit_id}
                self._record_effect_event(cur, updated, "record", request, reply, principal)
                return reply
            reply = {"state": "late_evidence", "effect_id": effect_id, "audit_id": audit_id}
            self._record_effect_event(cur, row, "late_evidence", request, reply, principal)
            return reply

    def reconcile_effect(self, request: dict[str, Any], principal: dict[str, str]) -> dict[str, Any]:
        evidence_refs = {(item["asset_id"], item["revision"], item["sha256"])
                         for item in request["evidence"]}
        verified = _verify_pin_receipts(request.get("asset_pin_receipts", []), self.pin_keys)
        if not evidence_refs.issubset(verified):
            raise StateStoreError("ASSET_PIN_REQUIRED", 409)
        decision_id = request["decision_id"]
        request_hash = digest(request)
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT * FROM s03.effect_allowance WHERE effect_id=%s", (request["effect_id"],))
            snapshot = cur.fetchone()
            if not snapshot:
                raise StateStoreError("EFFECT_NOT_FOUND", 404)
            resource_key = snapshot["resource_kind"] + ":" + snapshot["resource_id"]
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        ("effect-decision:" + decision_id,))
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (resource_key,))
            cur.execute("SELECT * FROM s03.effect_allowance WHERE effect_id=%s FOR UPDATE",
                        (request["effect_id"],))
            row = cur.fetchone()
            if (not row or row["operation_id"] != request["operation_id"]
                    or row["input_hash"].strip() != request["input_hash"]):
                raise StateStoreError("INPUT_CONFLICT", 409)
            cur.execute("SELECT effect_id,request_hash,reply FROM s03.effect_event "
                        "WHERE request->>'decision_id'=%s ORDER BY sequence DESC LIMIT 1 FOR SHARE",
                        (decision_id,))
            prior = cur.fetchone()
            if prior:
                if prior["effect_id"] != row["effect_id"] or prior["request_hash"].strip() != request_hash:
                    raise StateStoreError("INPUT_CONFLICT", 409)
                return _terminal_effect_reply(prior["reply"])
            if row["state"] not in {"consumed", "recorded"}:
                raise StateStoreError("EFFECT_NOT_RECONCILABLE", 409)
            if row["state"] == "recorded" and row["outcome"].get("state") != "unknown":
                raise StateStoreError("EFFECT_NOT_UNKNOWN", 409)
            cur.execute("SELECT * FROM s03.claim_binding WHERE binding_id=%s FOR UPDATE",
                        (row["grant_binding_id"],))
            binding = cur.fetchone()
            cur.execute("SELECT fence FROM s03.resource_fence WHERE kind=%s AND resource_id=%s FOR UPDATE",
                        (row["resource_kind"], row["resource_id"]))
            fence = cur.fetchone()
            cur.execute("SELECT clock_timestamp() AS now")
            now = cur.fetchone()["now"]
            original_active = (binding and binding["state"] == "active" and binding["not_after"] > now
                               and fence and fence["fence"] == row["resource_fence"]
                               and binding["resource_fence"] == row["resource_fence"])
            if original_active:
                raise StateStoreError("EFFECT_GRANT_STILL_ACTIVE", 409)
            audit_id = "audit-reconcile-" + uuid.uuid4().hex
            if request["decision"] == "inconclusive":
                reply = {"effect": _effect_view(row), "audit_id": audit_id}
                self._record_effect_event(cur, row, "reconcile", request, reply, principal)
                return reply
            cur.execute("UPDATE s03.effect_allowance SET state='reconciled',decision=%s,evidence=%s,audit_id=%s "
                        "WHERE effect_id=%s RETURNING *",
                        (request["decision"], _jsonb(request["evidence"]), audit_id, row["effect_id"]))
            updated = cur.fetchone()
            reply = {"effect": _effect_view(updated), "audit_id": audit_id}
            self._record_effect_event(cur, updated, "reconcile", request, reply, principal)
            return reply

    def use_effect(self, request: dict[str, Any], principal: dict[str, str]) -> dict[str, Any]:
        permit = request["permit"]
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT * FROM s03.effect_allowance WHERE effect_id=%s", (permit["effect_id"],))
            snapshot = cur.fetchone()
            if not snapshot:
                raise StateStoreError("EFFECT_NOT_FOUND", 404)
            resource_key = snapshot["resource_kind"] + ":" + snapshot["resource_id"]
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (resource_key,))
            cur.execute("SELECT * FROM s03.effect_allowance WHERE effect_id=%s FOR UPDATE",
                        (permit["effect_id"],))
            row = cur.fetchone()
            if not row or (row["operation_id"], row["input_hash"].strip(), row["kind"], row["step"], row["step_index"]) != (
                    request["operation_id"], request["input_hash"], request["kind"], request["step"], request["step_index"]):
                raise StateStoreError("INPUT_CONFLICT", 409)
            expected_fields = (row["operation_id"], row["input_hash"].strip(), row["grant_binding_id"],
                               row["resource_fence"], row["executor_role"], row["executor_identity"],
                               utc_text(row["permit_not_after"]))
            actual_fields = (permit["operation_id"], permit["input_hash"], permit["grant_binding_id"],
                             permit["resource_fence"], permit["executor_role"], permit["executor_identity"],
                             permit["not_after"])
            if expected_fields != actual_fields:
                raise StateStoreError("INPUT_CONFLICT", 409)
            expected_token = self._permit_token(row)
            if (not hmac.compare_digest(hashlib.sha256(permit["permit_token"].encode()).hexdigest(),
                                        row["permit_token_hash"].strip())
                    or not hmac.compare_digest(permit["permit_token"], expected_token)):
                raise StateStoreError("INVALID_PERMIT", 403)
            if principal["role"] != row["executor_role"] or principal["subject"] != row["executor_identity"]:
                raise StateStoreError("EFFECT_EXECUTOR_MISMATCH", 403)
            cur.execute("SELECT * FROM s03.claim_binding WHERE binding_id=%s FOR UPDATE",
                        (row["grant_binding_id"],))
            binding = cur.fetchone()
            cur.execute("SELECT fence FROM s03.resource_fence WHERE kind=%s AND resource_id=%s FOR UPDATE",
                        (row["resource_kind"], row["resource_id"]))
            current_fence = cur.fetchone()
            cur.execute("SELECT clock_timestamp() AS now")
            now = cur.fetchone()["now"]
            if (not binding or binding["state"] != "active" or binding["not_after"] <= now
                    or row["permit_not_after"] <= now or not current_fence
                    or current_fence["fence"] != row["resource_fence"]
                    or binding["resource_fence"] != row["resource_fence"]):
                raise StateStoreError("STALE_CLAIM", 409)
            if row["state"] != "prepared":
                raise StateStoreError("EFFECT_ALREADY_CONSUMED", 409)
            consume_request = request
            if request["kind"] == "publish_send":
                if request["step"] not in {"max_send", "telegram_send"}:
                    raise StateStoreError("PUBLISH_SEND_STEP_UNSUPPORTED", 409)
                admission = self._admit_new_send()
                consume_request = {**request, "storage_admission": admission}
            cur.execute("UPDATE s03.effect_allowance SET state='consumed',consumed_at=%s "
                        "WHERE effect_id=%s RETURNING *", (now, row["effect_id"]))
            consumed = cur.fetchone()
            reply = {"state": "granted_once", "effect_id": row["effect_id"], "consumed_at": utc_text(now)}
            self._record_effect_event(cur, consumed, "consume", consume_request, reply, principal)
            return reply

    def read(self, resource: dict[str, str], revision: int | None = None) -> dict[str, Any]:
        """Read the current resource head or one exact historical revision."""
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            if revision is None:
                cur.execute("SELECT kind,resource_id,revision,record_hash,record,updated_at FROM s03.resource_head WHERE kind=%s AND resource_id=%s",
                            (resource["kind"], resource["id"]))
            else:
                cur.execute("SELECT kind,resource_id,revision,record_hash,record,updated_at FROM s03.resource_revision WHERE kind=%s AND resource_id=%s AND revision=%s",
                            (resource["kind"], resource["id"], revision))
            row = cur.fetchone()
        return {"state": "found", "entry": _record_to_entry(row)} if row else {"state": "missing"}

    def inspect_command(self, command_id: str, principal: dict[str, str]) -> dict[str, Any]:
        """Read the command receipt visible to its original principal."""
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT principal_role,principal_subject,receipt FROM s03.command_receipt WHERE command_id=%s",
                        (command_id,))
            row = cur.fetchone()
        if not row:
            return {"state": "missing"}
        if row["principal_role"] != principal["role"] or row["principal_subject"] != principal["subject"]:
            raise StateStoreError("ACCESS_DENIED", 403)
        return {"state": "applied", "receipt": row["receipt"]}

    def list(self, kind: str, limit: int, cursor: str | None) -> dict[str, Any]:
        after = ""
        if cursor:
            decoded = _decode_cursor(cursor, kind="resource")
            if decoded.get("resource_kind") != kind or not isinstance(decoded.get("id"), str):
                raise StateStoreError("INVALID_INPUT", 400)
            after = decoded["id"]
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT kind,resource_id,revision,record_hash,record,updated_at FROM s03.resource_head WHERE kind=%s AND resource_id>%s ORDER BY resource_id LIMIT %s",
                        (kind, after, limit + 1))
            rows = cur.fetchall()
        next_cursor = None
        if len(rows) > limit:
            rows = rows[:limit]
            next_cursor = _encode_cursor({"kind": "resource", "resource_kind": kind,
                                          "id": rows[-1]["resource_id"]})
        reply = {"entries": [_record_to_entry(row) for row in rows]}
        if next_cursor:
            reply["next_cursor"] = next_cursor
        return reply

    def schedule_page(self, kind, limit, cursor, token_hash):
        """Page by time and resource ID at an immutable, per-credential audit watermark."""
        key = bytes.fromhex(token_hash)
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            if cursor:
                try:
                    data = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
                    tag, raw = data[:16], data[16:]
                    if not hmac.compare_digest(tag, hmac.digest(key, raw, "sha256")[:16]):
                        raise ValueError()
                    ckind, boundary, after_time, after_id = json.loads(raw)
                    if ckind != kind:
                        raise ValueError()
                except (TypeError, ValueError, UnicodeError):
                    raise StateStoreError("INVALID_INPUT", 400) from None
            else:
                cur.execute("SELECT pg_advisory_xact_lock_shared(hashtextextended('recipe-planning', 0))")
                cur.execute("SELECT COALESCE(max(sequence),0) AS boundary FROM s03.audit_event WHERE kind=%s", (kind,))
                boundary = cur.fetchone()["boundary"]
                after_time, after_id = "-infinity", ""
            time_field = "schedule_at" if kind == "slot" else "expires_at"
            cur.execute("WITH latest AS (SELECT DISTINCT ON (r.resource_id) r.* FROM s03.resource_revision r "
                        "JOIN s03.audit_event a ON a.command_id=r.command_id AND a.kind=r.kind AND a.resource_id=r.resource_id "
                        "WHERE r.kind=%s AND a.action='state_write' AND a.sequence<=%s ORDER BY r.resource_id,r.revision DESC) "
                        "SELECT * FROM latest WHERE (%s<>'slot' OR record->>'publication_type'='recipe') AND "
                        "((record->>%s)::timestamptz,resource_id)>(%s::timestamptz,%s) "
                        "ORDER BY (record->>%s)::timestamptz,resource_id LIMIT %s",
                        (kind,boundary,kind,time_field,after_time,after_id,time_field,limit+1))
            rows = cur.fetchall()
        reply = {"entries": [_record_to_entry(row) for row in rows[:limit]]}
        if len(rows) > limit:
            last = rows[limit-1]
            raw = canonical([kind,boundary,last["record"][time_field],last["resource_id"]])
            reply["next_cursor"] = base64.urlsafe_b64encode(hmac.digest(key,raw,"sha256")[:16]+raw).decode().rstrip("=")
        return reply

    def write(self, request: dict[str, Any], principal: dict[str, str]) -> dict[str, Any]:
        """Atomically persist authorized state changes, audit rows, and outbox events.

        ``command_id`` is replay-safe only for the same principal and exact
        request hash. Conflicts, stale revisions, and failed authorization raise
        ``StateStoreError``; normalizer writes are fenced against their acknowledged
        input task. Other service-write paths require their own scope checks.
        """
        actor = request["actor"]
        role = principal["role"]
        if actor["kind"] == "service":
            if actor["role"] != role or actor["identity"] != principal["subject"]:
                raise StateStoreError("ACCESS_DENIED", 403)
            allowed_kinds = ROLE_KINDS.get(role, set())
        elif role != "S01":
            raise StateStoreError("ACCESS_DENIED", 403)
        else:
            allowed_kinds = PERSON_KINDS.get(actor["role"], set())
        if any(change["kind"] not in allowed_kinds for change in request["changes"]):
            raise StateStoreError("ACCESS_DENIED", 403)
        allowed_tasks = set(next(r for r in _ROLE_RECORDS if r["role"] == role)["tasks"])
        if any(item["envelope"]["task_type"] not in allowed_tasks for item in request["outbox"]):
            raise StateStoreError("ACCESS_DENIED", 403)
        command_hash = _command_hash(request)
        if not hmac.compare_digest(command_hash, request["command_hash"]):
            raise StateStoreError("HASH_MISMATCH", 400)
        if len({(c["kind"], c["id"]) for c in request["changes"]}) != len(request["changes"]):
            raise StateStoreError("INVALID_INPUT", 400)

        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        ("command:" + request["command_id"],))
            actor_key = (role, principal["subject"])
            cur.execute("SELECT command_hash,principal_role,principal_subject,receipt FROM s03.command_receipt WHERE command_id=%s FOR UPDATE",
                        (request["command_id"],))
            prior = cur.fetchone()
            if prior:
                if (prior["principal_role"], prior["principal_subject"]) != actor_key:
                    raise StateStoreError("ACCESS_DENIED", 403)
                if prior["command_hash"].strip() != command_hash:
                    raise StateStoreError("INPUT_CONFLICT", 409)
                return prior["receipt"]

            if any(c["kind"] in {"reserve", "slot"} for c in request["changes"]):
                # Order all reserve/slot writers before both resource fences and the read snapshot.
                cur.execute("SELECT pg_advisory_xact_lock(hashtextextended('recipe-planning', 0))")
            deadline = None
            if actor["kind"] == "service":
                deadline = _authorize_worker_write(cur, request, principal, self.model_policies)

            verified_asset_refs = _verify_pin_receipts(request.get("asset_pin_receipts", []), self.pin_keys)

            if role == "S02" and actor["kind"] == "service":
                event, = request["outbox"]
                if not _asset_keys(event["envelope"]["payload"], max_refs=256).issubset(verified_asset_refs):
                    raise StateStoreError("ASSET_PIN_REQUIRED")
            changes = sorted(request["changes"], key=lambda item: (item["kind"], item["id"]))
            current_rows: dict[tuple[str, str], dict[str, Any] | None] = {}
            for change in changes:
                cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                            (change["kind"] + ":" + change["id"],))
                cur.execute("SELECT kind,resource_id,revision,record_hash,record,updated_at FROM s03.resource_head WHERE kind=%s AND resource_id=%s FOR UPDATE",
                            (change["kind"], change["id"]))
                current = cur.fetchone()
                current_rows[(change["kind"], change["id"])] = current
                retained = _asset_keys(current["record"]) if current else set()
                if not (_asset_keys(change["record"]) - retained).issubset(verified_asset_refs):
                    raise StateStoreError("ASSET_PIN_REQUIRED", 409)
                actual = current["revision"] if current else 0
                if actual != change["expected_revision"]:
                    raise StateStoreError("REVISION_CONFLICT", 409)
                if role == "S08" and deadline is not None:
                    if not current:
                        raise StateStoreError("REVISION_CONFLICT", 409)
                    if change["kind"] == "workflow":
                        old = current["record"]
                        if (old["stage"] != "normalize" or old["state"] not in {"running", "ready"}
                                or old["policy_hash"] != change["record"]["policy_hash"]):
                            raise StateStoreError("REVISION_CONFLICT", 409)

            committed_at = datetime.now(timezone.utc)
            audit_id = "audit-" + uuid.uuid4().hex
            if role in {"S19", "S20"}:
                from recipe_planning import tagged
                audit_id = tagged("audit-plan-", request["command_id"])
            if role == "S02" and actor["kind"] == "service":
                from recipe_planning import tagged
                audit_id = tagged("audit-recipe-advance-", request["command_id"])
            resource_receipts = []
            for change in changes:
                key = (change["kind"], change["id"])
                revision = change["expected_revision"] + 1
                record = change["record"]
                if change["kind"] == "recipe" and record.get("revision") != revision:
                    raise StateStoreError("INVARIANT_VIOLATION", 409)
                record_hash = digest(record)
                entry = {"kind": change["kind"], "id": change["id"], "revision": revision,
                         "record_hash": record_hash, "updated_at": utc_text(committed_at),
                         "record": record}
                _validate_schema(entry, "CoreStateEntry")
                current = current_rows[key]
                if current:
                    cur.execute("UPDATE s03.resource_head SET revision=%s,record_hash=%s,record=%s,updated_at=%s WHERE kind=%s AND resource_id=%s",
                                (revision, record_hash, _jsonb(record), committed_at, *key))
                else:
                    cur.execute("INSERT INTO s03.resource_head(kind,resource_id,revision,record_hash,record,updated_at) VALUES(%s,%s,%s,%s,%s,%s)",
                                (*key, revision, record_hash, _jsonb(record), committed_at))
                cur.execute("INSERT INTO s03.resource_revision(kind,resource_id,revision,record_hash,record,updated_at,command_id,audit_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
                            (*key, revision, record_hash, _jsonb(record), committed_at, request["command_id"], audit_id))
                resource_receipts.append({"resource": {"kind": change["kind"], "id": change["id"]},
                                          "revision": revision, "record_hash": record_hash})
                details_hash = digest({"command_id": request["command_id"], "mutation": change,
                                       "result_revision": revision, "result_hash": record_hash})
                evidence = _collect_evidence(record)
                cur.execute("INSERT INTO s03.audit_event(audit_id,action_id,command_id,actor,kind,resource_id,action,at,trace_id,details_hash,evidence) VALUES(%s,%s,%s,%s,%s,%s,'state_write',%s,%s,%s,%s)",
                            (audit_id, request["command_id"], request["command_id"], _jsonb(actor),
                             *key, committed_at, request["trace_id"], details_hash, _jsonb(evidence)))

            event_ids = []
            for item in request["outbox"]:
                _validate_schema(item, "CoreOutboxJob")
                cur.execute("SELECT event_id,idempotency_key,envelope FROM s03.outbox_event WHERE event_id=%s OR idempotency_key=%s FOR UPDATE",
                            (item["event_id"], item["idempotency_key"]))
                existing = cur.fetchone()
                if existing:
                    if (existing["event_id"] != item["event_id"]
                            or existing["idempotency_key"] != item["idempotency_key"]
                            or existing["envelope"] != item["envelope"]):
                        raise StateStoreError("INPUT_CONFLICT", 409)
                    raise StateStoreError("INPUT_CONFLICT", 409)
                cur.execute("INSERT INTO s03.outbox_event(event_id,idempotency_key,kind,resource_id,envelope,available_at,priority) VALUES(%s,%s,%s,%s,%s,%s,%s)",
                            (item["event_id"], item["idempotency_key"], item["resource"]["kind"],
                             item["resource"]["id"], _jsonb(item["envelope"]),
                             _parse_utc(item["available_at"]), item["priority"]))
                event_ids.append(item["event_id"])

            receipt = {"command_id": request["command_id"], "command_hash": command_hash,
                       "audit_id": audit_id, "committed_at": utc_text(committed_at),
                       "resources": resource_receipts, "outbox_event_ids": event_ids}
            _validate_schema(receipt, "CoreCommitReceipt")
            cur.execute("INSERT INTO s03.command_receipt(command_id,command_hash,principal_role,principal_subject,actor,receipt,committed_at) VALUES(%s,%s,%s,%s,%s,%s,%s)",
                        (request["command_id"], command_hash, role, principal["subject"],
                         _jsonb(actor), _jsonb(receipt), committed_at))
            if deadline is not None:
                cur.execute("SELECT clock_timestamp() AS now")
                if cur.fetchone()["now"] >= deadline:
                    raise StateStoreError("STALE_CLAIM", 409)
            return receipt

    def read_audit(self, resource: dict[str, str], limit: int, cursor: str | None) -> dict[str, Any]:
        after = 0
        if cursor:
            decoded = _decode_cursor(cursor, kind="audit")
            if isinstance(decoded.get("sequence"), bool) or not isinstance(decoded.get("sequence"), int):
                raise StateStoreError("INVALID_INPUT", 400)
            after = decoded["sequence"]
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT sequence,audit_id,action_id,actor,kind,resource_id,action,at,trace_id,details_hash,evidence FROM s03.audit_event WHERE kind=%s AND resource_id=%s AND sequence>%s ORDER BY sequence LIMIT %s",
                        (resource["kind"], resource["id"], after, limit + 1))
            rows = cur.fetchall()
        next_cursor = None
        if len(rows) > limit:
            rows = rows[:limit]
            next_cursor = _encode_cursor({"kind": "audit", "sequence": rows[-1]["sequence"]})
        entries = [{"audit_id": r["audit_id"], "action_id": r["action_id"], "actor": r["actor"],
                    "resource": {"kind": r["kind"], "id": r["resource_id"]}, "action": r["action"],
                    "at": utc_text(r["at"]), "trace_id": r["trace_id"],
                    "details_hash": r["details_hash"].strip(), "evidence": r["evidence"]} for r in rows]
        reply = {"entries": entries}
        if next_cursor:
            reply["next_cursor"] = next_cursor
        return reply

    def read_outbox(self, limit: int, cursor: str | None) -> dict[str, Any]:
        after = 0
        if cursor:
            decoded = _decode_cursor(cursor, kind="outbox")
            if not isinstance(decoded.get("position"), int):
                raise StateStoreError("INVALID_INPUT", 400)
            after = decoded["position"]
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT position,event_id,idempotency_key,kind,resource_id,envelope,available_at,priority,committed_at,acked_at FROM s03.outbox_event WHERE position>%s ORDER BY position LIMIT %s",
                        (after, limit + 1))
            rows = cur.fetchall()
        next_cursor = None
        if len(rows) > limit:
            rows = rows[:limit]
            next_cursor = _encode_cursor({"kind": "outbox", "position": rows[-1]["position"]})
        entries = [{"job": {"event_id": r["event_id"], "idempotency_key": r["idempotency_key"],
                             "resource": {"kind": r["kind"], "id": r["resource_id"]},
                             "envelope": r["envelope"], "available_at": utc_text(r["available_at"]),
                             "priority": r["priority"]}, "committed_at": utc_text(r["committed_at"]),
                    "position": r["position"]}
                   for r in rows]
        reply = {"entries": entries}
        if next_cursor:
            reply["next_cursor"] = next_cursor
        return reply

    def inspect_outbox(self, event_id: str) -> dict[str, Any]:
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT position,event_id,idempotency_key,kind,resource_id,envelope,available_at,priority,committed_at,acked_at FROM s03.outbox_event WHERE event_id=%s",
                        (event_id,))
            row = cur.fetchone()
        if not row:
            return {"state": "missing"}
        job = {"event_id": row["event_id"], "idempotency_key": row["idempotency_key"],
               "resource": {"kind": row["kind"], "id": row["resource_id"]},
               "envelope": row["envelope"], "available_at": utc_text(row["available_at"]),
               "priority": row["priority"]}
        entry = {"job": job, "committed_at": utc_text(row["committed_at"]), "position": row["position"]}
        return {"state": "found", "entry": entry}

    def ack_outbox(self, request: dict[str, Any]) -> dict[str, Any]:
        with self.connection_factory() as conn, conn.cursor(row_factory=_dict_row()) as cur:
            cur.execute("SELECT event_id,idempotency_key,envelope,acked_at,ack_job_id,ack_input_hash FROM s03.outbox_event WHERE event_id=%s FOR UPDATE",
                        (request["event_id"],))
            row = cur.fetchone()
            if not row:
                raise StateStoreError("RESOURCE_NOT_FOUND", 404)
            if (row["idempotency_key"] != request["idempotency_key"]
                    or row["envelope"].get("job_id") != request["job_id"]
                    or row["envelope"].get("input_hash") != request["input_hash"]):
                raise StateStoreError("INPUT_CONFLICT", 409)
            acked_at = row["acked_at"] or datetime.now(timezone.utc)
            if not row["acked_at"]:
                cur.execute("UPDATE s03.outbox_event SET acked_at=%s,ack_job_id=%s,ack_input_hash=%s WHERE event_id=%s",
                            (acked_at, request["job_id"], request["input_hash"], request["event_id"]))
            elif (row["ack_job_id"], row["ack_input_hash"]) != (request["job_id"], request["input_hash"]):
                raise StateStoreError("INPUT_CONFLICT", 409)
            return {"event_id": request["event_id"], "job_id": request["job_id"],
                    "acked_at": utc_text(acked_at)}


def _dict_row():
    from psycopg.rows import dict_row
    return dict_row


def _jsonb(value: Any):
    from psycopg.types.json import Jsonb
    return Jsonb(value)


def _parse_utc(value: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise StateStoreError("INVALID_INPUT", 400) from None
    if result.tzinfo is None:
        raise StateStoreError("INVALID_INPUT", 400)
    return result.astimezone(timezone.utc)


def _command_hash(request: dict[str, Any]) -> str:
    value = json.loads(canonical(request))
    value.pop("command_hash", None)
    for receipt in value.get("asset_pin_receipts", []):
        receipt.pop("signature", None)
    return digest(value)


def _collect_evidence(value: Any, max_refs=64) -> list[dict[str, Any]]:
    result: dict[tuple[str, int, str], dict[str, Any]] = {}
    def visit(node: Any) -> None:
        if isinstance(node, dict):
            if set(node) == {"asset_id", "revision", "sha256"}:
                key = (node["asset_id"], node["revision"], node["sha256"])
                result[key] = node
            else:
                for child in node.values():
                    visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)
    visit(value)
    if len(result) > max_refs:
        raise StateStoreError("INVALID_INPUT", 400)
    return list(result.values())


def _asset_keys(record, max_refs=64):
    return {(ref["asset_id"], ref["revision"], ref["sha256"]) for ref in _collect_evidence(record, max_refs)}


def _verify_pin_receipts(receipts: Any, pin_keys: dict[str, Any]) -> set[tuple[str, int, str]]:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if not isinstance(receipts, list):
        raise StateStoreError("INVALID_INPUT", 400)
    verified = set()
    for receipt in receipts:
        _validate_schema(receipt, "CoreAssetPinReply")
        key = pin_keys.get(receipt["key_id"])
        if (receipt["issuer"] != "artifact-store" or key is None
                or not isinstance(key, Ed25519PublicKey)):
            raise StateStoreError("ASSET_PIN_INVALID", 409)
        signed = dict(receipt)
        signature_text = signed.pop("signature")
        try:
            signature = base64.urlsafe_b64decode(signature_text + "=" * (-len(signature_text) % 4))
            key.verify(signature, canonical(signed))
        except (ValueError, InvalidSignature):
            raise StateStoreError("ASSET_PIN_INVALID", 409) from None
        asset = receipt["pin"]["asset"]
        verified.add((asset["asset_id"], asset["revision"], asset["sha256"]))
    return verified


_SCHEMA_ROOT: dict[str, Any] | None = None
_ROLE_RECORDS: list[dict[str, Any]] = []


def _validate_schema(value: Any, name: str) -> None:
    if _SCHEMA_ROOT is None:
        raise RuntimeError("S03_SCHEMA_VALIDATOR_UNINITIALIZED")
    validator = Draft202012Validator({"$ref": f"#/$defs/{name}", "$defs": _SCHEMA_ROOT["$defs"]},
                                     format_checker=FormatChecker())
    if any(validator.iter_errors(value)):
        raise StateStoreError("INVALID_INPUT", 400)


def _authorize_read(principal: dict[str, str], kind: str) -> None:
    role = principal["role"]
    if role != "S02" and kind not in ROLE_KINDS.get(role, set()):
        raise StateStoreError("ACCESS_DENIED", 403)


def create_app(*, store: PostgresStateStore, credentials: list[dict[str, Any]],
               contract_dir: Path | None = None) -> FastAPI:
    global _SCHEMA_ROOT, _ROLE_RECORDS
    directory = contract_dir or Path(__file__).parent / "contracts/recipes-v1/specs/integration"
    handoffs, openapi, schemas = _load_contract(directory)
    _SCHEMA_ROOT = schemas
    _ROLE_RECORDS = [{"role": role, "tasks": record.get("may_write_outbox_for", [])}
                     for role, record in handoffs["roles"].items()]
    principal_by_hash = _load_credentials(credentials, handoffs, allow_schedule_reader=True)
    operations = {
        (method.upper(), path): operation
        for path, path_item in openapi["paths"].items()
        for method, operation in path_item.items()
        if operation.get("x-provider") == "S03" and operation.get("operationId") in SUPPORTED
    }
    app = FastAPI(title="Recept S03 State Store", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.supported_operations = tuple(sorted(op["operationId"] for op in operations.values()))
    app.state.missing_operations = sorted(
        operation["operationId"] for path_item in openapi["paths"].values()
        for operation in path_item.values()
        if operation.get("x-provider") == "S03" and operation.get("operationId") not in SUPPORTED
    )

    async def dispatch(request: Request) -> JSONResponse:
        operation = operations.get((request.method, request.url.path))
        if not operation:
            return JSONResponse({"code": "OPERATION_UNAVAILABLE", "category": "dependency",
                                 "message": "Operation is not implemented.", "recovery": "operator"}, status_code=501)
        if (request.headers.get("X-Recept-Contract") != CONTRACT_VERSION
                or request.headers.get("X-Recept-Contract-SHA256") != CONTRACT_SHA256):
            return JSONResponse({"code": "CONTRACT_MISMATCH", "category": "validation",
                                 "message": "Contract version or digest does not match.",
                                 "recovery": "fix_input"}, status_code=412)
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer ") or not auth[7:] or any(c.isspace() for c in auth[7:]):
            return JSONResponse({"code": "AUTH_REQUIRED", "category": "auth",
                                 "message": "A valid service credential is required.",
                                 "recovery": "operator"}, status_code=401)
        token_hash = hashlib.sha256(auth[7:].encode("utf-8")).hexdigest()
        principal = next((entry for key, entry in principal_by_hash.items()
                          if hmac.compare_digest(key, token_hash)), None)
        if principal is None or principal["role"] not in operation.get("x-callers", []):
            return JSONResponse({"code": "ACCESS_DENIED", "category": "auth",
                                 "message": "The service role cannot call this operation.",
                                 "recovery": "operator"}, status_code=403)
        try:
            raw = await request.body()
            if len(raw) > MAX_BODY_BYTES:
                raise StateStoreError("REQUEST_TOO_LARGE", 413)
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise StateStoreError("INVALID_INPUT", 400)
            schema_ref = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
            schema_name = schema_ref.rsplit("/", 1)[-1]
            _validate_schema(payload, schema_name)
            op_id = operation["operationId"]
            schedule_reader = principal.get("access") == "recipe-schedule-read"
            if schedule_reader and (op_id != "state.list" or payload.get("kind") not in {"reserve", "slot"}):
                raise StateStoreError("ACCESS_DENIED", 403)
            if op_id == "state.read":
                _authorize_read(principal, payload["resource"]["kind"])
                reply = store.read(payload["resource"], payload.get("revision"))
            elif op_id == "state.list":
                if schedule_reader:
                    reply = store.schedule_page(payload["kind"],payload["limit"],payload.get("cursor"),token_hash)
                else:
                    _authorize_read(principal, payload["kind"])
                    reply = store.list(payload["kind"], payload["limit"], payload.get("cursor"))
            elif op_id == "state.inspect_command":
                reply = store.inspect_command(payload["command_id"], principal)
            elif op_id == "state.bind_claim":
                reply = store.bind_claim(payload, principal)
            elif op_id == "state.inspect_binding":
                reply = store.inspect_binding(payload["resource"], payload["binding_id"])
            elif op_id == "state.renew_claim":
                reply = store.renew_claim(payload, principal)
            elif op_id == "state.revoke_claim":
                reply = store.revoke_claim(payload, principal)
            elif op_id == "state.begin_effect":
                reply = store.begin_effect(payload, principal)
            elif op_id == "state.inspect_effect":
                reply = store.inspect_effect(payload["effect_id"], payload["operation_id"])
            elif op_id == "state.inspect_job_effects":
                reply = store.inspect_job_effects(payload)
            elif op_id == "state.record_effect":
                reply = store.record_effect(payload, principal)
            elif op_id == "state.reconcile_effect":
                reply = store.reconcile_effect(payload, principal)
            elif op_id == "state.use_effect":
                reply = store.use_effect(payload, principal)
            elif op_id == "state.write":
                reply = store.write(payload, principal)
            elif op_id == "state.read_audit":
                _authorize_read(principal, payload["resource"]["kind"])
                reply = store.read_audit(payload["resource"], payload["limit"], payload.get("cursor"))
            elif op_id == "state.read_outbox":
                reply = store.read_outbox(payload["limit"], payload.get("cursor"))
            elif op_id == "state.inspect_outbox":
                reply = store.inspect_outbox(payload["event_id"])
            elif op_id == "state.ack_outbox":
                reply = store.ack_outbox(payload)
            else:
                raise StateStoreError("OPERATION_UNAVAILABLE", 501)
            response_ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
            _validate_schema(reply, response_ref.rsplit("/", 1)[-1])
            return JSONResponse(reply)
        except StateStoreError as exc:
            category = "validation" if exc.status == 400 else "conflict"
            if exc.status == 403:
                category = "auth"
            if exc.status == 413:
                category = "validation"
            if exc.status in (501, 503):
                category = "dependency"
            recovery = "inspect" if exc.status == 503 or exc.code in (
                "REVISION_CONFLICT", "STALE_CLAIM", "STALE_FENCE", "EFFECT_ALREADY_CONSUMED") else "fix_input"
            if exc.code.startswith("STORAGE_ADMISSION_"):
                from storage_admission import storage_admission_recovery
                recovery = storage_admission_recovery(exc.code)
                category = "policy" if recovery == "wait" else "dependency"
            if exc.code in ("CLAIM_BARRIER_UNAVAILABLE", "PERMIT_KEY_MISMATCH"):
                recovery = "operator"
            return JSONResponse({"code": exc.code, "category": category,
                                 "message": "The state-store operation was rejected.",
                                 "recovery": recovery},
                                status_code=exc.status)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JSONResponse({"code": "INVALID_INPUT", "category": "validation",
                                 "message": "The request body is not valid JSON.",
                                 "recovery": "fix_input"}, status_code=400)
        except Exception:
            return JSONResponse({"code": "STATE_STORE_FAILURE", "category": "dependency",
                                 "message": "The state-store operation could not be confirmed.",
                                 "recovery": "inspect"}, status_code=503)

    for method, path in operations:
        app.add_api_route(path, dispatch, methods=[method], include_in_schema=False)

    @app.get("/health/live")
    def live():
        return {"state": "live"}

    @app.get("/health/ready")
    def ready():
        if app.state.missing_operations:
            raise HTTPException(status_code=503, detail={"code": "S03_INCOMPLETE",
                                                         "missing_operations": app.state.missing_operations})
        try:
            if not store.ready():
                raise RuntimeError
        except Exception:
            raise HTTPException(status_code=503, detail={"code": "STATE_STORE_NOT_READY"}) from None
        return {"state": "ready", "schema_version": 4}

    return app


def _read_secret(path_var: str) -> bytes:
    data = Path(os.environ[path_var]).read_bytes()
    if not data or b"\x00" in data:
        raise RuntimeError("S03_SECRET_INVALID")
    return data


def main() -> int:
    import psycopg
    import uvicorn
    credentials_doc = json.loads(_read_secret("S03_CREDENTIALS_FILE"))
    if not isinstance(credentials_doc, dict) or set(credentials_doc) != {"credentials"}:
        raise RuntimeError("S03_CREDENTIALS_INVALID")
    dsn = _read_secret("S03_DATABASE_DSN_FILE").decode("utf-8").strip()
    pin_keys_doc = json.loads(_read_secret("S03_PIN_KEYS_FILE"))
    permit_key = _read_secret("S03_PERMIT_KEY_FILE")
    if len(permit_key) < 32:
        raise RuntimeError("S03_PERMIT_KEY_INVALID")
    model_policy_path = os.getenv("S02_MODEL_POLICY_FILE")
    models = {}
    if model_policy_path:
        definition = json.loads(Path(model_policy_path).read_bytes())
        models[digest(definition)] = definition
    store = PostgresStateStore(lambda: psycopg.connect(dsn), model_policies=models, pin_keys=_load_pin_keys(pin_keys_doc),
                               permit_key=permit_key)
    app = create_app(store=store, credentials=credentials_doc["credentials"])
    uvicorn.run(app, host=os.environ.get("S03_HOST", "127.0.0.1"),
                port=int(os.environ.get("S03_PORT", "18003")),
                access_log=False, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
