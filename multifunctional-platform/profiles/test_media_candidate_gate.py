"""Synthetic E7 media candidate evidence gate tests."""

import copy
import hashlib
import io

import pytest

from media_candidate_gate import (
    MediaCandidateError,
    evaluate_media_candidate,
    verify_image_bytes,
)


def policy(**changes):
    value = {
        "version": "media-candidate-v1",
        "media_kind": "image",
        "max_bytes": 10_000_000,
        "min_width": 800,
        "min_height": 600,
        "max_duration_seconds": 60,
    }
    value.update(changes)
    return value


def candidate(**changes):
    value = {
        "asset_id": "asset-synthetic-1",
        "revision": 1,
        "sha256": "a" * 64,
        "media_type": "image/png",
        "byte_length": 2048,
        "width": 1200,
        "height": 800,
        "duration_seconds": None,
        "origin": "licensed_source",
        "source_url": "https://media.example.test/image/1",
        "credit": "Synthetic Photographer / Source",
        "rights_status": "verified",
        "rights_evidence_sha256": "b" * 64,
        "trend_receipt_sha256": "c" * 64,
        "qa_evidence_sha256": "d" * 64,
        "qa_checks": {
            "file_integrity": True,
            "visual_quality": True,
            "topic_match": True,
            "duplicate_check": True,
            "rights_check": True,
        },
    }
    value.update(changes)
    return value


def test_valid_synthetic_asset_is_review_only_and_reproducible():
    item = candidate()
    first = evaluate_media_candidate(item, policy=policy())
    second = evaluate_media_candidate(copy.deepcopy(item), policy=policy())

    assert first == second
    assert first["state"] == "ready_for_editorial_review_only"
    assert first["publishable"] is False
    assert first["evidence"]["candidate"] == item


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"rights_status": "unknown"}, "MEDIA_RIGHTS_UNVERIFIED"),
        ({"source_url": "http://media.example.test/image"}, "MEDIA_SOURCE_INVALID"),
        ({"media_type": "application/octet-stream"}, "MEDIA_TYPE_REJECTED"),
        ({"width": 100}, "MEDIA_DIMENSIONS_REJECTED"),
        ({"qa_checks": {"file_integrity": True}}, "MEDIA_QA_NOT_PASSED"),
        ({"sha256": "not-a-hash"}, "MEDIA_EVIDENCE_INVALID"),
    ],
)
def test_unverified_or_invalid_metadata_fails_closed(changes, error):
    with pytest.raises(MediaCandidateError, match=error):
        evaluate_media_candidate(candidate(**changes), policy=policy())


def test_video_requires_duration_and_accepted_video_container():
    video_policy = policy(media_kind="video", max_duration_seconds=45)
    video = candidate(media_type="video/mp4", duration_seconds=30)
    assert evaluate_media_candidate(video, policy=video_policy)["publishable"] is False

    with pytest.raises(MediaCandidateError, match="MEDIA_DURATION_REJECTED"):
        evaluate_media_candidate(
            candidate(media_type="video/mp4", duration_seconds=0), policy=video_policy
        )


def test_metadata_is_not_claimed_as_file_or_rights_verification():
    result = evaluate_media_candidate(candidate(), policy=policy())

    assert result["state"] == "ready_for_editorial_review_only"
    assert result["publishable"] is False
    assert "ready_for_editorial_review_only" in result["evidence"]["disposition"]


def test_actual_image_bytes_are_decoded_and_bound_to_digest_and_dimensions():
    from PIL import Image

    output = io.BytesIO()
    Image.new("RGB", (1200, 800), color="navy").save(output, format="PNG")
    content = output.getvalue()
    item = candidate(sha256=hashlib.sha256(content).hexdigest(), byte_length=len(content))

    receipt = verify_image_bytes(item, content)

    assert receipt["state"] == "image_bytes_verified"
    assert receipt["receipt"]["width"] == 1200
    assert receipt["receipt"]["height"] == 800


def test_image_bytes_reject_hash_or_dimension_mismatch_and_corruption():
    from PIL import Image

    output = io.BytesIO()
    Image.new("RGB", (1200, 800), color="navy").save(output, format="PNG")
    content = output.getvalue()
    item = candidate(sha256=hashlib.sha256(content).hexdigest(), byte_length=len(content))
    with pytest.raises(MediaCandidateError, match="MEDIA_DIMENSIONS_MISMATCH"):
        verify_image_bytes({**item, "width": 1201}, content)
    with pytest.raises(MediaCandidateError, match="MEDIA_HASH_MISMATCH"):
        verify_image_bytes(item, bytes([content[0] ^ 1]) + content[1:])
    with pytest.raises(MediaCandidateError, match="MEDIA_SIZE_MISMATCH"):
        verify_image_bytes({**item, "byte_length": len(content) + 1}, content)
    with pytest.raises(MediaCandidateError, match="MEDIA_FILE_INVALID"):
        verify_image_bytes(
            {
                **item,
                "sha256": hashlib.sha256(b"bad").hexdigest(),
                "byte_length": len(b"bad"),
            },
            b"bad",
        )
