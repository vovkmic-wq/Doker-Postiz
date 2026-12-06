"""Claim and commit one scoped recipe reserve/calendar task through the Recept APIs."""

import argparse
import hashlib
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from recipe_planning import (
    changes_for_task,
    continuation,
    planning_command_id,
    planning_result,
    reserve_key,
    tagged,
)
from recept_http import ReceptHTTPClient
from recipe_task_contract import _validator
from state_store_service import _command_hash

ROLES = {"S19": ("reserve-worker", "refill-reserve"), "S20": ("planner", "plan")}


def run_one(client, role, worker_id, request_id, journal_path):
    """Resume the same durable claim after restart, including a lost terminal response."""
    task_type = ROLES[role][1]
    identity = (role, worker_id, request_id)
    with closing(sqlite3.connect(journal_path)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS claims (role TEXT, worker TEXT, request_id TEXT, "
            "job_id TEXT NOT NULL, result_id TEXT NOT NULL, PRIMARY KEY(role,worker,request_id))"
        )
        prior = db.execute(
            "SELECT job_id,result_id FROM claims WHERE role=? AND worker=? AND request_id=?",
            identity,
        ).fetchone()
    if prior:
        view = client.post("jobs.inspect", {"by": "job_id", "job_id": prior[0]})
        if view["state"] != "found" or view["job"]["task_type"] != task_type:
            raise ValueError("PLANNING_JOB_REQUIRES_RECONCILIATION")
        job = view["job"]
        if job["state"] == "succeeded":
            if job.get("result_id") != prior[1]:
                raise ValueError("PLANNING_TERMINAL_RESULT_MISMATCH")
            return {"state": "final", "job": job}
        if job["state"] != "running":
            return {"state": job["state"], "job": job}
    claim_body = {"request_id": request_id, "task_types": [task_type], "lease_seconds": 120}
    deadline = time.monotonic() + claim_body["lease_seconds"]
    for _ in range(120):
        claim = client.post("jobs.claim", claim_body)
        if claim.get("state") != "activating":
            break
        poll_ms = claim.get("poll_after_ms", 1000)
        if not isinstance(poll_ms, int) or isinstance(poll_ms, bool) or poll_ms < 0:
            raise ValueError("PLANNING_CLAIM_POLL_INVALID")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError("PLANNING_CLAIM_ACTIVATING")
        time.sleep(min(poll_ms / 1000, 5, remaining))
    else:
        raise ValueError("PLANNING_CLAIM_ACTIVATING")
    if claim.get("state") != "active":
        if claim.get("state") in {"empty", "final"}:
            return claim
        raise ValueError("PLANNING_CLAIM_RESPONSE_INVALID")
    if not _validator("CoreActiveClaim").is_valid(claim):
        raise ValueError("PLANNING_ACTIVE_CLAIM_INVALID")
    env = claim["envelope"]
    proof = claim["proof"]
    grant = claim["grant"]
    if not _validator("TaskEnvelope").is_valid(env):
        raise ValueError("PLANNING_CLAIM_ENVELOPE_INVALID")
    payload_schema = "PrepReserveInput" if role == "S19" else "PrepPlanInput"
    canonical_identity = {
        key: env[key]
        for key in (
            "contract_version", "task_type", "policy_version", "recipe_id",
            "workflow_id", "payload", "effect_plan",
        )
        if key in env
    }
    input_digest = hashlib.sha256(
        json.dumps(canonical_identity, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()
    recipe_id = env.get("recipe_id")
    snapshot_key = "ready" if role == "S19" else "ready_recipes"
    payload = env["payload"]
    snapshots = payload.get(snapshot_key, [])
    resource = ({"kind": "reserve", "id": payload.get("reserve_id")} if role == "S19"
                else {"kind": "slot", "id": payload.get("calendar_id")})
    if (
        env["task_type"] != task_type
        or not isinstance(recipe_id, str)
        or not snapshots
        or snapshots[0].get("recipe_revision", {}).get("recipe_id") != recipe_id
        or not _validator(payload_schema).is_valid(env["payload"])
        or input_digest != env["input_hash"]
        or grant["worker_id"] != worker_id
        or grant["resource"] != resource
        or grant["job_id"] != env["job_id"]
        or proof["job_id"] != env["job_id"]
        or grant["operation_id"] != env["operation_id"]
        or grant["input_hash"] != env["input_hash"]
        or proof["queue_epoch"] != grant["queue_epoch"]
    ):
        raise ValueError("PLANNING_CLAIM_MISMATCH")
    command = planning_command_id(env)
    saved = (env["job_id"], tagged("result-plan-", command))
    with closing(sqlite3.connect(journal_path)) as db, db:
        db.execute(
            "INSERT INTO claims VALUES(?,?,?,?,?) ON CONFLICT(role,worker,request_id) DO NOTHING",
            (*identity, *saved),
        )
        if (
            db.execute(
                "SELECT job_id,result_id FROM claims WHERE role=? AND worker=? AND request_id=?",
                identity,
            ).fetchone()
            != saved
        ):
            raise ValueError("PLANNING_CLAIM_CONFLICT")
    prior = client.post("state.inspect_command", {"command_id": command})
    if prior["state"] == "applied":
        receipt = prior["receipt"]
    elif prior["state"] == "missing":
        reserve = None
        if role == "S20":
            rid = reserve_key(env["payload"]["ready_recipes"][0]["recipe_revision"]["recipe_id"])
            response = client.post("state.read", {"resource": {"kind": "reserve", "id": rid}})
            reserve = response.get("entry")
        changes = changes_for_task(env, reserve)
        keys = (
            "resource",
            "binding_id",
            "job_id",
            "queue_epoch",
            "operation_id",
            "input_hash",
            "resource_fence",
        )
        pins = [
            client.post(
                "assets.pin", {"asset": ref, "reference_id": command, "scope": "preparation"}
            )
            for ref in changes[0]["record"]["evidence"]
        ]
        req = {
            "command_id": command,
            "trace_id": env["trace_id"],
            "actor": {"kind": "service", "role": role, "identity": worker_id},
            "grant": {k: grant[k] for k in keys},
            "changes": changes,
            "asset_pin_receipts": pins,
            "outbox": [continuation(env)],
        }
        req["command_hash"] = _command_hash(req)
        receipt = client.post("state.write", req)
    else:
        raise ValueError("PLANNING_COMMAND_UNKNOWN")
    result = planning_result(env)
    if (
        receipt["audit_id"] != result["audit_id"]
        or receipt["outbox_event_ids"] != result["outbox_ids"]
    ):
        raise ValueError("PLANNING_COMMIT_MISMATCH")
    outcome = {
        "state": "succeeded",
        "result": result,
        "evidence": [],
        "commit_ids": [command],
        "effect_ids": [],
    }
    return client.post(
        "jobs.complete",
        {"proof": proof, "result_id": tagged("result-plan-", command), "outcome": outcome},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=ROLES)
    parser.add_argument("worker_id")
    parser.add_argument("request_id")
    parser.add_argument("token_file", type=Path)
    parser.add_argument("journal", type=Path)
    args = parser.parse_args()
    client = ReceptHTTPClient(
        role=args.role,
        services={n: f"http://{n}:8000" for n in ("state-store", "artifact-store", "job-api")},
        tokens={ROLES[args.role][0]: args.token_file.read_text().strip()},
    )
    try:
        print(run_one(client, args.role, args.worker_id, args.request_id, args.journal)["state"])
    finally:
        client.close()
