"""Synthetic E7 video pins, durable worker, C05 and isolated QA tests."""

from __future__ import annotations

from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import httpx
import imageio_ffmpeg
import pytest
import yaml

import media_generation_store as store
import media_qa_service
import media_video_generation_runner as runner_module
import media_video_generation_worker as worker_module
from artifact_store import VolumeAssetStore
from comfy_video_adapter import ComfyVideoAdapter, ComfyVideoError
from comfy_video_workflow_verifier import (
    ComfyVideoPin, ComfyVideoPinError, ComfyVideoWorkflowVerifier,
)
from media_video_generation_runner import MediaVideoGenerationRunner, MediaVideoRunnerError
from media_qa_http_client import MediaQAHTTPClient
from media_video_qa import verify_video_bytes
from max_postiz_agent.config import fingerprint


NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
TEST_AUTHORIZATION = "synthetic-token"
ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "deployment" / "e7" / "wan-video-fixture"


def _video_graph():
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan.safetensors"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5.safetensors"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "vae.safetensors"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": "prompt"}},
        "5": {"class_type": "CreateVideo", "inputs": {"images": ["4", 0], "fps": 8}},
        "50": {"class_type": "SaveVideo", "inputs": {"video": ["5", 0], "format": "mp4"}},
    }


def _synthetic_pin(graph=None, artifact_data=None):
    graph = graph or _video_graph()
    artifact_data = artifact_data or {
        "diffusion_models/wan.safetensors": b"diffusion fixture",
        "text_encoders/umt5.safetensors": b"text fixture",
        "vae/vae.safetensors": b"vae fixture",
    }
    node_types = {node_id: node["class_type"] for node_id, node in graph.items()}
    specifications = [
        ("1", "unet_name", "wan.safetensors", "models/diffusion_models/wan.safetensors",
         "diffusion_models/wan.safetensors"),
        ("2", "clip_name", "umt5.safetensors", "models/text_encoders/umt5.safetensors",
         "text_encoders/umt5.safetensors"),
        ("3", "vae_name", "vae.safetensors", "models/vae/vae.safetensors",
         "vae/vae.safetensors"),
    ]
    artifacts = []
    for node_id, field, value, path, file_key in specifications:
        data = artifact_data[file_key]
        artifacts.append({"node_id": node_id, "input": field, "value": value,
                          "path": path, "size_bytes": len(data),
                          "sha256": hashlib.sha256(data).hexdigest()})
    body = {"model_id": "wan-synthetic-v1", "workflow_sha256": fingerprint(graph),
            "node_types": node_types, "artifacts": artifacts}
    body["model_sha256"] = fingerprint({"model_id": body["model_id"],
                                        "artifacts": artifacts})
    return body, artifact_data


def _write_artifacts(root: Path, artifact_data: dict[str, bytes]) -> None:
    for relative, content in artifact_data.items():
        path = root / "models" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def _snapshot(pin, backend_hash="b" * 64):
    return {"prompt": "synthetic video", "negative_prompt": "", "workflow_sha256": pin["workflow_sha256"],
            "backend_binding_sha256": backend_hash, "model_id": pin["model_id"],
            "model_sha256": pin["model_sha256"], "media_kind": "video", "seed": 42,
            "parameters": {"duration_seconds": 1.0},
            "deadline": (NOW + timedelta(minutes=5)).isoformat(),
            "budget_limit": {"amount": "2.00", "currency": "RUB"},
            "estimated_cost": {"amount": "0.25", "currency": "RUB"}}


