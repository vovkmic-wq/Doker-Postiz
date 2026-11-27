"""Адаптер одиночного image output для ComfyUI из точной базы 0.15.28."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from max_postiz_agent.config import AgentError


_REMOTE_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_IMAGE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_. -]{0,180}\.(?:png|jpe?g|webp)$", re.I)
_SHA256 = re.compile(r"^[a-f0-9]{64}$")


class ComfyImageError(ValueError):
    """Стабильный код ошибки без текста запроса и адресов сервиса."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class ComfyImageAdapter:
    """Переиспользовать submit/reconcile ComfyUI и принять один файл изображения.

    Вызывающий код передаёт ComfyUI из образа приложения версии 0.15.28.
    Адаптер не повторяет отправку и не повышает статусы прав или QA.
    """

    def __init__(self, backend: Any, *, max_bytes: int = 10 * 1024 * 1024):
        if type(max_bytes) is not int or not 1 <= max_bytes <= 100 * 1024 * 1024:
            raise ComfyImageError("IMAGE_LIMIT_INVALID")
        if not callable(getattr(backend, "submit", None)) or not callable(
            getattr(backend, "reconcile", None)
        ):
            raise ComfyImageError("COMFY_BACKEND_INVALID")
        self.backend = backend
        self.max_bytes = max_bytes

    def submit(self, scene: dict[str, Any], request_id: str, seed: int) -> dict[str, Any]:
        """Один раз передать задачу штатному backend и сохранить unknown как unknown."""
        if not isinstance(scene, dict) or not isinstance(scene.get("prompt"), str):
            raise ComfyImageError("IMAGE_REQUEST_INVALID")
        if not isinstance(request_id, str) or not _ASSET_ID.fullmatch(request_id):
            raise ComfyImageError("IMAGE_REQUEST_ID_INVALID")
        if type(seed) is not int or not 0 <= seed <= 2**63 - 1:
            raise ComfyImageError("IMAGE_SEED_INVALID")
        try:
            remote_id = self.backend.submit(
                {
                    "prompt": scene["prompt"],
                    "negative_prompt": scene.get("negative_prompt", ""),
                    "duration_seconds": 1,
                },
                request_id,
                seed,
            )
        except AgentError as exc:
            if exc.code == "VIDEO_SUBMIT_UNKNOWN":
                raise ComfyImageError("IMAGE_SUBMIT_UNKNOWN") from None
            raise ComfyImageError("IMAGE_SUBMIT_REJECTED") from None
        if not isinstance(remote_id, str) or not _REMOTE_ID.fullmatch(remote_id):
            raise ComfyImageError("IMAGE_SUBMIT_UNKNOWN")
        return {
            "request_id": request_id,
            "remote_job_id": remote_id,
            "state": "submitted",
            "prompt_sha256": hashlib.sha256(scene["prompt"].encode("utf-8")).hexdigest(),
            "workflow_sha256": getattr(self.backend, "options", {}).get("workflow_sha256"),
            "backend_binding_sha256": getattr(self.backend, "binding_hash", None),
            "seed": seed,
            "publishable": False,
        }

    def reconcile(self, request_id: str) -> dict[str, Any]:
        """Найти прежнюю задачу по request ID, не создавая новую."""
        if not isinstance(request_id, str) or not _ASSET_ID.fullmatch(request_id):
            raise ComfyImageError("IMAGE_REQUEST_ID_INVALID")
        try:
            remote_id = self.backend.reconcile(request_id)
        except AgentError:
            raise ComfyImageError("IMAGE_RECONCILE_UNAVAILABLE") from None
        if remote_id is None:
            return {"request_id": request_id, "state": "unknown", "publishable": False}
        if not isinstance(remote_id, str) or not _REMOTE_ID.fullmatch(remote_id):
            raise ComfyImageError("IMAGE_RECONCILE_INVALID")
        return {
            "request_id": request_id,
            "remote_job_id": remote_id,
            "state": "reconciled",
            "publishable": False,
        }

    def poll(self, remote_job_id: str) -> dict[str, Any]:
        """Прочитать состояние задачи и принять ровно один безопасный image output."""
        if not isinstance(remote_job_id, str) or not _REMOTE_ID.fullmatch(remote_job_id):
            raise ComfyImageError("IMAGE_JOB_ID_INVALID")
        client = getattr(self.backend, "client", None)
        base_url = getattr(self.backend, "base_url", None)
        if client is None or not isinstance(base_url, str) or not base_url:
            raise ComfyImageError("COMFY_BACKEND_INVALID")
        try:
            response = client.get(base_url + "/history/" + remote_job_id)
            response.raise_for_status()
            history = response.json().get(remote_job_id)
        except Exception:
            raise ComfyImageError("IMAGE_HISTORY_UNAVAILABLE") from None
        if not history:
            return {"state": "running", "publishable": False}
        status = history.get("status", {})
        if not isinstance(status, dict):
            raise ComfyImageError("IMAGE_HISTORY_INVALID")
        if status.get("status_str") == "error":
            return {"state": "failed", "publishable": False}
        images = []
        outputs = history.get("outputs", {})
        if not isinstance(outputs, dict):
            raise ComfyImageError("IMAGE_HISTORY_INVALID")
        for output in outputs.values():
            if not isinstance(output, dict):
                raise ComfyImageError("IMAGE_HISTORY_INVALID")
            values = output.get("images", [])
            if not isinstance(values, list):
                raise ComfyImageError("IMAGE_HISTORY_INVALID")
            images.extend(values)
        if images:
            if len(images) != 1 or not isinstance(images[0], dict):
                raise ComfyImageError("IMAGE_OUTPUT_AMBIGUOUS")
            asset = images[0]
            name, subfolder, kind = (
                asset.get("filename"),
                asset.get("subfolder", ""),
                asset.get("type"),
            )
            if (
                not isinstance(name, str)
                or not _IMAGE_NAME.fullmatch(name)
                or not isinstance(subfolder, str)
                or subfolder.startswith("/")
                or any(part in {".", ".."} for part in re.split(r"[/\\]", subfolder))
                or any(char in subfolder for char in ("\\", ":"))
                or kind not in {None, "output"}
            ):
                raise ComfyImageError("IMAGE_OUTPUT_PATH_INVALID")
            return {
                "state": "completed",
                "asset": {"filename": name, "subfolder": subfolder, "type": "output"},
                "publishable": False,
            }
        if status.get("completed"):
            return {"state": "failed", "publishable": False}
        return {"state": "running", "publishable": False}

    def download(self, asset: dict[str, Any], asset_id: str, output_dir: Path) -> dict[str, Any]:
        """Ограниченно скачать изображение и атомарно создать файл без перезаписи."""
        if not isinstance(asset, dict) or set(asset) != {"filename", "subfolder", "type"}:
            raise ComfyImageError("IMAGE_ASSET_INVALID")
        name = asset["filename"]
        subfolder = asset["subfolder"]
        if (
            not isinstance(name, str)
            or not _IMAGE_NAME.fullmatch(name)
            or not isinstance(subfolder, str)
            or subfolder.startswith("/")
            or any(part in {".", ".."} for part in re.split(r"[/\\]", subfolder))
            or any(char in subfolder for char in ("\\", ":"))
            or asset["type"] != "output"
        ):
            raise ComfyImageError("IMAGE_OUTPUT_PATH_INVALID")
        if not isinstance(asset_id, str) or not _ASSET_ID.fullmatch(asset_id):
            raise ComfyImageError("IMAGE_ASSET_ID_INVALID")
        client, base_url = (
            getattr(self.backend, "client", None),
            getattr(self.backend, "base_url", None),
        )
        if client is None or not isinstance(base_url, str) or not base_url:
            raise ComfyImageError("COMFY_BACKEND_INVALID")
        extension = Path(name).suffix.lower()
        if extension == ".jpeg":
            extension = ".jpg"
        target_dir = Path(output_dir)
        temp_path: Path | None = None
        size = 0
        digest = hashlib.sha256()
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            descriptor, temp_name = tempfile.mkstemp(
                prefix=".comfy-image-", suffix=".tmp", dir=target_dir
            )
            temp_path = Path(temp_name)
            with os.fdopen(descriptor, "wb") as stream:
                with client.stream(
                    "GET",
                    base_url + "/view",
                    params={"filename": name, "subfolder": subfolder, "type": "output"},
                ) as response:
                    response.raise_for_status()
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > self.max_bytes:
                            raise ComfyImageError("IMAGE_TOO_LARGE")
                        stream.write(chunk)
                        digest.update(chunk)
                if size == 0:
                    raise ComfyImageError("IMAGE_EMPTY")
                stream.flush()
                os.fsync(stream.fileno())
            sha256 = digest.hexdigest()
            target = target_dir / f"{asset_id}{extension}"
            os.link(temp_path, target)
            return {
                "path": str(target),
                "byte_length": size,
                "sha256": sha256,
                "media_type": {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}[
                    extension
                ],
                "publishable": False,
                "rights_status": "unknown",
                "qa_status": "pending",
            }
        except FileExistsError:
            raise ComfyImageError("IMAGE_ASSET_ALREADY_EXISTS") from None
        except ComfyImageError:
            raise
        except Exception:
            raise ComfyImageError("IMAGE_DOWNLOAD_FAILED") from None
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
