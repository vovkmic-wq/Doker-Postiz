"""Cold checks for the separate private synthetic video job."""

from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import pytest

import synthetic_trend_video_job as video_job


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "deployment/e7"
TREND_FIXTURE = FIXTURES / "trend-synthetic-fixture"
WAN = FIXTURES / "wan-video-fixture"
NOW = datetime(2026, 11, 27, 20, 0, tzinfo=UTC)


def _binding():
    return {
        "selection": {
            "selection_id": video_job.SELECTION_ID,
            "snapshot_id": "score-a6eb3f838a74222e3d026137ef8c011d9f060ca6",
            "topic_id": video_job.TOPIC_ID,
            "topic_label": video_job.TOPIC_LABEL,
        },
        "receipt": {"selection_id": video_job.SELECTION_ID},
        "score_receipt_sha256": "a" * 64,
        "selection_receipt_sha256": "b" * 64,
        "profile_revision": "sha256:" + "c" * 64,
        "observation_ids": ["fixture-a", "fixture-b", "fixture-c"],
        "publisher_evidence_sha256": ["d" * 64, "e" * 64, "f" * 64],
        "source": {
            "original_sha256": video_job.ORIGINAL_SHA256,
            "terms_sha256": "1" * 64,
            "rights_evidence_sha256": "2" * 64,
        },
    }


def test_video_terms_and_pins_are_separate_and_exact():
    pin, workflow, evidence = video_job.verify_video_inputs(
        fixture_root=TREND_FIXTURE, fixture_dir=TREND_FIXTURE,
        pin_path=WAN / "pin.json", workflow_path=WAN / "workflow.json",
        sources_lock_path=WAN / "sources.lock.json")

    assert pin.model_sha256 == video_job.WAN_MODEL_SHA256
    assert pin.workflow_sha256 == video_job.WAN_WORKFLOW_SHA256
    assert evidence["video_generation_terms_sha256"] == video_job.TERMS_SHA256
    assert len(pin.artifacts) == 3
    assert workflow["48"]["class_type"] == "ModelSamplingSD3"


def test_video_snapshot_is_deterministic_and_review_only():
    pin, _workflow, evidence = video_job.verify_video_inputs(
        fixture_root=TREND_FIXTURE, fixture_dir=TREND_FIXTURE,
        pin_path=WAN / "pin.json", workflow_path=WAN / "workflow.json",
        sources_lock_path=WAN / "sources.lock.json")
    kwargs = dict(selection_binding=_binding(), pin=pin,
                  backend_binding_sha256="a" * 64, source_evidence=evidence,
                  request_id="trend-glass-video-" + video_job.SELECTION_ID.removeprefix("selection-"),
                  now=NOW)

    first = video_job.build_video_snapshot(**kwargs)
    second = video_job.build_video_snapshot(**kwargs)
    assert first == second
    assert first["media_kind"] == "video"
    assert first["parameters"]["video_generation_terms_sha256"] == video_job.TERMS_SHA256
    assert first["parameters"]["rights_status"] == "unknown"
    assert first["parameters"]["publishable"] is False
    assert first["parameters"]["source_external_distribution_authorized"] is False
    assert first["parameters"]["frames"] == 9
    assert first["parameters"]["fps"] == 8


def test_snapshot_rejects_changed_selection_or_terms():
    pin, _workflow, evidence = video_job.verify_video_inputs(
        fixture_root=TREND_FIXTURE, fixture_dir=TREND_FIXTURE,
        pin_path=WAN / "pin.json", workflow_path=WAN / "workflow.json",
        sources_lock_path=WAN / "sources.lock.json")
    bad = _binding()
    bad["selection"]["topic_id"] = "unrelated"
    with pytest.raises(ValueError, match="TREND_VIDEO_SELECTION_BINDING_INVALID"):
        video_job.build_video_snapshot(
            selection_binding=bad, pin=pin, backend_binding_sha256="a" * 64,
            source_evidence=evidence,
            request_id="trend-glass-video-" + video_job.SELECTION_ID.removeprefix("selection-"),
            now=NOW)
    broken = deepcopy(evidence)
    broken["video_generation_terms_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="TREND_VIDEO_SELECTION_BINDING_INVALID"):
        video_job.build_video_snapshot(
            selection_binding=_binding(), pin=pin, backend_binding_sha256="a" * 64,
            source_evidence=broken,
            request_id="trend-glass-video-" + video_job.SELECTION_ID.removeprefix("selection-"),
            now=NOW)
