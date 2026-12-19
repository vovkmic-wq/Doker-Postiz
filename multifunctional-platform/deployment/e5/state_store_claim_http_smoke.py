"""Synthetic PostgreSQL-backed lease/fencing acceptance for S03 C03 claims."""

from __future__ import annotations

import concurrent.futures
import hashlib
import time
import uuid

import httpx

from state_store_service import CONTRACT_SHA256, CONTRACT_VERSION, canonical


def main() -> int:
    s04_token = open("/run/secrets/s04_smoke_token", encoding="utf-8").read().strip()
    s01_token = open("/run/secrets/s03_smoke_token", encoding="utf-8").read().strip()
    base = "http://127.0.0.1:18003/v1/state-store/"
    headers = {"Content-Type": "application/json", "X-Recept-Contract": CONTRACT_VERSION,
               "X-Recept-Contract-SHA256": CONTRACT_SHA256}
    run_id = uuid.uuid4().hex[:14]

    def request(name: str, body: dict, token: str = s04_token) -> httpx.Response:
        return httpx.post(base + name, headers={**headers, "Authorization": "Bearer " + token},
                          content=canonical(body), timeout=10)

    resource = {"kind": "recipe", "id": "recipe-claim-" + run_id}

    def bind(suffix: str, *, lease_seconds: int = 30, queue_epoch: int = 1) -> dict:
        return {"resource": resource, "binding_id": "binding-" + run_id + suffix,
                "job_id": "job-" + run_id + suffix, "queue_epoch": queue_epoch,
                "operation_id": "operation-" + run_id + suffix,
                "input_hash": hashlib.sha256((run_id + suffix).encode()).hexdigest(),
                "worker_id": "worker-s04-claim-smoke", "lease_seconds": lease_seconds}

    candidates = [bind("-a"), bind("-b")]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        responses = [future.result() for future in
                     (pool.submit(request, "bind-claim", body) for body in candidates)]
    winners = [(body, response) for body, response in zip(candidates, responses, strict=True)
               if response.status_code == 200]
    losers = [response for response in responses if response.status_code == 409]
    assert len(winners) == len(losers) == 1, [response.text for response in responses]
    original, first = winners[0]
    active = first.json()
    assert active["state"] == "active" and active["grant"]["resource_fence"] == 1
    assert request("bind-claim", original).json() == active
    lookup = {"resource": resource, "binding_id": original["binding_id"]}
    assert request("inspect-binding", lookup).json() == active
    assert request("inspect-binding", lookup, s01_token).status_code == 403

    grant = active["grant"]
    proof = {key: grant[key] for key in
             ("resource", "binding_id", "job_id", "queue_epoch", "operation_id", "input_hash", "resource_fence")}
    renewal = {"binding": proof, "renewal_id": "renewal-" + run_id, "lease_seconds": 30}
    renewed = request("renew-claim", renewal)
    assert renewed.status_code == 200 and renewed.json()["state"] == "active", renewed.text
    renewed_reply = renewed.json()
    assert renewed_reply["grant"]["resource_fence"] == grant["resource_fence"]
    assert renewed_reply["grant"]["not_after"] > grant["not_after"]
    assert request("renew-claim", renewal).json() == renewed_reply

    revoke = {"binding": proof, "revocation_id": "revoke-" + run_id, "reason": "completed"}
    revoked = request("revoke-claim", revoke)
    assert revoked.status_code == 200 and revoked.json()["state"] == "revoked", revoked.text
    barrier = revoked.json()["barrier"]
    assert barrier["resource_fence"] == grant["resource_fence"] + 1
    assert request("revoke-claim", revoke).json() == revoked.json()
    assert request("inspect-binding", lookup).json() == revoked.json()
    renewal_after_revoke = request("renew-claim", renewal)
    assert renewal_after_revoke.status_code == 200
    assert renewal_after_revoke.json() == revoked.json()

    successor = bind("-successor", queue_epoch=2)
    successor_reply = request("bind-claim", successor)
    assert successor_reply.status_code == 200 and successor_reply.json()["state"] == "active"
    stale_revoke = {**revoke, "revocation_id": "late-revoke-" + run_id}
    assert request("revoke-claim", stale_revoke).status_code == 409
    successor_lookup = {"resource": resource, "binding_id": successor["binding_id"]}
    assert request("inspect-binding", successor_lookup).json() == successor_reply.json()
    successor_grant = successor_reply.json()["grant"]
    successor_proof = {key: successor_grant[key] for key in proof}
    successor_revoke = {"binding": successor_proof,
                        "revocation_id": "revoke-successor-" + run_id, "reason": "completed"}
    assert request("revoke-claim", successor_revoke).status_code == 200

    epoch_claims = [bind("-epoch-a"), bind("-epoch-b")]
    epoch_claims[0]["resource"] = {"kind": "recipe", "id": "recipe-epoch-a-" + run_id}
    epoch_claims[1]["resource"] = {"kind": "recipe", "id": "recipe-epoch-b-" + run_id}
    for candidate in epoch_claims:
        candidate["job_id"] = "job-epoch-reuse-" + run_id
        candidate["queue_epoch"] = 9
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        epoch_responses = [future.result() for future in
                           (pool.submit(request, "bind-claim", body) for body in epoch_claims)]
    epoch_winners = [(body, response) for body, response in zip(epoch_claims, epoch_responses, strict=True)
                     if response.status_code == 200]
    epoch_losers = [response for response in epoch_responses if response.status_code == 409]
    assert len(epoch_winners) == len(epoch_losers) == 1, [response.text for response in epoch_responses]
    _, epoch_response = epoch_winners[0]
    epoch_grant = epoch_response.json()["grant"]
    epoch_proof = {key: epoch_grant[key] for key in proof}
    assert request("revoke-claim", {"binding": epoch_proof,
                                    "revocation_id": "revoke-epoch-" + run_id,
                                    "reason": "completed"}).status_code == 200

    expiring = bind("-expiring", lease_seconds=5)
    expiring["resource"] = {"kind": "recipe", "id": "recipe-expiry-" + run_id}
    expiring["job_id"] = "job-expiry-" + run_id
    expiring["binding_id"] = "binding-expiry-" + run_id
    expiring["operation_id"] = "operation-expiry-" + run_id
    expiring["input_hash"] = hashlib.sha256((run_id + "-expiry").encode()).hexdigest()
    expired_bind = request("bind-claim", expiring)
    assert expired_bind.status_code == 200
    time.sleep(6)
    expiry_lookup = {"resource": expiring["resource"], "binding_id": expiring["binding_id"]}
    expired = request("inspect-binding", expiry_lookup)
    assert expired.status_code == 200 and expired.json()["state"] == "expired"
    expired_grant = expired.json()["grant"]
    expired_proof = {key: expired_grant[key] for key in proof}
    assert request("renew-claim", {"binding": expired_proof, "renewal_id": "renew-expired-" + run_id,
                                   "lease_seconds": 30}).status_code == 409

    expired_successor = {**expiring, "binding_id": "binding-expiry-successor-" + run_id,
                         "job_id": "job-expiry-successor-" + run_id,
                         "operation_id": "operation-expiry-successor-" + run_id,
                         "queue_epoch": 2, "lease_seconds": 30}
    next_expiry = request("bind-claim", expired_successor)
    assert next_expiry.status_code == 200 and next_expiry.json()["state"] == "active"
    assert next_expiry.json()["grant"]["resource_fence"] == 2
    next_grant = next_expiry.json()["grant"]
    next_proof = {key: next_grant[key] for key in proof}
    assert request("revoke-claim", {"binding": next_proof,
                                    "revocation_id": "revoke-expiry-successor-" + run_id,
                                    "reason": "completed"}).status_code == 200

    import psycopg
    dsn = open("/run/secrets/s03_database_dsn", encoding="utf-8").read().strip()
    with psycopg.connect(dsn) as connection, connection.cursor() as cursor:
        cursor.execute("SELECT action,count(*) FROM s03.claim_event WHERE binding_id LIKE %s "
                       "OR binding_id IN (%s,%s) GROUP BY action",
                       ("binding-" + run_id + "%", "binding-expiry-" + run_id,
                        "binding-expiry-successor-" + run_id))
        event_counts = dict(cursor.fetchall())
    assert event_counts == {"bind": 5, "renew": 1, "revoke": 4}, event_counts

    print("S03_CLAIMS=passed concurrent_bind=one_winner epoch_reuse=blocked bind_replay=stable "
          "renew_replay=stable revoke_barrier=advanced stale_revoke=blocked "
          "expiry_no_resurrection=passed event_ledger=10 run=" + run_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
