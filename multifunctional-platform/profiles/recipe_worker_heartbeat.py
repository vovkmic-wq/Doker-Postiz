"""Renew a model worker's current C03 fence through C04, preserving the original ID on uncertainty."""

from contextlib import closing
import sqlite3
import threading
import uuid

from recept_http import ReceptOutcomeUnknown


class WorkerHeartbeat:
    def __init__(self, client, claim, path, interval=60):
        self.client, self.claim, self.path, self.interval = client, claim, path, interval
        self.stop = threading.Event()
        self.failure = None
        self.role = client.role

    def post(self, operation, payload):
        self.check()
        return self.client.post(operation, payload)

    def check(self):
        if self.failure:
            raise ValueError("RECIPE_MODEL_LEASE_UNCONFIRMED") from self.failure

    def pulse(self):
        job = self.claim["proof"]["job_id"]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS heartbeat(job TEXT PRIMARY KEY, renewal TEXT NOT NULL)")
            db.execute(
                "INSERT OR IGNORE INTO heartbeat(job,renewal) VALUES(?,?)", (job, "renew-" + uuid.uuid4().hex)
            )
            renewal = db.execute("SELECT renewal FROM heartbeat WHERE job=?", (job,)).fetchone()[0]
        req = {"proof": self.claim["proof"], "lease_seconds": 300, "renewal_id": renewal}
        try:
            reply = self.client.post("jobs.heartbeat", req)
        except ReceptOutcomeUnknown:
            # C03 checks the saved renewal ID and returns the original active fence.
            reply = self.client.post("jobs.heartbeat", req)
        old = self.claim["grant"]
        current = reply["grant"]
        if (
            reply["job_id"] != job
            or reply["revision"] != req["proof"]["expected_revision"]
            or reply["lease_until"] != current.get("not_after")
            or {k: v for k, v in current.items() if k != "not_after"}
            != {k: v for k, v in old.items() if k != "not_after"}
        ):
            raise ValueError("RECIPE_MODEL_RENEWAL_FENCE_CHANGED")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM heartbeat WHERE job=? AND renewal=?", (job, renewal))

    def __enter__(self):
        # S03 must confirm the fence before any new native operation, including after restart.
        self.pulse()

        def maintain():
            while not self.stop.wait(self.interval):
                try:
                    self.pulse()
                except Exception as exc:
                    self.failure = exc
                    break

        self.thread = threading.Thread(target=maintain, name="recipe-claim-heartbeat", daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()
