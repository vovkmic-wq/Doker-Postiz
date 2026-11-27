"""Prepare one private review-only video job from an exact synthetic trend selection."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from max_postiz_agent.config import fingerprint

from comfy_video_workflow_verifier import load_pin
from media_generation_store import _canonical, initialize, load_job, prepare_job
from registry import apply_profile_command, get_current_profile
from synthetic_trend_generation_job import _selection_binding, _grant_isolated_media_role


INSTANCE_ID = "trend-synthetic-716c658aa79c"
SELECTION_ID = "selection-54347ed84e43cec57b1bec7c5c6681050c7f5ed1"
TOPIC_ID = "topic-glass-gardens-v1"
TOPIC_LABEL = "Fictional glass gardens"
ORIGINAL_SHA256 = "b80e460b182da465ba488989baaa27b787dd5085d77ea1507ec2b686c86682e2"
WAN_MODEL_SHA256 = "25fb3d10234aadd5143e3d23110953b20c94dd4a4dcd402c66236e30a71abdd3"
WAN_WORKFLOW_SHA256 = "83045a035d8aa2cc95dc5bc02afc372b0ee0b641f83cf32fa12688c8bab77076"
WAN_LICENSE_SHA256 = "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4"
WAN_REPACK_CARD_SHA256 = "5cbd5cc378f1842184fffe43e81fdeb68b8541e0ad9e31d27beb677e15e8b634"
TERMS_SHA256 = "ec379247e3c730c19e42d5d50919f3af672c6ac176321067f9b91f09ec0e871a"


def _sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _read_bounded(path: Path, limit: int = 262_144) -> bytes:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("TREND_VIDEO_INPUT_INVALID")
    return path.read_bytes()


def verify_video_inputs(*, fixture_root: Path, fixture_dir: Path,
                        pin_path: Path, workflow_path: Path,
                        sources_lock_path: Path) -> tuple[Any, dict[str, Any], dict[str, str]]:
    """Verify distinct video terms and immutable Wan pins without contacting Comfy."""
    original = _read_bounded(fixture_root / "original.md")
    video_terms = _read_bounded(fixture_dir / "video-generation-terms.md")
    lock = json.loads(_read_bounded(sources_lock_path))
    workflow = json.loads(_read_bounded(workflow_path))
    pin = load_pin(pin_path)
    normalized_terms = b" ".join(video_terms.lower().split())
    if (_sha(original) != ORIGINAL_SHA256 or _sha(video_terms) != TERMS_SHA256
            or ORIGINAL_SHA256.encode("ascii") not in video_terms
            or SELECTION_ID.encode("ascii") not in video_terms
            or b"exactly one video generation" not in normalized_terms
            or b"do not grant rights" not in normalized_terms
            or lock.get("license") != "Apache-2.0"
            or lock.get("upstream_license_sha256") != WAN_LICENSE_SHA256
            or lock.get("repack_card_sha256") != WAN_REPACK_CARD_SHA256
            or pin.model_id != "wan21-1.3b-synthetic-fixture"
            or pin.model_sha256 != WAN_MODEL_SHA256
            or pin.workflow_sha256 != WAN_WORKFLOW_SHA256
            or fingerprint(workflow) != WAN_WORKFLOW_SHA256):
        raise ValueError("TREND_VIDEO_EVIDENCE_UNVERIFIED")
    artifacts = lock.get("artifacts")
    if not isinstance(artifacts, dict) or len(artifacts) != 3:
        raise ValueError("TREND_VIDEO_ARTIFACT_LOCK_INVALID")
    for artifact in pin.artifacts:
        category = artifact["path"].split("/")[1]
        entry = artifacts.get(category)
        if (not isinstance(entry, dict) or entry.get("size_bytes") != artifact["size_bytes"]
                or entry.get("sha256") != artifact["sha256"]):
            raise ValueError("TREND_VIDEO_ARTIFACT_LOCK_INVALID")
    return pin, workflow, {
        "source_original_sha256": ORIGINAL_SHA256,
        "video_generation_terms_sha256": TERMS_SHA256,
        "model_license_sha256": WAN_LICENSE_SHA256,
        "repack_card_sha256": WAN_REPACK_CARD_SHA256,
    }


def build_video_snapshot(*, selection_binding: dict[str, Any], pin: Any,
                         backend_binding_sha256: str, source_evidence: dict[str, str],
                         request_id: str, now: datetime) -> dict[str, Any]:
    """Build the immutable job payload; no provider call or model access occurs here."""
    if (importlib.metadata.version("max-postiz-agent") != "0.15.28"
            or not request_id.startswith("trend-glass-video-")
            or not isinstance(backend_binding_sha256, str)
            or len(backend_binding_sha256) != 64):
        raise ValueError("TREND_VIDEO_SCOPE_INVALID")
    selection = selection_binding["selection"]
    if (selection.get("selection_id", SELECTION_ID) != SELECTION_ID
            or selection.get("topic_id") != TOPIC_ID
            or selection.get("topic_label") != TOPIC_LABEL
            or selection_binding["source"].get("original_sha256") != ORIGINAL_SHA256
            or source_evidence.get("video_generation_terms_sha256") != TERMS_SHA256
            or pin.model_sha256 != WAN_MODEL_SHA256
            or pin.workflow_sha256 != WAN_WORKFLOW_SHA256):
        raise ValueError("TREND_VIDEO_SELECTION_BINDING_INVALID")
    parameters = {
        "binding_version": "synthetic-trend-video-v1",
        "selection_id": selection_binding["receipt"]["selection_id"],
        "selection_receipt_sha256": selection_binding["selection_receipt_sha256"],
        "score_snapshot_id": selection["snapshot_id"],
        "score_receipt_sha256": selection_binding["score_receipt_sha256"],
        "selection_profile_revision": selection_binding["profile_revision"],
        "topic_id": TOPIC_ID,
        "topic_label": TOPIC_LABEL,
        "observation_ids": selection_binding["observation_ids"],
        "publisher_evidence_sha256": selection_binding["publisher_evidence_sha256"],
        "source_original_sha256": ORIGINAL_SHA256,
        "source_terms_sha256": selection_binding["source"]["terms_sha256"],
        "source_rights_evidence_sha256": selection_binding["source"]["rights_evidence_sha256"],
        "video_generation_terms_sha256": TERMS_SHA256,
        "video_use": "one_private_local_generation_and_qa_only",
        "source_external_distribution_authorized": False,
        "model_license": "Apache-2.0",
        "model_license_sha256": WAN_LICENSE_SHA256,
        "repack_card_sha256": WAN_REPACK_CARD_SHA256,
        "model_external_output_rights": "unknown",
        "rights_status": "unknown",
        "qa_status": "pending",
        "publishable": False,
    }
    seed_material = "\0".join((INSTANCE_ID, request_id, SELECTION_ID,
                               pin.workflow_sha256, pin.model_sha256)).encode("utf-8")
    seed = int(hashlib.sha256(seed_material).hexdigest()[:16], 16) & (2**63 - 1)
    return {
        "prompt": ("A short fantastical animation of a fictional glass garden in an arched "
                   "greenhouse: delicate translucent glass leaves and flowers move gently "
                   "in a soft breeze, soft light, no text, no logos, no real-world claim."),
        "negative_prompt": "text, letters, logo, watermark, label, people, real event",
        "workflow_sha256": pin.workflow_sha256,
        "backend_binding_sha256": backend_binding_sha256,
        "model_id": pin.model_id,
        "model_sha256": pin.model_sha256,
        "media_kind": "video",
        "seed": seed,
        "parameters": {**parameters, "duration_seconds": 1.125,
                       "frames": 9, "width": 192, "height": 192, "fps": 8},
        "deadline": now.astimezone(UTC) + timedelta(hours=12),
        "budget_limit": {"amount": "0", "currency": "RUB"},
        "estimated_cost": {"amount": "0", "currency": "RUB"},
    }


def enable_private_video_profile(admin_connection, *, readback_connection,
                                 instance_id: str, selection_id: str,
                                 selection_binding: dict[str, Any]) -> str:
    """Add one paused/manual fixture revision with only the video-test terms."""
    if instance_id != INSTANCE_ID or selection_id != SELECTION_ID:
        raise ValueError("TREND_VIDEO_SCOPE_INVALID")
    current = get_current_profile(admin_connection, instance_id)
    if not current:
        raise ValueError("TREND_VIDEO_PROFILE_NOT_FOUND")
    config = json.loads(json.dumps(current["config"], ensure_ascii=False))
    if (config.get("profile") != "trend-media" or config.get("state") != "paused"
            or config.get("approval") != {"mode": "manual"}
            or config.get("publication", {}).get("targets") != []
            or config.get("topics", {}).get("include") != [TOPIC_LABEL]
            or config.get("profile_options", {}).get("synthetic_fixture_only") is not True
            or config.get("profile_options", {}).get("synthetic_fixture_original_sha256") != ORIGINAL_SHA256
            or config.get("media", {}).get("mode") != "generated"
            or not isinstance(config.get("sources"), list)
            or any(source.get("enabled") is not False for source in config["sources"])):
        raise ValueError("TREND_VIDEO_PROFILE_SCOPE_INVALID")
    options = config["profile_options"]
    previous = options.get("synthetic_video_generation_terms_sha256")
    if previous not in {None, TERMS_SHA256}:
        raise ValueError("TREND_VIDEO_TERMS_CONFLICT")
    media = config["media"]
    if media.get("video_generation_enabled") is True:
        if (previous != TERMS_SHA256
                or any("video" not in source.get("rights", {}).get("allowed_uses", [])
                       or TERMS_SHA256 not in source.get("rights", {}).get("evidence_hashes", [])
                       for source in config["sources"])):
            raise ValueError("TREND_VIDEO_PROFILE_SCOPE_INVALID")
        runtime = get_current_profile(readback_connection, instance_id)
        if not runtime or runtime["revision"] != current["revision"]:
            raise ValueError("TREND_VIDEO_PROFILE_READBACK_MISMATCH")
        return current["revision"]
    options["synthetic_video_generation_terms_sha256"] = TERMS_SHA256
    options["synthetic_video_selection_id"] = selection_id
    media["video_generation_enabled"] = True
    for source in config["sources"]:
        rights = source.get("rights", {})
        hashes = set(rights.get("evidence_hashes", []))
        hashes.add(TERMS_SHA256)
        rights["evidence_hashes"] = sorted(hashes)
        uses = set(rights.get("allowed_uses", []))
        uses.add("video")
        rights["allowed_uses"] = sorted(uses)
    command_id = str(uuid5(NAMESPACE_URL, f"e7-private-video:{instance_id}:{selection_id}"))
    result = apply_profile_command(
        admin_connection, command_id=command_id, actor="e7-synthetic-video-test",
        config=config, expected_revision=current["revision"])
    updated = get_current_profile(admin_connection, instance_id)
    runtime = get_current_profile(readback_connection, instance_id)
    if (not updated or not runtime or updated["revision"] != result["revision"]
            or runtime["revision"] != updated["revision"]
            or updated["config"] != config or runtime["config"] != config
            or config["state"] != "paused" or config["approval"] != {"mode": "manual"}
            or config["publication"]["targets"] != []):
        raise ValueError("TREND_VIDEO_PROFILE_READBACK_MISMATCH")
    return updated["revision"]


def prepare_selected_video_job(*, trend_connection, jobs_connection, jobs_admin_connection,
                               control_connection, instance_id: str, selection_id: str,
                               request_id: str, fixture_root: Path, fixture_dir: Path,
                               editorial_root: Path,
                               pin_path: Path, workflow_path: Path, sources_lock_path: Path,
                               now: datetime) -> dict[str, Any]:
    """Prepare and independently read back one immutable video job in disposable DBs."""
    if importlib.metadata.version("max-postiz-agent") != "0.15.28":
        raise ValueError("TREND_VIDEO_VERSION_REQUIRED")
    connections = (trend_connection, jobs_connection, jobs_admin_connection, control_connection)
    if any(not conn.info.dbname.endswith(("_fixture", "_test")) for conn in connections):
        raise ValueError("TREND_VIDEO_DATABASE_NOT_DISPOSABLE")
    if (trend_connection.info.dbname == jobs_connection.info.dbname
            or jobs_admin_connection.info.dbname != jobs_connection.info.dbname
            or control_connection.info.dbname != jobs_connection.info.dbname):
        raise ValueError("TREND_VIDEO_DATABASE_SCOPE_INVALID")
    if (instance_id != INSTANCE_ID or selection_id != SELECTION_ID
            or request_id != "trend-glass-video-" + selection_id.removeprefix("selection-")):
        raise ValueError("TREND_VIDEO_SCOPE_INVALID")
    if load_job(jobs_connection, instance_id=instance_id, request_id=request_id) is not None:
        raise ValueError("TREND_VIDEO_JOB_ALREADY_EXISTS")
    binding = _selection_binding(trend_connection, instance_id=instance_id,
                                 selection_id=selection_id, fixture_root=fixture_root)
    pin, workflow, evidence = verify_video_inputs(
        fixture_root=fixture_root, fixture_dir=fixture_dir,
        pin_path=pin_path, workflow_path=workflow_path,
        sources_lock_path=sources_lock_path)
    # The prior image binding is not a video binding; derive the pinned binding from the
    # dedicated prepared Wan instance root without making a provider request.
    from max_postiz_agent.comfy import ComfyUI
    from max_postiz_agent.config import Settings
    backend = ComfyUI(Settings.load(editorial_root.resolve(strict=True)))
    try:
        if (backend.base_url != "http://comfyui:8188"
                or fingerprint(backend.configuration()) != pin.workflow_sha256):
            raise ValueError("TREND_VIDEO_BACKEND_BINDING_INVALID")
        prepared = backend.prepare({"prompt": "fixture", "negative_prompt": "", "duration_seconds": 1.125}, 42)
        if prepared["6"]["inputs"]["text"] != "fixture":
            raise ValueError("TREND_VIDEO_BACKEND_BINDING_INVALID")
        backend_hash = backend.binding_hash
    finally:
        backend.client.close()
    initialize(jobs_admin_connection)
    _grant_isolated_media_role(jobs_admin_connection, jobs_connection)
    revision = enable_private_video_profile(
        jobs_admin_connection, readback_connection=control_connection,
        instance_id=instance_id, selection_id=selection_id, selection_binding=binding)
    snapshot = build_video_snapshot(selection_binding=binding, pin=pin,
                                    backend_binding_sha256=backend_hash,
                                    source_evidence=evidence, request_id=request_id, now=now)
    saved = prepare_job(jobs_connection, instance_id=instance_id,
                        request_id=request_id, snapshot=snapshot, now=now)
    persisted = load_job(jobs_connection, instance_id=instance_id, request_id=request_id)
    expected_hash = hashlib.sha256(_canonical(persisted["snapshot"]).encode()).hexdigest()
    if (not persisted or persisted["state"] != "prepared"
            or persisted["request_sha256"] != expected_hash
            or persisted["snapshot"] != {**snapshot,
                "deadline": snapshot["deadline"].isoformat()
                if isinstance(snapshot["deadline"], datetime) else snapshot["deadline"]}):
        raise ValueError("TREND_VIDEO_JOB_READBACK_MISMATCH")
    runtime_profile = get_current_profile(control_connection, instance_id)
    return {"schema": "synthetic-trend-video-job/v1", "state": persisted["state"],
            "instance_id": instance_id, "selection_id": selection_id,
            "request_id": request_id, "request_sha256": persisted["request_sha256"],
            "profile_revision": revision, "model_id": pin.model_id,
            "model_sha256": pin.model_sha256, "workflow_sha256": pin.workflow_sha256,
            "backend_binding_sha256": backend_hash,
            "video_terms_sha256": TERMS_SHA256,
            "rights_status": "unknown", "publishable": False,
            "target_count": len(runtime_profile["config"]["publication"]["targets"]),
            "submit_count": 0, "external_sends": 0, "persist_result": saved["result"]}


def _read_dsn(path: Path) -> str:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 8192:
        raise ValueError("TREND_VIDEO_DSN_FILE_INVALID")
    value = path.read_text(encoding="utf-8").strip()
    if not value or "\n" in value or "\r" in value:
        raise ValueError("TREND_VIDEO_DSN_FILE_INVALID")
    return value


def main() -> int:
    """VM fixture entrypoint; consumes secret file paths, never prints DSNs."""
    import psycopg
    from psycopg.conninfo import make_conninfo
    from datetime import UTC

    control_db = os.environ.get("TREND_VIDEO_CONTROL_DATABASE", "")
    trend_db = os.environ.get("TREND_VIDEO_TREND_DATABASE", "")
    if not control_db.endswith(("_fixture", "_test")) or not trend_db.endswith(("_fixture", "_test")):
        raise ValueError("TREND_VIDEO_DATABASE_NOT_DISPOSABLE")
    control_admin = make_conninfo(_read_dsn(Path(os.environ["TREND_VIDEO_CONTROL_ADMIN_DSN_FILE"])),
                                  dbname=control_db)
    control_runtime = make_conninfo(_read_dsn(Path(os.environ["TREND_VIDEO_CONTROL_RUNTIME_DSN_FILE"])),
                                    dbname=control_db)
    trend_runtime = make_conninfo(_read_dsn(Path(os.environ["TREND_VIDEO_TREND_RUNTIME_DSN_FILE"])),
                                  dbname=trend_db)
    current_dir = Path(os.environ["TREND_VIDEO_SOURCE_ROOT"]).resolve(strict=True)
    fixture_root = current_dir / "deployment/e7/trend-synthetic-fixture"
    fixture_dir = Path(os.environ["TREND_VIDEO_TERMS_DIR"]).resolve(strict=True)
    wan_fixture = Path(os.environ.get(
        "TREND_VIDEO_WAN_FIXTURE_DIR", current_dir / "deployment/e7/wan-video-fixture"
    )).resolve(strict=True)
    editorial_root = Path(os.environ["TREND_VIDEO_EDITORIAL_ROOT"]).resolve(strict=True)
    with (psycopg.connect(trend_runtime, autocommit=True) as trend,
          psycopg.connect(control_runtime, autocommit=True) as jobs,
          psycopg.connect(control_admin, autocommit=True) as admin,
          psycopg.connect(control_runtime, autocommit=True) as readback):
        trend.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
        readback.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
        receipt = prepare_selected_video_job(
            trend_connection=trend, jobs_connection=jobs,
            jobs_admin_connection=admin, control_connection=readback,
            instance_id=INSTANCE_ID, selection_id=SELECTION_ID,
            request_id="trend-glass-video-" + SELECTION_ID.removeprefix("selection-"),
            fixture_root=fixture_root, fixture_dir=fixture_dir,
            editorial_root=editorial_root,
            pin_path=wan_fixture / "pin.json",
            workflow_path=wan_fixture / "workflow.json",
            sources_lock_path=wan_fixture / "sources.lock.json",
            now=datetime.now(UTC))
    print(json.dumps(receipt, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
