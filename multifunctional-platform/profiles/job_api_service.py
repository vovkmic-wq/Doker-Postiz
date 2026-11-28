"""Durable C04 normalization jobs. S03 owns the grant and the outbox."""

import argparse
import hashlib
import hmac
import json
import os
import secrets
import threading
from datetime import datetime
from pathlib import Path

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from recept_http import ReceptClientError, ReceptHTTPClient
from state_store_service import CONTRACT_SHA256, MAX_BODY_BYTES, canonical, digest, utc_text
from state_store_service import _load_credentials, _load_pin_keys
from storage_admission import check_storage_admission, valid_durable_admission_receipt

MODEL_TASKS = {"translate", "review"}
WORKER_TASK = {"S02": "advance-workflow", "S08": "normalize", "S09": "translate", "S10": "review", "S19": "refill-reserve", "S20": "plan"}

SUPPORTED = {"jobs.submit", "jobs.claim", "jobs.complete", "jobs.inspect", "jobs.heartbeat"}


class JobError(ValueError):
    def __init__(self, code, status=409):
        super().__init__(code)
        self.status = status
        self.code = code


def need(condition, code, status=409):
    if not condition:
        raise JobError(code, status)


def envelope_hash(e):
    identity = {
        k: e[k]
        for k in (
            "contract_version",
            "task_type",
            "policy_version",
            "payload",
            "recipe_id",
            "workflow_id",
            "effect_plan",
        ) if k in e
    }
    return digest(identity)


def identity(prefix, envelope):
    return (
        prefix
        + digest({k: envelope[k] for k in ("job_id", "operation_id", "input_hash", "workflow_id")})[:40]
    )


def same_submission(a, b):
    return {**a, "available_at": datetime.fromisoformat(a["available_at"])} == {
        **b,
        "available_at": datetime.fromisoformat(b["available_at"]),
    }


def job_view(row):
    sub = row["submission"]
    env = sub["envelope"]
    view = {
        **{k: env[k] for k in ("job_id", "operation_id", "input_hash", "task_type")},
        "resource": sub["resource"],
        "revision": row["revision"],
        "state": row["state"],
        "available_at": sub["available_at"],
        "updated_at": utc_text(row["updated_at"]),
    }
    lease = {"worker_id": row["worker"], "queue_epoch": 1, "binding_id": row["binding_id"]}
    if row["state"] == "activating":
        view.update(lease)
    elif row["state"] in {"running", "finishing"}:
        view["lease"] = {**lease, "lease_until": row["grant_record"]["not_after"]}
        if row["state"] == "finishing":
            view["desired_state"] = row["finish"]["outcome"]["state"]
    elif row["finish"]:
        view.update(result_id=row["finish"]["result_id"], outcome=row["finish"]["outcome"])
    return view


