"""Verify the exact VM113 G2 source grant and build a private preview only."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import importlib.metadata
import json
from pathlib import Path
import re
from typing import Any

from media_generation_store import G2_VIDEO_INSTANCE_ID, G2_VIDEO_REQUEST_ID, G2_VIDEO_SELECTION_ID
from registry import SAFE_DATABASE_DSN_KEYS, get_current_profile
from synthetic_trend_fixture import G2_FIXTURE, G2_FIXTURE_ROOT, fixture_hashes
from synthetic_trend_generation_job import _read_replayed_selection
from synthetic_trend_video_job import (PRIVATE_TEST_WINDOW, WAN_LICENSE_SHA256, WAN_REPACK_CARD_SHA256,
                                       _read_bounded, _read_dsn, _require_current_selection, _sha,
                                       _verify_wan_model)


INSTANCE_ID = G2_VIDEO_INSTANCE_ID
SELECTION_ID = G2_VIDEO_SELECTION_ID
SELECTION_SHA256 = "55d38fba4071d97d2afd563cd24596f329440d5f6a66097536945fc31ed35944"
SELECTION_REVISION = "sha256:e83bdf91c3041cb05d69373e65d6f7ef47e4054e52663909cd3a3938eac8215d"
SCORE_ID = "score-3faca21f468c9942aff508678c97eb053fb7ca73"
TOPIC_ID = "topic-paper-moon-lanterns-v2"
TOPIC_LABEL = "Fictional paper moon lanterns"
SELECTED_AT = datetime.fromisoformat("2026-12-06T02:43:08.762951Z")
EXPIRES_AT = SELECTED_AT + PRIVATE_TEST_WINDOW
SOURCE_ID = "fixture-g2-us"
SOURCE_URL = "https://fixture-g2-us.fixture.invalid/synthetic-only"
PUBLISHER_GROUP = "fixture-g2-group-us"
PUBLISHER_SHA256 = "33c4330910fbb749336ffbaa0001a2f176a758ec63228170e691a8c26f3f8b39"
VIDEO_TERMS_SHA256 = "9e998d6c38af7e48cea4cbb45ee78577a40229ffecaa30ecc451cbada451286b"
RIGHTS_EVIDENCE_SHA256 = "071df1686c6a54ee3646b00502893204c42889994da88a7d57ea7967c30945af"
TREND_DATABASE = "e7_trend_64bf71a32c09_fixture"
DESTINATION_DATABASE = "e7_wan_g2_64bf71a32c09_fixture"
DATABASE_HOSTS = {TREND_DATABASE: "trend-pg", DESTINATION_DATABASE: "wan-control-pg"}
REQUEST_ID = G2_VIDEO_REQUEST_ID
WAN_FIXTURE_ROOT = G2_FIXTURE_ROOT.with_name("wan-video-fixture")


def _read_pinned_source() -> tuple[dict[str, str], str]:
    hashes = fixture_hashes(G2_FIXTURE)
    original = _read_bounded(G2_FIXTURE_ROOT / "original.md")
    selection_terms = _read_bounded(G2_FIXTURE_ROOT / "terms.md")
    video_terms = _read_bounded(G2_FIXTURE_ROOT / "video-generation-terms.md")
    if (_sha(original) != hashes["original.md"] or _sha(selection_terms) != hashes["terms.md"]
            or _sha(original + b"\0" + selection_terms) != RIGHTS_EVIDENCE_SHA256
            or _sha(video_terms) != VIDEO_TERMS_SHA256):
        raise ValueError("G2_VIDEO_SOURCE_TERMS_INVALID")
    scene = original.decode("utf-8").strip().split("\n\n")[-1]
    return {
        "original_sha256": hashes["original.md"],
        "terms_sha256": hashes["terms.md"],
        "rights_evidence_sha256": RIGHTS_EVIDENCE_SHA256,
    }, scene


def _verify_selection(binding: dict[str, Any], source: dict[str, str], now: datetime) -> None:
    receipt = binding["receipt"]
    selected_at = _require_current_selection(receipt, SELECTION_ID, now)
    if (selected_at != SELECTED_AT or receipt.get("instance_id") != INSTANCE_ID
            or binding["selection_receipt_sha256"] != SELECTION_SHA256
            or binding["profile_revision"] != SELECTION_REVISION
            or binding["selection"]["snapshot_id"] != SCORE_ID):
        raise ValueError("G2_VIDEO_SELECTION_PIN_MISMATCH")
    rows = [row for row in binding["score"]["score"]["provenance"] if row["source_id"] == SOURCE_ID]
    if (len(rows) != 1 or rows[0]["source_url"] != SOURCE_URL
            or rows[0]["publisher_group"] != PUBLISHER_GROUP
            or rows[0]["publisher_group_evidence_sha256"] != PUBLISHER_SHA256
            or rows[0]["content_sha256"] != source["original_sha256"]
            or rows[0]["terms_sha256"] != source["terms_sha256"]
            or rows[0]["rights_evidence_sha256"] != source["rights_evidence_sha256"]):
        raise ValueError("G2_VIDEO_CANONICAL_SOURCE_MISMATCH")


def _verify_destination(connection, source: dict[str, str]) -> str:
    record = get_current_profile(connection, INSTANCE_ID)
    if not record:
        raise ValueError("G2_VIDEO_DESTINATION_PROFILE_REQUIRED")
    config = record["config"]
    options = config.get("profile_options", {})
    media = config.get("media", {})
    sources = config.get("sources")
    revision = record["revision"]
    if (config.get("instance_id") != INSTANCE_ID or config.get("profile") != "trend-media"
            or config.get("state") != "paused" or config.get("approval") != {"mode": "manual"}
            or config.get("publication", {}).get("targets") != []
            or config.get("topics", {}).get("include") != [TOPIC_LABEL]
            or options.get("synthetic_fixture_only") is not True
            or options.get("synthetic_fixture_original_sha256") != source["original_sha256"]
            or options.get("synthetic_fixture_terms_sha256") != source["terms_sha256"]
            or any(key.startswith("synthetic_video_") for key in options)
            or media.get("mode") != "generated"
            or media.get("image_generation_enabled") is not False
            or media.get("video_generation_enabled") is not False
            or re.fullmatch(r"sha256:[0-9a-f]{64}", revision) is None
            or not isinstance(sources, list) or len(sources) != 1):
        raise ValueError("G2_VIDEO_DESTINATION_PROFILE_INELIGIBLE")
    candidate, = sources
    rights = candidate.get("rights", {})
    expected_hashes = sorted([PUBLISHER_SHA256, source["original_sha256"], source["terms_sha256"]])
    hashes = rights.get("evidence_hashes")
    if (candidate.get("source_id") != SOURCE_ID or candidate.get("url") != SOURCE_URL
            or candidate.get("publisher_group") != PUBLISHER_GROUP
            or candidate.get("publisher_group_evidence_hash") != PUBLISHER_SHA256
            or candidate.get("kind") != "rss" or candidate.get("enabled") is not False
            or rights.get("status") != "verified" or rights.get("allowed_uses") != ["summary"]
            or not isinstance(hashes, list) or not all(isinstance(item, str) for item in hashes)
            or sorted(hashes) != expected_hashes):
        raise ValueError("G2_VIDEO_DESTINATION_SOURCE_INELIGIBLE")
    return revision


def _require_window(now: datetime) -> None:
    if now.utcoffset() is None or not SELECTED_AT <= now.astimezone(UTC) < EXPIRES_AT:
        raise ValueError("G2_VIDEO_TERMS_EXPIRED_OR_NOT_YET_VALID")


def preview_private_video(trend_connection, destination_connection, *, now: datetime) -> dict[str, Any]:
    """Make an evidence-bound preview with no profile, journal or provider writes."""
    if importlib.metadata.version("max-postiz-agent") != "0.15.28":
        raise ValueError("G2_VIDEO_VERSION_REQUIRED")
    if (trend_connection.info.dbname != TREND_DATABASE
            or destination_connection.info.dbname != DESTINATION_DATABASE):
        raise ValueError("G2_VIDEO_EXACT_DATABASES_REQUIRED")
    _require_window(now)
    source, scene = _read_pinned_source()
    binding = _read_replayed_selection(trend_connection, instance_id=INSTANCE_ID, selection_id=SELECTION_ID,
                                       source=source, topic_id=TOPIC_ID, topic_label=TOPIC_LABEL)
    _verify_selection(binding, source, now)
    profile_revision = _verify_destination(destination_connection, source)
    pin, _ = _verify_wan_model(pin_path=WAN_FIXTURE_ROOT / "pin.json",
                               workflow_path=WAN_FIXTURE_ROOT / "workflow.json",
                               sources_lock_path=WAN_FIXTURE_ROOT / "sources.lock.json")
    seed = int(_sha("\0".join((INSTANCE_ID, REQUEST_ID, SELECTION_ID, pin.model_sha256,
                               pin.workflow_sha256)).encode("ascii"))[:16], 16) & (2**63 - 1)
    return {
        "schema": "synthetic-trend-video-g2-preview/v1",
        "state": "private_video_preview_only",
        "instance_id": INSTANCE_ID,
        "selection_id": SELECTION_ID,
        "selection_receipt_sha256": SELECTION_SHA256,
        "selection_profile_revision": SELECTION_REVISION,
        "destination_profile_revision": profile_revision,
        "score_snapshot_id": SCORE_ID,
        "score_receipt_sha256": binding["score_receipt_sha256"],
        "source": {"source_id": SOURCE_ID, "url": SOURCE_URL,
                   "publisher_group": PUBLISHER_GROUP, "publisher_evidence_sha256": PUBLISHER_SHA256,
                   **source},
        "video_generation_terms_sha256": VIDEO_TERMS_SHA256,
        "deadline": EXPIRES_AT.isoformat(),
        "request_id": REQUEST_ID,
        "prompt": scene,
        "frames": 9,
        "fps": 8,
        "width": 192,
        "height": 192,
        "seed": seed,
        "model_id": pin.model_id,
        "model_sha256": pin.model_sha256,
        "workflow_sha256": pin.workflow_sha256,
        "model_license_sha256": WAN_LICENSE_SHA256,
        "repack_card_sha256": WAN_REPACK_CARD_SHA256,
        "source_external_distribution_authorized": False,
        "rights_status": "unknown",
        "qa_status": "pending",
        "publishable": False,
        "runtime_authorized": False,
        "submit_count": 0,
        "external_sends": 0,
    }


def _restricted_dsn(path: Path, database: str) -> str:
    from psycopg.conninfo import conninfo_to_dict

    dsn = _read_dsn(path)
    values = conninfo_to_dict(dsn)
    if (set(values) - SAFE_DATABASE_DSN_KEYS or values.get("dbname") != database
            or values.get("host") != DATABASE_HOSTS[database]
            or values.get("port") != "5432" or not values.get("user")):
        raise ValueError("G2_VIDEO_EXACT_DATABASES_REQUIRED")
    return dsn


def _require_restricted_reader(connection) -> None:
    connection.execute("SET TRANSACTION READ ONLY")
    flags = connection.execute(
        "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls, "
        "EXISTS (SELECT FROM pg_auth_members WHERE member=r.oid) "
        "FROM pg_roles r WHERE rolname=current_user"
    ).fetchone()
    if flags is None or any(flags):
        raise ValueError("G2_VIDEO_RESTRICTED_READER_REQUIRED")


def main(argv: list[str] | None = None) -> int:
    import psycopg

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trend-dsn-file", required=True, type=Path)
    parser.add_argument("--destination-dsn-file", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        _require_window(datetime.now(UTC))
        trend_dsn = _restricted_dsn(args.trend_dsn_file, TREND_DATABASE)
        destination_dsn = _restricted_dsn(args.destination_dsn_file, DESTINATION_DATABASE)
        with psycopg.connect(trend_dsn) as trend, psycopg.connect(destination_dsn) as destination:
            _require_restricted_reader(trend)
            _require_restricted_reader(destination)
            result = preview_private_video(trend, destination, now=datetime.now(UTC))
    except Exception as exc:
        reason = str(exc)
        if not re.fullmatch(r"(?:G2_VIDEO|TREND_VIDEO|TREND_GENERATION)_[A-Z0-9_]{1,60}", reason):
            reason = "G2_VIDEO_PREVIEW_FAILED"
        print(json.dumps({"state": "rejected", "reason": reason, "runtime_authorized": False}))
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
