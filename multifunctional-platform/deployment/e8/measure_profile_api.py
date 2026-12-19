"""Measure the authenticated E3 profile read path from inside its own API container."""

import hashlib
from http.client import HTTPConnection
import json
import math
import os
from pathlib import Path
from time import perf_counter_ns

CONTRACT = "sha256:09b3541762dcdca6e3fa5ec58d7b0b6747531f40af7a08838b560d287195da61"
FIXTURE_IDS = {"e3-news", "e3-recipes", "e3-finance", "e3-trend-media"}


def measure() -> dict:
    instance = os.environ["EDITORIAL_INSTANCE_ID"]
    if instance not in FIXTURE_IDS | {"e8-soak-" + name for name in ("news", "recipes", "finance", "trend-media")}:
        raise ValueError("E8_UNKNOWN_FIXTURE")
    headers = {"X-Editorial-Contract-Version": "1", "X-Editorial-Contract-Digest": CONTRACT}
    for header, env in (("Key", "EDITORIAL_INTERNAL_KEY_FILE"), ("Owner", "EDITORIAL_OWNER_USER_ID_FILE"),
                        ("Organization", "EDITORIAL_OWNER_ORGANIZATION_ID_FILE")):
        headers["X-Editorial-" + header] = Path(os.environ[env]).read_text().strip()
    timings = []
    reference = None
    for attempt in range(26):
        # Fresh connections include the TCP handshake and never follow redirects.
        conn = HTTPConnection("127.0.0.1", int(os.environ["PROFILE_API_PORT"]), timeout=5)
        try:
            start = perf_counter_ns()
            conn.request("GET", "/internal/editorial/profile-instances/" + instance, headers=headers)
            response = conn.getresponse()
            raw = response.read(262145)
            milliseconds = (perf_counter_ns() - start) / 1_000_000
        finally:
            conn.close()
        if response.status != 200 or len(raw) > 262144:
            raise ValueError("E8_PROFILE_READ_FAILED")
        row = json.loads(raw)
        cfg = row["config"]
        if (row["instance_id"] != instance or cfg["instance_id"] != instance or cfg["state"] != "paused"
                or cfg["approval"]["mode"] != "manual"):
            raise ValueError("E8_PROFILE_READ_MISMATCH")
        fingerprint = hashlib.sha256(raw).hexdigest()
        if attempt == 0:
            reference = fingerprint
            first_ms = milliseconds
        else:
            if fingerprint != reference:
                raise ValueError("E8_PROFILE_CHANGED_DURING_SAMPLE")
            timings.append(milliseconds)
    p95 = sorted(timings)[math.ceil(len(timings) * .95) - 1]
    return {"instance_id": instance, "samples": len(timings), "first_ms": round(first_ms, 2),
            "p95_ms": round(p95, 2), "max_ms": round(max(timings), 2), "within_2s": p95 <= 2000,
            "response_sha256": reference}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-only", action="store_true", help="let the controller record and evaluate latency")
    args = parser.parse_args()
    receipt = measure()
    print(json.dumps(receipt, sort_keys=True))
    raise SystemExit(0 if args.report_only or receipt["within_2s"] else 1)
