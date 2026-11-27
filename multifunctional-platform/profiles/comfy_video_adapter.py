"""No-retry MP4 adapter for the pinned 0.15.28 ComfyUI API client."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
from pathlib import Path
from typing import Any

from comfy_image_adapter import is_safe_output_subfolder


_REMOTE_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_VIDEO_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_. -]{0,180}\.mp4$", re.IGNORECASE)


class ComfyVideoError(ValueError):
    """Stable video adapter failure; never includes prompt, URL or response body."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class ComfyVideoAdapter:
    """Use the shipped ComfyUI object for one submit, readback and bounded download."""

    def __init__(self, backend: Any, *, max_bytes: int = 100 * 1024 * 1024):
        if (not callable(getattr(backend, "submit", None))
                or not callable(getattr(backend, "configuration", None))
                or getattr(backend, "client", None) is None
                or not isinstance(getattr(backend, "base_url", None), str)
                or type(max_bytes) is not int or not 1 <= max_bytes <= 1_073_741_824):
            raise ComfyVideoError("COMFY_VIDEO_BACKEND_INVALID")
        self.backend = backend
        self.max_bytes = max_bytes

    def submit(self, scene: dict[str, Any], request_id: str, seed: int) -> dict[str, Any]:
        if (not isinstance(scene, dict) or not isinstance(scene.get("prompt"), str)
                or not scene["prompt"] or not isinstance(request_id, str)
                or not _ASSET_ID.fullmatch(request_id) or type(seed) is not int
                or not 0 <= seed <= 2**63 - 1):
            raise ComfyVideoError("COMFY_VIDEO_REQUEST_INVALID")
        duration = scene.get("duration_seconds")
        if type(duration) not in {int, float} or isinstance(duration, bool) or not 0 < duration <= 600:
            raise ComfyVideoError("COMFY_VIDEO_DURATION_INVALID")
        try:
            remote_id = self.backend.submit(scene, request_id, seed)
        except Exception as exc:
            # Only the pinned backend's explicit 400 rejection is known not to have queued a job.
            if getattr(exc, "code", None) == "VIDEO_WORKFLOW_REJECTED":
                raise ComfyVideoError("COMFY_VIDEO_SUBMIT_REJECTED") from None
            raise ComfyVideoError("COMFY_VIDEO_SUBMIT_UNKNOWN") from None
        if not isinstance(remote_id, str) or not _REMOTE_ID.fullmatch(remote_id):
            raise ComfyVideoError("COMFY_VIDEO_SUBMIT_UNKNOWN")
        return {"request_id": request_id, "remote_job_id": remote_id,
                "state": "submitted", "workflow_sha256": self.backend.options.get("workflow_sha256"),
                "backend_binding_sha256": self.backend.binding_hash,
                "prompt_sha256": hashlib.sha256(scene["prompt"].encode("utf-8")).hexdigest(),
                "seed": seed, "publishable": False}

    def reconcile_with_evidence(self, request_id: str) -> dict[str, Any]:
        if not isinstance(request_id, str) or not _ASSET_ID.fullmatch(request_id):
            raise ComfyVideoError("COMFY_VIDEO_REQUEST_ID_INVALID")
        base = self.backend.base_url
        try:
            self.backend.configuration()
            history_raw, history = self._get_json_bounded(base + "/history")
            queue_raw, queue = self._get_json_bounded(base + "/queue")
            if not isinstance(history, dict) or not isinstance(queue, dict):
                raise ValueError
            prompts = []
            for entry in history.values():
                if not isinstance(entry, dict):
                    raise ValueError
                prompts.append(entry.get("prompt", []))
            for key in ("queue_running", "queue_pending"):
                values = queue.get(key, [])
                if not isinstance(values, list):
                    raise ValueError
                prompts.extend(values)
            matches = {
                prompt[1]
                for prompt in prompts
                if isinstance(prompt, list) and len(prompt) > 3
                and isinstance(prompt[1], str) and _REMOTE_ID.fullmatch(prompt[1])
                and isinstance(prompt[3], dict)
                and prompt[3].get("max_request_id") == request_id
            }
        except Exception:
            raise ComfyVideoError("COMFY_VIDEO_RECONCILE_UNAVAILABLE") from None
        framed = (len(history_raw).to_bytes(8, "big") + history_raw
                  + len(queue_raw).to_bytes(8, "big") + queue_raw)
        evidence_sha = hashlib.sha256(framed).hexdigest()
        decision = "absent" if not matches else "found" if len(matches) == 1 else "ambiguous"
        evidence = {"provider": "comfy-history-and-queue", "request_id": request_id,
                    "matches": len(matches), "evidence_sha256": evidence_sha}
        remote_id = next(iter(matches)) if len(matches) == 1 else None
        if remote_id is not None:
            evidence["remote_job_id"] = remote_id
        return {"decision": decision, "request_id": request_id,
                "remote_job_id": remote_id, "evidence": evidence, "publishable": False}

    def poll(self, remote_job_id: str) -> dict[str, Any]:
        if not isinstance(remote_job_id, str) or not _REMOTE_ID.fullmatch(remote_job_id):
            raise ComfyVideoError("COMFY_VIDEO_JOB_ID_INVALID")
        try:
            raw, payload = self._get_json_bounded(
                self.backend.base_url + "/history/" + remote_job_id
            )
            if not isinstance(payload, dict):
                raise ValueError
            history = payload.get(remote_job_id)
            evidence_sha = hashlib.sha256(len(raw).to_bytes(8, "big") + raw).hexdigest()
            if history is None:
                return {"state": "running", "evidence_sha256": evidence_sha,
                        "publishable": False}
            if not isinstance(history, dict):
                raise ValueError
            status = history.get("status", {})
            outputs = history.get("outputs", {})
            if not isinstance(status, dict) or not isinstance(outputs, dict):
                raise ValueError
            if status.get("status_str") == "error":
                return {"state": "failed", "evidence_sha256": evidence_sha,
                        "publishable": False}
            sink_ids = [
                node_id for node_id, node in self.backend.configuration().items()
                if node.get("class_type") == "SaveVideo"
            ]
            if len(sink_ids) != 1:
                raise ValueError
            videos = []
            for node_id, output in outputs.items():
                if not isinstance(output, dict):
                    raise ValueError
                explicit = output.get("videos", [])
                previews = output.get("images", [])
                gifs = output.get("gifs", [])
                if not all(isinstance(items, list) for items in (explicit, previews, gifs)) or gifs:
                    raise ValueError
                if (explicit or previews) and node_id != sink_ids[0]:
                    raise ValueError
                if previews:
                    # ComfyUI 0.46.0 serializes PreviewVideo as animated "images".
                    animated = output.get("animated")
                    if (not isinstance(animated, list) or len(animated) != 1
                            or animated[0] is not True or explicit):
                        raise ValueError
                videos.extend(explicit or previews)
            if videos:
                if len(videos) != 1 or not isinstance(videos[0], dict):
                    raise ValueError
                asset = videos[0]
                name, subfolder = asset.get("filename"), asset.get("subfolder", "")
                if (not isinstance(name, str) or not _VIDEO_NAME.fullmatch(name)
                        or not is_safe_output_subfolder(subfolder)
                        or asset.get("type") != "output"):
                    raise ValueError
                return {"state": "completed", "asset": {
                    "filename": name, "subfolder": subfolder, "type": "output"},
                    "evidence_sha256": evidence_sha, "publishable": False}
            if status.get("completed"):
                return {"state": "failed", "evidence_sha256": evidence_sha,
                        "publishable": False}
            return {"state": "running", "evidence_sha256": evidence_sha,
                    "publishable": False}
        except ComfyVideoError:
            raise
        except Exception:
            raise ComfyVideoError("COMFY_VIDEO_HISTORY_INVALID") from None

    def download(self, asset: dict[str, Any], asset_id: str, output_dir: Path) -> dict[str, Any]:
        if (not isinstance(asset, dict) or set(asset) != {"filename", "subfolder", "type"}
                or not isinstance(asset.get("filename"), str)
                or not _VIDEO_NAME.fullmatch(asset["filename"])
                or not is_safe_output_subfolder(asset.get("subfolder"))
                or asset.get("type") != "output" or not isinstance(asset_id, str)
                or not _ASSET_ID.fullmatch(asset_id) or not Path(output_dir).is_absolute()):
            raise ComfyVideoError("COMFY_VIDEO_OUTPUT_REFERENCE_INVALID")
        target_dir = Path(output_dir)
        temp_path: Path | None = None
        size = 0
        digest = hashlib.sha256()
        try:
            for parent in (target_dir, *target_dir.parents):
                if parent.exists() and parent.is_symlink():
                    raise ValueError
            target_dir.mkdir(parents=True, exist_ok=True)
            descriptor, temp_name = tempfile.mkstemp(
                prefix=".comfy-video-", suffix=".partial", dir=target_dir
            )
            temp_path = Path(temp_name)
            with os.fdopen(descriptor, "wb") as stream:
                with self.backend.client.stream(
                    "GET", self.backend.base_url + "/view",
                    params={"filename": asset["filename"], "subfolder": asset["subfolder"],
                            "type": "output"},
                ) as response:
                    response.raise_for_status()
                    declared = response.headers.get("content-length")
                    if declared is not None and int(declared) > self.max_bytes:
                        raise ComfyVideoError("COMFY_VIDEO_TOO_LARGE")
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > self.max_bytes:
                            raise ComfyVideoError("COMFY_VIDEO_TOO_LARGE")
                        stream.write(chunk)
                        digest.update(chunk)
                if not size:
                    raise ComfyVideoError("COMFY_VIDEO_EMPTY")
                stream.flush()
                os.fsync(stream.fileno())
            target = target_dir / f"{asset_id}.mp4"
            try:
                os.link(temp_path, target)
            except FileExistsError:
                descriptor = os.open(target, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
                with os.fdopen(descriptor, "rb") as existing:
                    info = os.fstat(existing.fileno())
                    if not stat.S_ISREG(info.st_mode) or info.st_size != size:
                        raise ComfyVideoError("COMFY_VIDEO_OUTPUT_COLLISION") from None
                    old_digest = hashlib.sha256()
                    old_size = 0
                    for chunk in iter(lambda: existing.read(1024 * 1024), b""):
                        old_size += len(chunk)
                        if old_size > size:
                            raise ComfyVideoError("COMFY_VIDEO_OUTPUT_COLLISION") from None
                        old_digest.update(chunk)
                    if old_size != size or old_digest.hexdigest() != digest.hexdigest():
                        raise ComfyVideoError("COMFY_VIDEO_OUTPUT_COLLISION") from None
            return {"path": str(target), "byte_length": size, "sha256": digest.hexdigest(),
                    "media_type": "video/mp4", "publishable": False,
                    "rights_status": "unknown", "qa_status": "pending"}
        except ComfyVideoError:
            raise
        except Exception:
            raise ComfyVideoError("COMFY_VIDEO_DOWNLOAD_FAILED") from None
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def _get_json_bounded(self, url: str) -> tuple[bytes, Any]:
        maximum = 8 * 1024 * 1024
        content = bytearray()
        with self.backend.client.stream("GET", url) as response:
            response.raise_for_status()
            declared = response.headers.get("content-length")
            if declared is not None and int(declared) > maximum:
                raise ValueError
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > maximum:
                    raise ValueError
        raw = bytes(content)
        return raw, json.loads(raw)
