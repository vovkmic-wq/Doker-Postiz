"""Normalize C05 and byte-QA receipts into the pinned MediaAsset/v1 contract."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any


_SHA = re.compile(r"^[a-f0-9]{64}$")
_C05_FIELDS = {
    "asset", "byte_length", "media_type", "metadata", "metadata_revision",
    "integrity", "receipt_id", "finalized_at",
}


class MediaAssetAdapterError(ValueError):
    """Stable adapter error that omits input payloads and private metadata."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _canonical(value: Any) -> bytes:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                          allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        raise MediaAssetAdapterError("MEDIA_RECEIPT_INVALID") from None


def _digest(value: Any) -> str:
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise MediaAssetAdapterError("MEDIA_HASH_INVALID")
    return value


def _utc_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not value.endswith(("Z", "+00:00")):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def adapt_c05_media_asset(
    c05_record: Any,
    qa_result: Any,
    *,
    validate_contract: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    """Bind a finalized C05 asset to exact byte-QA evidence as review-only.

    The injected validator must be the pinned platform-v1 `MediaAsset/v1`
    checker. Rights and visual suitability are not evaluated here, so the
    contract always carries `rights=unknown` and `qa=pending`; publication is
    unconditionally disabled.
    """
    if not callable(validate_contract):
        raise MediaAssetAdapterError("MEDIA_CONTRACT_VALIDATOR_REQUIRED")
    if not isinstance(c05_record, dict) or set(c05_record) != _C05_FIELDS:
        raise MediaAssetAdapterError("C05_RECEIPT_INVALID")
    asset = c05_record.get("asset")
    if (not isinstance(asset, dict) or set(asset) != {"asset_id", "revision", "sha256"}
            or not isinstance(asset.get("asset_id"), str) or not asset["asset_id"]
            or type(asset.get("revision")) is not int or asset["revision"] < 1):
        raise MediaAssetAdapterError("C05_RECEIPT_INVALID")
    _digest(asset.get("sha256"))
    if (type(c05_record.get("byte_length")) is not int
            or not 1 <= c05_record["byte_length"] <= 1_073_741_824
            or type(c05_record.get("metadata_revision")) is not int
            or c05_record["metadata_revision"] < 1
            or c05_record.get("integrity") != "verified"
            or not isinstance(c05_record.get("receipt_id"), str)
            or not c05_record["receipt_id"]
            or not _utc_timestamp(c05_record.get("finalized_at"))):
        raise MediaAssetAdapterError("C05_RECEIPT_INVALID")
    metadata = c05_record.get("metadata")
    if (not isinstance(metadata, dict)
            or not {"kind", "scope", "privacy", "rights_evidence"} <= set(metadata)
            or set(metadata) - {"kind", "scope", "privacy", "rights_evidence",
                                "source_url", "credit", "retention_until"}
            or metadata.get("kind") not in {"photo", "video"}):
        raise MediaAssetAdapterError("C05_RECEIPT_INVALID")

    if (not isinstance(qa_result, dict)
            or set(qa_result) != {"version", "kind", "state", "publishable", "receipt", "receipt_sha256"}
            or qa_result.get("version") != "media-byte-qa-v1"
            or qa_result.get("publishable") is not False
            or qa_result.get("kind") not in {"image", "video"}
            or not isinstance(qa_result.get("receipt"), dict)):
        raise MediaAssetAdapterError("MEDIA_QA_RECEIPT_INVALID")
    receipt = qa_result["receipt"]
    if hashlib.sha256(_canonical(receipt)).hexdigest() != _digest(qa_result.get("receipt_sha256")):
        raise MediaAssetAdapterError("MEDIA_QA_RECEIPT_HASH_MISMATCH")
    expected_kind = "image" if metadata["kind"] == "photo" else "video"
    if qa_result["kind"] != expected_kind:
        raise MediaAssetAdapterError("MEDIA_KIND_MISMATCH")
    allowed_types = {"image/jpeg", "image/png"} if expected_kind == "image" else {"video/mp4"}
    if c05_record["media_type"] not in allowed_types:
        raise MediaAssetAdapterError("MEDIA_KIND_MISMATCH")
    for key, expected in (
        ("asset_id", asset["asset_id"]), ("revision", asset["revision"]),
        ("sha256", asset["sha256"]), ("byte_length", c05_record["byte_length"]),
        ("media_type", c05_record["media_type"]),
    ):
        if receipt.get(key) != expected:
            raise MediaAssetAdapterError("MEDIA_RECEIPT_BINDING_MISMATCH")
    if (type(receipt.get("width")) is not int or receipt["width"] < 1
            or type(receipt.get("height")) is not int or receipt["height"] < 1):
        raise MediaAssetAdapterError("MEDIA_RECEIPT_INVALID")

    blockers = ["RIGHTS_NOT_INDEPENDENTLY_VERIFIED", "VISUAL_REVIEW_PENDING",
                "TREND_RELEVANCE_PENDING", "DUPLICATE_REVIEW_PENDING"]
    media_asset: dict[str, Any] = {
        "contract": "MediaAsset/v1",
        "sha256": "sha256:" + asset["sha256"],
        "mime_type": c05_record["media_type"],
        "size_bytes": c05_record["byte_length"],
        "width": receipt["width"],
        "height": receipt["height"],
        "lineage": [],
        "rights": {
            "status": "unknown",
            "basis": "C05 references and byte-QA do not independently establish media rights",
            "evidence_hashes": [],
        },
        "qa": "pending",
    }
    if expected_kind == "video":
        duration = receipt.get("duration_seconds")
        if (type(duration) not in {int, float} or isinstance(duration, bool)
                or not 0 < duration <= 86_400 or round(duration * 1000) < 1):
            raise MediaAssetAdapterError("MEDIA_RECEIPT_INVALID")
        media_asset["duration_ms"] = round(duration * 1000)
        if qa_result.get("state") == "review_required":
            blockers.append("VIDEO_BYTE_QA_FLAGS_REQUIRE_REVIEW")
        elif qa_result.get("state") != "video_bytes_verified":
            raise MediaAssetAdapterError("MEDIA_QA_STATE_INVALID")
    elif qa_result.get("state") != "image_bytes_verified":
        raise MediaAssetAdapterError("MEDIA_QA_STATE_INVALID")

    rights_refs = metadata.get("rights_evidence", [])
    if not isinstance(rights_refs, list) or len(rights_refs) > 64:
        raise MediaAssetAdapterError("C05_RIGHTS_REFS_INVALID")
    rights_hashes = []
    for ref in rights_refs:
        if not isinstance(ref, dict) or set(ref) != {"asset_id", "revision", "sha256"}:
            raise MediaAssetAdapterError("C05_RIGHTS_REFS_INVALID")
        _digest(ref.get("sha256"))
        if type(ref.get("revision")) is not int or ref["revision"] < 1:
            raise MediaAssetAdapterError("C05_RIGHTS_REFS_INVALID")
        rights_hashes.append("sha256:" + ref["sha256"])

    c05_sha = hashlib.sha256(_canonical(c05_record)).hexdigest()
    qa_sha = qa_result["receipt_sha256"]
    lineage = sorted({"sha256:" + c05_sha, "sha256:" + qa_sha, *rights_hashes})
    media_asset["lineage"] = lineage
    media_asset["rights"]["evidence_hashes"] = sorted(set(rights_hashes))
    try:
        validate_contract(media_asset)
    except Exception:
        raise MediaAssetAdapterError("MEDIA_PLATFORM_CONTRACT_INVALID") from None

    evidence = {
        "media_asset": media_asset,
        "c05_record_sha256": "sha256:" + c05_sha,
        "qa_receipt_sha256": "sha256:" + qa_sha,
        "rights_refs_sha256": sorted(set(rights_hashes)),
        "blockers": sorted(set(blockers)),
    }
    evidence_sha = hashlib.sha256(_canonical(evidence)).hexdigest()
    return {
        "state": "review_only",
        "publishable": False,
        "media_asset": media_asset,
        "blockers": evidence["blockers"],
        "evidence": evidence,
        "evidence_sha256": evidence_sha,
    }
