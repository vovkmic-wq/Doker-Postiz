"""Synthetic tests for E7 submit-once and unknown-result recovery orchestration."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
from types import SimpleNamespace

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


class _SubmitConnection:
    """Minimal stand-in for a dedicated idle autocommit psycopg connection."""

    autocommit = True
    info = SimpleNamespace(transaction_status="IDLE")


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
        self.admission_receipts = []
        self.provider_events = {}
        self.record_state_error = None

    def load_job(self, _connection, **_kwargs):
        return deepcopy(self.job)

    def claim_submission(self, _connection, *, now, admission_receipt=None, **_kwargs):
        if self.job["state"] != "prepared":
            return {"state": self.job["state"], "result": "duplicate"}
        if datetime.fromisoformat(self.job["snapshot"]["deadline"]) <= now:
            self.job["state"] = "rejected"
            return {"state": "rejected", "result": "transitioned"}
        self.job["state"] = "submitting"
        if admission_receipt is not None:
            self.admission_receipts.append(deepcopy(admission_receipt))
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

    def record_job_state(self, _connection, *, state, event_id, evidence, result, **_kwargs):
        if self.record_state_error:
            error, self.record_state_error = self.record_state_error, None
            raise error
        current = {"state": state, "evidence": deepcopy(evidence), "result": deepcopy(result)}
        prior = self.provider_events.get(event_id)
        if prior is not None:
            if prior != current:
                raise runner_module.store.MediaGenerationStoreError("MEDIA_EVENT_ID_CONFLICT")
            return {"state": state, "result": "duplicate"}
        if self.job["state"] not in {"submitted", "running"}:
            raise runner_module.store.MediaGenerationStoreError("MEDIA_JOB_STATE_CONFLICT")
        self.provider_events[event_id] = current
        self.job.update(state=state, result=deepcopy(result))
        self.events.append("provider-" + state)
        return {"state": state, "result": "transitioned", "recorded": current}


def _install_fake_store(monkeypatch, fake):
    for name in (
        "load_job",
        "claim_submission",
        "record_submit_result",
        "record_submit_unknown",
        "record_submit_rejected",
        "record_reconciliation",
        "record_job_state",
    ):
        monkeypatch.setattr(runner_module.store, name, getattr(fake, name))
    import storage_admission
    monkeypatch.setattr(storage_admission, "check_storage_admission",
                        lambda _operation, *, instance_id, profile, **_kw: {
                            "allowed": True, "state": "allowed",
                            "reason_code": "STORAGE_ADMISSION_ALLOWED",
                            "policy_id": "trend-test-policy", "policy_revision": 1,
                            "policy_sha256": "d" * 64, "snapshot_sha256": "e" * 64,
                            "operation": "new_generation", "profile": profile,
                            "instance_id": instance_id,
                        })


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


def test_submit_and_reconcile_require_idle_autocommit_connection(monkeypatch):
    fake_store = _FakeStore()
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter()
    worker = _runner(adapter)

    with pytest.raises(MediaGenerationRunnerError, match="MEDIA_SUBMIT_AUTOCOMMIT_REQUIRED"):
        worker.submit_once(
            SimpleNamespace(autocommit=False, info=SimpleNamespace(transaction_status="IDLE")),
            instance_id="trend-test",
            request_id="request-1",
            now=NOW,
        )
    with pytest.raises(MediaGenerationRunnerError, match="MEDIA_SUBMIT_CONNECTION_NOT_IDLE"):
        worker.submit_once(
            SimpleNamespace(autocommit=True, info=SimpleNamespace(transaction_status="INTRANS")),
            instance_id="trend-test",
            request_id="request-1",
            now=NOW,
        )
    with pytest.raises(MediaGenerationRunnerError, match="MEDIA_SUBMIT_AUTOCOMMIT_REQUIRED"):
        worker.reconcile_unknown(
            SimpleNamespace(autocommit=False, info=SimpleNamespace(transaction_status="IDLE")),
            instance_id="trend-test",
            request_id="request-1",
            now=NOW,
        )

    assert fake_store.events == []
    assert adapter.submit_calls == 0


def test_submit_claim_calls_backend_once_and_replay_never_calls_again(monkeypatch):
    fake_store = _FakeStore()
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter()
    worker = _runner(adapter)

    connection = _SubmitConnection()
    first = worker.submit_once(connection, instance_id="trend-test", request_id="request-1", now=NOW)
    second = worker.submit_once(connection, instance_id="trend-test", request_id="request-1", now=NOW)

    assert first["state"] == "submitted"
    assert second["result"] == "not_submitted"
    assert adapter.submit_calls == 1


def test_storage_admission_block_stops_before_durable_claim_and_comfy(monkeypatch):
    fake_store = _FakeStore()
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter()
    import storage_admission

    monkeypatch.setattr(storage_admission, "check_storage_admission", lambda *_a, **_kw: {
        "allowed": False, "state": "blocked", "reason_code": "STORAGE_ADMISSION_HARD_FLOOR",
        "policy_id": None, "policy_revision": None,
    })
    result = _runner(adapter).submit_once(
        _SubmitConnection(), instance_id="trend-test", request_id="request-1", now=NOW
    )
    assert result == {"state": "prepared", "result": "storage_admission_blocked",
                      "reason_code": "STORAGE_ADMISSION_HARD_FLOOR", "request_id": "request-1"}
    assert fake_store.events == [] and adapter.submit_calls == 0
    assert fake_store.job["state"] == "prepared"


def test_storage_admission_receipt_is_bound_to_durable_submit_claim(monkeypatch):
    fake_store = _FakeStore()
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter()
    receipt = {"allowed": True, "state": "warning", "reason_code": "STORAGE_ADMISSION_WARNING",
               "policy_id": "trend-storage-v1", "policy_revision": 1,
               "policy_sha256": "d" * 64, "snapshot_sha256": "e" * 64,
               "operation": "new_generation", "profile": "trend_media",
               "instance_id": "trend-test"}
    import storage_admission

    monkeypatch.setattr(storage_admission, "check_storage_admission", lambda *_a, **_kw: receipt)
    result = _runner(adapter).submit_once(
        _SubmitConnection(), instance_id="trend-test", request_id="request-1", now=NOW
    )
    assert result["state"] == "submitted"
    assert fake_store.admission_receipts == [receipt]
    assert fake_store.events[0] == "claim" and adapter.submit_calls == 1


def test_unset_storage_admission_mode_fails_closed(monkeypatch):
    fake_store = _FakeStore()
    import storage_admission
    check_admission = storage_admission.check_storage_admission
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter()
    monkeypatch.setattr(storage_admission, "check_storage_admission",
                        lambda operation, **kwargs: check_admission(
                            operation, env={}, **kwargs))
    result = _runner(adapter).submit_once(
        _SubmitConnection(), instance_id="trend-test", request_id="request-1", now=NOW
    )
    assert result["result"] == "storage_admission_blocked"
    assert result["reason_code"] == "STORAGE_ADMISSION_DECISION_INVALID"
    assert fake_store.job["state"] == "prepared"
    assert fake_store.events == [] and adapter.submit_calls == 0


def test_unknown_submit_reconciles_same_request_then_stays_non_retriable(monkeypatch):
    fake_store = _FakeStore()
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter(submit_error=ComfyImageError("IMAGE_SUBMIT_UNKNOWN"))
    worker = _runner(adapter)

    connection = _SubmitConnection()
    first = worker.submit_once(connection, instance_id="trend-test", request_id="request-1", now=NOW)
    recovered = worker.reconcile_unknown(
        connection, instance_id="trend-test", request_id="request-1", now=NOW
    )
    repeated = worker.submit_once(connection, instance_id="trend-test", request_id="request-1", now=NOW)

    assert first["state"] == "submit_unknown"
    assert recovered["state"] == "submitted"
    assert repeated["result"] == "not_submitted"
    assert adapter.submit_calls == 1 and adapter.reconcile_calls == 1


def test_restart_from_submitting_only_reconciles_and_never_submits(monkeypatch):
    fake_store = _FakeStore(state="submitting")
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter()

    result = _runner(adapter).reconcile_unknown(
        _SubmitConnection(), instance_id="trend-test", request_id="request-1", now=NOW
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
        _SubmitConnection(), instance_id="trend-test", request_id="request-1", now=NOW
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
        worker.submit_once(_SubmitConnection(), instance_id="trend-test", request_id="request-1", now=NOW)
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
            _SubmitConnection(), instance_id="trend-test", request_id="request-1", now=NOW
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
            _SubmitConnection(), instance_id="trend-test", request_id="request-1", now=NOW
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
        _SubmitConnection(), instance_id="trend-test", request_id="request-1", now=NOW
    )
    assert result["state"] == "rejected" and result["result"] == "not_submitted"
    assert adapter.submit_calls == 0


def test_binding_mismatch_after_submit_is_unknown_not_submitted(monkeypatch):
    fake_store = _FakeStore()
    _install_fake_store(monkeypatch, fake_store)
    adapter = _SyntheticAdapter(misbound_result=True)

    result = _runner(adapter).submit_once(
        _SubmitConnection(), instance_id="trend-test", request_id="request-1", now=NOW
    )
    assert result["state"] == "submit_unknown"
    assert fake_store.job["remote_job_id"] is None
    assert adapter.submit_calls == 1


class _PollingAdapter(_SyntheticAdapter):
    def __init__(self, poll_result, *, payload=b"synthetic PNG bytes", download_error=None,
                 receipt_overrides=None):
        super().__init__()
        self.poll_result = poll_result
        self.payload = payload
        self.download_error = download_error
        self.receipt_overrides = receipt_overrides or {}
        self.poll_calls = 0
        self.download_calls = 0

    def poll(self, remote_job_id):
        self.poll_calls += 1
        assert remote_job_id == "synthetic-job-1"
        if isinstance(self.poll_result, Exception):
            raise self.poll_result
        return deepcopy(self.poll_result)

    def download(self, asset, asset_id, output_dir):
        from pathlib import Path

        self.download_calls += 1
        assert asset == {"filename": "output.png", "subfolder": "", "type": "output"}
        path = Path(output_dir) / f"{asset_id}.png"
        if self.download_error:
            path.write_bytes(self.payload[:3])
            raise self.download_error
        path.write_bytes(self.payload)
        return {
            "path": str(path), "byte_length": len(self.payload),
            "sha256": hashlib.sha256(self.payload).hexdigest(), "media_type": "image/png",
            "publishable": False, "rights_status": "unknown", "qa_status": "pending",
            **self.receipt_overrides,
        }


def _poll_result(state="completed", *, asset=True):
    result = {"state": state, "evidence_sha256": "e" * 64, "publishable": False}
    if state == "completed" and asset:
        result["asset"] = {"filename": "output.png", "subfolder": "", "type": "output"}
    return result


def _polling_setup(monkeypatch, state="submitted", poll_result=None, **adapter_args):
    fake_store = _FakeStore(state=state)
    fake_store.job["remote_job_id"] = "synthetic-job-1"
    _install_fake_store(monkeypatch, fake_store)
    adapter = _PollingAdapter(_poll_result() if poll_result is None else poll_result, **adapter_args)
    return fake_store, adapter, _runner(adapter)


def _usage():
    return {"elapsed_ms": 1250, "cost": {"amount": "0.00", "currency": "RUB"},
            "resource_ref": "local-comfy-worker-1"}


def test_poll_running_persists_readback_without_download_or_submit(monkeypatch, tmp_path):
    fake_store, adapter, worker = _polling_setup(monkeypatch, poll_result=_poll_result("running"))
    result = worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                              output_dir=tmp_path, now=NOW)
    assert result["state"] == "running"
    assert fake_store.job["state"] == "running"
    assert fake_store.events == ["provider-running"]
    assert adapter.poll_calls == 1 and adapter.download_calls == 0 and adapter.submit_calls == 0


def test_poll_completed_downloads_one_bound_file_and_records_nonpublishable_usage(monkeypatch, tmp_path):
    fake_store, adapter, worker = _polling_setup(monkeypatch)
    result = worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                              output_dir=tmp_path, now=NOW, actual_usage=_usage())
    recorded = result["recorded"]["result"]
    asset_path = tmp_path / f"{store.provider_request_id('trend-test', 'request-1')}.png"
    assert asset_path.read_bytes() == adapter.payload
    assert recorded["asset_id"] == store.provider_request_id("trend-test", "request-1")
    assert recorded["sha256"] == hashlib.sha256(adapter.payload).hexdigest()
    assert recorded["byte_length"] == len(adapter.payload)
    assert recorded["media_type"] == "image/png"
    assert recorded["actual_usage"] == _usage()
    assert recorded["publishable"] is False and recorded["rights_status"] == "unknown"
    assert recorded["qa_status"] == "pending"
    assert result["recorded"]["evidence"]["remote_job_id"] == "synthetic-job-1"
    assert fake_store.job["state"] == "completed"
    assert adapter.poll_calls == 1 and adapter.download_calls == 1 and adapter.submit_calls == 0


def test_poll_completed_evaluates_actual_usage_after_output_download(monkeypatch, tmp_path):
    fake_store, adapter, worker = _polling_setup(monkeypatch)
    measured = []

    def usage():
        measured.append((adapter.poll_calls, adapter.download_calls))
        return _usage()

    result = worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                              output_dir=tmp_path, now=NOW, actual_usage=usage)
    assert result["recorded"]["result"]["actual_usage"] == _usage()
    assert measured == [(1, 1)]


def test_poll_failure_preserves_bound_job_and_never_downloads_or_submits(monkeypatch, tmp_path):
    fake_store, adapter, worker = _polling_setup(
        monkeypatch, poll_result=ComfyImageError("IMAGE_HISTORY_UNAVAILABLE")
    )
    result = worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                              output_dir=tmp_path, now=NOW)
    assert result == {"state": "submitted", "result": "poll_unavailable",
                      "error_code": "IMAGE_HISTORY_UNAVAILABLE", "request_id": "request-1"}
    assert fake_store.job["state"] == "submitted"
    assert adapter.poll_calls == 1 and adapter.download_calls == 0 and adapter.submit_calls == 0


def test_provider_failed_status_is_journaled_without_asset_or_submit(monkeypatch, tmp_path):
    fake_store, adapter, worker = _polling_setup(monkeypatch, poll_result=_poll_result("failed"))
    result = worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                              output_dir=tmp_path, now=NOW)
    assert result["state"] == "failed"
    assert result["recorded"]["result"] is None
    assert fake_store.job["state"] == "failed"
    assert adapter.poll_calls == 1 and adapter.download_calls == 0 and adapter.submit_calls == 0


def test_completed_file_recovery_after_lost_database_ack_is_idempotent(monkeypatch, tmp_path):
    fake_store, adapter, worker = _polling_setup(monkeypatch)
    fake_store.record_state_error = runner_module.store.MediaGenerationStoreError("SYNTHETIC_ACK_LOST")
    with pytest.raises(runner_module.store.MediaGenerationStoreError, match="SYNTHETIC_ACK_LOST"):
        worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                         output_dir=tmp_path, now=NOW, actual_usage=_usage())
    assert fake_store.job["state"] == "submitted"
    result = worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                              output_dir=tmp_path, now=NOW, actual_usage=_usage())
    assert result["state"] == "completed"
    assert len(list(tmp_path.glob("*.png"))) == 1
    assert adapter.poll_calls == 2 and adapter.download_calls == 2 and adapter.submit_calls == 0


def test_changed_bytes_after_lost_database_ack_are_quarantined_by_collision(monkeypatch, tmp_path):
    fake_store, adapter, worker = _polling_setup(monkeypatch)
    fake_store.record_state_error = runner_module.store.MediaGenerationStoreError("SYNTHETIC_ACK_LOST")
    with pytest.raises(runner_module.store.MediaGenerationStoreError):
        worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                         output_dir=tmp_path, now=NOW, actual_usage=_usage())
    asset_path = tmp_path / f"{store.provider_request_id('trend-test', 'request-1')}.png"
    original = asset_path.read_bytes()
    adapter.payload = b"different provider output"
    with pytest.raises(MediaGenerationRunnerError, match="MEDIA_OUTPUT_COLLISION"):
        worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                         output_dir=tmp_path, now=NOW, actual_usage=_usage())
    assert asset_path.read_bytes() == original
    assert fake_store.job["state"] == "submitted" and fake_store.events == []
    assert adapter.submit_calls == 0


def test_completed_output_collision_is_not_overwritten_or_journaled(monkeypatch, tmp_path):
    fake_store, adapter, worker = _polling_setup(monkeypatch)
    asset_path = tmp_path / f"{store.provider_request_id('trend-test', 'request-1')}.png"
    asset_path.write_bytes(b"unrelated existing bytes")
    with pytest.raises(MediaGenerationRunnerError, match="MEDIA_OUTPUT_COLLISION"):
        worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                         output_dir=tmp_path, now=NOW, actual_usage=_usage())
    assert asset_path.read_bytes() == b"unrelated existing bytes"
    assert fake_store.events == [] and fake_store.job["state"] == "submitted"
    assert adapter.submit_calls == 0


@pytest.mark.parametrize("receipt_overrides", [
    {"sha256": "0" * 64},
    {"media_type": "image/jpeg"},
])
def test_mismatched_download_receipt_is_cleaned_and_never_completed(
    monkeypatch, tmp_path, receipt_overrides
):
    fake_store, adapter, worker = _polling_setup(monkeypatch, receipt_overrides=receipt_overrides)
    with pytest.raises(MediaGenerationRunnerError):
        worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                         output_dir=tmp_path, now=NOW, actual_usage=_usage())
    assert not list(tmp_path.glob("*.png"))
    assert not list(tmp_path.glob(".media-stage-*"))
    assert fake_store.job["state"] == "submitted" and fake_store.events == []
    assert adapter.submit_calls == 0


@pytest.mark.parametrize("poll_result", [
    {"state": "completed", "asset": {"filename": "../unsafe.png", "subfolder": "", "type": "output"},
     "evidence_sha256": "e" * 64, "publishable": False},
    {"state": "completed", "asset": {"filename": "output.png", "subfolder": "", "type": "output"},
     "evidence_sha256": "bad-hash", "publishable": False},
    {"state": "completed", "asset": {"filename": "output.png", "subfolder": "", "type": "output"},
     "evidence_sha256": "e" * 64, "publishable": True},
    {"state": "completed", "asset": {"filename": "output.png", "subfolder": "", "type": "output"},
     "evidence_sha256": "e" * 64, "publishable": False, "remote_job_id": "other-job"},
    {"state": "completed", "asset": {"filename": "output.png", "subfolder": "x" * 513, "type": "output"},
     "evidence_sha256": "e" * 64, "publishable": False},
])
def test_malformed_completed_poll_is_rejected_before_download(monkeypatch, tmp_path, poll_result):
    fake_store, adapter, worker = _polling_setup(monkeypatch, poll_result=poll_result)
    with pytest.raises(MediaGenerationRunnerError):
        worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                         output_dir=tmp_path, now=NOW, actual_usage=_usage())
    assert adapter.download_calls == 0 and adapter.submit_calls == 0
    assert fake_store.events == [] and fake_store.job["state"] == "submitted"


def test_missing_usage_or_download_failure_never_marks_output_completed(monkeypatch, tmp_path):
    fake_store, adapter, worker = _polling_setup(monkeypatch)
    with pytest.raises(MediaGenerationRunnerError, match="MEDIA_USAGE_REQUIRED"):
        worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                         output_dir=tmp_path, now=NOW)
    assert adapter.download_calls == 0
    adapter.download_error = ComfyImageError("IMAGE_DOWNLOAD_FAILED")
    with pytest.raises(ComfyImageError, match="IMAGE_DOWNLOAD_FAILED"):
        worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                         output_dir=tmp_path, now=NOW, actual_usage=_usage())
    assert fake_store.events == [] and fake_store.job["state"] == "submitted"
    assert not list(tmp_path.glob("*.png"))
    assert not list(tmp_path.glob(".media-stage-*"))
    assert adapter.submit_calls == 0


def test_terminal_job_is_not_polled_again(monkeypatch, tmp_path):
    fake_store, adapter, worker = _polling_setup(monkeypatch, state="completed")
    result = worker.poll_once(None, instance_id="trend-test", request_id="request-1",
                              output_dir=tmp_path, now=NOW)
    assert result["result"] == "not_polled"
    assert adapter.poll_calls == 0 and adapter.submit_calls == 0
