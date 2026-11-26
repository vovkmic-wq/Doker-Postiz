"""Synthetic HTTP acceptance for the implemented S03 C03 subset."""

from __future__ import annotations

import concurrent.futures
import hashlib
import uuid
from datetime import datetime, timezone

import httpx

from state_store_service import CONTRACT_SHA256, CONTRACT_VERSION, canonical


def make_request(*, command_id: str, resource_id: str, trace_id: str, paused: bool,
                 event_id: str, idempotency_key: str, job_id: str, operation_id: str,
                 input_hash: str) -> dict:
    request = {
        "command_id": command_id,
        "command_hash": "0" * 64,
        "trace_id": trace_id,
        "actor": {
            "kind": "person",
            "actor_id": "state-smoke-editor",
            "role": "operator",
            "delegation_id": "delegation-s03-smoke",
        },
        "changes": [{
            "kind": "pause",
            "id": resource_id,
            "expected_revision": 0,
            "record": {
                "scope": {"kind": "preparation"},
                "paused": paused,
                "reason": "Synthetic isolated S03 CAS acceptance",
            },
        }],
        "outbox": [{
            "event_id": event_id,
            "idempotency_key": idempotency_key,
            "resource": {"kind": "command", "id": command_id},
            "envelope": {
                "contract_version": "1",
                "job_id": job_id,
                "operation_id": operation_id,
                "trace_id": trace_id,
                "input_hash": input_hash,
                "policy_version": "s03-smoke-v1",
                "task_type": "apply-editorial-command",
                "payload": {
                    "command_id": command_id,
                    "command_revision": 1,
                    "command_hash": "b" * 64,
                    "subject": {"kind": "pause", "id": resource_id},
                },
            },
            "available_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "priority": 3,
        }],
    }
    request["command_hash"] = hashlib.sha256(canonical(request_without_hash(request))).hexdigest()
    return request


def request_without_hash(value: dict) -> dict:
    return {key: child for key, child in value.items() if key != "command_hash"}


def main() -> int:
    token = open("/run/secrets/s03_smoke_token", encoding="utf-8").read().strip()
    relay_token = open("/run/secrets/s02_smoke_token", encoding="utf-8").read().strip()
    headers = {
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
        "X-Recept-Contract": CONTRACT_VERSION,
        "X-Recept-Contract-SHA256": CONTRACT_SHA256,
    }
    base = "http://127.0.0.1:18003"
    run_id = uuid.uuid4().hex[:16]
    resource_id = "pause-s03-" + run_id
    trace_id = "trace-s03-" + run_id
    resource = {"resource": {"kind": "pause", "id": resource_id}}
    event_id = "event-s03-" + run_id
    idempotency_key = "outbox-s03-" + run_id
    job_id = "job-s03-" + run_id
    operation_id = "op-s03-" + run_id
    input_hash = hashlib.sha256(("input-" + run_id).encode()).hexdigest()
    request_a = make_request(command_id="cmd-s03-" + run_id + "-a", resource_id=resource_id,
                             trace_id=trace_id, paused=True, event_id=event_id,
                             idempotency_key=idempotency_key, job_id=job_id,
                             operation_id=operation_id, input_hash=input_hash)
    request_b = make_request(command_id="cmd-s03-" + run_id + "-b", resource_id=resource_id,
                             trace_id=trace_id, paused=False, event_id=event_id + "-b",
                             idempotency_key=idempotency_key + "-b", job_id=job_id + "-b",
                             operation_id=operation_id + "-b", input_hash=input_hash)

    def write(request: dict):
        return httpx.post(base + "/v1/state-store/write", headers=headers,
                          content=canonical(request), timeout=10)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        a, b = [future.result() for future in
                (pool.submit(write, request_a), pool.submit(write, request_b))]
    winners = [response for response in (a, b) if response.status_code == 200]
    losers = [response for response in (a, b) if response.status_code == 409]
    assert len(winners) == len(losers) == 1, (a.status_code, b.status_code)
    winner_request = request_a if winners[0] is a else request_b
    first_receipt = winners[0].json()
    replay = write(winner_request)
    assert replay.status_code == 200 and replay.json() == first_receipt

    inspection = httpx.post(base + "/v1/state-store/inspect-command", headers=headers,
                            content=canonical({"command_id": winner_request["command_id"]}), timeout=10)
    assert inspection.status_code == 200
    assert inspection.json() == {"state": "applied", "receipt": first_receipt}
    current = httpx.post(base + "/v1/state-store/read", headers=headers,
                         content=canonical(resource), timeout=10)
    assert current.status_code == 200 and current.json()["entry"]["revision"] == 1
    history = httpx.post(base + "/v1/state-store/read-audit", headers=headers,
                         content=canonical({**resource, "limit": 10}), timeout=10)
    assert history.status_code == 200 and len(history.json()["entries"]) == 1
    relay_headers = {**headers, "Authorization": "Bearer " + relay_token}
    committed_outbox = winner_request["outbox"][0]
    committed_envelope = committed_outbox["envelope"]
    ack = {"event_id": committed_outbox["event_id"],
           "idempotency_key": committed_outbox["idempotency_key"],
           "job_id": committed_envelope["job_id"],
           "input_hash": committed_envelope["input_hash"]}
    ack_url = base + "/v1/state-store/ack-outbox"
    ack_first = httpx.post(ack_url, headers=relay_headers, content=canonical(ack), timeout=10)
    assert ack_first.status_code == 200, ack_first.text
    ack_repeat = httpx.post(ack_url, headers=relay_headers, content=canonical(ack), timeout=10)
    assert ack_repeat.status_code == 200 and ack_repeat.json() == ack_first.json()
    mismatch = {**ack, "input_hash": "f" * 64}
    ack_conflict = httpx.post(ack_url, headers=relay_headers, content=canonical(mismatch), timeout=10)
    assert ack_conflict.status_code == 409
    wrong_role = httpx.post(ack_url, headers=headers, content=canonical(ack), timeout=10)
    assert wrong_role.status_code == 403
    print("S03_HTTP=passed concurrent_cas=one_winner idempotent_replay=passed audit=single "
          "S02_ack=passed exact_replay=passed mismatch=409 wrong_role=403 run=" + run_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
