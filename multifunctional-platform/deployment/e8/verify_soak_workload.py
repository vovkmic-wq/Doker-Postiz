"""Verify hourly workload coverage from a closed E8 controller journal."""

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import stat

from soak_feed import HOURS, PER_SOURCE, PROFILES, RU_REJECTION_CASES, SOURCES


STAGES = ("ingestion", "start_prepare", "prepared", "start_dispatch", "synthetic_routes")
OBSERVATIONS = {"guest_resources", "workload_memory", "backlog", "api", "finance_facts_staged"}
MAX_JOURNAL = 128 * 1024 * 1024
MAX_ROW = 1024 * 1024


def _unique_json(pairs):
    row = {}
    for key, value in pairs:
        if key in row:
            raise ValueError("E8_WORKLOAD_DUPLICATE_JSON_KEY")
        row[key] = value
    return row


def _utc(value):
    if not isinstance(value, str):
        raise ValueError("E8_WORKLOAD_TIME_INVALID")
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("E8_WORKLOAD_TIME_INVALID") from None
    if stamp.utcoffset() != timedelta(0):
        raise ValueError("E8_WORKLOAD_TIME_INVALID")
    return stamp.astimezone(timezone.utc)


def _hash(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) is not None


def _claim(used, identity):
    if not isinstance(identity, str) or not 1 <= len(identity) <= 256:
        raise ValueError("E8_WORKLOAD_ID_INVALID")
    if identity in used:
        raise ValueError("E8_WORKLOAD_ID_REUSED")
    used.add(identity)


def _check_ingestion(receipt, profile, hour, *, news_russian=False):
    if not isinstance(receipt, dict):
        raise ValueError("E8_WORKLOAD_INGESTION_FAILED")
    total = 2 + len(RU_REJECTION_CASES) if news_russian else SOURCES * PER_SOURCE
    expected = receipt.get("expected_items")
    mirrors = int(profile == "news" and expected == total - 1)
    if news_russian and mirrors != 1:
        raise ValueError("E8_WORKLOAD_INGESTION_FAILED")
    if (receipt.get("profile") != profile or type(receipt.get("hour")) is not int
            or receipt["hour"] != hour or receipt.get("meets_ingestion_target") is not True
            or type(expected) is not int or expected != total - mirrors):
        raise ValueError("E8_WORKLOAD_INGESTION_FAILED")
    counts = {
        "detected_items": expected, "missing_items": 0, "unexpected_rows": 0,
        "duplicate_rows": mirrors, "detected_sources": 2 if news_russian else SOURCES,
    }
    timely = receipt.get("within_two_polls")
    lag = receipt.get("detection_p95_seconds")
    if (any(type(receipt.get(key)) is not int or receipt[key] != count for key, count in counts.items())
            or receipt.get("sample_truncated") is not False
            or type(timely) is not int or not math.ceil(0.95 * expected) <= timely <= expected
            or type(lag) not in (int, float) or not 0 <= lag < math.inf):
        raise ValueError("E8_WORKLOAD_INGESTION_FAILED")


