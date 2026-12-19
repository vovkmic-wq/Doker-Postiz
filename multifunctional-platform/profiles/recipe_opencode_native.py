"""Materialize only the isolated S15 provider configuration before starting pinned OpenCode 2.0.17."""

import hashlib
import json
import os
from pathlib import Path


ALIAS = "qwen25-coder-7b"


def configure(runtime, policy, native, token):
    digest = hashlib.sha256(
        json.dumps(native, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()
    review = policy["review"]
    if (
        policy["scope"] != "synthetic-recipes-prepare"
        or native["model"] != ALIAS
        or review["pin"]["native_profile"]["sha256"] != digest
        or not token
        or any(c.isspace() for c in token)
        or set(native["parameters"]) - {"temperature", "seed", "top_k", "top_p"}
    ):
        raise ValueError("RECIPE_OPENCODE_PROVIDER_POLICY_MISMATCH")
    model = {
        "name": "Ministral 3 8B (compatible slot)",
        "capabilities": {"tools": False, "input": ["text"], "output": ["text"]},
        "limit": {"context": 16384, "output": 4096},
        "cost": {"input": 0, "output": 0},
        "body": {
            **native["parameters"],
            "stream": native.get("wire") == "opencode-2.0.17-openai-sse-v1",
            "max_tokens": review["budget"]["max_output_tokens"],
        },
    }
    config = {
        "model": "proxmox/" + ALIAS,
        "providers": {
            "proxmox": {
                "name": "Isolated recipe review",
                "package": "@opencode-ai/ai/providers/openai-compatible",
                "settings": {"baseURL": "http://review-runtime:8000/v1", "apiKey": token},
                "models": {ALIAS: model},
            }
        },
        "permissions": [{"action": "*", "resource": "*", "effect": "deny"}],
    }
    directory = runtime / "data/opencode-runtime"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "opencode.json"
    content = json.dumps(config, sort_keys=True, separators=(",", ":")).encode()
    if path.exists():
        if path.is_symlink() or path.read_bytes() != content:
            raise ValueError("RECIPE_OPENCODE_EXISTING_CONFIG_CONFLICT")
        return
    # Publish a fully written configuration without replacing an existing one.
    import tempfile

    with tempfile.NamedTemporaryFile(delete=False, dir=directory) as tmp:
        tmp.write(content)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.link(tmp.name, path)
    finally:
        os.unlink(tmp.name)


if __name__ == "__main__":
    root = Path("/runtime")
    secrets = Path("/run/secrets")
    configure(
        root,
        json.loads((secrets / "model_policy").read_bytes()),
        json.loads((secrets / "provider_profile").read_bytes()),
        (secrets / "provider_token").read_text("utf8").strip(),
    )
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        os.environ.pop(name, None)
    python = "/opt/venv/bin/python"
    os.execv(
        python,
        [
            python,
            "/opt/opencode/serve_opencode.py",
            "--root",
            str(root),
            "--binary",
            "/usr/local/bin/opencode",
            "--port",
            "4108",
        ],
    )
