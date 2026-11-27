"""Shared E7 trend-selection integration assertions for pytest and CLI runner."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import psycopg
import registry
from trend_score_fixtures import global_observations, policy
from trend_store import record_observation


class AcceptanceSkip(Exception):
    """The requested isolated disposable databases are not available."""


def run_registered_score_command_and_replay(tmp_path):
    root = Path(__file__).resolve().parent
    env = os.environ.copy()
    instance = "trend-" + uuid4().hex[:12]
    env["EDITORIAL_INSTANCE_ID"] = instance
    databases = {}
    for role in ("control", "trend"):
        key = "EDITORIAL_" + role.upper()
        dsn_file = env.get(key + "_TEST_DSN_FILE")
        if dsn_file:
            path = Path(dsn_file)
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
                raise AssertionError(f"{key}_TEST_DSN_FILE must be a bounded regular secret file")
            dsn = path.read_text(encoding="utf-8").strip()
        else:
            dsn = env.get(key + "_TEST_DSN")
        if not dsn:
            raise AcceptanceSkip("two disposable PostgreSQL databases are required")
        registry.validate_disposable_test_database(dsn, disposable_marker=env.get("EDITORIAL_CONTROL_TEST_DISPOSABLE"))
        databases[role] = dsn
        runtime_secret = env.get(key + "_DSN_FILE")
        if not runtime_secret:
            secret = tmp_path / role
            secret.write_text(dsn, encoding="utf-8")
            runtime_secret = str(secret)
        env[key + "_DSN_FILE"] = runtime_secret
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
    replayed = run("replay-selection", "--selection-id", selected["selection_id"])
    assert replayed["matches_recorded"] and replayed["publishable"] is False

    foreign_instance = "trend-" + uuid4().hex[:12]
    foreign_config = json.loads(json.dumps(config))
    foreign_config["instance_id"] = foreign_instance
    with psycopg.connect(databases["control"]) as db:
        foreign_revision = registry.apply_profile_command(
            db, config=foreign_config, command_id=str(uuid4()),
            actor="fixture-owner", expected_revision=None
        )["revision"]
    env["EDITORIAL_INSTANCE_ID"] = foreign_instance
    foreign_replay = run("replay-selection", "--selection-id", selected["selection_id"], code=2)
    assert foreign_replay == {"state": "rejected", "code": "TREND_SELECTION_NOT_FOUND"}
    foreign_select = run("select", "--revision", foreign_revision, "--language", "en", "--cutoff",
                         end.isoformat(), "--operation", "operation-a", "--snapshot-id",
                         scored["snapshot_id"], code=2)
    assert foreign_select == {"state": "rejected", "code": "TREND_SCORE_NOT_FOUND"}

    with psycopg.connect(databases["trend"]) as db:
        for row in global_observations():
            row.update(window_start=(end - timedelta(hours=1)).isoformat(), window_end=end.isoformat(),
                       observed_at=now.isoformat())
            record_observation(db, instance_id=foreign_instance, observation=row, now=now,
                               window_seconds=3600, ttl_seconds=300)
    foreign_score = run("score", "--revision", foreign_revision, "--topic", "topic-ai", "--language", "en",
                        "--cutoff", end.isoformat())
    assert foreign_score["state"] == "scored" and foreign_score["publishable"] is False
    foreign_selection = run("select", "--revision", foreign_revision, "--language", "en", "--cutoff",
                            end.isoformat(), "--operation", "operation-a", "--snapshot-id",
                            foreign_score["snapshot_id"])
    assert foreign_selection["persisted"] and foreign_selection["publishable"] is False
    foreign_replayed = run("replay-selection", "--selection-id", foreign_selection["selection_id"])
    assert foreign_replayed["matches_recorded"] and foreign_replayed["publishable"] is False
    env["EDITORIAL_INSTANCE_ID"] = instance
    assert run("replay-selection", "--selection-id", selected["selection_id"])["matches_recorded"]

    with psycopg.connect(databases["trend"]) as db:
        with db.cursor() as cursor:
            cursor.execute(
                "SELECT instance_id, operation_id, selection_id "
                "FROM editorial_trend.selection_runs "
                "WHERE instance_id = ANY(%s) AND operation_id=%s",
                ([instance, foreign_instance], "operation-a"),
            )
            scoped_claims = {row[0]: (row[1], row[2]) for row in cursor.fetchall()}
    assert scoped_claims == {
        instance: ("operation-a", selected["selection_id"]),
        foreign_instance: ("operation-a", foreign_selection["selection_id"]),
    }

    with psycopg.connect(databases["control"]) as db:
        config["profile_options"]["selection"]["min_score"] = "0.6"
        updated = registry.apply_profile_command(db, config=config, command_id=str(uuid4()),
                                                 actor="fixture-owner", expected_revision=revision)["revision"]
    conflict = run("select", "--revision", updated, *selection_args[3:], "operation-a", code=2)
    assert conflict == {"state": "rejected", "code": "TREND_SELECTION_OPERATION_CONFLICT"}
    assert run("select", "--revision", updated, *selection_args[3:], "new-policy", code=2)["code"] == "TREND_SCORE_SCOPE_MISMATCH"
    final_replay = run("replay-selection", "--selection-id", selected["selection_id"])
    assert final_replay["matches_recorded"] and final_replay["publishable"] is False
    env["EDITORIAL_INSTANCE_ID"] = foreign_instance
    assert run("replay", "--snapshot-id", scored["snapshot_id"], code=2)["state"] == "rejected"
    return {
        "schema": "trend-selection-integration/v1",
        "state": "passed",
        "instance_id": instance,
        "foreign_instance_id": foreign_instance,
        "same_operation_id": "operation-a",
        "instance_scoped_claims": len(scoped_claims),
        "concurrent_cas_single_persist": True,
        "idempotent_replay": True,
        "foreign_score_rejected": True,
        "foreign_selection_replay_rejected": True,
        "foreign_score_replay_rejected": True,
        "changed_request_rejected": True,
        "publishable": False,
        "external_sends": 0,
    }
