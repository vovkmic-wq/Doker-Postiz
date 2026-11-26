"""Synthetic HTTP acceptance for the implemented S03 C03 subset."""

from __future__ import annotations

import concurrent.futures
import hashlib
import uuid

import httpx

from state_store_service import CONTRACT_SHA256, CONTRACT_VERSION, canonical


def make_request(*, command_id: str, resource_id: str, trace_id: str, paused: bool) -> dict:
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
        "outbox": [],
    }
    request["command_hash"] = hashlib.sha256(canonical(request_without_hash(request))).hexdigest()
    return request


def request_without_hash(value: dict) -> dict:
    return {key: child for key, child in value.items() if key != "command_hash"}


def main() -> int:
    token = open("/run/secrets/s03_smoke_token", encoding="utf-8").read().strip()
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
    request_a = make_request(command_id="cmd-s03-" + run_id + "-a", resource_id=resource_id,
                             trace_id=trace_id, paused=True)
    request_b = make_request(command_id="cmd-s03-" + run_id + "-b", resource_id=resource_id,
                             trace_id=trace_id, paused=False)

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
    print("S03_HTTP=passed concurrent_cas=one_winner idempotent_replay=passed audit=single run=" + run_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
