"""Resume a synthetic collected recipe at the durable normalize outbox checkpoint."""
from __future__ import annotations

import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import psycopg
from psycopg.types.json import Jsonb
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from normalizer_container_smoke import portion_request
from recept_asset_store import ReceptAssetStore
from recept_http import CONTRACT_VERSION, ReceptHTTPClient
from recipe_rules_asset import C05RecipeRulesAdapter


SERVICES = {name: f"http://{name}:8000" for name in ("artifact-store", "job-api", "state-store")}
WORKFLOW = "workflow-e5-vertical"
JOB = "normalize-e5-vertical"
WORKER = "recipe-normalizer"
SECRETS = Path("/run/secrets")


def digest(value):
    data = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def client(role, service, filename):
    return ReceptHTTPClient(role=role, services=SERVICES, tokens={service: (SECRETS/filename).read_text().strip()})


def seed(relay):
    # The input already collected by S07 is the starting checkpoint of this test.
    assets = client("S08", "normalizer", "worker")
    try:
        key = load_pem_public_key((SECRETS/"public").read_bytes())
        adapter = C05RecipeRulesAdapter(ReceptAssetStore(assets), principal={"subject": WORKER},
                                        signer=None, verifier=key.verify, key_id="e5-vertical")
        ref, _ = adapter._persist_asset(raw=b"Synthetic rice recipe: 100 g rice, 200 ml water for two.",
                                        operation_id="e5-original", trace_id="trace-e5-vertical",
                                        kind="source_original", media_type="text/plain", rights_evidence=[],
                                        pin_reference_id="e5-source-checkpoint")
    finally:
        assets.close()
    payload = portion_request(ref)
    recipe = payload["original"]
    recipe_id = recipe["recipe_id"]
    identity = {"contract_version": "1", "task_type": "normalize", "policy_version": "test-v1",
                "recipe_id": recipe_id, "workflow_id": WORKFLOW, "payload": payload}
    env = {**identity, "job_id": JOB, "operation_id": "op-e5-vertical", "trace_id": "trace-e5-vertical",
           "input_hash": digest(identity)}
    event = {"resource": {"kind": "recipe", "id": recipe_id}, "envelope": env,
             "event_id": "event-e5-input", "idempotency_key": "idem-e5-input", "priority": 4,
             "available_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}
    workflow = {"stage": "normalize", "state": "ready", "snapshot_hash": digest(recipe),
                "policy_hash": digest("test-v1"), "evidence": [], "blockers": []}
    # Privileged fixture bootstrap is only mounted in the seed container. S08 never receives this DSN.
    with psycopg.connect((SECRETS/"dsn").read_text().strip()) as db:
        if db.execute("SELECT current_user,current_database()").fetchone() != ("s03_state_store", "editorial"):
            raise RuntimeError("Unexpected fixture database identity")
        if db.execute("SELECT EXISTS(SELECT 1 FROM s03.resource_head)").fetchone()[0]:
            raise RuntimeError("Fresh fixture required")
        for kind, name, record in (("recipe", recipe_id, recipe), ("workflow", WORKFLOW, workflow)):
            args = (kind, name, digest(record), Jsonb(record))
            db.execute("INSERT INTO s03.resource_head(kind,resource_id,revision,record_hash,record) "
                       "VALUES(%s,%s,1,%s,%s)", args)
            db.execute("INSERT INTO s03.resource_revision(kind,resource_id,revision,record_hash,record,"
                       "command_id,audit_id) VALUES(%s,%s,1,%s,%s,'seed-e5','audit-seed-e5')", args)
        db.execute("INSERT INTO s03.outbox_event(event_id,idempotency_key,kind,resource_id,envelope,"
                   "available_at,priority) VALUES(%s,%s,'recipe',%s,%s,%s,%s)",
                   (event["event_id"], event["idempotency_key"], recipe_id, Jsonb(env),
                    event["available_at"], event["priority"]))
    submitted = relay.post("jobs.submit", event)
    assert submitted["job_id"] == JOB and submitted["state"] == "accepted"
    ack = {k: event[k] for k in ("event_id", "idempotency_key")}
    relay.post("state.ack_outbox", {**ack, "job_id": JOB, "input_hash": env["input_hash"]})
    print("E5_NORMALIZE_SUBMITTED")


def verify(relay):
    for _ in range(90):
        result = relay.post("jobs.inspect", {"by": "job_id", "job_id": JOB})
        if result["state"] == "found" and result["job"]["state"] == "succeeded":
            break
        time.sleep(1)
    else:
        raise RuntimeError("Normalizer job has not succeeded: " + result["job"]["state"])
    for kind, name in (("recipe", "recipe-e5-smoke"), ("workflow", WORKFLOW)):
        entry = relay.post("state.read", {"resource":{"kind":kind, "id":name}})["entry"]
        assert entry["revision"] == 2
        if kind == "recipe":
            record = entry["record"]
            assert record["servings"] == "4"
            assert [i["amount"]["quantity"] for i in record["ingredients"]] == ["200", "400"]
        else:
            assert entry["record"]["stage"] == "normalize" and entry["record"]["state"] == "succeeded"
    print("E5_VERTICAL_OK job=succeeded recipe_revision=2 servings=4 quantities=200,400 workflow=succeeded")


def check_revoked_write(relay):
    # The fixture owner supplies the stale grant expressly for this negative probe.
    with psycopg.connect((SECRETS/"dsn").read_text().strip()) as db:
        keys = ("binding_id", "job_id", "queue_epoch", "operation_id", "input_hash", "resource_fence")
        row = db.execute("SELECT binding_id,job_id,queue_epoch,operation_id,input_hash,resource_fence "
                         "FROM s03.claim_binding WHERE job_id=%s AND state='revoked'", (JOB,)).fetchone()
        assert row
        grant = dict(zip(keys, row, strict=True))
        grant["resource"] = {"kind":"recipe", "id":"recipe-e5-smoke"}
        record = db.execute("SELECT record FROM s03.resource_head WHERE kind='workflow' "
                            "AND resource_id=%s", (WORKFLOW,)).fetchone()[0]
        predecessor = db.execute("SELECT envelope->'payload' FROM s03.outbox_event "
                                 "WHERE envelope->>'task_type'='advance-workflow'").fetchall()
        assert len(predecessor) == 1
        command = predecessor[0][0]["predecessor_commit_id"]
        assert predecessor[0][0]["predecessor_job_id"] == JOB
        assert db.execute("SELECT count(*) FROM s03.command_receipt WHERE command_id=%s AND "
                          "principal_role='S08' AND principal_subject=%s", (command,WORKER)).fetchone()[0] == 1
        body = {"command_id":"stale-normalizer-probe","trace_id":"trace-e5-vertical",
                "actor":{"kind":"service","role":"S08","identity":WORKER},"grant":grant,
                "changes":[{"kind":"workflow","id":WORKFLOW,"expected_revision":2,"record":record}],
                "outbox":[]}
        body["command_hash"] = digest(body)
        headers = {"Authorization":"Bearer " + (SECRETS/"worker").read_text().strip(),
                   "X-Recept-Contract":CONTRACT_VERSION,"X-Recept-Contract-SHA256":relay.handoffs["contract_sha256"]}
        response = httpx.post(SERVICES["state-store"]+"/v1/state-store/write",json=body,headers=headers,
                              timeout=10,trust_env=False)
        assert response.status_code == 409 and response.json()["code"] == "STALE_CLAIM", response.status_code
        assert db.execute("SELECT count(*) FROM s03.command_receipt WHERE command_id=%s",
                          (body["command_id"],)).fetchone()[0] == 0
    print("E5_FENCE_OK predecessor=1 stale_write=409 receipts_added=0")


if __name__ == "__main__":
    relay = client("S02", "orchestrator", "relay")
    try:
        {"seed": seed, "verify": verify, "barrier": check_revoked_write}[sys.argv[1]](relay)
    finally:
        relay.close()
