"""Synthetic tests for E7 submit-once and unknown-result recovery orchestration."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib

import pytest

import media_generation_runner as runner_module
import media_generation_store as store
from comfy_image_adapter import ComfyImageAdapter, ComfyImageError
from media_generation_runner import MediaGenerationRunner, MediaGenerationRunnerError


NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)


def _snapshot():
    return {
        "prompt": "synthetic prompt",
        "negative_prompt": "",
        "workflow_sha256": "a" * 64,
        "backend_binding_sha256": "b" * 64,
        "model_id": "synthetic-model-v1",
        "model_sha256": "c" * 64,
        "media_kind": "image",
        "seed": 123,
        "parameters": {"width": 512, "height": 512},
        "deadline": (NOW + timedelta(minutes=5)).isoformat(),
        "budget_limit": {"amount": "1.00", "currency": "RUB"},
        "estimated_cost": {"amount": "0.25", "currency": "RUB"},
    }


class _Backend:
    options = {"workflow_sha256": "a" * 64}
    binding_hash = "b" * 64

    def submit(self, *_args):
        return "synthetic-job-1"

    def reconcile(self, _request_id):
        return None

    def configuration(self):
        return {
            "1": {
                "class_type": "CheckpointLoaderSimple",
                "inputs": {"ckpt_name": "synthetic-model-v1"},
            },
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "synthetic"}},
            "3": {"class_type": "EmptyLatentImage", "inputs": {"width": 64, "height": 64}},
            "4": {
                "class_type": "KSampler",
                "inputs": {
                    "model": ["1", 0],
                    "positive": ["2", 0],
                    "latent_image": ["3", 0],
                },
            },
            "5": {
                "class_type": "VAEDecode",
                "inputs": {"samples": ["4", 0], "vae": ["1", 2]},
            },
            "6": {"class_type": "SaveImage", "inputs": {"images": ["5", 0]}},
        }


class _SyntheticAdapter(ComfyImageAdapter):
    def __init__(self, *, submit_error=None, reconciliation=None, misbound_result=False):
        super().__init__(_Backend())
        self.submit_error = submit_error
        self.misbound_result = misbound_result
        self.reconciliation = reconciliation or {
            "decision": "found",
            "request_id": store.provider_request_id("trend-test", "request-1"),
            "remote_job_id": "synthetic-job-1",
            "evidence": {
                "provider": "comfy-history-and-queue",
                "request_id": store.provider_request_id("trend-test", "request-1"),
                "remote_job_id": "synthetic-job-1",
                "matches": 1,
                "evidence_sha256": "d" * 64,
            },
        }
        self.submit_calls = 0
        self.reconcile_calls = 0

    def submit(self, scene, request_id, seed):
        self.submit_calls += 1
        assert scene["prompt"] == "synthetic prompt"
        assert request_id == store.provider_request_id("trend-test", "request-1")
        assert seed == 123
        if self.submit_error:
            raise self.submit_error
        return {
            "request_id": request_id,
            "remote_job_id": "synthetic-job-1",
            "state": "submitted",
            "workflow_sha256": "f" * 64 if self.misbound_result else "a" * 64,
            "backend_binding_sha256": "b" * 64,
            "prompt_sha256": hashlib.sha256(b"synthetic prompt").hexdigest(),
            "seed": seed,
            "publishable": False,
        }

    def reconcile_with_evidence(self, _request_id):
        self.reconcile_calls += 1
        return deepcopy(self.reconciliation)


class _FakeStore:
    def __init__(self, state="prepared"):
        self.job = {
            "instance_id": "trend-test",
            "request_id": "request-1",
            "request_sha256": MediaGenerationRunner._snapshot_hash(_snapshot()),
            "snapshot": _snapshot(),
            "state": state,
            "revision": 1,
            "remote_job_id": None,
        }
        self.events = []

    def load_job(self, _connection, **_kwargs):
        return deepcopy(self.job)

    def claim_submission(self, _connection, *, now, **_kwargs):
        if self.job["state"] != "prepared":
            return {"state": self.job["state"], "result": "duplicate"}
        if datetime.fromisoformat(self.job["snapshot"]["deadline"]) <= now:
            self.job["state"] = "rejected"
            return {"state": "rejected", "result": "transitioned"}
        self.job["state"] = "submitting"
        self.events.append("claim")
        return {"state": "submitting", "result": "transitioned"}

    def record_submit_result(self, _connection, *, remote_job_id, **_kwargs):
        self.job.update(state="submitted", remote_job_id=remote_job_id)
        self.events.append("submitted")
        return {"state": "submitted", "result": "transitioned"}

    def record_submit_unknown(self, _connection, **_kwargs):
        self.job["state"] = "submit_unknown"
        self.events.append("unknown")
        return {"state": "submit_unknown", "result": "transitioned"}

    def record_submit_rejected(self, _connection, **_kwargs):
        self.job["state"] = "rejected"
        self.events.append("rejected")
        return {"state": "rejected", "result": "transitioned"}

    def record_reconciliation(self, _connection, *, decision, remote_job_id, **_kwargs):
        self.events.append("reconcile-" + decision)
        if decision == "found":
            self.job.update(state="submitted", remote_job_id=remote_job_id)
            return {"state": "submitted", "result": "transitioned"}
        self.job["state"] = "submit_unknown"
        return {"state": "submit_unknown", "result": "transitioned"}


def _install_fake_store(monkeypatch, fake):
    for name in (
        "load_job",
        "claim_submission",
        "record_submit_result",
        "record_submit_unknown",
        "record_submit_rejected",
        "record_reconciliation",
    ):
        monkeypatch.setattr(runner_module.store, name, getattr(fake, name))


def _runner(adapter):
    def verify_image_workflow(workflow):
        expected_classes = {
            "CheckpointLoaderSimple",
            "CLIPTextEncode",
            "EmptyLatentImage",
            "KSampler",
            "VAEDecode",
            "SaveImage",
        }
        classes = {node.get("class_type") for node in workflow.values()}
        return (
            classes == expected_classes
            and workflow["4"]["inputs"]["model"] == ["1", 0]
            and workflow["4"]["inputs"]["positive"] == ["2", 0]
            and workflow["5"]["inputs"]["samples"] == ["4", 0]
            and workflow["6"]["inputs"]["images"] == ["5", 0]
        )

    def verify_model(model_id, model_sha256, workflow):
        selected = {
            node.get("inputs", {}).get("ckpt_name")
            for node in workflow.values()
            if isinstance(node, dict)
        }
        return model_id in selected and model_sha256 == "c" * 64

    return MediaGenerationRunner(
        adapter,
        verify_image_workflow=verify_image_workflow,
        verify_model_binding=verify_model,
    )


def test_provider_correlation_id_is_stable_and_instance_scoped():
    first = store.provider_request_id("trend-a", "same-request")
    second = store.provider_request_id("trend-b", "same-request")
    assert first == store.provider_request_id("trend-a", "same-request")
    assert first != second
    assert store.provider_request_id("a:b", "c") != store.provider_request_id("a", "b:c")


def test_submit_claim_calls_backend_once_and_replay_never_calls_again(monkeypatch):
    fake_store = _FakeStore()
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter()
    worker = _runner(adapter)

    first = worker.submit_once(None, instance_id="trend-test", request_id="request-1", now=NOW)
    second = worker.submit_once(None, instance_id="trend-test", request_id="request-1", now=NOW)

    assert first["state"] == "submitted"
    assert second["result"] == "not_submitted"
    assert adapter.submit_calls == 1


def test_unknown_submit_reconciles_same_request_then_stays_non_retriable(monkeypatch):
    fake_store = _FakeStore()
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter(submit_error=ComfyImageError("IMAGE_SUBMIT_UNKNOWN"))
    worker = _runner(adapter)

    first = worker.submit_once(None, instance_id="trend-test", request_id="request-1", now=NOW)
    recovered = worker.reconcile_unknown(
        None, instance_id="trend-test", request_id="request-1", now=NOW
    )
    repeated = worker.submit_once(None, instance_id="trend-test", request_id="request-1", now=NOW)

    assert first["state"] == "submit_unknown"
    assert recovered["state"] == "submitted"
    assert repeated["result"] == "not_submitted"
    assert adapter.submit_calls == 1 and adapter.reconcile_calls == 1


def test_restart_from_submitting_only_reconciles_and_never_submits(monkeypatch):
    fake_store = _FakeStore(state="submitting")
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter()

    result = _runner(adapter).reconcile_unknown(
        None, instance_id="trend-test", request_id="request-1", now=NOW
    )

    assert result["state"] == "submitted"
    assert fake_store.events == ["unknown", "reconcile-found"]
    assert adapter.submit_calls == 0 and adapter.reconcile_calls == 1


@pytest.mark.parametrize(
    ("decision", "matches"),
    [("absent", 0), ("ambiguous", 2)],
)
def test_no_or_ambiguous_match_keeps_job_unknown(monkeypatch, decision, matches):
    fake_store = _FakeStore(state="submit_unknown")
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter(
        reconciliation={
            "decision": decision,
            "request_id": store.provider_request_id("trend-test", "request-1"),
            "remote_job_id": None,
            "evidence": {
                "provider": "comfy-history-and-queue",
                "request_id": store.provider_request_id("trend-test", "request-1"),
                "matches": matches,
                "evidence_sha256": "e" * 64,
            },
        }
    )

    result = _runner(adapter).reconcile_unknown(
        None, instance_id="trend-test", request_id="request-1", now=NOW
    )
    assert result["state"] == "submit_unknown"
    assert adapter.submit_calls == 0


def test_model_hash_mismatch_blocks_before_durable_claim_or_submit(monkeypatch):
    fake_store = _FakeStore()
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter()
    worker = MediaGenerationRunner(
        adapter,
        verify_image_workflow=lambda _workflow: True,
        verify_model_binding=lambda _model, _sha, _workflow: False,
    )

    with pytest.raises(MediaGenerationRunnerError, match="MEDIA_MODEL_HASH_UNVERIFIED"):
        worker.submit_once(None, instance_id="trend-test", request_id="request-1", now=NOW)
    assert fake_store.events == [] and adapter.submit_calls == 0


def test_video_only_workflow_blocks_image_job_before_claim_or_submit(monkeypatch):
    fake_store = _FakeStore()
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter()
    adapter.backend.configuration = lambda: {
        "1": {"class_type": "MaxWanVM109", "inputs": {}},
        "2": {"class_type": "SaveVideo", "inputs": {"video": ["1", 0]}},
    }

    with pytest.raises(MediaGenerationRunnerError, match="MEDIA_IMAGE_WORKFLOW_INVALID"):
        _runner(adapter).submit_once(
            None, instance_id="trend-test", request_id="request-1", now=NOW
        )
    assert fake_store.events == [] and adapter.submit_calls == 0


def test_unapproved_additional_output_class_fails_workflow_verifier_before_claim(monkeypatch):
    fake_store = _FakeStore()
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter()
    workflow = adapter.backend.configuration()
    workflow["3"] = {"class_type": "CustomVideoOutput", "inputs": {}}
    adapter.backend.configuration = lambda: workflow

    with pytest.raises(MediaGenerationRunnerError, match="MEDIA_IMAGE_WORKFLOW_UNVERIFIED"):
        _runner(adapter).submit_once(
            None, instance_id="trend-test", request_id="request-1", now=NOW
        )
    assert fake_store.events == [] and adapter.submit_calls == 0


def test_deadline_rejection_receipt_never_authorizes_backend_call(monkeypatch):
    fake_store = _FakeStore()
    fake_store.job["snapshot"]["deadline"] = (NOW - timedelta(seconds=1)).isoformat()
    fake_store.job["request_sha256"] = MediaGenerationRunner._snapshot_hash(
        fake_store.job["snapshot"]
    )
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter()

    result = _runner(adapter).submit_once(
        None, instance_id="trend-test", request_id="request-1", now=NOW
    )
    assert result["state"] == "rejected" and result["result"] == "not_submitted"
    assert adapter.submit_calls == 0


def test_binding_mismatch_after_submit_is_unknown_not_submitted(monkeypatch):
    fake_store = _FakeStore()
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter(misbound_result=True)

    result = _runner(adapter).submit_once(
        None, instance_id="trend-test", request_id="request-1", now=NOW
    )
    assert result["state"] == "submit_unknown"
    assert fake_store.job["remote_job_id"] is None
    assert adapter.submit_calls == 1