class FakeBackend:
    options = {"workflow_sha256": ""}
    binding_hash = "b" * 64
    base_url = "http://comfyui:8188"

    def __init__(self, graph=None, *, submit_error=None):
        self.graph = graph or _video_graph()
        self.submit_error = submit_error
        self.calls = []
        self.history_response = {}
        self.queue_response = {"queue_running": [], "queue_pending": []}
        self.output_bytes = b"synthetic-mp4"
        self.client = httpx.Client(transport=httpx.MockTransport(self._handle), trust_env=False)

    def configuration(self):
        return deepcopy(self.graph)

    def submit(self, scene, request_id, seed):
        self.calls.append(("submit", deepcopy(scene), request_id, seed))
        if self.submit_error:
            raise self.submit_error
        return "remote-video-1"

    def _handle(self, request):
        if request.url.path == "/history":
            return httpx.Response(200, json=self.history_response)
        if request.url.path == "/queue":
            return httpx.Response(200, json=self.queue_response)
        if request.url.path == "/history/remote-video-1":
            return httpx.Response(200, json=self.history_response or {"remote-video-1": {
                "status": {"completed": True, "status_str": "success"},
                "outputs": {"50": {"videos": [{"filename": "clip.mp4",
                    "subfolder": "", "type": "output"}]}}}})
        if request.url.path == "/view":
            return httpx.Response(200, content=self.output_bytes)
        return httpx.Response(404)


class FakeStore:
    def __init__(self, state="prepared", pin=None):
        pin = pin or _synthetic_pin()[0]
        snapshot = _snapshot(pin)
        self.job = {"instance_id": "trend-video", "request_id": "job-1",
                    "snapshot": snapshot,
                    "request_sha256": MediaVideoGenerationRunner._snapshot_hash(snapshot),
                    "state": state, "revision": 1, "remote_job_id": None, "result": None}
        self.events = []
        self.admission_receipts = []

    def load_job(self, _connection, **_kwargs):
        return deepcopy(self.job)

    def claim_submission(self, _connection, *, now, admission_receipt=None, **_kwargs):
        if self.job["state"] != "prepared":
            return {"state": self.job["state"], "result": "duplicate"}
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
        return {"state": "submit_unknown", "result": "transitioned"}

    def record_job_state(self, _connection, *, state, event_id, evidence, result, **_kwargs):
        self.events.append("poll-" + state)
        self.job.update(state=state, result=result)
        return {"state": state, "result": "transitioned", "event_id": event_id}


class IdleAutocommit:
    autocommit = True
    info = SimpleNamespace(transaction_status="IDLE")


def _install_store(monkeypatch, fake):
    for name in ("load_job", "claim_submission", "record_submit_result",
                 "record_submit_unknown", "record_submit_rejected",
                 "record_reconciliation", "record_job_state"):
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


def test_owner_wan_pin_matches_actual_graph_and_three_bindings():
    pin_doc = json.loads((FIXTURE / "pin.json").read_text(encoding="utf-8"))
    graph = json.loads((FIXTURE / "workflow.json").read_text(encoding="utf-8"))
    pin = ComfyVideoPin.from_dict(pin_doc)
    verifier = ComfyVideoWorkflowVerifier(FIXTURE, pin)
    assert pin.workflow_sha256 == "83045a035d8aa2cc95dc5bc02afc372b0ee0b641f83cf32fa12688c8bab77076"
    assert pin.model_sha256 == "25fb3d10234aadd5143e3d23110953b20c94dd4a4dcd402c66236e30a71abdd3"
    assert verifier.verify_video_workflow(graph)
    changed = deepcopy(graph)
    changed["37"]["inputs"]["unet_name"] = "other.safetensors"
    assert not verifier.verify_video_workflow(changed)


def test_pin_requires_three_correct_catalogs_node_types_and_fingerprints(tmp_path):
    pin_doc, artifact_data = _synthetic_pin()
    pin = ComfyVideoPin.from_dict(pin_doc)
    _write_artifacts(tmp_path, artifact_data)
    verifier = ComfyVideoWorkflowVerifier(tmp_path, pin)
    assert verifier.verify_video_workflow(_video_graph())
    assert verifier(pin.model_id, pin.model_sha256, _video_graph())
    (tmp_path / "models/text_encoders/umt5.safetensors").write_bytes(b"tampered")
    assert not verifier(pin.model_id, pin.model_sha256, _video_graph())
    damaged = deepcopy(pin_doc)
    damaged["artifacts"][1]["path"] = "models/diffusion_models/umt5.safetensors"
    with pytest.raises(ComfyVideoPinError, match="COMFY_VIDEO_PIN_INVALID"):
        ComfyVideoPin.from_dict(damaged)


