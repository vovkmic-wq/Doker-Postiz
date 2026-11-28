"""Initialize an isolated native editor with synthetic sources and a profile-scoped permit."""
import argparse
import json
import os
from pathlib import Path
import time
from uuid import uuid4

import psycopg

from max_postiz_agent.config import Settings
from rehearse_soak_collectors import poll_one
from registry import get_current_profile
from check_news_reviewer import review_response_format
from soak_feed import HOURS
from soak_hub_setup import create_tree, initialize_hub


def seed(source, state, settings_root, profile="news", hours=1, news_russian=False):
    if profile not in {"news", "finance"}:
        raise ValueError("SOAK_MODEL_FIXTURE_PROFILE_INVALID")
    if not 1 <= hours <= HOURS or (profile != "finance" and hours != 1):
        raise ValueError("SOAK_MODEL_FIXTURE_HOURS_INVALID")
    # Source is the checked E0 archive. All generated files belong to a fresh run.
    settings = create_tree(source, settings_root, profile, source / "config/app.example.json",
                           pinned_news_models=profile == "news" and not news_russian,
                           pinned_news_russian=news_russian,
                           pinned_finance_models=profile == "finance")
    hub_dsn = state / "hub.dsn"
    initialize_hub(settings, hub_dsn, state / "inboxes")
    epoch = int(time.time())
    pair = {role + "_dsn_file": state / (role + ".dsn") for role in ("control", "events")}
    report = poll_one(profile, pair, epoch, 2, uuid4().hex[:8], state, news_russian=news_russian)
    if report["successful_polls"] != 2 or report["ingestion"]["detected_items"] != 20:
        raise ValueError("NEWS_FIXTURE_INGESTION_INCOMPLETE")
    instance = report["instance"]
    with psycopg.connect(pair["control_dsn_file"].read_text().strip()) as control:
        revision = get_current_profile(control, instance)["revision"]
    permit = {"scope": f"synthetic-{profile}-prepare", "instance": instance, "revision": revision,
              "hours": hours, "start": epoch}
    if profile == "news":
        permit.update(source_index=1, item_index=0)
    else:
        from seed_historical_bulletin import planned_batch, stage_batch
        os.environ["EDITORIAL_INSTANCE_ID"] = instance
        permit["batch_sha256"] = {str(hour): planned_batch(instance, epoch, hour)[1]["batch_sha256"]
                                  for hour in range(hours)}
        if stage_batch(state, instance, epoch) != permit["batch_sha256"]["0"]:
            raise ValueError("SOAK_FINANCE_AUTHORIZATION_MISMATCH")
    with (state / "permit.json").open("x") as stream:
        json.dump(permit, stream)
    (state / "journal").mkdir(mode=0o700)
    provider = json.loads((source / "config/opencode.example.json").read_bytes())
    route = provider["providers"]["proxmox"]
    route["settings"] = {"baseURL":"http://llama-router:8083/v1"}
    for alias, limit in (("qwen35-9b", 1536), ("qwen25-coder-7b", 512)):
        route["models"][alias]["body"] = {"max_tokens":limit, "temperature":0,
                                         "chat_template_kwargs":{"enable_thinking":False}}
    route["models"]["qwen25-coder-7b"]["body"]["response_format"] = review_response_format()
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
    parser.add_argument("--profile", choices=["news", "finance"], default="news")
    parser.add_argument("--news-russian", action="store_true",
                        help="Seed Russian-only NEWS without a translation service")
    parser.add_argument("--hours", type=int, choices=range(1, HOURS + 1), default=1)
    args = parser.parse_args()
    print(json.dumps(seed(args.source, args.state, args.settings_root, args.profile, args.hours,
                          news_russian=args.news_russian)))