def verify(journal: Path, expected_sha256: str, *, news_russian=False):
    """Check the selected profile set for every hour in a single window."""
    if not _hash(expected_sha256) or not stat.S_ISREG(journal.lstat().st_mode):
        raise ValueError("E8_WORKLOAD_INPUT_INVALID")
    digest, size = hashlib.sha256(), 0
    slots, drafts, draft_ids, dispatch_ids = {}, {}, set(), set()
    revisions = {}
    profiles = ("news",) if news_russian else PROFILES
    message_ids = {name: set() for name in ("max", "telegram")}
    start = None
    finished_at = None
    with journal.open("rb") as stream:
        while raw := stream.readline(MAX_ROW + 1):
            size += len(raw)
            if size > MAX_JOURNAL or len(raw) > MAX_ROW or not raw.endswith(b"\n"):
                raise ValueError("E8_WORKLOAD_ROW_BOUND")
            digest.update(raw)
            row = json.loads(raw, object_pairs_hook=_unique_json)
            if not isinstance(row, dict) or finished_at is not None:
                raise ValueError("E8_WORKLOAD_EVENT_INVALID")
            event = row.get("event")
            when = _utc(row.get("time_utc"))
            if start is None:
                if event != "start" or type(row.get("requested_hours")) is not int or row["requested_hours"] != HOURS:
                    raise ValueError("E8_WORKLOAD_START_INVALID")
                if row.get("mode") != ("news-russian" if news_russian else None):
                    raise ValueError("E8_WORKLOAD_MODE_MISMATCH")
                start = _utc(row.get("start"))
                if start.microsecond or when > start:
                    raise ValueError("E8_WORKLOAD_START_INVALID")
                continue
            if event == "finished":
                if (type(row.get("hours")) is not int or row["hours"] != HOURS or row.get("full_duration") is not True
                        or row.get("gaps_or_failed_stages") is not False
                        or when < start + timedelta(hours=HOURS)):
                    raise ValueError("E8_WORKLOAD_FINISH_INVALID")
                finished_at = when
                continue
            if isinstance(event, str) and event in OBSERVATIONS:
                continue
            hour, profile = row.get("hour"), row.get("profile")
            if (event not in STAGES or type(hour) is not int or not 0 <= hour < HOURS
                    or profile not in profiles):
                raise ValueError("E8_WORKLOAD_EVENT_INVALID")
            if not start + timedelta(hours=hour) <= when < start + timedelta(hours=hour + 1):
                raise ValueError("E8_WORKLOAD_HOUR_MISMATCH")
            key = (hour, profile)
            index = slots.get(key, 0)
            if index >= len(STAGES) or event != STAGES[index]:
                raise ValueError("E8_WORKLOAD_STAGE_ORDER")
            slots[key] = index + 1
            if event == "ingestion":
                _check_ingestion(row.get("result"), profile, hour, news_russian=news_russian)
            elif event == "prepared":
                draft = row.get("draft_id")
                _claim(draft_ids, draft)
                if not all(_hash(row.get(field)) for field in ("evidence_sha256", "draft_content_sha256")):
                    raise ValueError("E8_WORKLOAD_PREPARATION_INVALID")
                if news_russian:
                    revision = row.get("draft_revision")
                    if (row.get("madlad_enabled") is not False or row.get("verified") is not True
                            or type(row.get("translate_calls")) is not int or row["translate_calls"] != 0
                            or type(revision) is not int or revision < 1):
                        raise ValueError("E8_WORKLOAD_NEWS_RU_PREPARATION_INVALID")
                    revisions[key] = revision
                drafts[key] = draft
            elif event in ("start_dispatch", "synthetic_routes") and row.get("draft_id") != drafts[key]:
                raise ValueError("E8_WORKLOAD_DRAFT_MISMATCH")
            if event == "synthetic_routes":
                routes = row.get("routes")
                if not isinstance(routes, dict) or routes.keys() != {"max", "telegram"}:
                    raise ValueError("E8_WORKLOAD_ROUTES_INVALID")
                for name, route in routes.items():
                    if (not isinstance(route, dict) or route.get("synthetic_readback") is not True
                            or type(route.get("attempts")) is not int or route["attempts"] != 1
                            or type(route.get("revision")) is not int or route["revision"] < 1
                            or not all(_hash(route.get(field)) for field in ("snapshot_hash", "body_sha256"))):
                        raise ValueError("E8_WORKLOAD_ROUTES_INVALID")
                    _claim(dispatch_ids, route.get("dispatch_id"))
                    _claim(message_ids[name], route.get("message_id"))
                    if news_russian and route["revision"] != revisions[key]:
                        raise ValueError("E8_WORKLOAD_DRAFT_REVISION_MISMATCH")
                if news_russian and routes["max"]["body_sha256"] != routes["telegram"]["body_sha256"]:
                    raise ValueError("E8_WORKLOAD_NEWS_RU_BODY_MISMATCH")
                if profile == "trend-media":
                    media = routes["max"].get("media_sha256")
                    if (not isinstance(media, list) or len(media) != 1 or not _hash(media[0])
                            or routes["telegram"].get("media_sha256") != media):
                        raise ValueError("E8_WORKLOAD_MEDIA_READBACK_INVALID")

    if digest.hexdigest() != expected_sha256:
        raise ValueError("E8_WORKLOAD_HASH_MISMATCH")
    if (finished_at is None or len(slots) != HOURS * len(profiles)
            or any(index != len(STAGES) for index in slots.values())):
        raise ValueError("E8_WORKLOAD_COVERAGE_INCOMPLETE")
    return {
        "schema": "e8-soak-workload-coverage-v1",
        "controller_journal_sha256": expected_sha256,
        "start_utc": start.isoformat(),
        "finished_utc": finished_at.isoformat(),
        "hours": HOURS,
        "profiles": list(profiles),
        "prepared": len(draft_ids),
        "synthetic_readbacks": len(dispatch_ids),
        "full_a22_acceptance": False,
    }