def test_unknown_submit_is_claimed_once_and_reconcile_never_reposts(monkeypatch):
    pin_doc, _ = _synthetic_pin()
    backend = FakeBackend(_video_graph(), submit_error=RuntimeError("lost ack"))
    backend.options["workflow_sha256"] = pin_doc["workflow_sha256"]
    adapter = ComfyVideoAdapter(backend)
    runner = MediaVideoGenerationRunner(
        adapter, verify_video_workflow=lambda graph: graph == _video_graph(),
        verify_model_binding=lambda *_args: True,
        verify_model_metadata=lambda *_args: True,
    )
    fake = FakeStore(pin=pin_doc)
    _install_store(monkeypatch, fake)
    result = runner.submit_once(IdleAutocommit(), instance_id="trend-video",
                                request_id="job-1", now=NOW)
    assert result["state"] == "submit_unknown"
    assert fake.events == ["claim", "unknown"]
    assert len(backend.calls) == 1
    reconciled = runner.reconcile_unknown(IdleAutocommit(), instance_id="trend-video",
                                          request_id="job-1", now=NOW)
    assert reconciled["state"] == "submit_unknown"
    assert fake.events[-1] == "reconcile-absent"
    replay = runner.submit_once(IdleAutocommit(), instance_id="trend-video",
                                request_id="job-1", now=NOW)
    assert replay["result"] == "not_submitted"
    assert len(backend.calls) == 1
    backend.client.close()


@pytest.mark.parametrize(("state", "operation"), [
    ("prepared", "submit_once"), ("submit_unknown", "reconcile_unknown"), ("running", "poll_once"),
])
@pytest.mark.parametrize("binding", [runner_module.G2_HELD_BINDING_VERSION, None, "synthetic-trend-video-v1"])
def test_exact_g2_identity_blocks_runner_and_worker_even_without_marker(
    monkeypatch, tmp_path, state, operation, binding,
):
    import storage_admission

    pin_doc, _ = _synthetic_pin()
    backend = FakeBackend()

    def forbidden(*args, **kwargs):
        pytest.fail("G2 held candidate must not touch storage gates, model, transport or claims")

    runner = MediaVideoGenerationRunner(
        ComfyVideoAdapter(backend), verify_video_workflow=forbidden,
        verify_model_binding=forbidden, verify_model_metadata=forbidden)
    fake = FakeStore(pin=pin_doc, state=state)
    instance, request = store.G2_VIDEO_INSTANCE_ID, store.G2_VIDEO_REQUEST_ID
    fake.job.update(instance_id=instance, request_id=request)
    if binding is not None:
        fake.job["snapshot"]["parameters"]["binding_version"] = binding
    fake.job["request_sha256"] = MediaVideoGenerationRunner._snapshot_hash(fake.job["snapshot"])
    before = deepcopy(fake.job)
    _install_store(monkeypatch, fake)
    monkeypatch.setattr(storage_admission, "check_storage_admission", forbidden)
    kwargs = {"instance_id": instance, "request_id": request, "now": NOW}
    if operation == "poll_once":
        kwargs["output_dir"] = tmp_path
    expected = {"state": state, "result": "execution_held",
                "reason_code": "G2_VIDEO_RUNTIME_AUTHORIZATION_REQUIRED",
                "request_id": request, "publishable": False}
    assert getattr(runner, operation)(IdleAutocommit(), **kwargs) == expected

    def read_secret(name):
        assert name == "MEDIA_JOBS_DSN_FILE"
        return "mock-dsn"

    monkeypatch.setattr(worker_module, "_read_secret", read_secret)
    monkeypatch.setattr(worker_module.psycopg, "connect", lambda *_args, **_kwargs: nullcontext(object()))
    monkeypatch.setattr(worker_module, "build_runtime", forbidden)
    monkeypatch.setattr(worker_module, "ReceptHTTPClient", forbidden)
    assert worker_module._run_one(instance, request) == expected
    assert fake.job == before and not backend.calls and not fake.events
    backend.client.close()


