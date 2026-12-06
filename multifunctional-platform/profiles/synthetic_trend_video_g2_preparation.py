"""Verify an exact G2 private preparation candidate without recording a job."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
import re
from typing import Any

import media_generation_store as media
from max_postiz_agent.config import fingerprint, inside, parse_json
from media_video_generation_runner import G2_HELD_BINDING_VERSION
from storage_admission import check_storage_admission, valid_durable_admission_receipt
from synthetic_trend_video_g2 import (EXPIRES_AT, INSTANCE_ID, REQUEST_ID, _require_restricted_reader,
                                      _require_window, preview_private_video)
from synthetic_trend_video_job import _read_bounded


MEDIA_DATABASE = media.G2_MEDIA_DATABASE
MEDIA_AUDIT_ROLE = media.G2_MEDIA_AUDIT_ROLE
BACKEND_SHA256 = "a773976502975415d35a5b6c81534d215392c312ad9828a94a6b23519d8bfc14"
STORAGE_OPERATION = "new_preparation"
STORAGE_PROFILE = "trend_media"


def preview_sha256(preview: Mapping[str, Any]) -> str:
    """Hash the displayed receipt. The undisplayed prompt is tied to the pinned original."""
    return fingerprint({key: value for key, value in preview.items() if key != "prompt"})


def typed_held_snapshot(candidate: Mapping[str, Any]) -> dict[str, Any]:
    """Translate a reviewed candidate into the store input type without writing it."""
    snapshot = candidate.get("snapshot")
    if (candidate.get("schema") != "synthetic-trend-video-g2-held-preparation/v1"
            or candidate.get("instance_id") != INSTANCE_ID or candidate.get("request_id") != REQUEST_ID
            or candidate.get("runtime_authorized") is not False
            or candidate.get("prepared_job_written") is not False
            or not isinstance(snapshot, dict) or snapshot.get("deadline") != EXPIRES_AT.isoformat()):
        raise ValueError("G2_VIDEO_EXACT_HELD_CANDIDATE_REQUIRED")
    return {**snapshot, "deadline": EXPIRES_AT}


def _read_backend_binding(root: Path, preview: dict[str, Any]) -> str:
    root = root.resolve(strict=True)
    app = parse_json(_read_bounded(inside(root, "config/app.json")).decode("utf-8-sig"))
    options = app.get("video")
    if not isinstance(options, dict) or options.get("workflow_sha256") != preview["workflow_sha256"]:
        raise ValueError("G2_VIDEO_BACKEND_PIN_MISMATCH")
    binding = fingerprint({"base_url": "http://comfyui:8188", "options": options})
    if binding != BACKEND_SHA256:
        raise ValueError("G2_VIDEO_BACKEND_PIN_MISMATCH")
    workflow = parse_json(_read_bounded(inside(root, options["workflow_path"])).decode("utf-8-sig"))
    if fingerprint(workflow) != preview["workflow_sha256"]:
        raise ValueError("G2_VIDEO_BACKEND_PIN_MISMATCH")
    return binding


def _audit_media_scope(connection) -> str:
    if (connection.info.dbname != MEDIA_DATABASE or connection.info.user != MEDIA_AUDIT_ROLE):
        raise ValueError("G2_VIDEO_DISTINCT_MEDIA_AUDIT_DB_REQUIRED")
    with connection.transaction():
        _require_restricted_reader(connection)
        if not connection.execute(
            "SELECT to_regclass('editorial_media.schema_meta') IS NOT NULL "
            "AND to_regclass('editorial_media.generation_jobs') IS NOT NULL "
            "AND to_regclass('editorial_media.generation_events') IS NOT NULL"
        ).fetchone()[0]:
            return "G2_VIDEO_MEDIA_SCHEMA_REQUIRED"
        definition = connection.execute(
            "SELECT version, ddl_sha256 FROM editorial_media.schema_meta WHERE singleton=true"
        ).fetchone()
        if definition != (media.SCHEMA_VERSION, media.ddl_sha256()):
            raise ValueError("G2_VIDEO_MEDIA_SCHEMA_PIN_MISMATCH")
        previous = media.load_job(connection, instance_id=INSTANCE_ID, request_id=REQUEST_ID)
        if previous is not None:
            raise ValueError("G2_VIDEO_EXISTING_REQUEST_RECONCILE_REQUIRED")
        flags = connection.execute(
            "SELECT row_security_active('editorial_media.generation_jobs'), "
            "row_security_active('editorial_media.generation_events')"
        ).fetchone()
        if flags != (True, True):
            return "G2_VIDEO_MEDIA_SCOPE_RLS_REQUIRED"
    return "G2_VIDEO_EXACT_MEDIA_ROLE_AND_RUNTIME_PROMOTION_REQUIRED"


def inspect_private_preparation(trend_connection, destination_connection, media_audit_connection, *,
                                expected_preview_sha256: str, editorial_root: Path,
                                storage_env: Mapping[str, str], now: datetime) -> dict[str, Any]:
    """Build a bounded candidate using current checks; this route has no writer or submitter."""
    _require_window(now)
    if not isinstance(expected_preview_sha256, str) or re.fullmatch(r"[a-f0-9]{64}", expected_preview_sha256) is None:
        raise ValueError("G2_VIDEO_EXACT_PREVIEW_REQUIRED")
    if storage_env.get("EDITORIAL_STORAGE_ADMISSION_MODE") != "required":
        raise ValueError("G2_VIDEO_SIGNED_RUNTIME_STORAGE_REQUIRED")
    with (trend_connection.transaction(), destination_connection.transaction()):
        _require_restricted_reader(trend_connection)
        _require_restricted_reader(destination_connection)
        # Match the registry's per-instance mutation advisory lock while re-reading the revision.
        destination_connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (INSTANCE_ID,))
        preview = preview_private_video(trend_connection, destination_connection, now=now)
        if preview_sha256(preview) != expected_preview_sha256:
            raise ValueError("G2_VIDEO_PREVIEW_PIN_MISMATCH")
        admission = check_storage_admission(
            STORAGE_OPERATION, instance_id=INSTANCE_ID, profile=STORAGE_PROFILE, env=storage_env, now=now)
        if (not valid_durable_admission_receipt(admission, operation=STORAGE_OPERATION,
                                                instance_id=INSTANCE_ID, profile=STORAGE_PROFILE)
                or admission["state"] != "allowed"):
            raise ValueError("G2_VIDEO_STORAGE_PREPARATION_DENIED")
        backend_hash = _read_backend_binding(editorial_root, preview)
        blocker = _audit_media_scope(media_audit_connection)
    return {
        "schema": "synthetic-trend-video-g2-held-preparation/v1",
        "state": "candidate_only",
        "instance_id": INSTANCE_ID,
        "request_id": REQUEST_ID,
        "blocker": blocker,
        "executable": False,
        "runtime_authorized": False,
        "prepared_job_written": False,
        "submit_count": 0,
        "external_sends": 0,
        "snapshot": {
            "prompt": preview["prompt"],
            "negative_prompt": "text, letters, logo, watermark, label, people, real event",
            "workflow_sha256": preview["workflow_sha256"],
            "backend_binding_sha256": backend_hash,
            "model_id": preview["model_id"],
            "model_sha256": preview["model_sha256"],
            "media_kind": "video",
            "seed": preview["seed"],
            "deadline": preview["deadline"],
            "budget_limit": {"amount": "0", "currency": "RUB"},
            "estimated_cost": {"amount": "0", "currency": "RUB"},
            "parameters": {
                "binding_version": G2_HELD_BINDING_VERSION,
                "runtime_authorized": False,
                "preview_sha256": expected_preview_sha256,
                "selection_id": preview["selection_id"],
                "selection_receipt_sha256": preview["selection_receipt_sha256"],
                "selection_profile_revision": preview["selection_profile_revision"],
                "destination_profile_revision": preview["destination_profile_revision"],
                "score_snapshot_id": preview["score_snapshot_id"],
                "score_receipt_sha256": preview["score_receipt_sha256"],
                "source": preview["source"],
                "video_generation_terms_sha256": preview["video_generation_terms_sha256"],
                "model_license_sha256": preview["model_license_sha256"],
                "repack_card_sha256": preview["repack_card_sha256"],
                "source_external_distribution_authorized": False,
                "rights_status": "unknown",
                "qa_status": "pending",
                "publishable": False,
                "duration_seconds": preview["frames"] / preview["fps"],
                "frames": preview["frames"],
                "fps": preview["fps"],
                "width": preview["width"],
                "height": preview["height"],
                "storage_preparation_admission": admission,
            },
        },
    }
