"""Relay only the opted-in recipe preparation stages from C03 to C04."""

import sqlite3
from contextlib import closing

from recipe_advance_worker import read_record, task_hash
from recipe_normalizer_worker import _sha


class PreparationRelay:
    def __init__(self, client, journal, *, policy_id, policy_hash):
        self.client, self.journal = client, journal
        self.policy_id, self.policy_hash = policy_id, policy_hash
        if client.role != "S02":
            raise ValueError("RECIPE_RELAY_ROLE_INVALID")
        with self.db() as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS sent(event TEXT PRIMARY KEY, digest TEXT NOT NULL, acked INTEGER NOT NULL DEFAULT 0)"
            )

    def db(self):
        return closing(sqlite3.connect(self.journal))

    def eligible(self, task):
        if task["policy_version"] != self.policy_id:
            return False
        if task["task_type"] in {"translate", "review"}:
            return True
        if task["task_type"] != "advance-workflow":
            return False
        p = task["payload"]
        previous = self.client.post("jobs.inspect", {"by": "job_id", "job_id": p["predecessor_job_id"]}).get(
            "job", {}
        )
        return (
            previous.get("task_type") in {"normalize", "translate"}
            and previous.get("state") == "succeeded"
            and previous.get("operation_id") == p["predecessor_operation_id"]
            and previous.get("input_hash") == p["predecessor_input_hash"]
            and previous["outcome"]["commit_ids"] == [p["predecessor_commit_id"]]
        )

    def process(self, event):
        task, key = event["envelope"], event["event_id"]
        digest = _sha(event)
        with self.db() as db:
            prior = db.execute("SELECT digest,acked FROM sent WHERE event=?", (key,)).fetchone()
        if prior and prior[0] != digest:
            raise ValueError("RECIPE_RELAY_EVENT_CHANGED")
        if prior and prior[1]:
            return False
        if not self.eligible(task):
            return False
        policy = read_record(self.client, {"kind": "policy", "id": self.policy_id})["record"]
        if (
            policy["state"] != "enabled"
            or policy["policy_hash"] != self.policy_hash
            or policy["policy_id"] != self.policy_id
            or task_hash(task) != task["input_hash"]
        ):
            raise ValueError("RECIPE_RELAY_POLICY_MISMATCH")
        origin = self.client.post("state.inspect_outbox", {"event_id": key})
        if origin.get("entry", {}).get("job") != event:
            raise ValueError("RECIPE_RELAY_ORIGIN_CHANGED")
        with self.db() as db, db:
            fresh = db.execute("INSERT OR IGNORE INTO sent(event,digest) VALUES(?,?)", (key, digest)).rowcount
        # Once the intent is durable, a restart observes by idempotency key only.
        seen = self.client.post(
            "jobs.inspect", {"by": "idempotency_key", "idempotency_key": event["idempotency_key"]}
        )
        if seen["state"] == "missing" and fresh:
            self.client.post("jobs.submit", event)
            seen = self.client.post(
                "jobs.inspect", {"by": "idempotency_key", "idempotency_key": event["idempotency_key"]}
            )
        job = seen.get("job", {})
        if (
            any(job.get(k) != task[k] for k in ("job_id", "operation_id", "input_hash", "task_type"))
            or job.get("resource") != event["resource"]
        ):
            raise ValueError("RECIPE_RELAY_SUBMISSION_UNCONFIRMED")
        ack = self.client.post(
            "state.ack_outbox",
            dict(
                event_id=key,
                idempotency_key=event["idempotency_key"],
                job_id=task["job_id"],
                input_hash=task["input_hash"],
            ),
        )
        if ack["event_id"] != key or ack["job_id"] != task["job_id"]:
            raise ValueError("RECIPE_RELAY_ACK_UNCONFIRMED")
        with self.db() as db, db:
            db.execute("UPDATE sent SET acked=1 WHERE event=? AND digest=?", (key, digest))
        return True

    def scan(self):
        cursor, count = None, 0
        while True:
            query = {"limit": 100}
            if cursor:
                query["cursor"] = cursor
            reply = self.client.post("state.read_outbox", query)
            count += sum(self.process(row["job"]) for row in reply["entries"])
            cursor = reply.get("next_cursor")
            if not cursor:
                return count
