"""Score a registered instance's durable trend observations or replay one exact receipt."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

import psycopg

from registry import get_current_profile
from trend_scoring import TrendScoringError, profile_window, score_trend
from trend_store import (
    TrendStoreError, initialize, load_observations, record_score, record_selection,
    replay_score_snapshot, replay_selection,
)


def registered_profile(control, instance, revision, language):
    record = get_current_profile(control, instance)
    if not record or record["revision"] != revision:
        raise TrendStoreError("TREND_PROFILE_REVISION_MISMATCH")
    profile = record["config"]
    options = profile["profile_options"]
    if (profile["profile"] != "trend-media" or profile["instance_id"] != instance
            or options.get("trend_score_version") != "2"
            or language not in profile["topics"]["languages"]):
        raise TrendStoreError("TREND_PROFILE_SCOPE_INVALID")
    return profile


def score_registered(control, trends, instance, revision, topic, language, cutoff, now):
    profile = registered_profile(control, instance, revision, language)
    options = profile["profile_options"]
    kind = options.get("trend_window_kind")
    start, end = profile_window(kind, profile["timezone"], cutoff, now)
    required = ("region", "min_independent_sources", "min_regions", "weights", "ttl_seconds")
    if any(field not in options for field in required) or options["region"] == "unset":
        raise TrendStoreError("TREND_PROFILE_POLICY_INCOMPLETE")
    policy = {key: options[key] for key in required}
    policy.update(version="trend-score-v2", topic_id=topic, language=language,
                  profile_revision=revision, timezone=profile["timezone"], window_kind=kind, window_end=end.isoformat())
    rows = load_observations(trends, instance_id=instance, topic_id=topic, limit=10000,
                             window_start=start.isoformat(), window_end=end.isoformat(), require_complete=True)
    if not rows:
        empty = score_trend([], policy=policy, now=now)
        return {"state": empty["state"], "instance_id": instance, "profile_revision": revision,
                "reason": "NO_STORED_OBSERVATIONS_IN_WINDOW", "publishable": False}
    receipt = record_score(trends, instance_id=instance, observations=rows, policy=policy, now=now)
    return {"instance_id": instance, "profile_revision": revision, "snapshot_id": receipt["snapshot_id"],
            "state": receipt["state"], "publishable": False}


def select_registered(control, trends, instance, args):
    profile = registered_profile(control, instance, args.revision, args.language)
    options = profile["profile_options"]
    selection = options.get("selection")
    if not isinstance(selection, dict) or options.get("region") in (None, "unset"):
        raise TrendStoreError("TREND_PROFILE_POLICY_INCOMPLETE")
    with trends.transaction(), trends.cursor() as cursor:
        # Serialize time assignment with the store's selection and cooldown transaction.
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                       (f"editorial_trend:{instance}",))
        cursor.execute("SELECT COALESCE((SELECT selected_at FROM editorial_trend.selection_runs "
                       "WHERE instance_id=%s AND operation_id=%s),clock_timestamp())", (instance, args.operation))
        selected_at = cursor.fetchone()[0]
        _, end = profile_window(options.get("trend_window_kind"), profile["timezone"], args.cutoff, selected_at)
        policy = dict(selection, version="trend-selection-v2", profile_revision=args.revision,
                      language=args.language, region=options["region"], window_end=end.isoformat())
        receipt = record_selection(trends, instance_id=instance, operation_id=args.operation,
                                   score_snapshot_ids=args.snapshot_id, policy=policy, now=selected_at)
    return dict(receipt, publishable=False)


def _connect_file(variable):
    with Path(os.environ[variable]).open("rb") as stream:
        raw = stream.read(4097)
    if not 0 < len(raw) <= 4096 or not raw.strip():
        raise TrendStoreError("TREND_DSN_FILE_INVALID")
    return psycopg.connect(raw.decode().strip(), connect_timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="command", required=True)
    modes.add_parser("init")
    score = modes.add_parser("score")
    for name in ("revision", "topic", "language", "cutoff"):
        score.add_argument("--" + name, required=True)
    modes.add_parser("replay").add_argument("--snapshot-id", required=True)
    select = modes.add_parser("select")
    for name in ("revision", "language", "cutoff", "operation"):
        select.add_argument("--" + name, required=True)
    select.add_argument("--snapshot-id", action="append", required=True)
    modes.add_parser("replay-selection").add_argument("--selection-id", required=True)
    args = parser.parse_args()
    try:
        instance = os.environ["EDITORIAL_INSTANCE_ID"]
        with _connect_file("EDITORIAL_TREND_DSN_FILE") as trends:
            if args.command == "init":
                initialize(trends)
                result = {"state": "ready"}
            elif args.command in ("replay", "replay-selection"):
                if args.command == "replay":
                    result = replay_score_snapshot(trends, instance_id=instance, snapshot_id=args.snapshot_id)
                else:
                    result = replay_selection(trends, instance_id=instance, selection_id=args.selection_id)
                if not result["matches_recorded"]:
                    raise TrendStoreError("TREND_SCORE_REPLAY_MISMATCH")
                result["publishable"] = False
            else:
                with _connect_file("EDITORIAL_CONTROL_DSN_FILE") as control:
                    if args.command == "select":
                        result = select_registered(control, trends, instance, args)
                    else:
                        result = score_registered(control, trends, instance, args.revision, args.topic,
                                                  args.language, args.cutoff, datetime.now(timezone.utc))
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except (TrendStoreError, TrendScoringError) as exc:
        print(json.dumps({"state": "rejected", "code": exc.code}), file=sys.stderr)
        return 2
    except (KeyError, OSError, UnicodeError, psycopg.Error):
        print('{"state":"failed","code":"TREND_STORAGE_UNAVAILABLE"}', file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
