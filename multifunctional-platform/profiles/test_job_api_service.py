"""C04 accepts only exact C07 output and signed, result-scoped C05 pins."""

import copy

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from artifact_store import VolumeAssetStore
from job_api_service import Jobs, JobError, same_submission
from recipe_normalizer_worker import RecipeNormalizerWorker
from recipe_rules_asset import C05RecipeRulesAdapter
from test_recipe_normalizer_worker import PREPARATION, SyntheticCore, prepare_claim
import job_api_service
from state_store_service import digest


class _ClaimDb:
    def __init__(self, *, candidate=True, prior=None, active=0):
        self.candidate = candidate
        self.prior = prior
        self.active = active
        self.sql = []
        self.params = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params=None):
        self.sql.append(" ".join(sql.split()))
        self.params.append(params)
        normalized = self.sql[-1]
        if "FROM s04.claim_request WHERE worker=%s AND request_id=%s" in normalized:
            return _Result(self.prior)
        if "FROM s04.normalization_job WHERE state='accepted'" in normalized:
            return _Result(_recipe_job() if self.candidate else None)
        if "SELECT count(*) AS n FROM s04.normalization_job" in normalized:
            return _Result({"n": self.active})
        if normalized.startswith("UPDATE s04.normalization_job"):
            return _Result({**_recipe_job(), "state": "activating", "revision": 2,
                            "worker": "worker-a", "binding_id": "bind-test"})
        return _Result(None)


class _Result:
    def __init__(self, value):
        self.value = value

    def fetchone(self):
        return self.value


def _recipe_job():
    envelope = {"task_type": "translate"}
    return {"job_id": "recipe-job-1", "submission": {"envelope": envelope},
            "state": "accepted", "revision": 1}


def _claim_body():
    return {"request_id": "request-1", "task_types": ["translate"], "lease_seconds": 60}


def _warning_receipt():
    return {"allowed": True, "state": "warning", "reason_code": "STORAGE_ADMISSION_WARNING",
            "policy_id": "recipes-policy", "policy_revision": 3, "policy_sha256": "a" * 64,
            "snapshot_sha256": "b" * 64, "operation": "new_preparation", "profile": "recipes",
            "instance_id": "recipes-north"}


def test_recipe_claim_storage_block_leaves_job_accepted_without_claim(monkeypatch):
    db = _ClaimDb()
    jobs = Jobs(None, None, b"synthetic", {}, admission_env={"EDITORIAL_INSTANCE_ID": "recipes-north"})
    monkeypatch.setattr(jobs, "db", lambda: db)
    monkeypatch.setattr(job_api_service, "check_storage_admission",
                        lambda *_args, **_kwargs: {"allowed": False, "state": "blocked",
                                                  "reason_code": "STORAGE_ADMISSION_HARD_FLOOR"})

    with pytest.raises(JobError, match="STORAGE_ADMISSION_HARD_FLOOR") as error:
        jobs.claim(_claim_body(), {"role": "S09", "subject": "worker-a"})

    assert error.value.status == 503
    assert not any(sql.startswith("INSERT INTO s04.claim_request") for sql in db.sql)
    assert not any(sql.startswith("UPDATE s04.normalization_job") for sql in db.sql)
    assert not any(sql.startswith("INSERT INTO s04.job_event") for sql in db.sql)
    assert "SET TRANSACTION ISOLATION LEVEL READ COMMITTED" in db.sql[0]


def test_recipe_claim_rejects_unset_mode_compatibility_decision(monkeypatch):
    db = _ClaimDb()
    jobs = Jobs(None, None, b"synthetic", {}, admission_env={"EDITORIAL_INSTANCE_ID": "recipes-north"})
    monkeypatch.setattr(jobs, "db", lambda: db)
    monkeypatch.setattr(job_api_service, "check_storage_admission",
                        lambda *_args, **_kwargs: {"allowed": True, "state": "disabled",
                                                  "reason_code": "STORAGE_ADMISSION_MODE_UNSET"})

    with pytest.raises(JobError, match="STORAGE_ADMISSION_RECEIPT_INVALID"):
        jobs.claim(_claim_body(), {"role": "S09", "subject": "worker-a"})

    assert not any(sql.startswith("INSERT INTO s04.claim_request") for sql in db.sql)
    assert not any(sql.startswith("UPDATE s04.normalization_job") for sql in db.sql)


