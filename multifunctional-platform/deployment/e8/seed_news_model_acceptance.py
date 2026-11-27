"""Initialize a new isolated news acceptance fixture and register two synthetic feeds."""
import argparse
import json
from pathlib import Path
import time
from uuid import uuid4

import psycopg

from max_postiz_agent.config import Settings
from rehearse_soak_collectors import poll_one
from registry import get_current_profile
from soak_hub_setup import create_tree, initialize_hub


def seed(source, state, settings_root):
    # Source is the checked E0 archive. All generated files belong to a fresh run.
    settings = create_tree(source, settings_root, "news", source / "config/app.example.json",
                           pinned_news_models=True)
    hub_dsn = state / "hub.dsn"
    initialize_hub(settings, hub_dsn, state / "inboxes")
    epoch = int(time.time())
    pair = {role + "_dsn_file": state / (role + ".dsn") for role in ("control", "events")}
    report = poll_one("news", pair, epoch, 2, uuid4().hex[:8], state)
    if report["successful_polls"] != 2 or report["ingestion"]["detected_items"] != 20:
        raise ValueError("NEWS_FIXTURE_INGESTION_INCOMPLETE")
    instance = report["instance"]
    with psycopg.connect(pair["control_dsn_file"].read_text().strip()) as control:
        revision = get_current_profile(control, instance)["revision"]
    permit = {"scope": "synthetic-news-prepare", "instance": instance, "revision": revision,
              "hours": 1, "start": epoch, "source_index": 1, "item_index": 0}
    with (state / "permit.json").open("x") as stream:
        json.dump(permit, stream)
    (state / "journal").mkdir(mode=0o700)
    provider = json.loads((source / "config/opencode.example.json").read_bytes())
    route = provider["providers"]["proxmox"]
    route["settings"] = {"baseURL":"http://llama-router:8083/v1"}
    for alias, limit in (("qwen35-9b", 1536), ("qwen25-coder-7b", 512)):
        route["models"][alias]["body"] = {"max_tokens":limit, "temperature":0,
                                         "chat_template_kwargs":{"enable_thinking":False}}
    # Only the independent news reviewer uses this alias in this fixture.
    # Preserve both verdicts and the model's own unrestricted issue descriptions.
    route["models"]["qwen25-coder-7b"]["body"]["response_format"] = {
        "type": "json_schema",
        "json_schema": {"name": "news_editorial_review", "strict": True, "schema": {
            "type": "object", "properties": {
                "verified": {"type": "boolean"}, "issues": {"type": "array", "items": {"type": "string"}},
            }, "required": ["verified", "issues"], "additionalProperties": False,
        }},
    }
    runtime = settings.root / "data/opencode-runtime"
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (runtime / "opencode.json").open("x") as stream:
        json.dump(provider, stream)
    assert Settings.load(settings.root).hash == settings.hash
    return {"start": epoch, "instance":instance, "profile_revision":revision, "observations":report["ingestion"]["detected_items"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source","state","settings-root"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(seed(args.source, args.state, args.settings_root)))
