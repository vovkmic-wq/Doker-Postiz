"""Durable submit-once and reconciliation path for pinned E7 video jobs."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import media_generation_store as store
from comfy_video_adapter import ComfyVideoAdapter, ComfyVideoError


G2_HELD_BINDING_VERSION = store.G2_HELD_BINDING_VERSION


def g2_execution_hold(job: dict[str, Any], *, instance_id: str, request_id: str) -> dict[str, Any] | None:
    if (instance_id, request_id) == (store.G2_VIDEO_INSTANCE_ID, store.G2_VIDEO_REQUEST_ID):
        return {"state": job["state"], "result": "execution_held",
                "reason_code": "G2_VIDEO_RUNTIME_AUTHORIZATION_REQUIRED",
                "request_id": request_id, "publishable": False}
    return None


class MediaVideoRunnerError(ValueError):
    """Stable orchestration failure without prompt/model contents."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class MediaVideoGenerationRunner:
    def __init__(self, adapter: ComfyVideoAdapter, *, verify_video_workflow: Callable,
                 verify_model_binding: Callable, verify_model_metadata: Callable):
        if (not isinstance(adapter, ComfyVideoAdapter)
                or not callable(verify_video_workflow)
                or not callable(verify_model_binding)
                or not callable(verify_model_metadata)):
            raise MediaVideoRunnerError("MEDIA_VIDEO_RUNNER_CONFIGURATION_INVALID")
        self.adapter = adapter
        self.verify_video_workflow = verify_video_workflow
        self.verify_model_binding = verify_model_binding
        self.verify_model_metadata = verify_model_metadata

    @staticmethod
    def _snapshot_hash(snapshot: Any) -> str:
        try:
            encoded = json.dumps(snapshot, ensure_ascii=False, sort_keys=True,
                                 separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError):
            raise MediaVideoRunnerError("MEDIA_SNAPSHOT_INVALID") from None
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def _verify_binding(self, job: dict[str, Any], *, require_models: bool) -> dict[str, Any]:
        snapshot = job.get("snapshot")
        if (not isinstance(snapshot, dict)
                or self._snapshot_hash(snapshot) != job.get("request_sha256")):
            raise MediaVideoRunnerError("MEDIA_SNAPSHOT_HASH_MISMATCH")
        backend = self.adapter.backend
        options = getattr(backend, "options", None)
        if (not isinstance(options, dict)
                or options.get("workflow_sha256") != snapshot.get("workflow_sha256")
                or getattr(backend, "binding_hash", None)
                != snapshot.get("backend_binding_sha256")):
            raise MediaVideoRunnerError("MEDIA_VIDEO_BACKEND_BINDING_MISMATCH")
        try:
            workflow = backend.configuration()
        except Exception:
            raise MediaVideoRunnerError("MEDIA_VIDEO_BACKEND_BINDING_MISMATCH") from None
        try:
            valid_graph = self.verify_video_workflow(workflow)
        except Exception:
            valid_graph = False
        if valid_graph is not True:
            raise MediaVideoRunnerError("MEDIA_VIDEO_WORKFLOW_UNVERIFIED")
        if snapshot.get("media_kind") != "video":
            raise MediaVideoRunnerError("MEDIA_KIND_UNSUPPORTED")
        try:
            metadata_verified = self.verify_model_metadata(
                snapshot["model_id"], snapshot["model_sha256"], workflow
            )
        except Exception:
            metadata_verified = False
        if metadata_verified is not True:
            raise MediaVideoRunnerError("MEDIA_VIDEO_MODEL_BINDING_UNVERIFIED")
        parameters = snapshot.get("parameters")
        duration = parameters.get("duration_seconds") if isinstance(parameters, dict) else None
        if (type(duration) not in {int, float} or isinstance(duration, bool)
                or not math.isfinite(float(duration)) or not 0 < duration <= 600):
            raise MediaVideoRunnerError("MEDIA_VIDEO_DURATION_INVALID")
        if require_models:
            try:
                result = self.verify_model_binding(
                    snapshot["model_id"], snapshot["model_sha256"], workflow
                )
            except Exception:
                result = False
            if result is not True:
                raise MediaVideoRunnerError("MEDIA_VIDEO_MODEL_BINDING_UNVERIFIED")
        return snapshot

    @staticmethod
    def _require_idle_autocommit(connection: Any) -> None:
        if getattr(connection, "autocommit", False) is not True:
            raise MediaVideoRunnerError("MEDIA_SUBMIT_AUTOCOMMIT_REQUIRED")
        status = getattr(getattr(connection, "info", None), "transaction_status", None)
        if getattr(status, "name", status) != "IDLE":
            raise MediaVideoRunnerError("MEDIA_SUBMIT_CONNECTION_NOT_IDLE")

    def submit_once(self, connection, *, instance_id: str, request_id: str,
                    now: datetime) -> dict[str, Any]:
        self._require_idle_autocommit(connection)
        job = store.load_job(connection, instance_id=instance_id, request_id=request_id)
        if job is None:
            raise MediaVideoRunnerError("MEDIA_JOB_NOT_FOUND")
        if (held := g2_execution_hold(job, instance_id=instance_id, request_id=request_id)) is not None:
            return held
        if job["state"] != "prepared":
            return {"state": job["state"], "result": "not_submitted", "request_id": request_id}
        from storage_admission import (
            check_storage_admission,
            valid_durable_admission_receipt,
        )

        admission = check_storage_admission(
            "new_generation", instance_id=instance_id, profile="trend_media", now=now
        )
        if isinstance(admission, dict) and admission.get("allowed") is False:
            reason = (admission.get("reason_code") if isinstance(admission, dict)
                      else "STORAGE_ADMISSION_DECISION_INVALID")
            return {"state": "prepared", "result": "storage_admission_blocked",
                    "reason_code": reason, "request_id": request_id}
        if not valid_durable_admission_receipt(
                admission, operation="new_generation", instance_id=instance_id,
                profile="trend_media"):
            return {"state": "prepared", "result": "storage_admission_blocked",
                    "reason_code": "STORAGE_ADMISSION_DECISION_INVALID",
                    "request_id": request_id}
        admission_receipt = admission
        snapshot = self._verify_binding(job, require_models=True)
        claim = store.claim_submission(connection, instance_id=instance_id,
                                       request_id=request_id, now=now,
                                       admission_receipt=admission_receipt)
        if claim.get("result") != "transitioned" or claim.get("state") != "submitting":
            return {**claim, "result": "not_submitted"}
        scene = {"prompt": snapshot["prompt"],
                 "negative_prompt": snapshot["negative_prompt"],
                 "duration_seconds": snapshot["parameters"]["duration_seconds"]}
        try:
            result = self.adapter.submit(scene, store.provider_request_id(instance_id, request_id),
                                         snapshot["seed"])
            if (not isinstance(result, dict)
                    or result.get("request_id") != store.provider_request_id(instance_id, request_id)
                    or result.get("state") != "submitted"
                    or not isinstance(result.get("remote_job_id"), str)
                    or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", result["remote_job_id"])
                    or result.get("workflow_sha256") != snapshot["workflow_sha256"]
                    or result.get("backend_binding_sha256") != snapshot["backend_binding_sha256"]
                    or result.get("prompt_sha256") != hashlib.sha256(
                        snapshot["prompt"].encode("utf-8")).hexdigest()
                    or result.get("seed") != snapshot["seed"]
                    or result.get("publishable") is not False):
                return store.record_submit_unknown(
                    connection, instance_id=instance_id, request_id=request_id,
                    error_code="MEDIA_VIDEO_SUBMIT_RESULT_UNKNOWN", now=now)
        except ComfyVideoError as exc:
            if exc.code == "COMFY_VIDEO_SUBMIT_REJECTED":
                return store.record_submit_rejected(
                    connection, instance_id=instance_id, request_id=request_id,
                    error_code=exc.code, now=now)
            return store.record_submit_unknown(
                connection, instance_id=instance_id, request_id=request_id,
                error_code=exc.code, now=now)
        except Exception:
            return store.record_submit_unknown(
                connection, instance_id=instance_id, request_id=request_id,
                error_code="MEDIA_VIDEO_SUBMIT_RESULT_UNKNOWN", now=now)
        return store.record_submit_result(
            connection, instance_id=instance_id, request_id=request_id,
            remote_job_id=result["remote_job_id"], now=now)

    def reconcile_unknown(self, connection, *, instance_id: str, request_id: str,
                          now: datetime) -> dict[str, Any]:
        self._require_idle_autocommit(connection)
        job = store.load_job(connection, instance_id=instance_id, request_id=request_id)
        if job is None:
            raise MediaVideoRunnerError("MEDIA_JOB_NOT_FOUND")
        if (held := g2_execution_hold(job, instance_id=instance_id, request_id=request_id)) is not None:
            return held
        if job["state"] not in {"submitting", "submit_unknown"}:
            return {"state": job["state"], "result": "not_reconciled", "request_id": request_id}
        self._verify_binding(job, require_models=False)
        provider_id = store.provider_request_id(instance_id, request_id)
        if job["state"] == "submitting":
            store.record_submit_unknown(
                connection, instance_id=instance_id, request_id=request_id,
                error_code="WORKER_RESTART_RECONCILE", now=now)
        try:
            result = self.adapter.reconcile_with_evidence(provider_id)
        except ComfyVideoError:
            current = store.load_job(connection, instance_id=instance_id, request_id=request_id)
            return {"state": current["state"], "result": "still_unknown", "request_id": request_id}
        evidence = dict(result["evidence"])
        if (result.get("request_id") != provider_id or evidence.get("request_id") != provider_id):
            raise MediaVideoRunnerError("MEDIA_VIDEO_RECONCILIATION_CORRELATION_MISMATCH")
        evidence["request_id"] = request_id
        evidence["provider_request_id"] = provider_id
        return store.record_reconciliation(
            connection, instance_id=instance_id, request_id=request_id,
            event_id="reconcile-" + evidence["evidence_sha256"][:32],
            decision=result["decision"], remote_job_id=result["remote_job_id"],
            evidence=evidence, now=now)

    def poll_once(self, connection, *, instance_id: str, request_id: str,
                  output_dir: Path, now: datetime,
                  actual_usage: dict[str, Any] | Callable[[], dict[str, Any]] | None = None
                  ) -> dict[str, Any]:
        job = store.load_job(connection, instance_id=instance_id, request_id=request_id)
        if job is None:
            raise MediaVideoRunnerError("MEDIA_JOB_NOT_FOUND")
        if (held := g2_execution_hold(job, instance_id=instance_id, request_id=request_id)) is not None:
            return held
        if job["state"] not in {"submitted", "running"}:
            return {"state": job["state"], "result": "not_polled", "request_id": request_id}
        if not isinstance(job.get("remote_job_id"), str):
            raise MediaVideoRunnerError("MEDIA_REMOTE_JOB_ID_INVALID")
        self._verify_binding(job, require_models=False)
        try:
            poll = self.adapter.poll(job["remote_job_id"])
        except ComfyVideoError as exc:
            current = store.load_job(connection, instance_id=instance_id, request_id=request_id)
            return {"state": current["state"], "result": "poll_unavailable",
                    "error_code": exc.code, "request_id": request_id}
        state = poll.get("state") if isinstance(poll, dict) else None
        if (not isinstance(poll, dict) or poll.get("publishable") is not False
                or state not in {"running", "completed", "failed"}
                or not isinstance(poll.get("evidence_sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", poll["evidence_sha256"])
                or (state == "completed" and (set(poll) != {
                    "state", "asset", "evidence_sha256", "publishable"}
                    or not isinstance(poll.get("asset"), dict)))
                or (state != "completed" and set(poll) != {
                    "state", "evidence_sha256", "publishable"})):
            raise MediaVideoRunnerError("MEDIA_VIDEO_PROVIDER_STATE_INVALID")
        evidence = {"provider": "comfyui-history", "remote_job_id": job["remote_job_id"],
                    "state": state, "readback_sha256": poll["evidence_sha256"]}
        result = None
        if state == "completed":
            if actual_usage is None:
                raise MediaVideoRunnerError("MEDIA_USAGE_REQUIRED")
            asset = poll["asset"]
            if set(asset) != {"filename", "subfolder", "type"}:
                raise MediaVideoRunnerError("MEDIA_VIDEO_PROVIDER_STATE_INVALID")
            asset_id = store.provider_request_id(instance_id, request_id)
            receipt = self.adapter.download(asset, asset_id, Path(output_dir))
            evidence["provider_asset"] = asset
            evidence["asset_id"] = asset_id
            usage = actual_usage() if callable(actual_usage) else actual_usage
            result = {"asset_id": asset_id, "sha256": receipt["sha256"],
                      "byte_length": receipt["byte_length"], "media_type": "video/mp4",
                      "rights_status": "unknown", "qa_status": "pending",
                      "publishable": False, "actual_usage": usage}
        event_payload = {"state": state, "evidence": evidence, "result": result}
        event_id = "provider-" + hashlib.sha256(json.dumps(
            event_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
            allow_nan=False).encode("utf-8")).hexdigest()[:48]
        return store.record_job_state(
            connection, instance_id=instance_id, request_id=request_id, state=state,
            event_id=event_id, evidence=evidence, result=result, now=now)
