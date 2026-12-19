"""Одноразовая оркестрация submit и unknown reconciliation для E7 image jobs."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import media_generation_store as store
from comfy_image_adapter import ComfyImageAdapter, ComfyImageError, is_safe_output_subfolder

_KNOWN_VIDEO_SINKS = {"SaveVideo", "CreateVideo", "VHS_VideoCombine", "VideoCombine"}


class MediaGenerationRunnerError(ValueError):
    """Стабильная ошибка orchestration без prompt и настроек backend."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _require_idle_autocommit_connection(connection: Any) -> None:
    """Require a dedicated connection whose transaction blocks commit each claim.

    A submit claim must be durable before any provider request. With a regular
    psycopg connection, ``connection.transaction()`` inside the store can be a
    savepoint under an implicit outer transaction, leaving the claim invisible
    while the HTTP request is already in flight.
    """
    if getattr(connection, "autocommit", False) is not True:
        raise MediaGenerationRunnerError("MEDIA_SUBMIT_AUTOCOMMIT_REQUIRED")
    info = getattr(connection, "info", None)
    status = getattr(info, "transaction_status", None)
    status_name = getattr(status, "name", status)
    if status_name != "IDLE":
        raise MediaGenerationRunnerError("MEDIA_SUBMIT_CONNECTION_NOT_IDLE")


