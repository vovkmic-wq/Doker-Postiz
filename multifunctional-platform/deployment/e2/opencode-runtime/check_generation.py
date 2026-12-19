"""Check one synthetic answer through the 0.15.28 session client on a private Linux namespace."""

import argparse
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import time

import httpx

from max_postiz_agent.adapters import OpenCode
from max_postiz_agent.config import Settings


SAMPLES = {
    "qwen35-9b": ("What color is grass?", "green"),
    "qwen25-coder-7b": ("What color is a ripe lemon?", "yellow"),
}


def generate(alias):
    root = Path("/runtime")
    if version("max-postiz-agent") != "0.15.28":
        raise ValueError("OPENCODE_AGENT_PIN_MISMATCH")
    if any(line.split()[1] == "00000000" for line in Path("/proc/net/route").read_text().splitlines()[1:]):
        raise ValueError("OPENCODE_PRIVATE_NAMESPACE_REQUIRED")
    config = json.loads((root / "data/opencode-runtime/opencode.json").read_bytes())
    provider = config["providers"]["proxmox"]
    if (set(config["providers"]) != {"proxmox"} or alias not in provider["models"]
            or provider["settings"]["baseURL"] != "http://127.0.0.1:8083/v1"):
        raise ValueError("OPENCODE_PRIVATE_PROVIDER_REQUIRED")
    with httpx.Client(trust_env=False, timeout=5) as http:
        models = http.get("http://127.0.0.1:8083/v1/models")
        models.raise_for_status()
        if [m["id"] for m in models.json()["data"]] != [alias]:
            raise ValueError("OPENCODE_ALIAS_MISMATCH")
    opts = dict(adapter_mode="live", required_version="2.0.17", base_url_env="E8_PROBE_BASE",
                auth_secret_env="E8_PROBE_AUTH", model_id_env="E8_PROBE_MODEL",
                local_access_path="data/opencode-runtime/access.json", task_timeout_seconds=600,
                generate_transport="session", runtime_dir="data/opencode-runtime")
    backend = OpenCode(Settings(root, {"opencode": opts}, {}, {}))
    try:
        if backend.base_url != "http://127.0.0.1:4108" or backend.probe().get("reported_version") != "2.0.17":
            raise ValueError("OPENCODE_RUNTIME_REQUIRED")
        backend.model = "proxmox/" + alias
        question, expected = SAMPLES[alias]
        prompt = "Answer in English in a single word. " + question
        intent = root / ("generation-" + alias + ".intent")
        with intent.open("x", encoding="utf-8") as marker:
            marker.write(hashlib.sha256(prompt.encode()).hexdigest())
            marker.flush()
            os.fsync(marker.fileno())
        directory = os.open(root, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        start = time.monotonic()
        answer, _ = backend.generate_text(prompt)
        evidence = backend.last_completed_generation
        if (answer.strip().lower().rstrip(".!") != expected or
                evidence["text_sha256"] != hashlib.sha256(answer.encode()).hexdigest()):
            raise ValueError("OPENCODE_SYNTHETIC_ANSWER_INVALID")
        return {"agent": "0.15.28", "opencode": "2.0.17", "model": backend.model,
                "answer": expected, "seconds": round(time.monotonic() - start, 3), "journal": evidence}
    finally:
        backend.client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("alias", choices=SAMPLES)
    print(json.dumps(generate(parser.parse_args().alias), sort_keys=True))
