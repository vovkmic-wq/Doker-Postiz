"""Exercise the process entry point with isolated registry and observation databases."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import psycopg
import pytest

import registry
from test_trend_scoring import global_observations, policy
from trend_store import record_observation


def test_registered_score_command_and_replay(tmp_path):
    root = Path(__file__).resolve().parent
    env = os.environ.copy()
    instance = "trend-" + uuid4().hex[:12]
    env["EDITORIAL_INSTANCE_ID"] = instance
    databases = {}
    for role in ("control", "trend"):
        key = "EDITORIAL_" + role.upper()
        dsn = env.get(key + "_TEST_DSN")
        if not dsn:
            pytest.skip("two disposable PostgreSQL databases are required")
        registry.validate_disposable_test_database(dsn, disposable_marker=env.get("EDITORIAL_CONTROL_TEST_DISPOSABLE"))
        databases[role] = dsn
        secret = tmp_path / role
        secret.write_text(dsn, encoding="utf-8")
        env[key + "_DSN_FILE"] = str(secret)
    assert databases["control"] != databases["trend"]

    def run(*arguments, code=0):
        result = subprocess.run([sys.executable, "-m", "trend_score_runner", *arguments],
                                cwd=root, env=env, capture_output=True, text=True, timeout=30)
        assert result.returncode == code, result.stderr
        return json.loads(result.stderr if code else result.stdout)

    assert run("init")["state"] == "ready"
    config = json.loads((root / "examples/trend-media.json").read_text(encoding="utf-8"))
    config["instance_id"] = instance
    rules = policy()
    config["profile_options"].update({k: rules[k] for k in
                                      ("weights", "ttl_seconds", "min_independent_sources", "min_regions", "region")})
    config["profile_options"].update(trend_score_version="2", trend_window_kind="rolling_hour")
    config["profile_options"]["selection"] = {
        "max_topics": 1, "max_score_age_seconds": 3600, "cooldown_seconds": 3600,
        "min_score": "0.5", "min_confidence": "0.5", "max_per_category": 1,
        "topic_categories": {"topic-ai": "science"},
    }
    with psycopg.connect(databases["control"]) as db:
        registry.initialize(db)
        revision = registry.apply_profile_command(db, config=config, command_id=str(uuid4()),
                                                  actor="fixture-owner", expected_revision=None)["revision"]
    now = datetime.now(timezone.utc)
    end = now - timedelta(seconds=5)
    args = ("score", "--revision", revision, "--topic", "topic-ai", "--language", "en", "--cutoff")
    assert run(*args, (now - timedelta(hours=1)).isoformat(), code=2)["code"] == "TREND_WINDOW_EXPIRED"
    assert run(*args, end.isoformat())["state"] == "insufficient_evidence"
    with psycopg.connect(databases["trend"]) as db:
        for row in global_observations():
            row.update(window_start=(end - timedelta(hours=1)).isoformat(), window_end=end.isoformat(),
                       observed_at=now.isoformat())
            record_observation(db, instance_id=instance, observation=row, now=now, window_seconds=3600,
                               ttl_seconds=300)
    scored = run(*args, end.isoformat())
    assert scored["state"] == "scored" and scored["publishable"] is False
    replay = run("replay", "--snapshot-id", scored["snapshot_id"])
    assert replay["matches_recorded"] and replay["score"]["policy_snapshot"]["profile_revision"] == revision
    assert run("score", "--revision", "sha256:" + "0" * 64, *args[3:], end.isoformat(),
               code=2)["code"] == "TREND_PROFILE_REVISION_MISMATCH"
    selection_args = ("select", "--revision", revision, "--language", "en", "--cutoff", end.isoformat(),
                      "--snapshot-id", scored["snapshot_id"], "--operation")
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run, *selection_args, "operation-a") for _ in range(2)]
        selected, concurrent = sorted((f.result() for f in futures), key=lambda r: not r["persisted"])
    assert not concurrent["persisted"] and concurrent["selection_id"] == selected["selection_id"]
    assert selected["persisted"] and not selected["publishable"]
    assert selected["selection"]["selected"][0]["topic_id"] == "topic-ai"
    repeated = run(*selection_args, "operation-a")
    assert repeated["selection_id"] == selected["selection_id"] and not repeated["persisted"]
    cooldown = run(*selection_args, "operation-b")
    assert not cooldown["selection"]["selected"]
    assert cooldown["selection"]["rejected"][0]["reason"] == "TOPIC_COOLDOWN"
    assert run("replay-selection", "--selection-id", selected["selection_id"])["matches_recorded"]
    with psycopg.connect(databases["control"]) as db:
        config["profile_options"]["selection"]["min_score"] = "0.6"
        updated = registry.apply_profile_command(db, config=config, command_id=str(uuid4()),
                                                 actor="fixture-owner", expected_revision=revision)["revision"]
    assert run("select", "--revision", updated, *selection_args[3:], "new-policy", code=2)["code"] == "TREND_SCORE_SCOPE_MISMATCH"
    assert run("replay-selection", "--selection-id", selected["selection_id"])["matches_recorded"]
    env["EDITORIAL_INSTANCE_ID"] = "foreign-fixture"
    assert run("replay", "--snapshot-id", scored["snapshot_id"], code=2)["state"] == "rejected"
