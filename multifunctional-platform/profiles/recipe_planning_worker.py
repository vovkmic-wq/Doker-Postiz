"""Claim and commit one scoped recipe reserve/calendar task through the Recept APIs."""

import argparse
import sqlite3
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
    claim = client.post(
        "jobs.claim", {"request_id": request_id, "task_types": [task_type], "lease_seconds": 120}
    )
    if claim["state"] != "active":
        return claim
    env = claim["envelope"]
    grant = claim["grant"]
    if env["task_type"] != task_type or grant["worker_id"] != worker_id:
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
        {"proof": claim["proof"], "result_id": tagged("result-plan-", command), "outcome": outcome},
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