@pytest.mark.parametrize(("instance", "job_id"), [
    (store.G2_VIDEO_INSTANCE_ID, "another-video-request"),
    ("trend-other-instance", store.G2_VIDEO_REQUEST_ID),
])
@pytest.mark.parametrize(("state", "operation", "expected_events"), [
    ("prepared", "submit_once", ["claim", "submitted"]),
    ("submit_unknown", "reconcile_unknown", ["reconcile-absent"]),
])
def test_marker_does_not_hold_other_job_scopes(monkeypatch, instance, job_id, state, operation, expected_events):
    pin_doc, _ = _synthetic_pin()
    backend = FakeBackend()
    backend.options["workflow_sha256"] = pin_doc["workflow_sha256"]
    runner = MediaVideoGenerationRunner(
        ComfyVideoAdapter(backend), verify_video_workflow=lambda graph: graph == _video_graph(),
        verify_model_binding=lambda *_args: True, verify_model_metadata=lambda *_args: True,
    )
    fake = FakeStore(pin=pin_doc, state=state)
    fake.job.update(instance_id=instance, request_id=job_id)
    fake.job["snapshot"]["parameters"]["binding_version"] = runner_module.G2_HELD_BINDING_VERSION
    fake.job["request_sha256"] = MediaVideoGenerationRunner._snapshot_hash(fake.job["snapshot"])
    _install_store(monkeypatch, fake)
    result = getattr(runner, operation)(IdleAutocommit(), instance_id=instance, request_id=job_id, now=NOW)
    assert result["result"] == "transitioned" and fake.events == expected_events
    assert len(backend.calls) == (1 if state == "prepared" else 0)
    backend.client.close()


def test_successful_submit_commits_claim_then_binds_exact_remote_job(monkeypatch):
    pin_doc, _ = _synthetic_pin()
    backend = FakeBackend()
    backend.options["workflow_sha256"] = pin_doc["workflow_sha256"]
    runner = MediaVideoGenerationRunner(
        ComfyVideoAdapter(backend), verify_video_workflow=lambda graph: graph == _video_graph(),
        verify_model_binding=lambda *_args: True,
        verify_model_metadata=lambda *_args: True,
    )
    fake = FakeStore(pin=pin_doc)
    _install_store(monkeypatch, fake)
    result = runner.submit_once(IdleAutocommit(), instance_id="trend-video",
                                request_id="job-1", now=NOW)
    assert result["state"] == "submitted"
    assert fake.events == ["claim", "submitted"]
    assert backend.calls[0][0] == "submit"
    assert backend.calls[0][1]["duration_seconds"] == 1.0
    assert backend.calls[0][2] == store.provider_request_id("trend-video", "job-1")
    backend.client.close()


def test_video_storage_admission_block_prevents_claim_and_comfy(monkeypatch):
    pin_doc, _ = _synthetic_pin()
    backend = FakeBackend()
    backend.options["workflow_sha256"] = pin_doc["workflow_sha256"]
    runner = MediaVideoGenerationRunner(
        ComfyVideoAdapter(backend), verify_video_workflow=lambda graph: graph == _video_graph(),
        verify_model_binding=lambda *_args: True,
        verify_model_metadata=lambda *_args: True,
    )
    fake = FakeStore(pin=pin_doc)
    _install_store(monkeypatch, fake)
    import storage_admission
    monkeypatch.setattr(storage_admission, "check_storage_admission", lambda *_a, **_kw: {
        "allowed": False, "state": "blocked", "reason_code": "STORAGE_ADMISSION_HARD_FLOOR",
    })
    result = runner.submit_once(IdleAutocommit(), instance_id="trend-video",
                                request_id="job-1", now=NOW)
    assert result["result"] == "storage_admission_blocked"
    assert result["reason_code"] == "STORAGE_ADMISSION_HARD_FLOOR"
    assert fake.job["state"] == "prepared" and fake.events == []
    assert backend.calls == []
    backend.client.close()


