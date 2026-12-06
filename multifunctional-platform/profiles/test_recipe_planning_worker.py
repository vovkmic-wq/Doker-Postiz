"""Offline crash/replay checks for the one-shot S19/S20 planning worker."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing

import pytest

from recipe_planning import planning_result, ready_record, reserve_key
from recipe_planning_worker import run_one


WORKER_ID = "recipe-worker-fixture"
REQUEST_ID = "recipe-request-fixture-001"
NOW = "2026-11-29T12:00:00Z"
POLICY = {"policy_id": "recipe-policy-fixture", "version": "1", "sha256": "a" * 64}


def _asset(asset_id):
    return {"asset_id": asset_id, "revision": 1, "sha256": hashlib.sha256(asset_id.encode()).hexdigest()}


def _snapshot():
    return {
        "recipe_revision": {"recipe_id": "recipe-fixture-001", "revision": 3, "sha256": "b" * 64},
        "sealed_snapshot": _asset("snapshot-fixture"),
        "policy": POLICY,
        "cuisine": "fixture",
        "category": "fixture",
        "not_before": "2026-11-29T00:00:00Z",
        "expires_at": "2026-11-30T00:00:00Z",
        "ready_for": [
            {"platform": "max", "target_id": "max-fixture"},
            {"platform": "telegram", "target_id": "telegram-fixture"},
        ],
        "rights_evidence": [_asset("rights-fixture")],
        "conversion_evidence": _asset("conversion-fixture"),
        "review_report": _asset("review-fixture"),
        "opening_photo": _asset("photo-fixture"),
        "media_evidence": [_asset("media-fixture")],
    }


def _task(role):
    snapshot = _snapshot()
    if role == "S19":
        task_type = "refill-reserve"
        payload = {
            "reserve_id": reserve_key(snapshot["recipe_revision"]["recipe_id"]),
            "expected_revision": 0,
            "as_of": NOW,
            "limits": {
                "policy": POLICY,
                "target": 6,
                "refill_at": 3,
                "maximum": 12,
                "parallel_preparation_limit": 2,
                "cuisines": [],
                "categories": [],
            },
            "counts": {"ready": 0, "assigned": 0, "preparing": 0,
                       "rejected": 0, "cancelled": 0, "unknown": 0},
            "ready": [snapshot],
            "holiday_policy": {"preparation_lead_days": 0, "publication_lead_days": 0, "events": []},
            "available_sources": [],
        }
    else:
        task_type = "plan"
        payload = {
            "calendar_id": "calendar-fixture-001",
            "expected_revision": 0,
            "plan_day": "2026-11-29",
            "timezone": "UTC",
            "as_of": NOW,
            "policy": POLICY,
            "logical_recipe_plan": 1,
            "min_recipe_gap_seconds": 3600,
            "global_paused": False,
            "global_pause_revision": 0,
            "target_windows": [
                {"target": target, "paused": False, "pause_revision": 0,
                 "unknown_operations": []}
                for target in snapshot["ready_for"]
            ],
            "holiday_policy": {"preparation_lead_days": 0, "publication_lead_days": 0, "events": []},
            "ready_recipes": [snapshot],
            "reader_quota": {"per_reader_per_day": 1, "plan_percent": 10,
                             "logical_limit": 0, "reserved": 0, "completed": 0, "requests": []},
            "ad_policy": {"state": "disabled", "reason": "owner_disabled"},
            "ad_candidates": [],
            "existing_reservations": [],
        }
    task = {
        "contract_version": "1",
        "job_id": f"job-{role.lower()}-fixture-001",
        "operation_id": f"operation-{role.lower()}-fixture-001",
        "trace_id": "trace-recipe-fixture-001",
        "input_hash": "c" * 64,
        "policy_version": "recipe-policy-v1",
        "task_type": task_type,
        "workflow_id": "workflow-recipe-fixture-001",
        "payload": payload,
        "recipe_id": snapshot["recipe_revision"]["recipe_id"],
    }
    identity = {
        key: task[key]
        for key in (
            "contract_version", "task_type", "policy_version", "recipe_id",
            "workflow_id", "payload", "effect_plan",
        )
        if key in task
    }
    task["input_hash"] = hashlib.sha256(
        json.dumps(identity, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()
    return task


class SimulatedCrash(RuntimeError):
    """A synthetic lost response or worker interruption at an API boundary."""


class FakeRecept:
    def __init__(self, role, worker_id, request_id, failpoint=None):
        self.task = _task(role)
        self.role = role
        self.worker_id = worker_id
        self.request_id = request_id
        self.failpoint = failpoint
        self.failed = False
        self.claim_calls = []
        self.claim_assignments = {}
        self.command_reads = 0
        self.state_reads = 0
        self.pin_calls = []
        self.pin_effects = {}
        self.write_calls = 0
        self.write_result_id = None
        self.write_effects = {}
        self.complete_calls = 0
        self.completed_result_id = None
        self.outbox_events = set()
        self.receipt = None

    def _active_claim(self):
        env = self.task
        proof = {
            "job_id": env["job_id"], "queue_epoch": 4,
            "claim_token": "synthetic-claim-token-000000000001",
            "expected_revision": 1,
        }
        grant = {
            "resource": ({"kind": "reserve", "id": env["payload"]["reserve_id"]}
                         if env["task_type"] == "refill-reserve"
                         else {"kind": "slot", "id": env["payload"]["calendar_id"]}),
            "binding_id": f"binding-{self.role.lower()}-fixture",
            "job_id": env["job_id"], "queue_epoch": 4,
            "operation_id": env["operation_id"], "input_hash": env["input_hash"],
            "worker_id": self.worker_id, "resource_fence": 7,
            "not_after": "2026-11-30T12:00:00Z",
        }
        return {"state": "active", "envelope": env, "proof": proof, "grant": grant,
                "lease_until": "2026-11-30T12:00:00Z"}

    def post(self, operation, body):
        if operation == "jobs.inspect":
            assert body["by"] == "job_id"
            job_id = body["job_id"]
            if self.completed_result_id:
                return {"state": "found", "job": {
                    "job_id": job_id, "task_type": self.task["task_type"],
                    "state": "succeeded", "result_id": self.completed_result_id,
                }}
            return {"state": "found", "job": {
                "job_id": job_id, "task_type": self.task["task_type"],
                "state": "running",
            }}
        if operation == "jobs.claim":
            self.claim_calls.append(body.copy())
            assert body["request_id"] == self.request_id
            assert body["task_types"] == [self.task["task_type"]]
            key = (self.role, self.worker_id, self.request_id)
            if self.failpoint in {"activating-then-active", "activating-forever"} and not self.failed:
                self.failed = True
                return {"state": "activating", "poll_after_ms": 0}
            if self.failpoint == "activating-forever":
                return {"state": "activating", "poll_after_ms": 0}
            if key not in self.claim_assignments:
                self.claim_assignments[key] = self._active_claim()
            claim = self.claim_assignments[key]
            mutations = {
                "claim-binding-operation": ("grant", "operation_id"),
                "claim-binding-grant-job": ("grant", "job_id"),
                "claim-binding-input": ("grant", "input_hash"),
                "claim-binding-resource": ("grant", "resource"),
                "claim-binding-epoch": ("grant", "queue_epoch"),
                "claim-binding-proof-job": ("proof", "job_id"),
                "claim-binding-proof-epoch": ("proof", "queue_epoch"),
                "claim-binding-envelope-job": ("envelope", "job_id"),
            }
            if self.failpoint in mutations:
                section, field = mutations[self.failpoint]
                changed = {**claim[section]}
                if field == "resource":
                    changed[field] = {"kind": "recipe", "id": "other-recipe"}
                elif field == "queue_epoch":
                    changed[field] += 1
                elif field == "input_hash":
                    changed[field] = "d" * 64
                else:
                    changed[field] = "other-value"
                claim = {**claim, section: changed}
            if self.failpoint == "claim-response-lost" and not self.failed:
                self.failed = True
                raise SimulatedCrash("claim response lost after server assignment")
            return claim
        if operation == "state.read":
            self.state_reads += 1
            assert self.role == "S20"
            assert body["resource"] == {"kind": "reserve", "id": reserve_key(self.task["recipe_id"])}
            return {"entry": {"record": ready_record(self.task["payload"]["ready_recipes"][0]),
                              "revision": 1}}
        if operation == "state.inspect_command":
            self.command_reads += 1
            if self.failpoint == "after-journal-insert" and not self.failed:
                self.failed = True
                raise SimulatedCrash("worker interrupted after local claim journal insert")
            if self.receipt:
                return {"state": "applied", "receipt": self.receipt}
            if self.failpoint == "unknown-command":
                return {"state": "unknown"}
            return {"state": "missing"}
        if operation == "assets.pin":
            self.pin_calls.append(body.copy())
            asset = body["asset"]
            key = (asset["asset_id"], asset["revision"], body["reference_id"], body["scope"])
            self.pin_effects.setdefault(key, {"state": "pinned", "asset": asset,
                                              "reference_id": body["reference_id"],
                                              "scope": body["scope"]})
            if (self.failpoint == "partial-pin-response-lost" and len(self.pin_effects) == 1
                    and not self.failed):
                self.failed = True
                raise SimulatedCrash("first asset pin committed but response was lost")
            return self.pin_effects[key]
        if operation == "state.write":
            self.write_calls += 1
            command_id = body["command_id"]
            if not self.receipt:
                result = planning_result(self.task)
                self.receipt = {"audit_id": result["audit_id"],
                                "outbox_event_ids": result["outbox_ids"]}
                from recipe_planning import planning_command_id, tagged

                self.write_result_id = tagged("result-plan-", planning_command_id(self.task))
                self.write_effects[command_id] = 1
                self.outbox_events.update(item["event_id"] for item in body["outbox"])
            if self.failpoint == "state-write-response-lost" and not self.failed:
                self.failed = True
                raise SimulatedCrash("state.write committed but response was lost")
            return self.receipt
        if operation == "jobs.complete":
            self.complete_calls += 1
            self.completed_result_id = body["result_id"]
            if self.failpoint == "complete-response-lost" and not self.failed:
                self.failed = True
                raise SimulatedCrash("jobs.complete committed but response was lost")
            return {"state": "final", "job": {"job_id": self.task["job_id"],
                    "task_type": self.task["task_type"], "state": "succeeded",
                    "result_id": self.completed_result_id}}
        raise AssertionError(f"unexpected Recept operation: {operation}")


@pytest.mark.parametrize("role", ["S19", "S20"])
@pytest.mark.parametrize("failpoint", [
    "claim-response-lost", "after-journal-insert",
    "partial-pin-response-lost", "state-write-response-lost", "complete-response-lost",
])
def test_planning_worker_replays_same_durable_attempt_after_crash(tmp_path, role, failpoint):
    journal = tmp_path / f"{role.lower()}-claims.sqlite"
    client = FakeRecept(role, WORKER_ID, REQUEST_ID, failpoint)

    with pytest.raises(SimulatedCrash):
        run_one(client, role, WORKER_ID, REQUEST_ID, journal)
    result = run_one(client, role, WORKER_ID, REQUEST_ID, journal)

    assert result["state"] == "final"
    assert len(client.claim_assignments) == 1
    assert len(client.claim_calls) == (1 if failpoint == "complete-response-lost" else 2)
    assert {call["request_id"] for call in client.claim_calls} == {REQUEST_ID}
    expected_assets = len(ready_record(
        client.task["payload"]["ready"][0] if role == "S19"
        else client.task["payload"]["ready_recipes"][0]
    )["evidence"])
    assert len(client.pin_calls) == expected_assets + (1 if failpoint == "partial-pin-response-lost" else 0)
    assert len(client.pin_effects) == expected_assets
    assert client.write_calls == 1
    assert len(client.write_effects) == 1
    assert len(client.outbox_events) == 1
    assert client.complete_calls == 1
    assert client.state_reads == (0 if role == "S19" else
                                  (2 if failpoint == "partial-pin-response-lost" else 1))
    with closing(sqlite3.connect(journal)) as db:
        rows = db.execute("SELECT role,worker,request_id,job_id,result_id FROM claims").fetchall()
    assert rows == [(role, WORKER_ID, REQUEST_ID, client.task["job_id"], client.write_result_id)]


@pytest.mark.parametrize("role", ["S19", "S20"])
def test_planning_worker_unknown_command_fails_without_writing_or_completing(tmp_path, role):
    client = FakeRecept(role, WORKER_ID, REQUEST_ID, "unknown-command")
    journal = tmp_path / "claims.sqlite"
    for _ in range(2):
        with pytest.raises(ValueError, match="PLANNING_COMMAND_UNKNOWN"):
            run_one(client, role, WORKER_ID, REQUEST_ID, journal)
    assert len(client.claim_calls) == 2
    assert len(client.claim_assignments) == 1
    assert client.pin_calls == []
    assert client.write_calls == 0
    assert client.complete_calls == 0
    with closing(sqlite3.connect(journal)) as db:
        assert db.execute("SELECT COUNT(*) FROM claims").fetchone() == (1,)


def test_planning_worker_reconciles_conflicting_persisted_local_claim(tmp_path):
    role = "S19"
    client = FakeRecept(role, WORKER_ID, REQUEST_ID)
    journal = tmp_path / "claims.sqlite"
    with closing(sqlite3.connect(journal)) as db, db:
        db.execute("CREATE TABLE claims (role TEXT, worker TEXT, request_id TEXT, job_id TEXT NOT NULL, result_id TEXT NOT NULL, PRIMARY KEY(role,worker,request_id))")
        db.execute("INSERT INTO claims VALUES(?,?,?,?,?)", (role, WORKER_ID, REQUEST_ID,
                  "job-conflicting-fixture", "result-conflicting-fixture"))
    with pytest.raises(ValueError, match="PLANNING_CLAIM_CONFLICT"):
        run_one(client, role, WORKER_ID, REQUEST_ID, journal)
    assert len(client.claim_calls) == 1
    assert client.pin_calls == []
    assert client.write_calls == 0
    assert client.complete_calls == 0


@pytest.mark.parametrize("role", ["S19", "S20"])
def test_planning_worker_retries_activating_with_same_request_until_active(tmp_path, role):
    client = FakeRecept(role, WORKER_ID, REQUEST_ID, "activating-then-active")
    result = run_one(client, role, WORKER_ID, REQUEST_ID, tmp_path / "claims.sqlite")
    assert result["state"] == "final"
    assert len(client.claim_calls) == 2
    assert all(call["request_id"] == REQUEST_ID for call in client.claim_calls)


@pytest.mark.parametrize("role", ["S19", "S20"])
def test_planning_worker_fails_closed_on_persistent_activating(tmp_path, role):
    client = FakeRecept(role, WORKER_ID, REQUEST_ID, "activating-forever")
    with pytest.raises(ValueError, match="PLANNING_CLAIM_ACTIVATING"):
        run_one(client, role, WORKER_ID, REQUEST_ID, tmp_path / "claims.sqlite")
    assert len(client.claim_calls) == 120
    assert client.pin_calls == []
    assert client.write_calls == 0
    assert client.complete_calls == 0


@pytest.mark.parametrize("role", ["S19", "S20"])
@pytest.mark.parametrize("binding", [
    "operation", "grant-job", "input", "resource", "epoch", "proof-job",
    "proof-epoch", "envelope-job",
])
def test_planning_worker_rejects_cross_bound_claim_before_pinning(tmp_path, role, binding):
    client = FakeRecept(role, WORKER_ID, REQUEST_ID, f"claim-binding-{binding}")
    with pytest.raises(ValueError, match="PLANNING_CLAIM_MISMATCH"):
        run_one(client, role, WORKER_ID, REQUEST_ID, tmp_path / "claims.sqlite")
    assert client.pin_calls == []
    assert client.write_calls == 0
    assert client.complete_calls == 0