class Jobs:
    def __init__(self, dsn, client, key, pin_keys, *, admission_env=None):
        self.dsn, self.client, self.key, self.pin_keys = dsn, client, key, pin_keys
        self.admission_env = os.environ if admission_env is None else admission_env
        self.instance_id = self.admission_env.get("EDITORIAL_INSTANCE_ID")

    def db(self):
        return psycopg.connect(self.dsn, row_factory=dict_row)

    def event(self, db, row):
        db.execute(
            "INSERT INTO s04.job_event(job_id,revision,state) VALUES (%s,%s,%s)",
            (row["job_id"], row["revision"], row["state"]),
        )

    def submit(self, body, principal):
        """Admit a C07 job only after independently reading its committed S03 outbox event."""
        env = body["envelope"]
        task_type = env.get("task_type")
        need(task_type in WORKER_TASK.values() and env.get("workflow_id")
             and (bool(env.get("effect_plan")) if task_type in MODEL_TASKS else "effect_plan" not in env),
             "TASK_UNSUPPORTED", 422)
        if task_type == "advance-workflow":
            need(env.get("recipe_id") and env["workflow_id"] == env["payload"]["workflow_id"], "TASK_UNSUPPORTED", 422)
            source = env["payload"]
            with self.db() as db:
                previous = db.execute("SELECT submission,state,finish FROM s04.normalization_job WHERE job_id=%s",
                                      (source["predecessor_job_id"],)).fetchone()
            old = previous["submission"]["envelope"] if previous else {}
            need(old.get("task_type") in {"normalize", "translate"}, "ADVANCE_PREDECESSOR_UNSUPPORTED", 422)
            need(previous["state"] == "succeeded" and old["operation_id"] == source["predecessor_operation_id"]
                 and old["input_hash"] == source["predecessor_input_hash"] and old["recipe_id"] == env["recipe_id"]
                 and old["workflow_id"] == env["workflow_id"] and old["policy_version"] == env["policy_version"]
                 and previous["finish"]["outcome"]["commit_ids"] == [source["predecessor_commit_id"]],
                 "ADVANCE_PREDECESSOR_NOT_COMPLETED")
            resource = {"kind":"workflow","id":env["workflow_id"]}
        elif task_type == "normalize" or task_type in MODEL_TASKS:
            need(env.get("recipe_id"), "TASK_UNSUPPORTED", 422)
            resource = {"kind": "recipe", "id": env["recipe_id"]}
        else:
            from recipe_planning import PlanningError, planning_result
            try:
                planning_result(env)
            except (PlanningError, KeyError, IndexError, ValueError):
                raise JobError("PLANNING_INPUT_UNSUPPORTED", 422) from None
            resource = ({"kind": "reserve", "id": env["payload"]["reserve_id"]} if task_type == "refill-reserve"
                        else {"kind": "slot", "id": env["payload"]["calendar_id"]})
        need(body["resource"] == resource and envelope_hash(env) == env["input_hash"], "HASH_MISMATCH")
        origin = self.client.post("state.inspect_outbox", {"event_id": body["event_id"]})
        need(
            origin["state"] == "found" and same_submission(origin["entry"]["job"], body),
            "OUTBOX_CONFLICT",
        )
        with self.db() as db:
            row = db.execute(
                """INSERT INTO s04.normalization_job(job_id,idem,operation_id,event_id,submission,
                priority,available_at,state) VALUES (%s,%s,%s,%s,%s,%s,%s,'accepted')
                ON CONFLICT DO NOTHING RETURNING *""",
                (
                    env["job_id"],
                    body["idempotency_key"],
                    env["operation_id"],
                    body["event_id"],
                    Jsonb(body),
                    body["priority"],
                    body["available_at"],
                ),
            ).fetchone()
            if row:
                self.event(db, row)
            else:
                row = db.execute(
                    "SELECT * FROM s04.normalization_job WHERE idem=%s", (body["idempotency_key"],)
                ).fetchone()
                need(row and same_submission(row["submission"], body), "INPUT_CONFLICT")
        return {
            **{k: env[k] for k in ("job_id", "operation_id", "input_hash")},
            "idempotency_key": row["idem"],
            "revision": row["revision"],
            "state": row["state"],
        }

    def inspect(self, body, principal):
        with self.db() as db:
            query = (
                "SELECT * FROM s04.normalization_job WHERE job_id=%s"
                if body["by"] == "job_id"
                else "SELECT * FROM s04.normalization_job WHERE idem=%s"
            )
            row = db.execute(query, (body[body["by"]],)).fetchone()
        if (row and row["submission"]["envelope"]["task_type"] != "normalize"
                and principal["role"] not in {"S02", next((r for r,t in WORKER_TASK.items()
                                                         if t == row["submission"]["envelope"]["task_type"]), None)}):
            return {"state": "missing"}
        if not row or (principal["role"] in WORKER_TASK and principal["role"] != "S02" and (row["worker"] not in {None, principal["subject"]}
                       or row["submission"]["envelope"]["task_type"] != WORKER_TASK[principal["role"]])):
            return {"state": "missing"}
        return {"state": "found", "job": job_view(row)}

    def token(self, row):
        msg = canonical([row["job_id"], row["binding_id"], row["worker"], 1])
        return hmac.new(self.key, msg, hashlib.sha256).hexdigest()

    def claim(self, body, principal):
        """Reserve one row before asking S03 to fence the recipe for this worker."""
        need(
            principal["role"] in WORKER_TASK and body["task_types"] == [WORKER_TASK[principal["role"]]], "JOB_ROLE_FORBIDDEN", 403
        )
        worker = principal["subject"]
        receipt = None
        with self.db() as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            db.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                (worker + ":" + body["request_id"],),
            )
            prior = db.execute(
                "SELECT * FROM s04.claim_request WHERE worker=%s AND request_id=%s",
                (worker, body["request_id"]),
            ).fetchone()
            if prior:
                need(prior["request_hash"] == digest(body), "INPUT_CONFLICT")
                job_id = prior["job_id"]
            else:
                db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                           ("storage-admission:recipes:" + str(self.instance_id),))
                row = db.execute("""SELECT * FROM s04.normalization_job WHERE state='accepted'
                  AND submission->'envelope'->>'task_type'=%s AND available_at<=clock_timestamp()
                  ORDER BY priority DESC,available_at,job_id LIMIT 1 FOR UPDATE SKIP LOCKED""",
                                 (WORKER_TASK[principal["role"]],)).fetchone()
                job_id = row["job_id"] if row else None
                if row:
                    receipt = check_storage_admission("new_preparation", instance_id=self.instance_id,
                                                      profile="recipes", env=self.admission_env)
                    if not isinstance(receipt, dict) or not receipt.get("allowed"):
                        code = (receipt.get("reason_code", "STORAGE_ADMISSION_BLOCKED")
                                if isinstance(receipt, dict) else "STORAGE_ADMISSION_BLOCKED")
                        raise JobError(code, 503)
                    if not valid_durable_admission_receipt(receipt, operation="new_preparation",
                                                          instance_id=self.instance_id, profile="recipes"):
                        raise JobError("STORAGE_ADMISSION_RECEIPT_INVALID", 503)
                    if receipt.get("state") == "warning":
                        active = db.execute("""SELECT count(*) AS n FROM s04.normalization_job
                          WHERE state IN ('activating','running','finishing')""").fetchone()["n"]
                        if active:
                            raise JobError("STORAGE_ADMISSION_WARNING_CONCURRENCY_LIMIT", 503)
                db.execute(
                    "INSERT INTO s04.claim_request(worker,request_id,request_hash,job_id,lease_seconds,admission_receipt) "
                    "VALUES(%s,%s,%s,%s,%s,%s)",
                    (worker, body["request_id"], digest(body), job_id, body["lease_seconds"],
                     Jsonb(receipt) if receipt is not None else None),
                )
                if row:
                    row = db.execute(
                        """UPDATE s04.normalization_job SET state='activating',revision=revision+1,
                      worker=%s,binding_id=%s,updated_at=clock_timestamp() WHERE job_id=%s RETURNING *""",
                        (worker, "bind-" + secrets.token_hex(20), job_id),
                    ).fetchone()
                    self.event(db, row)
        if not job_id:
            return {"state": "empty", "poll_after_ms": 5000}
        return self.activate(job_id, body["lease_seconds"])

    def activate(self, job_id, seconds):
        with self.db() as db:
            row = db.execute(
                "SELECT * FROM s04.normalization_job WHERE job_id=%s FOR UPDATE", (job_id,)
            ).fetchone()
            need(row["state"] in {"activating", "running"}, "STALE_CLAIM")
            env = row["submission"]["envelope"]
            lookup = {"resource": row["submission"]["resource"], "binding_id": row["binding_id"]}
            binding = self.client.post("state.inspect_binding", lookup)
            if binding["state"] == "missing" and row["state"] == "activating":
                binding = self.client.post(
                    "state.bind_claim",
                    {
                        **lookup,
                        "job_id": job_id,
                        "queue_epoch": 1,
                        "operation_id": env["operation_id"],
                        "input_hash": env["input_hash"],
                        "worker_id": row["worker"],
                        "lease_seconds": seconds,
                    },
                )
            need(binding["state"] == "active", "STALE_CLAIM")
            grant = binding["grant"]
            need(
                all(
                    grant[k] == v
                    for k, v in {
                        **lookup,
                        "job_id": job_id,
                        "queue_epoch": 1,
                        "operation_id": env["operation_id"],
                        "input_hash": env["input_hash"],
                        "worker_id": row["worker"],
                    }.items()
                ),
                "CLAIM_BINDING_MISMATCH",
            )
            if row["state"] == "activating":
                row = db.execute(
                    """UPDATE s04.normalization_job SET state='running',revision=revision+1,
                    grant_record=%s,updated_at=clock_timestamp() WHERE job_id=%s RETURNING *""",
                    (Jsonb(grant), job_id),
                ).fetchone()
                self.event(db, row)
            response = {
                "state": "active",
                "envelope": env,
                "grant": grant,
                "lease_until": grant["not_after"],
                "proof": {
                    "job_id": job_id,
                    "queue_epoch": 1,
                    "claim_token": self.token(row),
                    "expected_revision": row["revision"],
                },
            }
            claim = db.execute("SELECT admission_receipt FROM s04.claim_request WHERE job_id=%s",
                               (job_id,)).fetchone()
            if claim and claim["admission_receipt"] is not None:
                response["storage_admission"] = claim["admission_receipt"]
            return response

    def check_result(self, body, row):
        env = row["submission"]["envelope"]
        out = body["outcome"]
        if env["task_type"] == "advance-workflow":
            from recipe_advance_scope import advance_id, child_ids
            from recipe_planning import tagged
            command = advance_id("cmd-recipe-advance-", env)
            previous = self.inspect({"by":"job_id","job_id":env["payload"]["predecessor_job_id"]},
                                    {"role":"S02","subject":row["worker"]})
            job = previous.get("job", {})
            stage = {"normalize":"translate","translate":"review"}.get(job.get("task_type"))
            need(stage and job.get("state") == "succeeded", "ADVANCE_PREDECESSOR_NOT_COMPLETED")
            child = child_ids(env,stage)
            result = {"status":"advanced","next_event_ids":[tagged("event-",child["operation_id"])],
                      "audit_id":tagged("audit-recipe-advance-",command)}
            need(out == {"state":"succeeded","result":result,"evidence":[],"effect_ids":[],"commit_ids":[command]}
                 and body["result_id"] == advance_id("result-recipe-advance-",env)
                 and not body.get("asset_pin_receipts"), "RESULT_IDENTITY_CONFLICT")
            return
        if env["task_type"] not in MODEL_TASKS | {"normalize"}:
            from recipe_planning import planning_command_id, planning_result, tagged
            command = planning_command_id(env)
            expected = {"state": "succeeded", "result": planning_result(env), "evidence": [],
                        "commit_ids": [command], "effect_ids": []}
            need(out == expected and body["result_id"] == tagged("result-plan-", command)
                 and not body.get("asset_pin_receipts"), "RESULT_IDENTITY_CONFLICT")
            return
        if env["task_type"] in MODEL_TASKS:
            from recipe_model_scope import model_command_id
            from recipe_task_contract import _validator
            translate = env["task_type"] == "translate"
            result = out["result"]
            need(_validator("PrepTranslateOutput" if translate else "PrepReviewOutput").is_valid(result),
                 "MODEL_RESULT_INVALID")
            snapshot = env["payload"] if translate else env["payload"]["context"]
            need(result["english_revision"] == snapshot["english_revision"], "MODEL_RESULT_REVISION_CONFLICT")
            if translate:
                from recipe_model_scope import assert_translation_shape
                assert_translation_shape(snapshot["normalized_english"], result["candidate"])
                need(result["complete"] and result["candidate_revision"]["sha256"] == digest(result["candidate"])
                     and result["conversion_map"] == snapshot["conversion_map"], "MODEL_RESULT_REVISION_CONFLICT")
            else:
                need(result["russian_revision"] == snapshot["russian_revision"]
                     and result["rubric"] == env["payload"]["rubric"], "MODEL_RESULT_REVISION_CONFLICT")
            command = model_command_id(env)
            desired = "succeeded" if translate or result["verdict"] == "approved" else "rejected"
            need(out["state"] == desired and out["commit_ids"] == [command]
                 and out["effect_ids"] == [e["effect_id"] for e in env["effect_plan"]]
                 and body["result_id"] == identity("result-model-", env), "RESULT_IDENTITY_CONFLICT")
        else:
            need(
                out["state"] == "succeeded"
                and out["result"].get("status") == "normalized"
                and out["result"]["recipe"]["recipe_id"] == env["recipe_id"],
                "RESULT_REQUIRES_RECONCILIATION",
            )
            need(
                out["commit_ids"] == [identity("cmd-s08-", env)]
                and out["effect_ids"] == []
                and body["result_id"] == identity("result-s08-", env),
                "RESULT_IDENTITY_CONFLICT",
            )

        # C03's immutable input outbox already holds its AssetRefs. Every new
        # result/evidence reference must have a signature scoped to this result.
        def refs(node):
            if isinstance(node, dict):
                if set(node) == {"asset_id", "revision", "sha256"}:
                    yield (node["asset_id"], node["revision"], node["sha256"])
                else:
                    for value in node.values():
                        yield from refs(value)
            elif isinstance(node, list):
                for value in node:
                    yield from refs(value)

        from cryptography.exceptions import InvalidSignature
        import base64

        good = set()
        for receipt in body.get("asset_pin_receipts", []):
            pin = receipt["pin"]
            need(
                receipt["issuer"] == "artifact-store"
                and receipt["key_id"] in self.pin_keys
                and pin["scope"] == "preparation"
                and pin["reference_id"] == body["result_id"],
                "ASSET_PIN_INVALID",
            )
            try:
                sig = receipt["signature"]
                self.pin_keys[receipt["key_id"]].verify(
                    base64.urlsafe_b64decode(sig + "=" * (-len(sig) % 4)),
                    canonical({k: v for k, v in receipt.items() if k != "signature"}),
                )
            except (InvalidSignature, ValueError):
                raise JobError("ASSET_PIN_INVALID") from None
            good.update(refs(pin["asset"]))
        need(set(refs(out)) - set(refs(env)) <= good, "ASSET_PIN_MISSING")
        result_sha = (digest(out["result"]) if env["task_type"] in MODEL_TASKS
                      else hashlib.sha256(canonical(out["result"]) + b"\n").hexdigest())
        need(any(a[2] == result_sha for a in good & set(refs(out["evidence"]))), "RESULT_ASSET_MISSING")

    def check_continuation(self, env, result=None):
        """Inspect the successor S03 inserted atomically with this exact C07 commit."""
        if env["task_type"] == "advance-workflow":
            from recipe_advance_scope import child_ids
            from recipe_planning import tagged
            event_id, = result["next_event_ids"]
            seen = self.client.post("state.inspect_outbox",{"event_id":event_id})
            need(seen.get("state") == "found", "COMMIT_NOT_OBSERVED")
            job = seen["entry"]["job"]
            child = job["envelope"]
            need(child["task_type"] in MODEL_TASKS and event_id == tagged("event-",child["operation_id"])
                 and job["resource"] == {"kind":"recipe","id":env["recipe_id"]}
                 and all(child.get(k) == v for k,v in child_ids(env,child["task_type"]).items())
                 and child["input_hash"] == envelope_hash(child), "COMMIT_NOT_OBSERVED")
            return
        if env["task_type"] in MODEL_TASKS:
            from recipe_model_scope import model_continuation
            event = model_continuation(env, digest(result), "2000-01-01T00:00:00Z")
            seen = self.client.post("state.inspect_outbox", {"event_id":event["event_id"]})
            need(seen["state"] == "found", "COMMIT_NOT_OBSERVED")
            job = seen["entry"]["job"]
            need(event == {**job, "available_at":event["available_at"]}, "COMMIT_NOT_OBSERVED")
            return
        if env["task_type"] != "normalize":
            from recipe_planning import continuation
            event = continuation(env)
            seen = self.client.post("state.inspect_outbox", {"event_id": event["event_id"]})
            need(seen["state"] == "found" and same_submission(seen["entry"]["job"], event), "COMMIT_NOT_OBSERVED")
            return
        cmd = identity("cmd-s08-", env)
        suffix = digest({"command_id": cmd, "task_type": "advance-workflow"})[:40]
        expected = {
            "workflow_id": env["workflow_id"],
            "predecessor_job_id": env["job_id"],
            "predecessor_operation_id": env["operation_id"],
            "predecessor_input_hash": env["input_hash"],
            "predecessor_commit_id": cmd,
        }
        receipt = self.client.post("state.inspect_outbox", {"event_id": "event-s08-" + suffix})
        need(receipt["state"] == "found", "COMMIT_NOT_OBSERVED")
        job = receipt["entry"]["job"]
        need(
            job["resource"] == {"kind": "workflow", "id": env["workflow_id"]}
            and job["envelope"]["task_type"] == "advance-workflow"
            and job["envelope"]["payload"] == expected,
            "COMMIT_NOT_OBSERVED",
        )

    def worker_row(self, db, proof, principal):
        row = db.execute(
            "SELECT * FROM s04.normalization_job WHERE job_id=%s FOR UPDATE", (proof["job_id"],)
        ).fetchone()
        need(row and WORKER_TASK.get(principal["role"]) == row["submission"]["envelope"]["task_type"]
             and principal["subject"] == row["worker"] and proof["queue_epoch"] == 1
             and hmac.compare_digest(proof["claim_token"], self.token(row)), "STALE_CLAIM", 403)
        return row

    def heartbeat(self, body, principal):
        """C03 owns lease time and deduplicates the original renewal ID, including a lost ACK."""
        proof = body["proof"]
        with self.db() as db:
            row = self.worker_row(db, proof, principal)
            need(row["state"] == "running" and row["revision"] == proof["expected_revision"], "STALE_CLAIM")
            old = row["grant_record"]
            binding = {k: v for k, v in old.items() if k not in {"not_after", "worker_id"}}
            reply = self.client.post("state.renew_claim", {"binding":binding, "renewal_id":body["renewal_id"],
                                                         "lease_seconds":body["lease_seconds"]})
            grant = reply.get("grant", {})
            need(reply.get("state") == "active" and grant.get("worker_id") == row["worker"]
                 and {k:v for k,v in grant.items() if k!="not_after"} == {k:v for k,v in old.items() if k!="not_after"},
                 "STALE_CLAIM")
            db.execute("UPDATE s04.normalization_job SET grant_record=%s WHERE job_id=%s", (Jsonb(grant),row["job_id"]))
            return {"job_id":row["job_id"], "revision":row["revision"], "grant":grant, "lease_until":grant["not_after"]}

    def complete(self, body, principal):
        proof = body["proof"]
        with self.db() as db:
            row = self.worker_row(db, proof, principal)
            # Persist only the hash of the authorized body; the claim token is
            # derived from a separate secret and never stored in the outcome.
            finish = {k: v for k, v in body.items() if k != "proof"}
            finish["request_hash"] = digest(body)
            if row["finish"]:
                need(row["finish"] == finish, "RESULT_ALREADY_FINAL")
            else:
                need(
                    row["state"] == "running" and row["revision"] == proof["expected_revision"],
                    "STALE_CLAIM",
                )
                self.check_result(body, row)
                self.check_continuation(row["submission"]["envelope"], body["outcome"]["result"])
                binding = self.client.post(
                    "state.inspect_binding",
                    {"resource": row["submission"]["resource"], "binding_id": row["binding_id"]},
                )
                need(binding == {"state": "active", "grant": row["grant_record"]}, "STALE_CLAIM")
                row = db.execute(
                    """UPDATE s04.normalization_job SET state='finishing',revision=revision+1,
                   updated_at=clock_timestamp(),finish=%s WHERE job_id=%s RETURNING *""",
                    (Jsonb(finish), row["job_id"]),
                ).fetchone()
                self.event(db, row)
        return self.finalize(proof["job_id"])

    def check_effects(self, env, grant):
        expected = {e["effect_id"]:e for e in env.get("effect_plan", [])}
        scope = {k: env[k] for k in ("job_id", "operation_id", "input_hash")}
        page_request = {**scope, "limit":50 if expected else 1}
        seen = set()
        while True:
            page = self.client.post("state.inspect_job_effects", page_request)
            for row in page["effects"]:
                entry = expected.pop(row["effect_id"], None)
                need(entry and all(row.get(k) == v for k,v in entry.items() if k not in {"executor_role", "executor_identity"})
                     and row["state"] == "recorded" and row["outcome"]["state"] == "succeeded"
                     and row["outcome"]["evidence"] and row["resource_fence"] == grant["resource_fence"]
                     and row["grant_binding_id"] == grant["binding_id"], "UNEXPECTED_EFFECT")
            cursor = page.get("next_cursor")
            if not cursor:
                need(not expected, "MISSING_COMPLETED_EFFECT")
                return
            need(expected and page["effects"] and cursor not in seen, "UNEXPECTED_EFFECT")
            seen.add(cursor)
            page_request["cursor"] = cursor

    def finalize(self, job_id):
        """Resume a durable finishing intent, fence writes, then verify the actual successor."""
        with self.db() as db:
            row = db.execute(
                "SELECT * FROM s04.normalization_job WHERE job_id=%s FOR UPDATE", (job_id,)
            ).fetchone()
            need(row and row["finish"], "RESULT_REQUIRED")
            env = row["submission"]["envelope"]
            result_id = row["finish"]["result_id"]
            if row["state"] == "finishing":
                grant = row["grant_record"]
                fields = (
                    "resource",
                    "binding_id",
                    "job_id",
                    "queue_epoch",
                    "operation_id",
                    "input_hash",
                    "resource_fence",
                )
                proof = {k: grant[k] for k in fields}
                barrier = self.client.post(
                    "state.revoke_claim",
                    {
                        "binding": proof,
                        "revocation_id": "revoke-" + row["binding_id"],
                        "reason": "completed",
                    },
                )
                need(
                    barrier["state"] == "revoked"
                    and barrier["barrier"]["binding_id"] == row["binding_id"]
                    and barrier["barrier"]["resource"] == proof["resource"]
                    and barrier["barrier"]["resource_fence"] > grant["resource_fence"],
                    "BARRIER_UNAVAILABLE",
                )
                self.check_effects(env, grant)
                self.check_continuation(env, row["finish"]["outcome"]["result"])
                row = db.execute(
                    """UPDATE s04.normalization_job SET state=%s,revision=revision+1,
                    updated_at=clock_timestamp(),barrier=%s WHERE job_id=%s RETURNING *""",
                    (row["finish"]["outcome"]["state"], Jsonb(barrier["barrier"]), job_id),
                ).fetchone()
                self.event(db, row)
            return {
                "state": "final",
                "result_id": result_id,
                "audit_id": row["binding_id"] + "-finished",
                "job": job_view(row),
            }

    def recover(self, stop):
        while not stop.wait(2):
            try:
                with self.db() as db:
                    rows = db.execute(
                        "SELECT job_id FROM s04.normalization_job WHERE state='finishing' ORDER BY updated_at LIMIT 20"
                    ).fetchall()
                for row in rows:
                    try:
                        self.finalize(row["job_id"])
                    except (JobError, ReceptClientError, psycopg.Error):
                        continue
            except psycopg.Error:
                continue