def test_video_storage_admission_receipt_is_bound_to_submit_claim(monkeypatch):
    pin_doc, _ = _synthetic_pin()
    backend = FakeBackend()
    backend.options["workflow_sha256"] = pin_doc["workflow_sha256"]
    runner = MediaVideoGenerationRunner(
        ComfyVideoAdapter(backend), verify_video_workflow=lambda graph: graph == _video_graph(),
        verify_model_binding=lambda *_args: True,
        verify_model_metadata=lambda *_args: True,
    )
    fake = FakeStore(pin=pin_doc)
    _install_store(monkeypatch, fake)
    receipt = {"allowed": True, "state": "warning", "reason_code": "STORAGE_ADMISSION_WARNING",
               "policy_id": "trend-storage-v1", "policy_revision": 1,
               "policy_sha256": "d" * 64, "snapshot_sha256": "e" * 64,
               "operation": "new_generation", "profile": "trend_media",
               "instance_id": "trend-video"}
    import storage_admission
    monkeypatch.setattr(storage_admission, "check_storage_admission", lambda *_a, **_kw: receipt)
    result = runner.submit_once(IdleAutocommit(), instance_id="trend-video",
                                request_id="job-1", now=NOW)
    assert result["state"] == "submitted"
    assert fake.admission_receipts == [receipt]
    assert fake.events[0] == "claim"
    backend.client.close()


def test_video_unset_storage_admission_mode_fails_closed(monkeypatch):
    pin_doc, _ = _synthetic_pin()
    backend = FakeBackend()
    backend.options["workflow_sha256"] = pin_doc["workflow_sha256"]
    runner = MediaVideoGenerationRunner(
        ComfyVideoAdapter(backend), verify_video_workflow=lambda graph: graph == _video_graph(),
        verify_model_binding=lambda *_args: True,
        verify_model_metadata=lambda *_args: True,
    )
    fake = FakeStore(pin=pin_doc)
    import storage_admission
    check_admission = storage_admission.check_storage_admission
    _install_store(monkeypatch, fake)
    monkeypatch.setattr(storage_admission, "check_storage_admission",
                        lambda operation, **kwargs: check_admission(
                            operation, env={}, **kwargs))
    result = runner.submit_once(IdleAutocommit(), instance_id="trend-video",
                                request_id="job-1", now=NOW)
    assert result["result"] == "storage_admission_blocked"
    assert result["reason_code"] == "STORAGE_ADMISSION_DECISION_INVALID"
    assert fake.job["state"] == "prepared" and fake.events == []
    assert backend.calls == []
    backend.client.close()


def test_reconcile_found_binds_existing_prompt_id_without_new_submit(monkeypatch):
    pin_doc, _ = _synthetic_pin()
    backend = FakeBackend()
    backend.options["workflow_sha256"] = pin_doc["workflow_sha256"]
    fake = FakeStore(state="submit_unknown", pin=pin_doc)
    provider_id = store.provider_request_id("trend-video", "job-1")
    backend.history_response = {"recorded": {"prompt": [None, "remote-video-1", None,
        {"max_request_id": provider_id}]}}
    runner = MediaVideoGenerationRunner(
        ComfyVideoAdapter(backend), verify_video_workflow=lambda graph: graph == _video_graph(),
        verify_model_binding=lambda *_args: True,
        verify_model_metadata=lambda *_args: True,
    )
    _install_store(monkeypatch, fake)
    result = runner.reconcile_unknown(IdleAutocommit(), instance_id="trend-video",
                                      request_id="job-1", now=NOW)
    assert result["state"] == "submitted"
    assert fake.job["remote_job_id"] == "remote-video-1"
    assert not backend.calls
    backend.client.close()