def test_recipe_warning_claim_is_limited_and_receipt_is_saved(monkeypatch):
    db = _ClaimDb(active=1)
    jobs = Jobs(None, None, b"synthetic", {}, admission_env={"EDITORIAL_INSTANCE_ID": "recipes-north"})
    monkeypatch.setattr(jobs, "db", lambda: db)
    monkeypatch.setattr(job_api_service, "check_storage_admission", lambda *_args, **_kwargs: _warning_receipt())

    with pytest.raises(JobError, match="STORAGE_ADMISSION_WARNING_CONCURRENCY_LIMIT"):
        jobs.claim(_claim_body(), {"role": "S09", "subject": "worker-a"})

    assert not any(sql.startswith("INSERT INTO s04.claim_request") for sql in db.sql)
    assert not any(sql.startswith("UPDATE s04.normalization_job") for sql in db.sql)

    db = _ClaimDb(active=0)
    jobs = Jobs(None, None, b"synthetic", {}, admission_env={"EDITORIAL_INSTANCE_ID": "recipes-north"})
    monkeypatch.setattr(jobs, "db", lambda: db)
    monkeypatch.setattr(jobs, "activate", lambda *_args: {"state": "active"})
    monkeypatch.setattr(job_api_service, "check_storage_admission", lambda *_args, **_kwargs: _warning_receipt())
    result = jobs.claim(_claim_body(), {"role": "S09", "subject": "worker-a"})

    insert_index = next(i for i, sql in enumerate(db.sql) if sql.startswith("INSERT INTO s04.claim_request"))
    assert "admission_receipt" in db.sql[insert_index]
    assert db.params[insert_index][-1].obj == _warning_receipt()
    assert result == {"state": "active"}


def test_recipe_claim_replay_bypasses_storage_admission(monkeypatch):
    body = _claim_body()
    db = _ClaimDb(prior={"request_hash": digest(body), "job_id": "recipe-job-1"})
    jobs = Jobs(None, None, b"synthetic", {}, admission_env={"EDITORIAL_INSTANCE_ID": "recipes-north"})
    monkeypatch.setattr(jobs, "db", lambda: db)
    monkeypatch.setattr(jobs, "activate", lambda *_args: {"state": "active", "storage_admission": _warning_receipt()})
    monkeypatch.setattr(job_api_service, "check_storage_admission",
                        lambda *_args, **_kwargs: pytest.fail("replay must not re-check storage"))

    result = jobs.claim(body, {"role": "S09", "subject": "worker-a"})

    assert result["storage_admission"] == _warning_receipt()
    assert not any("storage-admission:recipes:" in str(params) for params in db.params)


def test_recipe_job_api_compose_requires_signed_read_only_runtime_inputs():
    from pathlib import Path

    compose = Path(__file__).with_name("compose.job-api.yaml").read_text(encoding="utf-8")
    dockerfile = Path(__file__).with_name("Dockerfile.job-api").read_text(encoding="utf-8")
    assert "EDITORIAL_STORAGE_ADMISSION_MODE: required" in compose
    assert "EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256" in compose
    assert "EDITORIAL_INSTANCE_ID" in compose
    assert "read_only: true" in compose
    assert "storage_policy_public_key" in compose and "storage_snapshot_public_key" in compose
    assert "storage_admission.py" in dockerfile and "storage_governance_runtime.py" in dockerfile
    assert "PRIVATE_KEY" not in compose.upper() and "SIGNING_PRIVATE" not in compose.upper()


def test_c04_verifies_actual_s08_output_pins_and_rejects_body_or_signature_changes(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    signer = Ed25519PrivateKey.generate()
    adapter = C05RecipeRulesAdapter(
        store,
        principal=PREPARATION,
        signer=signer.sign,
        verifier=signer.public_key().verify,
        key_id="test-key",
    )
    claim = prepare_claim(store)
    peer = SyntheticCore(claim)
    RecipeNormalizerWorker(
        state_jobs_client=peer, rules_adapter=adapter, worker_id=claim["grant"]["worker_id"]
    ).execute_active_claim(claim)
    body = peer.completions[0]
    jobs = Jobs(None, None, b"synthetic", {"test-key": signer.public_key()})
    row = {"submission": {"envelope": claim["envelope"]}}
    jobs.check_result(body, row)
    substitutions = [
        (
            lambda req: req["asset_pin_receipts"][0]["pin"].update(reference_id="other-result"),
            "ASSET_PIN_INVALID",
        ),
        (lambda req: req["asset_pin_receipts"][0].update(signature="AA"), "ASSET_PIN_INVALID"),
        (lambda req: req.pop("asset_pin_receipts"), "ASSET_PIN_MISSING"),
        (lambda req: req["outcome"]["result"]["recipe"].update(servings="99"), "RESULT_ASSET_MISSING"),
        (lambda req: req["outcome"].update(commit_ids=["wrong-command"]), "RESULT_IDENTITY_CONFLICT"),
    ]
    for mutate, reason in substitutions:
        altered = copy.deepcopy(body)
        mutate(altered)
        with pytest.raises(JobError, match=reason):
            jobs.check_result(altered, row)


def test_outbox_timestamp_comparison_accepts_only_equivalent_instants():
    a = {"available_at": "2026-11-27T06:00:00Z", "priority": 2}
    assert same_submission(a, {**a, "available_at": "2026-11-27T06:00:00.000000Z"})
    assert not same_submission(a, {**a, "available_at": "2026-11-27T06:00:01Z"})
    assert not same_submission(a, {**a, "priority": 3})
