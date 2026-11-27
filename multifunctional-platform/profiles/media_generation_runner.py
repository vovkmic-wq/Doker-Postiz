"""Одноразовая оркестрация submit и unknown reconciliation для E7 image jobs."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Any, Callable

import media_generation_store as store
from comfy_image_adapter import ComfyImageAdapter, ComfyImageError

_KNOWN_VIDEO_SINKS = {"SaveVideo", "CreateVideo", "VHS_VideoCombine", "VideoCombine"}


class MediaGenerationRunnerError(ValueError):
    """Стабильная ошибка orchestration без prompt и настроек backend."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class MediaGenerationRunner:
    """Связать durable claim с Comfy adapter, не выполняя повторный submit."""

    def __init__(
        self,
        adapter: ComfyImageAdapter,
        *,
        verify_image_workflow: Callable[[dict[str, Any]], bool],
        verify_model_binding: Callable[[str, str, dict[str, Any]], bool],
    ):
        """Require trusted image-graph and model-to-checkpoint binding verifiers."""
        if (
            not isinstance(adapter, ComfyImageAdapter)
            or not callable(verify_image_workflow)
            or not callable(verify_model_binding)
        ):
            raise MediaGenerationRunnerError("MEDIA_RUNNER_CONFIGURATION_INVALID")
        self.adapter = adapter
        self.verify_image_workflow = verify_image_workflow
        self.verify_model_binding = verify_model_binding

    @staticmethod
    def _snapshot_hash(snapshot: Any) -> str:
        try:
            canonical = json.dumps(
                snapshot,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError):
            raise MediaGenerationRunnerError("MEDIA_SNAPSHOT_INVALID") from None
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _verify_binding(
        self, job: dict[str, Any], *, require_model: bool
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        snapshot = job.get("snapshot")
        if not isinstance(snapshot, dict) or self._snapshot_hash(snapshot) != job.get(
            "request_sha256"
        ):
            raise MediaGenerationRunnerError("MEDIA_SNAPSHOT_HASH_MISMATCH")
        options = getattr(self.adapter.backend, "options", {})
        if (
            not isinstance(options, dict)
            or options.get("workflow_sha256") != snapshot.get("workflow_sha256")
            or getattr(self.adapter.backend, "binding_hash", None)
            != snapshot.get("backend_binding_sha256")
        ):
            raise MediaGenerationRunnerError("MEDIA_BACKEND_BINDING_MISMATCH")
        try:
            workflow = self.adapter.backend.configuration()
        except Exception:
            raise MediaGenerationRunnerError("MEDIA_BACKEND_BINDING_MISMATCH") from None
        if (
            not isinstance(workflow, dict)
            or not workflow
            or any(not isinstance(node, dict) for node in workflow.values())
        ):
            raise MediaGenerationRunnerError("MEDIA_BACKEND_BINDING_MISMATCH")
        image_savers = [
            node
            for node in workflow.values()
            if isinstance(node, dict) and node.get("class_type") == "SaveImage"
        ]
        if len(image_savers) != 1:
            raise MediaGenerationRunnerError("MEDIA_IMAGE_WORKFLOW_INVALID")
        saver_inputs = image_savers[0].get("inputs")
        image_link = saver_inputs.get("images") if isinstance(saver_inputs, dict) else None
        if (
            not isinstance(image_link, list)
            or len(image_link) != 2
            or not isinstance(image_link[0], str)
            or image_link[0] not in workflow
            or type(image_link[1]) is not int
            or any(
                isinstance(node.get("class_type"), str) and node["class_type"] in _KNOWN_VIDEO_SINKS
                for node in workflow.values()
            )
        ):
            raise MediaGenerationRunnerError("MEDIA_IMAGE_WORKFLOW_INVALID")
        try:
            approved_image_workflow = self.verify_image_workflow(workflow)
        except Exception:
            raise MediaGenerationRunnerError("MEDIA_IMAGE_WORKFLOW_UNVERIFIED") from None
        if approved_image_workflow is not True:
            raise MediaGenerationRunnerError("MEDIA_IMAGE_WORKFLOW_UNVERIFIED")
        if require_model:
            try:
                verified = self.verify_model_binding(
                    snapshot["model_id"], snapshot["model_sha256"], workflow
                )
            except Exception:
                raise MediaGenerationRunnerError("MEDIA_MODEL_HASH_UNVERIFIED") from None
            if verified is not True:
                raise MediaGenerationRunnerError("MEDIA_MODEL_HASH_UNVERIFIED")
        if snapshot.get("media_kind") != "image":
            raise MediaGenerationRunnerError("MEDIA_KIND_UNSUPPORTED")
        return snapshot, workflow

    def submit_once(
        self, connection, *, instance_id: str, request_id: str, now: datetime
    ) -> dict[str, Any]:
        """Submit только при новом durable claim; replay никогда не вызывает backend."""
        job = store.load_job(connection, instance_id=instance_id, request_id=request_id)
        if job is None:
            raise MediaGenerationRunnerError("MEDIA_JOB_NOT_FOUND")
        if job["state"] != "prepared":
            return {
                "state": job["state"],
                "result": "not_submitted",
                "request_id": request_id,
            }
        snapshot, _workflow = self._verify_binding(job, require_model=True)
        claim = store.claim_submission(
            connection, instance_id=instance_id, request_id=request_id, now=now
        )
        if claim["result"] != "transitioned" or claim["state"] != "submitting":
            return {**claim, "result": "not_submitted"}
        scene = {
            "prompt": snapshot["prompt"],
            "negative_prompt": snapshot["negative_prompt"],
            "duration_seconds": 1,
        }
        try:
            result = self.adapter.submit(
                scene,
                store.provider_request_id(instance_id, request_id),
                snapshot["seed"],
            )
            expected_provider_id = store.provider_request_id(instance_id, request_id)
            expected_prompt_hash = hashlib.sha256(snapshot["prompt"].encode("utf-8")).hexdigest()
            if (
                not isinstance(result, dict)
                or result.get("request_id") != expected_provider_id
                or result.get("state") != "submitted"
                or not isinstance(result.get("remote_job_id"), str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", result["remote_job_id"])
                or result.get("workflow_sha256") != snapshot["workflow_sha256"]
                or result.get("backend_binding_sha256") != snapshot["backend_binding_sha256"]
                or result.get("prompt_sha256") != expected_prompt_hash
                or result.get("seed") != snapshot["seed"]
                or result.get("publishable") is not False
            ):
                return store.record_submit_unknown(
                    connection,
                    instance_id=instance_id,
                    request_id=request_id,
                    error_code="MEDIA_SUBMIT_RESULT_UNKNOWN",
                    now=now,
                )
        except ComfyImageError as exc:
            if exc.code == "IMAGE_SUBMIT_REJECTED":
                return store.record_submit_rejected(
                    connection,
                    instance_id=instance_id,
                    request_id=request_id,
                    error_code=exc.code,
                    now=now,
                )
            return store.record_submit_unknown(
                connection,
                instance_id=instance_id,
                request_id=request_id,
                error_code=exc.code,
                now=now,
            )
        except Exception:
            return store.record_submit_unknown(
                connection,
                instance_id=instance_id,
                request_id=request_id,
                error_code="MEDIA_SUBMIT_RESULT_UNKNOWN",
                now=now,
            )
        return store.record_submit_result(
            connection,
            instance_id=instance_id,
            request_id=request_id,
            remote_job_id=result["remote_job_id"],
            now=now,
        )

    def reconcile_unknown(
        self, connection, *, instance_id: str, request_id: str, now: datetime
    ) -> dict[str, Any]:
        """Reconcile an interrupted/unknown submit from exact Comfy history+queue bytes."""
        job = store.load_job(connection, instance_id=instance_id, request_id=request_id)
        if job is None:
            raise MediaGenerationRunnerError("MEDIA_JOB_NOT_FOUND")
        if job["state"] not in {"submitting", "submit_unknown"}:
            return {"state": job["state"], "result": "not_reconciled", "request_id": request_id}
        self._verify_binding(job, require_model=False)
        provider_id = store.provider_request_id(instance_id, request_id)
        if job["state"] == "submitting":
            store.record_submit_unknown(
                connection,
                instance_id=instance_id,
                request_id=request_id,
                error_code="WORKER_RESTART_RECONCILE",
                now=now,
            )
        try:
            reconciliation = self.adapter.reconcile_with_evidence(provider_id)
        except ComfyImageError:
            current = store.load_job(connection, instance_id=instance_id, request_id=request_id)
            return {"state": current["state"], "result": "still_unknown", "request_id": request_id}
        evidence = dict(reconciliation["evidence"])
        if (
            reconciliation.get("request_id") != provider_id
            or evidence.get("request_id") != provider_id
        ):
            raise MediaGenerationRunnerError("MEDIA_RECONCILIATION_CORRELATION_MISMATCH")
        evidence["request_id"] = request_id
        evidence["provider_request_id"] = provider_id
        return store.record_reconciliation(
            connection,
            instance_id=instance_id,
            request_id=request_id,
            event_id="reconcile-" + evidence["evidence_sha256"][:32],
            decision=reconciliation["decision"],
            remote_job_id=reconciliation["remote_job_id"],
            evidence=evidence,
            now=now,
        )
