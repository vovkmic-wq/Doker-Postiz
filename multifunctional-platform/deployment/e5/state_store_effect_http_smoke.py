"""Synthetic S03 begin/use/inspect acceptance; it never invokes an executor."""

from __future__ import annotations

import concurrent.futures
import hashlib
import uuid
from datetime import datetime, timezone

import httpx
import psycopg
from psycopg.types.json import Jsonb

from state_store_service import CONTRACT_SHA256, CONTRACT_VERSION, canonical


def main() -> int:
    s04_token = open("/run/secrets/s04_smoke_token", encoding="utf-8").read().strip()
    s07_token = open("/run/secrets/s07_smoke_token", encoding="utf-8").read().strip()
    dsn = open("/run/secrets/s03_database_dsn", encoding="utf-8").read().strip()
    run_id = uuid.uuid4().hex[:14]
    resource = {"kind": "recipe", "id": "recipe-effect-" + run_id}
    job_id = "job-effect-" + run_id
    parent_operation_id = "task-operation-" + run_id
    step_operation = "collect-step-" + run_id
    step_hash = hashlib.sha256((run_id + "-step").encode()).hexdigest()
    worker_id = "collector-effect-smoke"
    effect_id = "effect-" + run_id
    task = {"contract_version": "1", "job_id": job_id,
            "operation_id": parent_operation_id, "trace_id": "trace-effect-" + run_id,
            "input_hash": "0" * 64, "policy_version": "effect-smoke-v1",
            "task_type": "collect",
            "payload": {"source_id": "synthetic-source", "source_profile":
                        {"version": "fixture-v1", "sha256": "a" * 64},
                        "access_method": "rss", "query_en": "synthetic no-network fixture",
                        "cuisines": [], "categories": [],
                        "expected_terms": {"asset_id": "terms-effect-" + run_id,
                                            "revision": 1, "sha256": "b" * 64},
                        "required_scopes": ["translate"], "cursor_revision": 0,
                        "limit": 1, "parser": {"version": "parser-v1", "sha256": "c" * 64},
                        "max_response_bytes": 1024, "max_pages": 1,
                        "deadline_at": "2026-11-26T23:59:59Z"},
            "effect_plan": [{"effect_id": effect_id, "kind": "source_fetch", "step": "collect_fetch",
                             "step_index": 0, "operation_id": step_operation, "input_hash": step_hash,
                             "executor_role": "S07", "executor_identity": worker_id}]}
    task_identity = {key: task[key] for key in ("contract_version", "task_type", "policy_version",
                                                "payload", "effect_plan")}
    parent_hash = hashlib.sha256(canonical(task_identity)).hexdigest()
    task["input_hash"] = parent_hash
    event_id = "event-effect-" + run_id
    with psycopg.connect(dsn) as connection, connection.cursor() as cursor:
        cursor.execute("INSERT INTO s03.outbox_event(event_id,idempotency_key,kind,resource_id,envelope,available_at,priority,acked_at,ack_job_id,ack_input_hash) "
                       "VALUES(%s,%s,%s,%s,%s,%s,1,clock_timestamp(),%s,%s)",
                       (event_id, "idem-effect-" + run_id, resource["kind"], resource["id"],
                        Jsonb(task), datetime.now(timezone.utc), job_id, parent_hash))

    base = "http://127.0.0.1:18003/v1/state-store/"
    headers = {"Content-Type": "application/json", "X-Recept-Contract": CONTRACT_VERSION,
               "X-Recept-Contract-SHA256": CONTRACT_SHA256}

    def request(name: str, body: dict, token: str) -> httpx.Response:
        return httpx.post(base + name, headers={**headers, "Authorization": "Bearer " + token},
                          content=canonical(body), timeout=10)

    bind = {"resource": resource, "binding_id": "binding-effect-" + run_id,
            "job_id": job_id, "queue_epoch": 1, "operation_id": parent_operation_id,
            "input_hash": parent_hash, "worker_id": worker_id, "lease_seconds": 60}
    response = request("bind-claim", bind, s04_token)
    assert response.status_code == 200, response.text
    grant = response.json()["grant"]
    proof = {key: grant[key] for key in
             ("resource", "binding_id", "job_id", "queue_epoch", "operation_id", "input_hash", "resource_fence")}
    begin = {"effect_id": effect_id, "kind": "source_fetch", "step": "collect_fetch",
             "step_index": 0, "operation_id": step_operation, "input_hash": step_hash,
             "trace_id": "trace-effect-" + run_id, "grant": proof,
             "executor_role": "S07", "executor_identity": worker_id}
    permit_response = request("begin-effect", begin, s07_token)
    assert permit_response.status_code == 200, permit_response.text
    permit = permit_response.json()["permit"]
    replay = request("begin-effect", begin, s07_token)
    assert replay.status_code == 200 and replay.json() == permit_response.json()
    inspection = request("inspect-effect", {"effect_id": begin["effect_id"],
                                              "operation_id": step_operation}, s07_token)
    assert inspection.status_code == 200 and inspection.json()["effect"]["state"] == "prepared"
    assert "permit_token" not in inspection.json()["effect"]
    consume = {"permit": permit, "kind": begin["kind"], "step": begin["step"],
               "step_index": begin["step_index"], "operation_id": step_operation,
               "input_hash": step_hash}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        uses = [future.result() for future in
                (pool.submit(request, "use-effect", consume, s07_token) for _ in range(2))]
    assert sorted(result.status_code for result in uses) == [200, 409], [r.text for r in uses]
    consumed = next(result for result in uses if result.status_code == 200).json()
    assert consumed["state"] == "granted_once"
    spent = request("begin-effect", begin, s07_token)
    assert spent.status_code == 200 and spent.json()["state"] == "spent"
    final = request("inspect-effect", {"effect_id": begin["effect_id"],
                                       "operation_id": step_operation}, s07_token)
    assert final.status_code == 200 and final.json()["effect"]["state"] == "consumed"

    with psycopg.connect(dsn) as connection, connection.cursor() as cursor:
        cursor.execute("SELECT count(*),count(*) FILTER "
                       "(WHERE request #>> '{permit,permit_token}' IS NOT NULL "
                       "OR reply #>> '{permit,permit_token}' IS NOT NULL) "
                       "FROM s03.effect_event WHERE effect_id=%s",
                       (begin["effect_id"],))
        event_count, token_leaks = cursor.fetchone()
    assert event_count == 2 and token_leaks == 0, (event_count, token_leaks)
    append_only = False
    try:
        with psycopg.connect(dsn) as connection, connection.cursor() as cursor:
            cursor.execute("UPDATE s03.effect_event SET action=action WHERE effect_id=%s",
                           (begin["effect_id"],))
    except psycopg.Error as exc:
        append_only = "S03_APPEND_ONLY_LEDGER" in str(exc)
    assert append_only, "effect event ledger accepted an update"
    print("S03_EFFECT=passed exact_replay=stable inspect_redacted=passed concurrent_use=one_winner "
          "spent_no_regrant=passed audit_token_leaks=0 append_only=passed run=" + run_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
