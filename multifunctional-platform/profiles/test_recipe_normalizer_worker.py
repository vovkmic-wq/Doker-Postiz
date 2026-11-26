"""Synthetic S08 orchestration checks using C03/C04 and C05 fakes."""

import copy
import hashlib
import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from artifact_store import VolumeAssetStore
from recept_http import ReceptOutcomeUnknown
from recipe_normalizer_worker import RecipeNormalizerWorker
from recipe_rules_asset import C05RecipeRulesAdapter
from test_recipe_normalizer import update_recipe_revision
from test_recipe_rules_asset import PREPARATION, seed_source_asset
from test_recipe_task_contract import active_claim


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def prepare_claim(store, *, ambiguous=False, target_servings=None):
    claim = active_claim()
    payload = claim["envelope"]["payload"]
    source = seed_source_asset(store, b"synthetic source recipe")
    payload["original_asset"] = source
    payload["original"]["source"]["original"] = source
    if ambiguous:
        payload["original"]["ingredients"][0]["amount"] = {
            "quantity": "1",
            "unit": "cup",
            "lexeme": "1 cup",
        }
    if target_servings is not None:
        payload["target_servings"] = target_servings
    update_recipe_revision(payload)
    identity = {
        "contract_version": "1",
        "task_type": "normalize",
        "policy_version": claim["envelope"]["policy_version"],
        "payload": payload,
        "recipe_id": claim["envelope"]["recipe_id"],
        "workflow_id": claim["envelope"]["workflow_id"],
    }
    claim["envelope"]["input_hash"] = hashlib.sha256(canonical(identity)).hexdigest()
    claim["grant"]["input_hash"] = claim["envelope"]["input_hash"]
    claim["proof"]["expected_revision"] = payload["original_revision"]["revision"]
    claim["grant"]["resource"] = {
        "kind": "recipe",
        "id": claim["envelope"]["recipe_id"],
    }
    return claim


class SyntheticCore:
    def __init__(self, claim, *, crash_before_complete=False, drop_state_write_ack=False):
        payload = claim["envelope"]["payload"]
        recipe = copy.deepcopy(payload["original"])
        workflow = {
            "stage": "normalize",
            "state": "running",
            "snapshot_hash": "0" * 64,
            "policy_hash": "a" * 64,
            "evidence": [],
            "blockers": [],
        }
        self.entries = {
            ("recipe", recipe["recipe_id"]): self._entry(
                "recipe", recipe["recipe_id"], recipe, recipe["revision"]
            ),
            ("workflow", claim["envelope"]["workflow_id"]): self._entry(
                "workflow", claim["envelope"]["workflow_id"], workflow, 1
            ),
        }
        self.receipts = {}
        self.completions = []
        self.crash_before_complete = crash_before_complete
        self.drop_state_write_ack = drop_state_write_ack
        self.write_calls = 0
        envelope = claim["envelope"]
        grant = claim["grant"]
        self.job = {
            "state": "running",
            "job_id": envelope["job_id"],
            "operation_id": envelope["operation_id"],
            "input_hash": envelope["input_hash"],
            "task_type": "normalize",
            "resource": grant["resource"],
            "revision": 2,
            "available_at": "2026-11-26T10:00:00Z",
            "updated_at": "2026-11-26T10:00:00Z",
            "lease": {
                "worker_id": grant["worker_id"],
                "queue_epoch": grant["queue_epoch"],
                "binding_id": grant["binding_id"],
                "lease_until": claim["lease_until"],
            },
        }

    @staticmethod
    def _entry(kind, identity, record, revision):
        return {
            "kind": kind,
            "id": identity,
            "revision": revision,
            "record_hash": sha(record),
            "record": record,
            "updated_at": "2026-11-26T10:00:00Z",
        }

    def post(self, operation, body):
        if operation == "state.read":
            resource = body["resource"]
            entry = self.entries[(resource["kind"], resource["id"])]
            return {"state": "found", "entry": copy.deepcopy(entry)}
        if operation == "state.inspect_command":
            receipt = self.receipts.get(body["command_id"])
            return {"state": "applied", "receipt": receipt} if receipt else {"state": "missing"}
        if operation == "state.write":
            self.write_calls += 1
            receipt = {
                "command_id": body["command_id"],
                "command_hash": body["command_hash"],
                "audit_id": "audit-synthetic-1",
                "committed_at": "2026-11-26T10:01:00Z",
                "resources": [],
                "outbox_event_ids": [item["event_id"] for item in body["outbox"]],
            }
            for change in body["changes"]:
                key = (change["kind"], change["id"])
                before = self.entries[key]
                assert change["expected_revision"] == before["revision"]
                entry = self._entry(
                    change["kind"], change["id"], change["record"], before["revision"] + 1
                )
                self.entries[key] = entry
                receipt["resources"].append(
                    {
                        "resource": {"kind": change["kind"], "id": change["id"]},
                        "revision": entry["revision"],
                        "record_hash": entry["record_hash"],
                    }
                )
            self.receipts[body["command_id"]] = receipt
            if self.drop_state_write_ack:
                self.drop_state_write_ack = False
                raise ReceptOutcomeUnknown("state.write")
            return receipt
        if operation == "jobs.inspect":
            assert body == {"by": "job_id", "job_id": self.job["job_id"]}
            return {"state": "found", "job": copy.deepcopy(self.job)}
        if operation == "jobs.complete":
            if self.crash_before_complete:
                self.crash_before_complete = False
                raise RuntimeError("synthetic process crash after C03 commit")
            self.completions.append(body)
            self.job = {
                **{key: value for key, value in self.job.items() if key != "lease"},
                "state": body["outcome"]["state"],
                "result_id": body["result_id"],
                "outcome": body["outcome"],
            }
            return {
                "state": "final",
                "job": {},
                "result_id": body["result_id"],
                "audit_id": "audit-finish",
            }
        raise AssertionError(operation)


