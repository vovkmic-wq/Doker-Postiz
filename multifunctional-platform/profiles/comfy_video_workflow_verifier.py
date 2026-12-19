"""Strict 0.15.28 ComfyUI Wan pin and workflow verification."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from max_postiz_agent.config import fingerprint


_SHA = re.compile(r"^[a-f0-9]{64}$")
_NODE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_ARTIFACTS = (
    ("diffusion_models", "UNETLoader", "unet_name"),
    ("text_encoders", "CLIPLoader", "clip_name"),
    ("vae", "VAELoader", "vae_name"),
)
_PIN_FIELDS = {"model_id", "model_sha256", "workflow_sha256", "node_types", "artifacts"}


class ComfyVideoPinError(ValueError):
    """Stable pin error without printing model paths or private workflow data."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ComfyVideoPin:
    model_id: str
    model_sha256: str
    workflow_sha256: str
    node_types: dict[str, str]
    artifacts: list[dict[str, Any]]

    @classmethod
    def from_dict(cls, value: Any) -> "ComfyVideoPin":
        if not isinstance(value, dict) or set(value) != _PIN_FIELDS:
            raise ComfyVideoPinError("COMFY_VIDEO_PIN_INVALID")
        if (not isinstance(value["model_id"], str) or not value["model_id"]
                or len(value["model_id"]) > 128
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", value["model_id"])):
            raise ComfyVideoPinError("COMFY_VIDEO_PIN_INVALID")
        if any(not isinstance(value[key], str) or not _SHA.fullmatch(value[key])
               for key in ("model_sha256", "workflow_sha256")):
            raise ComfyVideoPinError("COMFY_VIDEO_PIN_INVALID")
        node_types = value["node_types"]
        if (not isinstance(node_types, dict) or not node_types
                or len(node_types) > 512
                or any(not isinstance(node_id, str) or not _NODE_ID.fullmatch(node_id)
                       or not isinstance(kind, str) or not kind or len(kind) > 128
                       for node_id, kind in node_types.items())):
            raise ComfyVideoPinError("COMFY_VIDEO_PIN_INVALID")
        artifacts = value["artifacts"]
        if not isinstance(artifacts, list) or len(artifacts) != len(_ARTIFACTS):
            raise ComfyVideoPinError("COMFY_VIDEO_PIN_INVALID")
        normalized: list[dict[str, Any]] = []
        seen_nodes: set[str] = set()
        seen_paths: set[str] = set()
        for item, (catalog, expected_class, expected_input) in zip(
            artifacts, _ARTIFACTS, strict=True
        ):
            if not isinstance(item, dict) or set(item) != {
                "node_id", "input", "value", "path", "size_bytes", "sha256"
            }:
                raise ComfyVideoPinError("COMFY_VIDEO_PIN_INVALID")
            node_id, input_name = item["node_id"], item["input"]
            path_value, value_name = item["path"], item["value"]
            if (not isinstance(node_id, str) or not _NODE_ID.fullmatch(node_id)
                    or node_id in seen_nodes or node_types.get(node_id) != expected_class
                    or input_name != expected_input
                    or not isinstance(value_name, str)
                    or not isinstance(path_value, str)):
                raise ComfyVideoPinError("COMFY_VIDEO_PIN_INVALID")
            value_path = _safe_relative(value_name)
            artifact_path = _safe_relative(path_value)
            if (artifact_path.parts[:2] != ("models", catalog)
                    or artifact_path.parts[2:] != value_path.parts
                    or path_value in seen_paths
                    or type(item["size_bytes"]) is not int or item["size_bytes"] < 1
                    or not isinstance(item["sha256"], str) or not _SHA.fullmatch(item["sha256"])):
                raise ComfyVideoPinError("COMFY_VIDEO_PIN_INVALID")
            seen_nodes.add(node_id)
            seen_paths.add(path_value)
            normalized.append(dict(item))
        try:
            expected_model_sha = fingerprint(
                {"model_id": value["model_id"], "artifacts": normalized}
            )
        except Exception:
            raise ComfyVideoPinError("COMFY_VIDEO_PIN_INVALID") from None
        if expected_model_sha != value["model_sha256"]:
            raise ComfyVideoPinError("COMFY_VIDEO_MODEL_FINGERPRINT_MISMATCH")
        return cls(
            model_id=value["model_id"], model_sha256=value["model_sha256"],
            workflow_sha256=value["workflow_sha256"], node_types=dict(node_types),
            artifacts=normalized,
        )


def _safe_relative(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    raw_parts = value.split("/")
    if (not value or len(value) > 512 or path.is_absolute()
            or any(part in {"", ".", ".."} for part in raw_parts)
            or ":" in value or "\\" in value or "\x00" in value
            or any(ord(char) < 32 for char in value)):
        raise ComfyVideoPinError("COMFY_VIDEO_PIN_INVALID")
    return path


def load_pin(path: Path) -> ComfyVideoPin:
    """Read a strict UTF-8 pin, rejecting duplicate keys and linked files."""
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(descriptor, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > 512 * 1024:
                raise ValueError
            raw = stream.read(512 * 1024 + 1)
        if len(raw) > 512 * 1024:
            raise ValueError

        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError
                result[key] = value
            return result

        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        return ComfyVideoPin.from_dict(value)
    except (OSError, UnicodeError, ValueError):
        raise ComfyVideoPinError("COMFY_VIDEO_PIN_INVALID") from None


class ComfyVideoWorkflowVerifier:
    """Bind the approved Wan graph and three exact model artifacts before submit."""

    def __init__(self, model_root: Path, pin: ComfyVideoPin):
        if not isinstance(pin, ComfyVideoPin):
            raise ComfyVideoPinError("COMFY_VIDEO_PIN_INVALID")
        try:
            root = Path(model_root).resolve(strict=True)
        except OSError:
            raise ComfyVideoPinError("COMFY_VIDEO_MODEL_ROOT_INVALID") from None
        if not root.is_dir():
            raise ComfyVideoPinError("COMFY_VIDEO_MODEL_ROOT_INVALID")
        self.model_root = root
        self.pin = pin

    def verify_video_workflow(self, workflow: dict[str, Any]) -> bool:
        if not isinstance(workflow, dict) or not workflow or set(workflow) != set(self.pin.node_types):
            return False
        try:
            if fingerprint(workflow) != self.pin.workflow_sha256:
                return False
        except Exception:
            return False
        for node_id, expected_class in self.pin.node_types.items():
            node = workflow.get(node_id)
            if (not isinstance(node, dict) or node.get("class_type") != expected_class
                    or not isinstance(node.get("inputs"), dict)):
                return False
        for artifact in self.pin.artifacts:
            node = workflow.get(artifact["node_id"])
            if (not isinstance(node, dict)
                    or node.get("inputs", {}).get(artifact["input"]) != artifact["value"]):
                return False
        sinks = [(node_id, node) for node_id, node in workflow.items()
                 if node.get("class_type") == "SaveVideo"]
        if len(sinks) != 1 or any(
            node.get("class_type") == "SaveImage" for node in workflow.values()
        ):
            return False
        sink_id, sink = sinks[0]
        inputs = sink.get("inputs", {})
        links = [value for value in inputs.values() if isinstance(value, list)]
        return any(
            len(link) == 2 and isinstance(link[0], str) and link[0] in workflow
            and type(link[1]) is int and link[0] != sink_id
            for link in links
        )

    def verify_model_metadata(self, model_id: str, model_sha256: str,
                              workflow: dict[str, Any]) -> bool:
        """Check immutable model identity without rereading multi-gigabyte weights."""
        return (model_id == self.pin.model_id and model_sha256 == self.pin.model_sha256
                and self.verify_video_workflow(workflow))

    def __call__(self, model_id: str, model_sha256: str, workflow: dict[str, Any]) -> bool:
        if not self.verify_model_metadata(model_id, model_sha256, workflow):
            return False
        return all(self._artifact_matches(artifact) for artifact in self.pin.artifacts)

    def _artifact_matches(self, artifact: dict[str, Any]) -> bool:
        relative = _safe_relative(artifact["path"])
        candidate = self.model_root.joinpath(*relative.parts)
        current = self.model_root
        try:
            for part in relative.parts:
                current = current / part
                if current.is_symlink():
                    return False
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(self.model_root)
            descriptor = os.open(resolved, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(descriptor, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size != artifact["size_bytes"]:
                    return False
                digest = hashlib.sha256()
                size = 0
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    size += len(chunk)
                    if size > artifact["size_bytes"]:
                        return False
                    digest.update(chunk)
                return size == artifact["size_bytes"] and digest.hexdigest() == artifact["sha256"]
        except (OSError, ValueError):
            return False
