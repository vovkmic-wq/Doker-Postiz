"""Compare one real ingestion journal hour against the deterministic E8 feed."""

import argparse
from datetime import datetime
import json
import math
from pathlib import Path
import sys

from soak_feed import HOURS, PER_SOURCE, PROFILES, SOURCES, SOURCE_ORIGIN, identity


def measure(rows, profile, start, hour, poll_seconds):
    if profile not in PROFILES or not 0 <= hour < HOURS or not 1 <= poll_seconds <= 86400:
        raise ValueError("SOAK_WINDOW_INVALID")
    published = start + hour * 3600
    expected = {f"{SOURCE_ORIGIN}/materials/{identity(profile, hour, source, item)}": f"feed-{source:02}"
                for source in range(SOURCES) for item in range(PER_SOURCE)}
    latency = {}
    duplicate_rows = unexpected = 0
    for source, url, published_at, received_at in rows:
        if (expected.get(url) != source or published != published_at
                or not math.isfinite(received_at) or received_at < published):
            unexpected += 1
            continue
        if url in latency:
            duplicate_rows += 1
        latency[url] = min(latency.get(url, math.inf), received_at - published)
    lags = sorted(latency.values())
    timely = sum(value <= 2 * poll_seconds for value in lags)
    return {"profile": profile, "hour": hour, "expected_items": len(expected),
            "detected_items": len(lags), "missing_items": len(expected) - len(lags),
            "unexpected_rows": unexpected, "duplicate_rows": duplicate_rows,
            "within_two_polls": timely, "detected_sources": len({expected[url] for url in latency}),
            "detection_p95_seconds": lags[math.ceil(.95 * len(lags)) - 1] if lags else None,
            "meets_ingestion_target": len(lags) == len(expected) and timely >= .95 * len(expected)
            and not duplicate_rows and not unexpected}


def read_hour(connection, instance, profile, start, hour, poll_seconds):
    prefix = f"{SOURCE_ORIGIN}/materials/soak-{profile}-{hour:02}-%"
    published = start + hour * 3600
    # The union of URL namespace and timestamp also detects wrong hour timestamps
    # and records from another source/profile in this dedicated test instance.
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        cursor.execute("SELECT source_id, canonical_url, published_at, extract(epoch FROM received_at) "
                       "FROM editorial_news.observations WHERE instance_id=%s "
                       "AND (canonical_url LIKE %s OR published_at=%s) LIMIT %s",
                       (instance, prefix, published, SOURCES * PER_SOURCE + 1))
        rows = [(source, url, stamp, float(received)) for source, url, stamp, received in cursor]
    receipt = measure(rows, profile, start, hour, poll_seconds)
    # Over-cap results cannot claim exact counts; keep the negative verdict explicit.
    receipt["sample_truncated"] = len(rows) > SOURCES * PER_SOURCE
    return receipt


def main():
    import psycopg

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn-file", required=True, type=Path)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--profile", required=True, choices=PROFILES)
    parser.add_argument("--start", required=True)
    parser.add_argument("--hour", required=True, type=int)
    parser.add_argument("--poll-seconds", required=True, type=int)
    parser.add_argument("--report-only", action="store_true", help="Return measurement even below target")
    args = parser.parse_args()
    start = datetime.fromisoformat(args.start.replace("Z", "+00:00"))
    if start.utcoffset() is None or start.utcoffset().total_seconds() or start.microsecond:
        parser.error("--start must be UTC with whole seconds")
    try:
        with psycopg.connect(args.dsn_file.read_text().strip(), connect_timeout=5) as db:
            receipt = read_hour(db, args.instance, args.profile, int(start.timestamp()), args.hour, args.poll_seconds)
    except (ValueError, OSError, psycopg.Error):
        print("E8_SOAK_INGESTION_READ_FAILED", file=sys.stderr)
        return 2
    print(json.dumps(receipt, sort_keys=True, allow_nan=False))
    return 0 if args.report_only or receipt["meets_ingestion_target"] else 1


if __name__ == "__main__":
    sys.exit(main())
