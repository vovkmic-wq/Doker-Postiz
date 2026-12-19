"""Run one explicitly scoped local S02/S09/S10 recipe preparation worker."""

import json
import os
import re
import signal
import sqlite3
import threading
import uuid
from contextlib import closing
from pathlib import Path

from recipe_advance_worker import advance, read_record, result_id
from recipe_language_review import policy_version
from recipe_model_worker import ModelAssets, execute_claim
from recipe_normalizer_worker import _identity, _sha
from recipe_prepare_relay import PreparationRelay
from recipe_worker_heartbeat import WorkerHeartbeat
from recipe_sealed_inputs import SealedInputs
from recipe_review_policy import FORMAT
from recipe_reviewer_worker import review_claim
from recipe_translator_worker import translate_claim
from effect_executor import EffectExecutor


TASK = {"S02": "advance-workflow", "S09": "translate", "S10": "review"}


class RightsReader:
    def __init__(self, adapter):
        self.adapter = adapter

    def head(self, _, request):
        return self.adapter.store.head(self.adapter.principal, request)

    def read_chunk(self, _, request):
        return self.adapter.store.read_chunk(self.adapter.principal, request)


class PreparationWorker:
    def __init__(
        self, client, adapter, *, identity, role, policy, policy_id, root, evidence, language_transport=None
    ):
        self.client, self.adapter, self.identity, self.role = client, adapter, identity, role
        self.policy, self.policy_id, self.root, self.evidence = policy, policy_id, Path(root), Path(evidence)
        if role != client.role or role not in TASK or policy.get("scope") != "synthetic-recipes-prepare":
            raise ValueError("RECIPE_WORKER_SCOPE_INVALID")
        self.language_transport = language_transport
        self.path = self.root / "worker.sqlite"
        self.relay = (
            PreparationRelay(
                client, self.root / "relay.sqlite", policy_id=policy_id, policy_hash=_sha(policy)
            )
            if role == "S02"
            else None
        )
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS claim(slot INTEGER PRIMARY KEY CHECK(slot=1),request TEXT NOT NULL,job TEXT,digest TEXT,result TEXT)"
            )

    def invoke(self, claim, *, client=None):
        client = client or self.client
        t = claim["envelope"]
        if t["policy_version"] != self.policy_id or t["task_type"] != TASK[self.role]:
            raise ValueError("RECIPE_WORKER_POLICY_MISMATCH")
        a = ModelAssets(self.adapter, t["trace_id"])
        if self.role == "S02":
            return advance(claim, client=client, assets=a, worker=self.identity)

        def sealed():
            return SealedInputs(a, t, read_record(client, {"kind": "workflow", "id": t["workflow_id"]}))

        p = t["payload"]
        if self.role == "S09":
            conf = self.policy["translate"]

            def run():
                snapshots = sealed()

                def sealed_inputs(op, b):
                    return snapshots.save(op, "input", b)[0]

                return translate_claim(
                    claim,
                    client=client,
                    worker=self.identity,
                    pin=conf["pin"],
                    budget={**conf["budget"], "deadline_at": p["deadline_at"]},
                    expected_format=conf["format"],
                    save_input=sealed_inputs,
                    save_raw=lambda op, b: a.save(op, "translated-raw", b)[0],
                    read_ref=a.read,
                )
        else:
            ctx = p["context"]
            english = ctx["english"]
            # The read-only editorial bundle is selected by the exact archived original digest.
            source = english["source"]
            name = source["original"]["sha256"]
            if not re.fullmatch("[0-9a-f]{64}", name):
                raise ValueError("RECIPE_WORKER_ORIGINAL_INVALID")

            def read(name):
                return json.loads((self.evidence / name).read_bytes())

            dossier = read(name + ".json")
            terms = dossier["current_terms"]
            conf = self.policy["review"]
            if (
                dossier["candidate"]["original"] != source["original"]
                or conf["pin"] != p["review_profile"]
                or policy_version(dossier["language_policy"]) != conf["language"]
                or terms.get("text")
                != self.policy["source_grants"][source["source_id"]]["license_terms_sha256"]
            ):
                raise ValueError("RECIPE_WORKER_REVIEW_INPUT_MISMATCH")
            normalized = read_record(
                client, {"kind": "recipe", "id": t["recipe_id"]}, ctx["russian_revision"]["revision"] - 1
            )["record"]

            def run():
                return review_claim(
                    claim,
                    client=client,
                    worker=self.identity,
                    assets=sealed(),
                    executor=EffectExecutor(
                        state_client=client, executor_role=self.role, executor_identity=self.identity
                    ),
                    expected_format=FORMAT,
                    language_policy=dossier["language_policy"],
                    language_url="http://languagetool:8010/v2/check",
                    normalized=normalized,
                    profile=dossier["profile"],
                    candidate=dossier["candidate"],
                    current_terms=terms,
                    store=RightsReader(self.adapter),
                    transport=self.language_transport,
                )

        return execute_claim(claim, client=client, assets=a, role=self.role, worker=self.identity, invoke=run)

    def once(self):
        if self.relay:
            self.relay.scan()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT OR IGNORE INTO claim(slot,request) VALUES(1,?)", ("claim-" + uuid.uuid4().hex,)
            )
            request, job, digest, rid = db.execute(
                "SELECT request,job,digest,result FROM claim WHERE slot=1"
            ).fetchone()

        def finish():
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("DELETE FROM claim WHERE request=?", (request,))

        if job:
            state = self.client.post("jobs.inspect", {"by": "job_id", "job_id": job}).get("job", {})
            if state.get("input_hash") != digest or state.get("task_type") != TASK[self.role]:
                raise ValueError("RECIPE_WORKER_REPLAY_CONFLICT")
            if state["state"] in {"succeeded", "rejected"} and state.get("result_id") == rid:
                finish()
                return 0
            if state["state"] == "finishing":
                return 1
            if state["state"] != "running" or state["lease"]["worker_id"] != self.identity:
                raise ValueError("RECIPE_WORKER_CLAIM_UNCONFIRMED")
        claim = self.client.post(
            "jobs.claim", {"request_id": request, "task_types": [TASK[self.role]], "lease_seconds": 300}
        )
        if claim["state"] == "empty" and not job:
            finish()
            return claim["poll_after_ms"] / 1000
        if claim["state"] == "activating":
            return claim["poll_after_ms"] / 1000
        if claim["state"] != "active":
            raise ValueError("RECIPE_WORKER_CLAIM_UNCONFIRMED")
        t = claim["envelope"]
        rid = result_id(t) if self.role == "S02" else _identity("result-model-", t)
        if job and (job, digest) != (t["job_id"], t["input_hash"]):
            raise ValueError("RECIPE_WORKER_CLAIM_CHANGED")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "UPDATE claim SET job=?,digest=?,result=? WHERE request=?",
                (t["job_id"], t["input_hash"], rid, request),
            )
        if self.role == "S02":
            self.invoke(claim)
        else:
            with WorkerHeartbeat(self.client, claim, self.path) as bound:
                self.invoke(claim, client=bound)
        # Read back the C04 terminal result before clearing the persisted request.
        return 0


def main():
    from recipe_role_config import configured

    role = os.environ["RECIPE_ROLE"]
    client, adapter, policy, identity = configured(role)
    try:
        worker = PreparationWorker(
            client,
            adapter,
            identity=identity,
            role=role,
            policy=policy,
            policy_id=os.environ["RECIPE_POLICY_ID"],
            root="/var/lib/recipe-role",
            evidence="/etc/recipe-evidence",
        )
        stopped = threading.Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *args: stopped.set())
        while not stopped.is_set():
            stopped.wait(worker.once())
    finally:
        client.close()


if __name__ == "__main__":
    main()
