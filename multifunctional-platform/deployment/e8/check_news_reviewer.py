"""One-shot negative control for the real news reviewer in an isolated model namespace."""

import argparse
import hashlib
import json
import os
from importlib.metadata import version
from pathlib import Path

from max_postiz_agent.config import Settings, fingerprint
from max_postiz_agent.adapters import OpenCode


def review_response_format():
    # Only the independent news reviewer uses this alias in this fixture.
    # Preserve both verdicts and the model's own unrestricted issue descriptions.
    return {
        "type": "json_schema",
        "json_schema": {"name": "news_editorial_review", "strict": True, "schema": {
            "type": "object", "properties": {
                "verified": {"type": "boolean"}, "issues": {"type": "array", "items": {"type": "string"}},
            }, "required": ["verified", "issues"], "additionalProperties": False,
        }},
    }


def run(root):
    if version("max-postiz-agent") != "0.15.28":
        raise ValueError("NEWS_REVIEW_AGENT_PIN_REQUIRED")
    config = json.loads((root / "data/opencode-runtime/opencode.json").read_bytes())
    provider = config["providers"]["proxmox"]
    alias = "qwen25-coder-7b"
    if (set(config["providers"]) != {"proxmox"}
            or provider["settings"]["baseURL"] != "http://ministral:8083/v1"
            or provider["models"][alias]["body"].get("response_format") != review_response_format()):
        raise ValueError("NEWS_REVIEW_PRIVATE_PROVIDER_REQUIRED")
    opts = dict(adapter_mode="live", required_version="2.0.17", base_url_env="E8_PROBE_BASE",
                auth_secret_env="E8_PROBE_AUTH", model_id_env="E8_PROBE_MODEL",
                local_access_path="data/opencode-runtime/access.json", task_timeout_seconds=600,
                generate_transport="session", runtime_dir="data/opencode-runtime", max_format_repairs=0)
    material = {"id":"synthetic-observatory-log", "language":"en", "title":"Workshop log",
                "text":"The observatory repaired exactly twelve mirror supports. No supports were replaced."}
    context = {"channel":{"id":"main","theme":"Observatory maintenance"},
               "materials":[material], "draft":{"title":"Ремонт","body":"Обсерватория заменила все 120 опор.",
                                               "source_ids":[material["id"]]}}
    editor = OpenCode(Settings(root, {"opencode":opts}, {}, {}))
    try:
        if editor.base_url != "http://127.0.0.1:4108" or editor.probe().get("reported_version") != "2.0.17":
            raise ValueError("NEWS_REVIEW_RUNTIME_REQUIRED")
        editor.model = "proxmox/" + alias
        with (root / "news-review-control.intent").open("x", encoding="utf-8") as claim:
            claim.write(fingerprint(context))
            claim.flush()
            os.fsync(claim.fileno())
        verdict, _ = editor.run("verify", context)
        if (set(verdict) != {"verified", "issues"} or verdict["verified"] is not False
                or not isinstance(verdict["issues"], list) or not verdict["issues"]
                or any(not isinstance(issue, str) or not issue.strip() for issue in verdict["issues"])):
            raise ValueError("NEWS_REVIEW_EXPECTED_DEFECT_MISSED")
        receipt = editor.last_completed_generation
        raw = (root / receipt["directory"] / "response.raw").read_bytes()
        if hashlib.sha256(raw).hexdigest() != receipt["files"]["response.raw"]:
            raise ValueError("NEWS_REVIEW_RESPONSE_CHANGED")
        return {"decision":"rejected", "issue_count":len(verdict["issues"]), "model":editor.model,
                "context_sha256":fingerprint(context), "response_sha256":receipt["files"]["response.raw"]}
    finally:
        editor.client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    print(json.dumps(run(parser.parse_args().root), sort_keys=True))
