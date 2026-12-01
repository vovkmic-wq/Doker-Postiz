"""Compare one real ingestion journal hour against the deterministic E8 feed."""

import argparse
from datetime import datetime
import json
import math
from pathlib import Path
import sys

from soak_feed import HOURS, PER_SOURCE, PROFILES, RU_REJECTION_CASES, SOURCES, SOURCE_ORIGIN, identity


def measure(rows, profile, start, hour, poll_seconds, *, news_russian=False, russian_worker_fixture=False):
    if (profile not in PROFILES or not 0 <= hour < HOURS or not 1 <= poll_seconds <= 86400
            or russian_worker_fixture and (profile != "news" or not news_russian)):
        raise ValueError("SOAK_WINDOW_INVALID")
    published = start + hour * 3600
    source_items = {0: (0,), 1: (0, *RU_REJECTION_CASES)} if russian_worker_fixture else {
        source: range(PER_SOURCE) for source in range(SOURCES)
    }
    expected = {f"{SOURCE_ORIGIN}/materials/{identity(profile, hour, source, item)}": {f"feed-{source:02}"}
                for source, items in source_items.items() for item in items}
    mirror_url = f"{SOURCE_ORIGIN}/materials/{identity('news', hour, 0, 0)}"
    if news_russian:
        expected.pop(f"{SOURCE_ORIGIN}/materials/{identity('news', hour, 1, 0)}")
        expected[mirror_url] = {"feed-00", "feed-01"}
    latency = {}
    observed_sources = set()
    sources_by_url = {}
    duplicate_rows = unexpected = 0
    for source, url, published_at, received_at in rows:
        expected_sources = expected.get(url, set())
        if news_russian and url == mirror_url:
            expected_timestamp = published if source == "feed-00" else published - 60 if source == "feed-01" else None
            timestamp_ok = expected_timestamp == published_at
        else:
            timestamp_ok = published == published_at
        if (source not in expected_sources or not timestamp_ok
                or not math.isfinite(received_at) or received_at < published_at):
            unexpected += 1
            continue
        if url in latency:
            duplicate_rows += 1
        observed_sources.add(source)
        counts_for_url = sources_by_url.setdefault(url, {})
        counts_for_url[source] = counts_for_url.get(source, 0) + 1
        latency[url] = min(latency.get(url, math.inf), received_at - published_at)
    lags = sorted(latency.values())
    timely = sum(value <= 2 * poll_seconds for value in lags)
    mirror_sources = sources_by_url.get(mirror_url, {})
    other_repeated_urls = any(url != mirror_url and any(count > 1 for count in source_counts.values())
                              for url, source_counts in sources_by_url.items())
    duplicate_rows_ok = (
        news_russian and duplicate_rows == 1 and not unexpected and not other_repeated_urls
        and mirror_sources == {"feed-00": 1, "feed-01": 1}
    ) if news_russian else not duplicate_rows
    return {"profile": profile, "hour": hour, "expected_items": len(expected),
            "detected_items": len(lags), "missing_items": len(expected) - len(lags),
            "unexpected_rows": unexpected, "duplicate_rows": duplicate_rows,
            "within_two_polls": timely, "detected_sources": len(observed_sources),
            "detection_p95_seconds": lags[math.ceil(.95 * len(lags)) - 1] if lags else None,
            "meets_ingestion_target": len(lags) == len(expected) and timely >= .95 * len(expected)
            and duplicate_rows_ok and not unexpected}


def read_hour(connection, instance, profile, start, hour, poll_seconds, *,
              news_russian=False, russian_worker_fixture=False):
    prefix = f"{SOURCE_ORIGIN}/materials/soak-{profile}-{hour:02}-%"
    published = start + hour * 3600
    expected_rows = 2 + len(RU_REJECTION_CASES) if russian_worker_fixture else SOURCES * PER_SOURCE
    # The union of URL namespace and timestamp also detects wrong hour timestamps
    # and records from another source/profile in this dedicated test instance.
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        cursor.execute("SELECT source_id, canonical_url, published_at, extract(epoch FROM received_at) "
                       "FROM editorial_news.observations WHERE instance_id=%s "
                       "AND (canonical_url LIKE %s OR published_at=%s) LIMIT %s",
                       (instance, prefix, published, expected_rows + 1))
        rows = [(source, url, stamp, float(received)) for source, url, stamp, received in cursor]
    receipt = measure(rows, profile, start, hour, poll_seconds, news_russian=news_russian,
                      russian_worker_fixture=russian_worker_fixture)
    # Over-cap results cannot claim exact counts; keep the negative verdict explicit.
    receipt["sample_truncated"] = len(rows) > expected_rows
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
    parser.add_argument("--news-russian", action="store_true",
                        help="Account for the explicit RU cross-source mirror fixture")
    parser.add_argument("--russian-worker-fixture", action="store_true",
                        help="Measure the two-source NEWS RU worker workload")
    args = parser.parse_args()
    start = datetime.fromisoformat(args.start.replace("Z", "+00:00"))
    if start.utcoffset() is None or start.utcoffset().total_seconds() or start.microsecond:
        parser.error("--start must be UTC with whole seconds")
    try:
        with psycopg.connect(args.dsn_file.read_text().strip(), connect_timeout=5) as db:
            receipt = read_hour(db, args.instance, args.profile, int(start.timestamp()), args.hour,
                                args.poll_seconds, news_russian=args.news_russian,
                                russian_worker_fixture=args.russian_worker_fixture)
    except (ValueError, OSError, psycopg.Error):
        print("E8_SOAK_INGESTION_READ_FAILED", file=sys.stderr)
        return 2
    print(json.dumps(receipt, sort_keys=True, allow_nan=False))
    return 0 if args.report_only or receipt["meets_ingestion_target"] else 1


if __name__ == "__main__":
    sys.exit(main())