class MediaGenerationRunner:
    """Связать durable claim с Comfy adapter, не выполняя повторный submit."""

    def __init__(
        self,
        adapter: ComfyImageAdapter,
        *,
        verify_image_workflow: Callable[[dict[str, Any]], bool],
        verify_model_binding: Callable[[str, str, dict[str, Any]], bool],
    ):
        """Подключить adapter и обязательные проверяющие callback-и workflow/model.

        Отсутствие доверенных проверок конфигурации отклоняется через
        ``MediaGenerationRunnerError``.
        """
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
        """Submit only on an idle autocommit connection after the claim commits.

        The connection is dedicated to this job operation. Store transactions
        commit on exit so ``submitting`` is durable before calling the backend;
        replay never invokes the backend.
        """
        _require_idle_autocommit_connection(connection)
        job = store.load_job(connection, instance_id=instance_id, request_id=request_id)
        if job is None:
            raise MediaGenerationRunnerError("MEDIA_JOB_NOT_FOUND")
        if job["state"] != "prepared":
            return {
                "state": job["state"],
                "result": "not_submitted",
                "request_id": request_id,
            }
        admission_receipt = None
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
        snapshot, _workflow = self._verify_binding(job, require_model=True)
        claim = store.claim_submission(
            connection, instance_id=instance_id, request_id=request_id, now=now,
            admission_receipt=admission_receipt,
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
        _require_idle_autocommit_connection(connection)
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

    @staticmethod
    def _canonical_hash(value: Any) -> str:
        """Хешировать канонический JSON для детерминированного ID события."""
        try:
            raw = json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode("utf-8")
        except (TypeError, ValueError):
            raise MediaGenerationRunnerError("MEDIA_PROVIDER_EVIDENCE_INVALID") from None
        return hashlib.sha256(raw).hexdigest()

    @staticmethod
    def _file_receipt(path: Path) -> dict[str, Any]:
        """Проверить обычный файл и вернуть измеренные размер и SHA-256."""
        try:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_size < 1 or info.st_size > 1_073_741_824:
                raise ValueError
            digest = hashlib.sha256()
            size = 0
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    size += len(chunk)
                    if size > 1_073_741_824:
                        raise ValueError
                    digest.update(chunk)
            if size != info.st_size:
                raise ValueError
            return {"byte_length": size, "sha256": digest.hexdigest()}
        except (OSError, ValueError):
            raise MediaGenerationRunnerError("MEDIA_OUTPUT_FILE_INVALID") from None

    def _download_once(self, asset: dict[str, Any], asset_id: str, output_dir: Path) -> dict[str, Any]:
        """Скачать один bounded output во staging и атомарно закрепить без замены.

        Повтор существующего файла допустим только при совпадении размера и SHA.
        Подтверждённые байты сами по себе не подтверждают права или QA и не
        переводят asset в публикуемое состояние.
        """
        try:
            if not output_dir.is_absolute():
                raise ValueError
            for parent in (output_dir, *output_dir.parents):
                if parent.exists() and parent.is_symlink():
                    raise ValueError
            output_dir.mkdir(parents=True, exist_ok=True)
            if output_dir.is_symlink() or not output_dir.is_dir():
                raise ValueError
            with tempfile.TemporaryDirectory(prefix=".media-stage-", dir=output_dir) as stage_name:
                stage_dir = Path(stage_name)
                receipt = self.adapter.download(asset, asset_id, stage_dir)
                if (not isinstance(receipt, dict)
                        or set(receipt) != {"path", "byte_length", "sha256", "media_type",
                                            "publishable", "rights_status", "qa_status"}
                        or receipt.get("publishable") is not False
                        or receipt.get("rights_status") != "unknown"
                        or receipt.get("qa_status") != "pending"):
                    raise MediaGenerationRunnerError("MEDIA_DOWNLOAD_RECEIPT_INVALID")
                staged_path = Path(receipt["path"])
                if staged_path.parent.resolve() != stage_dir.resolve():
                    raise MediaGenerationRunnerError("MEDIA_OUTPUT_PATH_INVALID")
                if staged_path.name not in {f"{asset_id}.png", f"{asset_id}.jpg", f"{asset_id}.webp"}:
                    raise MediaGenerationRunnerError("MEDIA_OUTPUT_NAME_INVALID")
                measured = self._file_receipt(staged_path)
                if (measured["byte_length"] != receipt["byte_length"]
                        or measured["sha256"] != receipt["sha256"]):
                    raise MediaGenerationRunnerError("MEDIA_DOWNLOAD_HASH_MISMATCH")
                media_types = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}
                extension = staged_path.suffix.lower()
                if media_types.get(extension) != receipt["media_type"]:
                    raise MediaGenerationRunnerError("MEDIA_DOWNLOAD_TYPE_MISMATCH")
                target = output_dir / f"{asset_id}{extension}"
                try:
                    os.link(staged_path, target)
                except FileExistsError:
                    existing = self._file_receipt(target)
                    if existing != measured:
                        raise MediaGenerationRunnerError("MEDIA_OUTPUT_COLLISION") from None
                return {**measured, "media_type": receipt["media_type"], "path": str(target)}
        except (ComfyImageError, MediaGenerationRunnerError):
            raise
        except (OSError, ValueError):
            raise MediaGenerationRunnerError("MEDIA_OUTPUT_STORAGE_FAILED") from None

    def poll_once(
        self,
        connection,
        *,
        instance_id: str,
        request_id: str,
        output_dir: Path,
        now: datetime,
        actual_usage: dict[str, Any] | Callable[[], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Опросить только ранее связанный job и записать результат как непубликуемый.

        Ошибка/таймаут history оставляет durable state без изменений; этот путь
        только читает status и при завершении скачивает готовый output, но никогда
        не submit-ит задачу повторно. ``actual_usage`` измеряет и передаёт вызывающий
        код: runner не выводит usage из ответа Comfy. Сырой history payload
        представлен fingerprint-ом в evidence. Poll states остаются
        ``publishable=False``; результат завершённого asset дополнительно содержит
        ``rights_status=unknown`` и ``qa_status=pending``.
        """
        job = store.load_job(connection, instance_id=instance_id, request_id=request_id)
        if job is None:
            raise MediaGenerationRunnerError("MEDIA_JOB_NOT_FOUND")
        if job["state"] not in {"submitted", "running"}:
            return {"state": job["state"], "result": "not_polled", "request_id": request_id}
        remote_job_id = job.get("remote_job_id")
        if not isinstance(remote_job_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", remote_job_id):
            raise MediaGenerationRunnerError("MEDIA_REMOTE_JOB_ID_INVALID")
        self._verify_binding(job, require_model=False)
        try:
            poll = self.adapter.poll(remote_job_id)
        except ComfyImageError as exc:
            current = store.load_job(connection, instance_id=instance_id, request_id=request_id)
            return {"state": current["state"], "result": "poll_unavailable", "error_code": exc.code,
                    "request_id": request_id}
        except Exception:
            current = store.load_job(connection, instance_id=instance_id, request_id=request_id)
            return {"state": current["state"], "result": "poll_unavailable",
                    "error_code": "IMAGE_HISTORY_UNAVAILABLE", "request_id": request_id}
        if (not isinstance(poll, dict) or poll.get("publishable") is not False
                or poll.get("state") not in {"running", "completed", "failed"}
                or not isinstance(poll.get("evidence_sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", poll["evidence_sha256"])
                or (poll["state"] == "completed"
                    and (set(poll) != {"state", "asset", "evidence_sha256", "publishable"}
                         or not isinstance(poll.get("asset"), dict)))
                or (poll["state"] != "completed" and set(poll) !=
                    {"state", "evidence_sha256", "publishable"})):
            raise MediaGenerationRunnerError("MEDIA_PROVIDER_STATE_INVALID")
        state = poll["state"]
        evidence = {"provider": "comfyui-history", "remote_job_id": remote_job_id,
                    "state": state, "readback_sha256": poll["evidence_sha256"]}
        result = None
        asset_id = store.provider_request_id(instance_id, request_id)
        if state == "completed":
            if actual_usage is None:
                raise MediaGenerationRunnerError("MEDIA_USAGE_REQUIRED")
            asset = poll["asset"]
            filename, subfolder = asset.get("filename"), asset.get("subfolder")
            if (set(asset) != {"filename", "subfolder", "type"}
                    or not isinstance(filename, str)
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,180}\.(?:png|jpe?g|webp)",
                                        filename, re.IGNORECASE)
                    or not is_safe_output_subfolder(subfolder)
                    or asset.get("type") != "output"):
                raise MediaGenerationRunnerError("MEDIA_PROVIDER_STATE_INVALID")
            receipt = self._download_once(asset, asset_id, Path(output_dir))
            evidence["provider_asset"] = asset
            evidence["asset_id"] = asset_id
            measured_usage = actual_usage() if callable(actual_usage) else actual_usage
            result = {"asset_id": asset_id, "sha256": receipt["sha256"],
                      "byte_length": receipt["byte_length"], "media_type": receipt["media_type"],
                      "rights_status": "unknown", "qa_status": "pending", "publishable": False,
                      "actual_usage": measured_usage}
        event_id = "provider-" + self._canonical_hash({"state": state, "evidence": evidence,
                                                        "result": result})[:48]
        return store.record_job_state(
            connection, instance_id=instance_id, request_id=request_id, state=state,
            event_id=event_id, evidence=evidence, result=result, now=now,
        )