def create_app(jobs, credentials):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    c = jobs.client
    roles = _load_credentials(credentials, c.handoffs)
    ops = {
        path: v["post"]
        for path, v in c.openapi["paths"].items()
        if v.get("post", {}).get("operationId") in SUPPORTED
    }
    stop = threading.Event()

    @app.on_event("startup")
    def startup():
        app.state.recovery = threading.Thread(target=jobs.recover, args=(stop,), daemon=True)
        app.state.recovery.start()

    @app.on_event("shutdown")
    def shutdown():
        stop.set()
        app.state.recovery.join(timeout=3)

    @app.get("/health/ready")
    def ready():
        with jobs.db() as db:
            db.execute("SELECT 1 FROM s04.normalization_job LIMIT 1")
        return {"state": "ready"}

    @app.post("/v1/job-api/{name}")
    async def call(name: str, request: Request):
        op = ops.get("/v1/job-api/" + name)
        try:
            need(op, "OPERATION_UNAVAILABLE", 404)
            need(
                request.headers.get("X-Recept-Contract") == "1"
                and request.headers.get("X-Recept-Contract-SHA256") == CONTRACT_SHA256,
                "CONTRACT_MISMATCH",
                400,
            )
            auth = request.headers.get("Authorization", "")
            need(auth.startswith("Bearer "), "AUTH_REQUIRED", 401)
            principal = roles.get(hashlib.sha256(auth[7:].encode()).hexdigest())
            need(principal and principal["role"] in op["x-callers"], "ACCESS_DENIED", 403)
            raw = bytearray()
            async for chunk in request.stream():
                need(len(raw) + len(chunk) <= MAX_BODY_BYTES, "REQUEST_TOO_LARGE", 413)
                raw.extend(chunk)
            body = json.loads(raw)
            need(c._validator(op, "requestBody").is_valid(body), "INVALID_INPUT", 400)
            from starlette.concurrency import run_in_threadpool

            out = await run_in_threadpool(getattr(jobs, name), body, principal)
            need(c._validator(op, "responses").is_valid(out), "RESPONSE_INVALID", 503)
            return out
        except JobError as exc:
            code, status = exc.code, exc.status
        except (ValueError, KeyError, TypeError, UnicodeError):
            code, status = "INVALID_INPUT", 400
        except (psycopg.Error, ReceptClientError):
            code, status = "DEPENDENCY_UNAVAILABLE", 503
        return JSONResponse(
            {
                "code": code,
                "category": "dependency"
                if status == 503
                else "auth"
                if status in (401, 403)
                else "conflict"
                if status == 409
                else "validation",
                "message": "Normalization queue request was rejected.",
                "recovery": "inspect" if status in (409, 503) else "fix_input",
            },
            status_code=status,
        )

    return app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--migrate", action="store_true")
    args = parser.parse_args()

    def secret(name):
        return Path(os.environ[name]).read_text(encoding="utf-8").strip()

    dsn = secret("S04_DATABASE_DSN_FILE")
    if args.migrate:
        with psycopg.connect(dsn) as db:
            db.execute(Path(__file__).with_name("job_api_schema.sql").read_text("utf-8"))
        return
    token = secret("S04_STATE_TOKEN_FILE")
    client = ReceptHTTPClient(
        role="S04", services={"state-store": os.environ["S04_STATE_URL"]}, tokens={"job-api": token}
    )
    key = secret("S04_CLAIM_KEY_FILE").encode()
    if len(key) < 32:
        raise RuntimeError("S04_CLAIM_KEY_INVALID")
    keys = _load_pin_keys(json.loads(secret("S04_PIN_KEYS_FILE")))
    credentials = json.loads(secret("S04_CREDENTIALS_FILE"))["credentials"]
    import uvicorn

    uvicorn.run(
        create_app(Jobs(dsn, client, key, keys), credentials),
        host=os.environ.get("S04_HOST", "127.0.0.1"),
        port=int(os.environ.get("S04_PORT", "18004")),
        access_log=False,
    )


if __name__ == "__main__":
    main()
