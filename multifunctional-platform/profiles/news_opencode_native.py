"""Build the isolated, tools-disabled OpenCode config for synthetic NEWS work."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import tempfile


WRITER_ALIAS = "qwen35-9b"
REVIEWER_ALIAS = "qwen25-coder-7b"
MODEL_GATEWAY_URL = "http://model-gateway:8083/v1"
_ALLOWED_PARAMETERS = {"temperature", "seed", "top_k", "top_p"}


def _require_exact_base() -> None:
    import max_postiz_agent

    if (max_postiz_agent.__version__ != "0.15.28"
            or importlib.metadata.version("max-postiz-agent") != "0.15.28"):
        raise ValueError("NEWS_OPENCODE_BASE_VERSION_MISMATCH")


def _canonical_digest(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _validate_parameters(value: object) -> dict:
    if not isinstance(value, dict) or set(value) - _ALLOWED_PARAMETERS:
        raise ValueError("NEWS_OPENCODE_PARAMETERS_INVALID")
    for name, item in value.items():
        if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item):
            raise ValueError("NEWS_OPENCODE_PARAMETERS_INVALID")
        if name == "temperature" and not 0 <= item <= 2:
            raise ValueError("NEWS_OPENCODE_PARAMETERS_INVALID")
        if name == "top_p" and not 0 < item <= 1:
            raise ValueError("NEWS_OPENCODE_PARAMETERS_INVALID")
        if name == "top_k" and (type(item) is not int or not 1 <= item <= 4096):
            raise ValueError("NEWS_OPENCODE_PARAMETERS_INVALID")
        if name == "seed" and (type(item) is not int or not 0 <= item <= 2**31 - 1):
            raise ValueError("NEWS_OPENCODE_PARAMETERS_INVALID")
    return dict(value)


def _atomic_create(path: Path, content: bytes) -> None:
    root = path.parents[2]
    if root.is_symlink():
        raise ValueError("NEWS_OPENCODE_CONFIG_PATH_INVALID")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root = root.resolve(strict=True)
    directory = root
    for component in ("data", "opencode-runtime"):
        directory = directory / component
        if directory.is_symlink():
            raise ValueError("NEWS_OPENCODE_CONFIG_PATH_INVALID")
        directory.mkdir(mode=0o700, exist_ok=True)
        if not directory.resolve(strict=True).is_relative_to(root):
            raise ValueError("NEWS_OPENCODE_CONFIG_PATH_INVALID")
    path = directory / path.name
    if path.is_symlink():
        raise ValueError("NEWS_OPENCODE_CONFIG_PATH_INVALID")
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise ValueError("NEWS_OPENCODE_EXISTING_CONFIG_CONFLICT")
        return
    with tempfile.NamedTemporaryFile(delete=False, dir=path.parent) as stream:
        temporary = Path(stream.name)
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        # Hard-link publication is atomic and cannot replace an existing config.
        os.link(temporary, path)
    except FileExistsError:
        if not path.is_file() or path.is_symlink() or path.read_bytes() != content:
            raise ValueError("NEWS_OPENCODE_EXISTING_CONFIG_CONFLICT") from None
    finally:
        temporary.unlink(missing_ok=True)


def configure(runtime: Path, policy: dict, native: dict, token: str) -> Path:
    """Materialize only the pinned NEWS model pair into a private runtime volume."""
    _require_exact_base()
    if not isinstance(policy, dict) or not isinstance(native, dict):
        raise ValueError("NEWS_OPENCODE_POLICY_INVALID")
    if (set(policy) != {"scope", "native_profile_sha256", "writer_model", "reviewer_model",
                       "max_output_tokens"}
            or policy.get("scope") != "synthetic-news-prepare"
            or policy.get("native_profile_sha256") != _canonical_digest(native)
            or policy.get("writer_model") != f"proxmox/{WRITER_ALIAS}"
            or policy.get("reviewer_model") != f"proxmox/{REVIEWER_ALIAS}"
            or policy.get("max_output_tokens") != 4096
            or native.get("base_url") != MODEL_GATEWAY_URL
            or set(native) != {"base_url", "models"}
            or not isinstance(native.get("models"), dict)
            or set(native["models"]) != {WRITER_ALIAS, REVIEWER_ALIAS}
            or not isinstance(token, str) or len(token) < 16 or any(char.isspace() for char in token)):
        raise ValueError("NEWS_OPENCODE_PROVIDER_POLICY_MISMATCH")

    models = {}
    for alias, display in ((WRITER_ALIAS, "Qwen 3.5 9B"),
                           (REVIEWER_ALIAS, "Qwen 2.5 Coder 7B reviewer")):
        profile = native["models"][alias]
        if not isinstance(profile, dict) or set(profile) != {"parameters"}:
            raise ValueError("NEWS_OPENCODE_MODEL_PROFILE_INVALID")
        parameters = _validate_parameters(profile["parameters"])
        models[alias] = {
            "name": display,
            "capabilities": {"tools": False, "input": ["text"], "output": ["text"]},
            "limit": {"context": 16384, "output": 4096},
            "cost": {"input": 0, "output": 0},
            "body": {**parameters, "stream": True, "max_tokens": 4096},
        }
    config = {
        "$schema": "https://opencode.ai/config.json",
        "model": f"proxmox/{WRITER_ALIAS}",
        "providers": {"proxmox": {
            "name": "Isolated synthetic NEWS models",
            "package": "@opencode-ai/ai/providers/openai-compatible",
            "settings": {"baseURL": MODEL_GATEWAY_URL, "apiKey": token},
            "models": models,
        }},
        "permissions": [{"action": "*", "resource": "*", "effect": "deny"}],
    }
    path = Path(runtime) / "data/opencode-runtime/opencode.json"
    _atomic_create(path, json.dumps(config, sort_keys=True, separators=(",", ":"),
                                 ensure_ascii=False, allow_nan=False).encode())
    return path
