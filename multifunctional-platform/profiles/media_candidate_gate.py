"""Evidence-shape gate for E7 media assets; never performs file QA or publication."""

from __future__ import annotations

import hashlib
import io
import json
import re
from typing import Any


_SHA = re.compile(r"^[a-f0-9]{64}$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
_VIDEO_TYPES = {"video/mp4", "video/webm"}


class MediaCandidateError(ValueError):
    """Stable media-gate error without echoing private metadata."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def verify_image_bytes(
    candidate: dict[str, Any], content: bytes, *, max_bytes: int = 10_485_760
) -> dict[str, Any]:
    """Verify image bytes against candidate digest/type/dimensions using Pillow.

    Rights, trend relevance and visual quality remain separate human/evidence
    gates. The byte buffer is bounded before decoding.
    """
    if not isinstance(candidate, dict) or not isinstance(content, bytes):
        raise MediaCandidateError("MEDIA_FILE_INVALID")
    if type(max_bytes) is not int or not 1 <= max_bytes <= 100_000_000:
        raise MediaCandidateError("MEDIA_POLICY_INVALID")
    if not 1 <= len(content) <= max_bytes:
        raise MediaCandidateError("MEDIA_SIZE_REJECTED")
    if candidate.get("byte_length") != len(content):
        raise MediaCandidateError("MEDIA_SIZE_MISMATCH")
    if hashlib.sha256(content).hexdigest() != candidate.get("sha256"):
        raise MediaCandidateError("MEDIA_HASH_MISMATCH")
    try:
        from PIL import Image, UnidentifiedImageError

        with Image.open(io.BytesIO(content)) as image:
            image_format = image.format
            actual_type = Image.MIME.get(image_format)
            width, height = image.size
            if image_format not in {"JPEG", "PNG"} or width * height > 40_000_000:
                raise MediaCandidateError("MEDIA_FILE_INVALID")
            image.verify()
        if actual_type != candidate.get("media_type") or actual_type not in {
            "image/jpeg",
            "image/png",
        }:
            raise MediaCandidateError("MEDIA_TYPE_REJECTED")
        if width != candidate.get("width") or height != candidate.get("height"):
            raise MediaCandidateError("MEDIA_DIMENSIONS_MISMATCH")
    except MediaCandidateError:
        raise
    except (OSError, UnidentifiedImageError, ValueError):
        raise MediaCandidateError("MEDIA_FILE_INVALID") from None
    receipt = {
        "asset_id": candidate.get("asset_id"),
        "revision": candidate.get("revision"),
        "sha256": hashlib.sha256(content).hexdigest(),
        "media_type": actual_type,
        "byte_length": len(content),
        "width": width,
        "height": height,
        "check": "pillow-decode-and-verify-v1",
    }
    return {
        "state": "image_bytes_verified",
        "receipt": receipt,
        "receipt_sha256": hashlib.sha256(_canonical(receipt).encode("utf-8")).hexdigest(),
    }


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def evaluate_media_candidate(candidate: Any, *, policy: dict[str, Any]) -> dict[str, Any]:
    """Validate declared provenance/QA evidence and return review-only readiness.

    This checks evidence structure and policy bindings only. It does not inspect
    asset bytes, confirm rights, verify a trend receipt, or run visual/video QA.
    """
    if not isinstance(policy, dict) or set(policy) != {
        "version",
        "media_kind",
        "max_bytes",
        "min_width",
        "min_height",
        "max_duration_seconds",
    }:
        raise MediaCandidateError("MEDIA_POLICY_INVALID")
    if policy["version"] != "media-candidate-v1" or policy["media_kind"] not in {"image", "video"}:
        raise MediaCandidateError("MEDIA_POLICY_INVALID")
    for key, minimum, maximum in (
        ("max_bytes", 1, 1_073_741_824),
        ("min_width", 1, 100_000),
        ("min_height", 1, 100_000),
        ("max_duration_seconds", 0, 86_400),
    ):
        value = policy[key]
        if type(value) is not int or not minimum <= value <= maximum:
            raise MediaCandidateError("MEDIA_POLICY_INVALID")
    required = {
        "asset_id",
        "revision",
        "sha256",
        "media_type",
        "byte_length",
        "width",
        "height",
        "duration_seconds",
        "origin",
        "source_url",
        "credit",
        "rights_status",
        "rights_evidence_sha256",
        "trend_receipt_sha256",
        "qa_evidence_sha256",
        "qa_checks",
    }
    if not isinstance(candidate, dict) or set(candidate) != required:
        raise MediaCandidateError("MEDIA_CANDIDATE_INVALID")
    if not isinstance(candidate["asset_id"], str) or not _ID.fullmatch(candidate["asset_id"]):
        raise MediaCandidateError("MEDIA_CANDIDATE_INVALID")
    if type(candidate["revision"]) is not int or candidate["revision"] < 1:
        raise MediaCandidateError("MEDIA_CANDIDATE_INVALID")
    for key in ("sha256", "rights_evidence_sha256", "trend_receipt_sha256", "qa_evidence_sha256"):
        if not isinstance(candidate[key], str) or not _SHA.fullmatch(candidate[key]):
            raise MediaCandidateError("MEDIA_EVIDENCE_INVALID")
    media_types = _IMAGE_TYPES if policy["media_kind"] == "image" else _VIDEO_TYPES
    if candidate["media_type"] not in media_types:
        raise MediaCandidateError("MEDIA_TYPE_REJECTED")
    if (
        type(candidate["byte_length"]) is not int
        or not 1 <= candidate["byte_length"] <= policy["max_bytes"]
    ):
        raise MediaCandidateError("MEDIA_SIZE_REJECTED")
    for key, minimum in (("width", policy["min_width"]), ("height", policy["min_height"])):
        if type(candidate[key]) is not int or candidate[key] < minimum:
            raise MediaCandidateError("MEDIA_DIMENSIONS_REJECTED")
    duration = candidate["duration_seconds"]
    if policy["media_kind"] == "image":
        if duration is not None:
            raise MediaCandidateError("MEDIA_DURATION_INVALID")
    elif (
        type(duration) not in {int, float}
        or isinstance(duration, bool)
        or not 0 < duration <= policy["max_duration_seconds"]
    ):
        raise MediaCandidateError("MEDIA_DURATION_REJECTED")
    if candidate["origin"] not in {"licensed_source", "generated"}:
        raise MediaCandidateError("MEDIA_CANDIDATE_INVALID")
    if candidate["rights_status"] != "verified":
        raise MediaCandidateError("MEDIA_RIGHTS_UNVERIFIED")
    if (
        not isinstance(candidate["credit"], str)
        or not candidate["credit"].strip()
        or len(candidate["credit"]) > 1000
    ):
        raise MediaCandidateError("MEDIA_CREDIT_INVALID")
    if not isinstance(candidate["source_url"], str) or not candidate["source_url"].startswith(
        "https://"
    ):
        raise MediaCandidateError("MEDIA_SOURCE_INVALID")
    if (
        not isinstance(candidate["qa_checks"], dict)
        or set(candidate["qa_checks"])
        != {"file_integrity", "visual_quality", "topic_match", "duplicate_check", "rights_check"}
        or any(value is not True for value in candidate["qa_checks"].values())
    ):
        raise MediaCandidateError("MEDIA_QA_NOT_PASSED")
    evidence = {
        "policy": policy,
        "candidate": candidate,
        "disposition": "ready_for_editorial_review_only",
    }
    return {
        "state": "ready_for_editorial_review_only",
        "publishable": False,
        "candidate_sha256": hashlib.sha256(_canonical(candidate).encode("utf-8")).hexdigest(),
        "evidence_sha256": hashlib.sha256(_canonical(evidence).encode("utf-8")).hexdigest(),
        "evidence": evidence,
    }
