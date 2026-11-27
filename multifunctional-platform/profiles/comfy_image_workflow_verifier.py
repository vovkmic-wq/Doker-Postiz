"""Проверка закреплённого Comfy image graph и model artifact по SHA-256."""

from __future__ import annotations

import hashlib
import json
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from max_postiz_agent.config import fingerprint


_HEX_SHA256 = frozenset("0123456789abcdef")
_VIDEO_SINKS = {"SaveVideo", "CreateVideo", "VHS_VideoCombine", "VideoCombine"}
_CHECKPOINT_LOADERS = {"CheckpointLoaderSimple", "CheckpointLoader"}
_PIN_FIELDS = {
    "workflow_sha256",
    "node_types",
    "model_id",
    "model_sha256",
    "model_path",
    "model_node_id",
    "model_input",
    "model_value",
}


class ComfyImagePinError(ValueError):
    """Стабильная ошибка pin verifier без локального пути и prompt."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ComfyImagePin:
    """Неизменяемая привязка одного workflow и его checkpoint файла."""

    workflow_sha256: str
    node_types: dict[str, str]
    model_id: str
    model_sha256: str
    model_path: str
    model_node_id: str
    model_input: str
    model_value: str

    @classmethod
    def from_dict(cls, value: Any) -> ComfyImagePin:
        if not isinstance(value, dict) or set(value) != _PIN_FIELDS:
            raise ComfyImagePinError("COMFY_IMAGE_PIN_INVALID")
        for key in ("workflow_sha256", "model_sha256"):
            digest = value[key]
            if (
                not isinstance(digest, str)
                or len(digest) != 64
                or any(char not in _HEX_SHA256 for char in digest)
            ):
                raise ComfyImagePinError("COMFY_IMAGE_PIN_INVALID")
        for key in ("model_id", "model_node_id", "model_input", "model_value"):
            if not isinstance(value[key], str) or not value[key] or len(value[key]) > 256:
                raise ComfyImagePinError("COMFY_IMAGE_PIN_INVALID")
        if not isinstance(value["node_types"], dict) or not value["node_types"]:
            raise ComfyImagePinError("COMFY_IMAGE_PIN_INVALID")
        if any(
            not isinstance(node_id, str)
            or not node_id
            or not isinstance(class_type, str)
            or not class_type
            for node_id, class_type in value["node_types"].items()
        ):
            raise ComfyImagePinError("COMFY_IMAGE_PIN_INVALID")
        if not isinstance(value["model_path"], str):
            raise ComfyImagePinError("COMFY_IMAGE_PIN_INVALID")
        rel = PurePosixPath(value["model_path"])
        if (
            not value["model_path"]
            or rel.is_absolute()
            or any(part in {"", ".", ".."} for part in rel.parts)
            or ":" in value["model_path"]
            or "\\" in value["model_path"]
        ):
            raise ComfyImagePinError("COMFY_IMAGE_PIN_INVALID")
        model_parts = rel.parts
        value_path = PurePosixPath(value["model_value"])
        if (
            len(model_parts) < 3
            or model_parts[:2] != ("models", "checkpoints")
            or value_path.is_absolute()
            or any(part in {"", ".", ".."} for part in value_path.parts)
            or ":" in value["model_value"]
            or "\\" in value["model_value"]
            or value_path.parts != model_parts[2:]
            or value["model_node_id"] not in value["node_types"]
            or value["node_types"][value["model_node_id"]] not in _CHECKPOINT_LOADERS
            or value["model_input"] != "ckpt_name"
        ):
            raise ComfyImagePinError("COMFY_IMAGE_PIN_INVALID")
        return cls(**value)


class ComfyImageWorkflowVerifier:
    """Проверить точный workflow graph и bytes модели перед submit."""

    def __init__(self, model_root: Path, pin: ComfyImagePin):
        if not isinstance(pin, ComfyImagePin):
            raise ComfyImagePinError("COMFY_IMAGE_PIN_INVALID")
        try:
            root = Path(model_root).resolve(strict=True)
        except OSError:
            raise ComfyImagePinError("COMFY_MODEL_ROOT_INVALID") from None
        if not root.is_dir():
            raise ComfyImagePinError("COMFY_MODEL_ROOT_INVALID")
        self.model_root = root
        self.pin = pin

    def verify_image_workflow(self, workflow: dict[str, Any]) -> bool:
        """Require the pinned graph fingerprint, nodes and one connected image sink."""
        if not isinstance(workflow, dict) or not workflow:
            return False
        if set(workflow) != set(self.pin.node_types):
            return False
        for node_id, expected_class in self.pin.node_types.items():
            node = workflow.get(node_id)
            if not isinstance(node, dict) or node.get("class_type") != expected_class:
                return False
            if not isinstance(node.get("inputs"), dict):
                return False
        if fingerprint(workflow) != self.pin.workflow_sha256:
            return False
        image_savers = [
            (node_id, node)
            for node_id, node in workflow.items()
            if node.get("class_type") == "SaveImage"
        ]
        if len(image_savers) != 1 or any(
            node.get("class_type") in _VIDEO_SINKS for node in workflow.values()
        ):
            return False
        saver_id, saver = image_savers[0]
        link = saver["inputs"].get("images")
        if (
            not isinstance(link, list)
            or len(link) != 2
            or not isinstance(link[0], str)
            or link[0] not in workflow
            or type(link[1]) is not int
        ):
            return False
        if saver_id != next(
            (node_id for node_id, kind in self.pin.node_types.items() if kind == "SaveImage"),
            None,
        ):
            return False
        model_node = workflow.get(self.pin.model_node_id)
        return (
            isinstance(model_node, dict)
            and model_node.get("inputs", {}).get(self.pin.model_input) == self.pin.model_value
        )

    def __call__(self, model_id: str, model_sha256: str, workflow: dict[str, Any]) -> bool:
        """Verify the exact selected model file and its relationship to the pinned graph."""
        if (
            model_id != self.pin.model_id
            or model_sha256 != self.pin.model_sha256
            or not self.verify_image_workflow(workflow)
        ):
            return False
        model_file = self._model_file()
        if model_file is None:
            return False
        try:
            digest = hashlib.sha256()
            with model_file.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
        except OSError:
            return False
        return digest.hexdigest() == self.pin.model_sha256

    def _model_file(self) -> Path | None:
        candidate = self.model_root.joinpath(*PurePosixPath(self.pin.model_path).parts)
        current = self.model_root
        try:
            for part in PurePosixPath(self.pin.model_path).parts:
                current = current / part
                if current.is_symlink():
                    return None
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(self.model_root)
            if not stat.S_ISREG(resolved.stat().st_mode):
                return None
            return resolved
        except (OSError, ValueError):
            return None


def load_pin(path: Path) -> ComfyImagePin:
    """Load a strict UTF-8 JSON image pin without accepting duplicate keys."""
    try:
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError
                result[key] = value
            return result

        data = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)
    except (OSError, UnicodeError, ValueError):
        raise ComfyImagePinError("COMFY_IMAGE_PIN_INVALID") from None
    return ComfyImagePin.from_dict(data)