def verify_vm113_capacity_overlap(workload: dict, summary_bytes: bytes, expected_summary_sha256: str) -> dict:
    """Compare separately verified evidence windows; never grant acceptance."""
    from guest_capacity_vm113 import VM113_FILESYSTEMS

    if workload.get("profiles") != ["news"] or workload.get("hours") != HOURS:
        raise ValueError("E8_WORKLOAD_NEWS_RU_REQUIRED")
    if (not isinstance(summary_bytes, bytes) or not 1 <= len(summary_bytes) <= MAX_ROW
            or not _hash(expected_summary_sha256) or hashlib.sha256(summary_bytes).hexdigest() != expected_summary_sha256):
        raise ValueError("E8_WORKLOAD_CAPACITY_SUMMARY_HASH_MISMATCH")
    summary = json.loads(summary_bytes, object_pairs_hook=_unique_json)
    if not isinstance(summary, dict):
        raise ValueError("E8_WORKLOAD_VM113_CAPACITY_SUMMARY_INVALID")
    storage = summary.get("containerd_storage_identity")
    docker = summary.get("docker_storage_identity")
    if (summary.get("schema") != "capacity-window-summary-v1"
            or summary.get("scope") != "capacity_samples_only"
            or summary.get("capacity_sample_gate_status") != "passed"
            or summary.get("window_complete") is not True
            or summary.get("psi_complete") is not True
            or type(summary.get("oom_kills_during_window")) is not int
            or summary.get("oom_kills_during_window") != 0
            or not _hash(summary.get("input_sha256"))
            or not isinstance(storage, dict)
            or storage.get("mount_uuid") != VM113_FILESYSTEMS["/"]
            or storage.get("mountpoint") != "/" or storage.get("data_root") != "/var/lib/containerd"
            or not isinstance(docker, dict) or docker.get("mountpoint") != "/srv/editorial-containers"
            or docker.get("data_root") != "/srv/editorial-containers/docker"):
        raise ValueError("E8_WORKLOAD_VM113_CAPACITY_SUMMARY_INVALID")
    if (_utc(summary.get("start_observed_at")) > _utc(workload.get("start_utc"))
            or _utc(summary.get("end_observed_at")) < _utc(workload.get("finished_utc"))):
        raise ValueError("E8_WORKLOAD_CAPACITY_WINDOW_NOT_COVERED")
    return {
        "capacity_summary_sha256": expected_summary_sha256,
        "capacity_journal_sha256": summary["input_sha256"],
        "capacity_window_covers_workload": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal", required=True, type=Path)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--news-russian", action="store_true")
    parser.add_argument("--capacity-summary", type=Path)
    parser.add_argument("--capacity-summary-sha256")
    args = parser.parse_args()
    if bool(args.capacity_summary) != bool(args.capacity_summary_sha256):
        parser.error("--capacity-summary and --capacity-summary-sha256 are required together")
    try:
        result = verify(args.journal, args.expected_sha256, news_russian=args.news_russian)
        if args.capacity_summary is not None:
            with args.capacity_summary.open("rb") as stream:
                data = stream.read(MAX_ROW + 1)
            result.update(verify_vm113_capacity_overlap(result, data, args.capacity_summary_sha256))
    except (OSError, ValueError, UnicodeError, RecursionError) as error:
        code = str(error)
        parser.exit(2, (code if code.startswith("E8_WORKLOAD_") else "E8_WORKLOAD_INPUT_INVALID") + "\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