@pytest.mark.parametrize(
    "node_id,animated,name,valid",
    [("50", [True], "sailboat.mp4", True),
     ("50", [1], "sailboat.mp4", False),
     ("50", [False], "sailboat.mp4", False),
     ("50", [True], "other.png", False),
     ("7", [True], "sailboat.mp4", False)],
)
def test_native_save_video_preview_is_scoped_to_the_configured_sink(node_id, animated, name, valid):
    backend = FakeBackend()
    backend.history_response = {"remote-video-1": {
        "status": {"completed": True, "status_str": "success"},
        "outputs": {node_id: {"images": [{"filename": name, "subfolder": "video", "type": "output"}],
                              "animated": animated}},
    }}
    try:
        adapter = ComfyVideoAdapter(backend)
        if valid:
            result = adapter.poll("remote-video-1")
            assert result["state"] == "completed"
            assert result["asset"] == {"filename": name, "subfolder": "video", "type": "output"}
        else:
            with pytest.raises(ComfyVideoError, match="COMFY_VIDEO_HISTORY_INVALID"):
                adapter.poll("remote-video-1")
    finally:
        backend.client.close()


def test_adapter_poll_requires_exactly_one_mp4_and_download_is_idempotent(tmp_path):
    backend = FakeBackend()
    adapter = ComfyVideoAdapter(backend)
    poll = adapter.poll("remote-video-1")
    assert poll["state"] == "completed" and poll["publishable"] is False
    asset_id = store.provider_request_id("trend-video", "job-1")
    first = adapter.download(poll["asset"], asset_id, tmp_path)
    second = adapter.download(poll["asset"], asset_id, tmp_path)
    assert first["sha256"] == second["sha256"]
    assert first["media_type"] == "video/mp4" and first["publishable"] is False
    backend.client.close()


def test_adapter_rejects_ambiguous_video_outputs_without_downloading():
    backend = FakeBackend()
    backend.history_response = {"remote-video-1": {
        "status": {"completed": True, "status_str": "success"},
        "outputs": {"50": {"videos": [
            {"filename": "one.mp4", "subfolder": "", "type": "output"},
            {"filename": "two.mp4", "subfolder": "", "type": "output"},
        ]}}}}
    with pytest.raises(ComfyVideoError, match="COMFY_VIDEO_HISTORY_INVALID"):
        ComfyVideoAdapter(backend).poll("remote-video-1")
    backend.client.close()


def test_worker_c05_video_readback_and_qa_are_review_only(tmp_path, monkeypatch):
    video_path = tmp_path / "synthetic.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-f", "lavfi",
                    "-i", "testsrc2=size=192x192:rate=8", "-frames:v", "9", "-c:v",
                    "libx264", "-pix_fmt", "yuv420p", str(video_path)], check=True, timeout=30)
    content = video_path.read_bytes()
    output_dir = tmp_path / "worker-output"
    output_dir.mkdir()
    asset_id = store.provider_request_id("trend-video", "job-1")
    output = output_dir / (asset_id + ".mp4")
    output.write_bytes(content)
    fake_job = {"state": "completed", "result": {"asset_id": asset_id,
        "sha256": hashlib.sha256(content).hexdigest(), "byte_length": len(content),
        "media_type": "video/mp4", "rights_status": "unknown", "qa_status": "pending",
        "publishable": False}}
    events = []
    monkeypatch.setattr(worker_module.generation_store, "load_job", lambda *_a, **_kw: fake_job)
    monkeypatch.setattr(worker_module.generation_store, "load_events", lambda *_a, **_kw: events)
    monkeypatch.setattr(worker_module.generation_store, "record_media_qa",
                        lambda _c, **kw: (events.append({"payload": {"media_qa": kw["qa_result"]}})
                                          or {"state": "completed", "revision": 4}))
    monkeypatch.setenv("PLATFORM_CONTRACT_ROOT", str(ROOT / "contracts" / "platform-v1"))
    c05 = VolumeAssetStore(tmp_path / "c05")

    def video_qa(record, exact_bytes, _width, _height):
        candidate = {"asset_id": record["asset"]["asset_id"],
                     "revision": record["asset"]["revision"],
                     "sha256": record["asset"]["sha256"],
                     "byte_length": record["byte_length"], "media_type": "video/mp4"}
        result = verify_video_bytes(candidate, exact_bytes)
        return {"version": "media-byte-qa-v1", "kind": "video",
                "state": result["state"], "publishable": False,
                "receipt": result["receipt"], "receipt_sha256": result["receipt_sha256"]}

    result = worker_module.process_completed_video_job(
        connection=object(), instance_id="trend-video", request_id="job-1",
        output_dir=output_dir, c05_store=c05, qa_executor=video_qa,
        validate_contract=worker_module._validate_media_asset, now=NOW,
    )
    assert result["result"] == "media_qa_recorded"
    assert result["publishable"] is False and result["rights"] == "unknown"
    assert result["qa_state"] == "video_bytes_verified"
    duplicate = worker_module.process_completed_video_job(
        connection=object(), instance_id="trend-video", request_id="job-1",
        output_dir=output_dir, c05_store=c05,
        qa_executor=lambda *_: (_ for _ in ()).throw(AssertionError("QA repeated")),
        validate_contract=worker_module._validate_media_asset, now=NOW,
    )
    assert duplicate["result"] == "media_qa_already_recorded"