def build_adapter(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    key = Ed25519PrivateKey.generate()
    adapter = C05RecipeRulesAdapter(
        store,
        principal=PREPARATION,
        signer=key.sign,
        verifier=key.public_key().verify,
        key_id="synthetic-worker-key",
    )
    return store, adapter


def test_s08_commits_recipe_and_outbox_before_c04_completion(tmp_path):
    store, adapter = build_adapter(tmp_path)
    claim = prepare_claim(store)
    core = SyntheticCore(claim)
    result = RecipeNormalizerWorker(
        state_jobs_client=core, rules_adapter=adapter, worker_id="worker-normalizer-1"
    ).execute_active_claim(claim)

    assert result["result"]["status"] == "normalized"
    assert len(core.completions) == 1
    assert core.completions[0]["outcome"]["state"] == "succeeded"
    assert len(result["commit"]["outbox_event_ids"]) == 1
    assert core.entries[("recipe", claim["envelope"]["recipe_id"])]["record"]["revision"] == 2

    replay = RecipeNormalizerWorker(
        state_jobs_client=core, rules_adapter=adapter, worker_id="worker-normalizer-1"
    ).execute_active_claim(claim)
    assert replay["completion"]["state"] == "reconciled"
    assert len(core.completions) == 1


def test_s08_portion_scale_is_bound_to_claim_and_commits_one_recipe_revision(tmp_path):
    store, adapter = build_adapter(tmp_path)
    claim = prepare_claim(store, target_servings="4")
    original = claim["envelope"]["payload"]["original"]
    core = SyntheticCore(claim)

    result = RecipeNormalizerWorker(
        state_jobs_client=core, rules_adapter=adapter, worker_id="worker-normalizer-1"
    ).execute_active_claim(claim)

    saved_recipe = core.entries[("recipe", claim["envelope"]["recipe_id"])]["record"]
    assert result["result"]["status"] == "normalized"
    assert saved_recipe["servings"] == "4"
    assert saved_recipe["revision"] == original["revision"] + 1
    assert result["commit"]["outbox_event_ids"]
    assert len(core.completions) == 1
    assert core.completions[0]["outcome"]["state"] == "succeeded"


def test_s08_recovers_c03_commit_before_completing_same_c04_claim(tmp_path):
    store, adapter = build_adapter(tmp_path)
    claim = prepare_claim(store)
    core = SyntheticCore(claim, crash_before_complete=True)
    worker = RecipeNormalizerWorker(
        state_jobs_client=core, rules_adapter=adapter, worker_id="worker-normalizer-1"
    )

    try:
        worker.execute_active_claim(claim)
    except RuntimeError as error:
        assert "synthetic process crash" in str(error)
    else:
        raise AssertionError("synthetic crash was not injected")
    assert len(core.receipts) == 1
    assert not core.completions

    recovered = worker.execute_active_claim(claim)

    assert recovered["result"]["status"] == "normalized"
    assert len(core.receipts) == 1
    assert len(core.completions) == 1


def test_s08_inspects_unknown_c03_write_before_any_new_commit(tmp_path):
    store, adapter = build_adapter(tmp_path)
    claim = prepare_claim(store)
    core = SyntheticCore(claim, drop_state_write_ack=True)
    worker = RecipeNormalizerWorker(
        state_jobs_client=core, rules_adapter=adapter, worker_id="worker-normalizer-1"
    )

    try:
        worker.execute_active_claim(claim)
    except ReceptOutcomeUnknown:
        pass
    else:
        raise AssertionError("state.write ACK loss was not injected")

    result = worker.execute_active_claim(claim)

    assert result["result"]["status"] == "normalized"
    assert core.write_calls == 1
    assert len(core.completions) == 1


def test_editor_required_is_durable_and_rejected_at_c04(tmp_path):
    store, adapter = build_adapter(tmp_path)
    claim = prepare_claim(store, ambiguous=True)
    core = SyntheticCore(claim)

    result = RecipeNormalizerWorker(
        state_jobs_client=core, rules_adapter=adapter, worker_id="worker-normalizer-1"
    ).execute_active_claim(claim)

    assert result["result"]["status"] == "editor_required"
    assert not result["commit"]["outbox_event_ids"]
    assert core.completions[0]["outcome"]["state"] == "rejected"
    assert (
        core.entries[("recipe", claim["envelope"]["recipe_id"])]["record"]
        == claim["envelope"]["payload"]["original"]
    )