def test_video_qa_http_route_binds_exact_c05_mp4_and_auth(monkeypatch, tmp_path):
    monkeypatch.setattr(media_qa_service.importlib.metadata, "version", lambda _name: "0.15.28")
    app = media_qa_service.create_app(token=TEST_AUTHORIZATION)
    video_path = tmp_path / "synthetic-qa.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-f", "lavfi",
                    "-i", "testsrc2=size=192x192:rate=8", "-frames:v", "9", "-c:v",
                    "libx264", "-pix_fmt", "yuv420p", str(video_path)], check=True, timeout=30)
    content = video_path.read_bytes()
    record = {"integrity": "verified", "metadata": {"kind": "video", "scope": "preparation"},
              "media_type": "video/mp4", "byte_length": len(content),
              "asset": {"asset_id": "asset-1", "revision": 1,
                        "sha256": hashlib.sha256(content).hexdigest()}}
    body = {"c05_record": record,
            "content_base64": __import__("base64").b64encode(content).decode("ascii")}
    client = TestClient(app)
    assert client.post("/v1/media/video-qa", json=body).status_code == 401
    response = client.post("/v1/media/video-qa", json=body,
                           headers={"Authorization": "Bearer " + TEST_AUTHORIZATION})
    assert response.status_code == 200
    assert response.json()["kind"] == "video"
    assert response.json()["publishable"] is False
    assert response.json()["receipt"]["decoded"] is True
    assert len(response.json()["receipt"]["frame_fingerprints"]) == 3
    assert response.json()["receipt_sha256"] == hashlib.sha256(json.dumps(
        response.json()["receipt"], ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode("utf-8")).hexdigest()
    record["asset"]["sha256"] = "0" * 64
    mismatch = client.post("/v1/media/video-qa", json=body,
                           headers={"Authorization": "Bearer " + TEST_AUTHORIZATION})
    assert mismatch.status_code == 400


def test_video_qa_http_client_makes_one_fixed_internal_post_and_validates_receipt(monkeypatch):
    calls = []
    receipt = {"sha256": "a" * 64, "duration_seconds": 1.0}
    receipt_sha = hashlib.sha256(json.dumps(
        receipt, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")).hexdigest()

    def respond(request):
        calls.append((request.method, request.url.host, request.url.path))
        return httpx.Response(200, json={"version": "media-byte-qa-v1", "kind": "video",
            "state": "video_bytes_verified", "publishable": False, "receipt": receipt,
            "receipt_sha256": receipt_sha})

    transport = httpx.MockTransport(respond)
    http_client = httpx.Client(transport=transport, trust_env=False)
    client = MediaQAHTTPClient(token=TEST_AUTHORIZATION, client=http_client)
    result = client.verify_video({"asset": {"asset_id": "asset"}}, b"synthetic")
    assert result["state"] == "video_bytes_verified"
    assert calls == [("POST", "media-qa-service", "/v1/media/video-qa")]
    http_client.close()


def test_video_worker_isolated_compose_and_allowlisted_role():
    compose = yaml.safe_load((ROOT / "profiles" / "compose.media-generation.yaml").read_text(encoding="utf-8"))
    service = compose["services"]["media-video-generation-worker"]
    assert service["image"] == "max-postiz-media-video-generation:0.15.28"
    assert service["environment"]["COMFYUI_BASE_URL"] == "http://comfyui:8188"
    assert service["environment"]["MEDIA_VIDEO_PIN_FILE"] == "/run/pins/video-pin.json"
    assert service["environment"]["EDITORIAL_STORAGE_ADMISSION_MODE"] == "required"
    assert service["environment"]["EDITORIAL_STORAGE_ADMISSION_INPUT_DIR"] == "/run/storage-admission"
    assert service["environment"]["EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE"] == "/run/secrets/storage_policy_public_key"
    assert service["environment"]["EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE"] == "/run/secrets/storage_snapshot_public_key"
    assert "storage_policy_public_key" in service["secrets"]
    assert "storage_snapshot_public_key" in service["secrets"]
    admission_mount = next(v for v in service["volumes"]
                           if isinstance(v, dict) and v.get("target") == "/run/storage-admission")
    assert admission_mount == {
        "type": "bind",
        "source": "${EDITORIAL_STORAGE_ADMISSION_HOST_DIR:?Set the per-instance storage policy and snapshot directory}",
        "target": "/run/storage-admission", "read_only": True,
        "bind": {"create_host_path": False},
    }
    assert service["restart"] == "no" and service["read_only"] is True
    assert "ports" not in service
    assert service["networks"] == ["editorial", "recept", "mediaqa"]
    assert service["healthcheck"]["test"][-1] == "--healthcheck"
    assert compose["services"]["media-qa-service"]["profiles"] == [
        "media-generation", "media-video-generation"]
    for worker, variable in [("media-generation-worker", "MEDIA_REQUEST_ID"),
                             ("media-video-generation-worker", "MEDIA_VIDEO_REQUEST_ID")]:
        role = compose["services"][worker]
        assert role["environment"][variable] == "${" + variable + ":-}"
        pin = next(v for v in role["volumes"] if isinstance(v, dict) and v["target"] == "/run/pins")
        assert pin["type"] == "bind" and pin["read_only"] and not pin["bind"]["create_host_path"]
    overlay = yaml.safe_load((ROOT / "deployment" / "e7" / "comfy-cpu" /
                              "compose.comfy-cpu.yaml").read_text(encoding="utf-8"))
    assert overlay["services"]["media-video-generation-worker"]["environment"] == {
        "COMFYUI_BASE_URL": "http://comfyui:8188",
        "MEDIA_VIDEO_PIN_FILE": "/run/pins/pin.json",
    }
    assert overlay["services"]["media-video-generation-worker"]["networks"] == ["comfy_test"]
    import platform_entry
    assert platform_entry.ROLE_MODULES["media-video-generation"] == "media_video_generation_worker"


def test_video_runner_requires_dedicated_idle_autocommit_connection():
    with pytest.raises(MediaVideoRunnerError, match="MEDIA_SUBMIT_AUTOCOMMIT_REQUIRED"):
        MediaVideoGenerationRunner._require_idle_autocommit(object())
    connection = SimpleNamespace(autocommit=True,
                                 info=SimpleNamespace(transaction_status="INTRANS"))
    with pytest.raises(MediaVideoRunnerError, match="MEDIA_SUBMIT_CONNECTION_NOT_IDLE"):
        MediaVideoGenerationRunner._require_idle_autocommit(connection)
