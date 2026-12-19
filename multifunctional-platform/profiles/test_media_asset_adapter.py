"""Offline E7 adapter tests against the pinned platform-v1 MediaAsset contract."""

import hashlib
import importlib.util
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker, ValidationError
import pytest

from media_asset_adapter import MediaAssetAdapterError, adapt_c05_media_asset


ROOT = Path(__file__).resolve().parents[1]
CONTRACT_ROOT = ROOT / "contracts" / "platform-v1"
SCHEMA = json.loads((CONTRACT_ROOT / "schemas.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(
    {"$ref": "#/$defs/media_asset", "$defs": SCHEMA["$defs"]},
    format_checker=FormatChecker(),
)


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def c05_record(kind="photo", media_type="image/png", *, rights_refs=None):
    return {
        "asset": {"asset_id": "asset-synthetic-1", "revision": 3, "sha256": "a" * 64},
        "byte_length": 128,
        "media_type": media_type,
        "metadata": {"kind": kind, "scope": "preparation", "privacy": "public_source",
                     "rights_evidence": [] if rights_refs is None else rights_refs},
        "metadata_revision": 1,
        "integrity": "verified",
        "receipt_id": "rcpt-synthetic-1",
        "finalized_at": "2026-11-27T11:00:00Z",
    }


def qa_result(kind="image", state=None, *, receipt_changes=None):
    receipt = {
        "asset_id": "asset-synthetic-1",
        "revision": 3,
        "sha256": "a" * 64,
        "byte_length": 128,
        "media_type": "image/png" if kind == "image" else "video/mp4",
        "width": 1280,
        "height": 720,
    }
    if kind == "image":
        receipt["check"] = "pillow-decode-and-verify-v1"
        state = "image_bytes_verified" if state is None else state
    else:
        receipt.update({"duration_seconds": 1.234, "has_audio": False,
                        "decoded": True, "frame_fingerprints": ["0" * 22] * 3,
                        "flags": [], "qa_version": "pinned-video-tools-adapter-v1",
                        "elapsed_seconds": 0.1})
        state = "video_bytes_verified" if state is None else state
    if receipt_changes:
        receipt.update(receipt_changes)
    return {
        "version": "media-byte-qa-v1",
        "kind": kind,
        "state": state,
        "publishable": False,
        "receipt": receipt,
        "receipt_sha256": hashlib.sha256(_canonical(receipt)).hexdigest(),
    }


def adapt(c05=None, qa=None, validator=VALIDATOR.validate):
    return adapt_c05_media_asset(
        c05_record() if c05 is None else c05,
        qa_result() if qa is None else qa,
        validate_contract=validator,
    )


def test_media_asset_adapter_binds_c05_and_qa_receipts_review_only():
    rights_ref = {"asset_id": "license-1", "revision": 1, "sha256": "b" * 64}
    result = adapt(c05_record(rights_refs=[rights_ref]))

    assert result["state"] == "review_only"
    assert result["publishable"] is False
    assert result["media_asset"]["contract"] == "MediaAsset/v1"
    assert result["media_asset"]["sha256"] == "sha256:" + "a" * 64
    assert result["media_asset"]["lineage"] == sorted({
        result["evidence"]["c05_record_sha256"],
        result["evidence"]["qa_receipt_sha256"],
        "sha256:" + "b" * 64,
    })
    assert result["media_asset"]["rights"] == {
        "status": "unknown",
        "basis": "C05 references and byte-QA do not independently establish media rights",
        "evidence_hashes": ["sha256:" + "b" * 64],
    }
    assert result["media_asset"]["qa"] == "pending"
    assert {"RIGHTS_NOT_INDEPENDENTLY_VERIFIED", "VISUAL_REVIEW_PENDING",
            "TREND_RELEVANCE_PENDING", "DUPLICATE_REVIEW_PENDING"} <= set(result["blockers"])
    assert result["evidence_sha256"] == hashlib.sha256(_canonical(result["evidence"])).hexdigest()


def test_video_adapter_preserves_duration_and_byte_qa_review_flags():
    result = adapt(c05_record("video", "video/mp4"),
                   qa_result("video", "review_required",
                             receipt_changes={"flags": ["BLACK_FRAMES_REVIEW"]}))

    assert result["media_asset"]["duration_ms"] == 1234
    assert result["media_asset"]["qa"] == "pending"
    assert result["publishable"] is False
    assert "VIDEO_BYTE_QA_FLAGS_REQUIRE_REVIEW" in result["blockers"]


@pytest.mark.parametrize(("field", "value"), [
    ("kind", []), ("scope", []), ("privacy", {}),
    ("source_url", "file:///private"), ("credit", 7),
    ("retention_until", "2026-11-27T12:00:00+03:00"),
])
def test_malformed_c05_metadata_returns_stable_receipt_error(field, value):
    record = c05_record()
    record["metadata"][field] = value
    with pytest.raises(MediaAssetAdapterError, match="C05_RECEIPT_INVALID"):
        adapt(record)


@pytest.mark.parametrize(("ref_change",), [
    ({"asset_id": ""},), ({"asset_id": []},), ({"revision": True},),
    ({"sha256": "not-a-hash"},),
])
def test_invalid_rights_reference_is_rejected_without_payload_echo(ref_change):
    ref = {"asset_id": "license-1", "revision": 1, "sha256": "b" * 64}
    ref.update(ref_change)
    with pytest.raises(MediaAssetAdapterError, match="C05_RIGHTS_REFS_INVALID"):
        adapt(c05_record(rights_refs=[ref]))


@pytest.mark.parametrize(("receipt_change", "state"), [
    ({"decoded": False}, "video_bytes_verified"),
    ({"frame_fingerprints": ["broken"] * 3}, "video_bytes_verified"),
    ({"flags": [{"private": "value"}]}, "review_required"),
    ({"duration_seconds": float("inf")}, "video_bytes_verified"),
])
def test_incomplete_or_malformed_video_receipt_is_rejected(receipt_change, state):
    record = c05_record("video", "video/mp4")
    if "duration_seconds" in receipt_change:
        receipt = qa_result("video", state)
        receipt["receipt"].update(receipt_change)
        raw = json.dumps(receipt["receipt"], ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
        receipt["receipt_sha256"] = hashlib.sha256(raw).hexdigest()
    else:
        receipt = qa_result("video", state, receipt_changes=receipt_change)
    with pytest.raises(MediaAssetAdapterError, match="MEDIA_RECEIPT_INVALID"):
        adapt(record, receipt)


def test_video_state_must_match_review_flags():
    record = c05_record("video", "video/mp4")
    receipt = qa_result("video", "video_bytes_verified",
                        receipt_changes={"flags": ["BLACK_FRAMES_REVIEW"]})
    with pytest.raises(MediaAssetAdapterError, match="MEDIA_QA_STATE_INVALID"):
        adapt(record, receipt)


@pytest.mark.parametrize(("c05_change", "qa_change", "code"), [
    ({"integrity": "unverified"}, None, "C05_RECEIPT_INVALID"),
    ({"byte_length": 129}, None, "MEDIA_RECEIPT_BINDING_MISMATCH"),
    ({"media_type": "image/jpeg"}, None, "MEDIA_RECEIPT_BINDING_MISMATCH"),
    (None, {"receipt_changes": {"width": 0}}, "MEDIA_RECEIPT_INVALID"),
    (None, {"receipt_changes": {"sha256": "c" * 64}}, "MEDIA_RECEIPT_BINDING_MISMATCH"),
    (None, {"kind": "video"}, "MEDIA_KIND_MISMATCH"),
    (None, {"state": "unknown"}, "MEDIA_QA_STATE_INVALID"),
])
def test_tampered_or_mismatched_receipts_fail_closed(c05_change, qa_change, code):
    record = c05_record()
    checked = qa_result()
    if c05_change:
        record.update(c05_change)
    if qa_change:
        if "receipt_changes" in qa_change:
            checked = qa_result(receipt_changes=qa_change["receipt_changes"])
        else:
            checked.update(qa_change)
    with pytest.raises(MediaAssetAdapterError, match=code):
        adapt(record, checked)


def test_unknown_or_unverified_rights_cannot_be_upgraded_and_contract_is_pinned():
    record = c05_record(rights_refs=[{"asset_id": "license-1", "revision": 1,
                                     "sha256": "b" * 64}])
    result = adapt(record)
    assert result["media_asset"]["rights"]["status"] == "unknown"
    assert result["media_asset"]["qa"] != "passed"

    checker_path = CONTRACT_ROOT / "check_contracts.py"
    spec = importlib.util.spec_from_file_location("pinned_platform_contract_checker", checker_path)
    checker = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(checker)
    assert checker.check()["contracts"] == 8


def test_replay_and_mapping_key_order_keep_exact_artifact_and_receipt_lineage():
    original = c05_record()
    reordered = {key: original[key] for key in reversed(list(original))}
    qa = qa_result()
    first = adapt(original, qa)
    replay = adapt(reordered, dict(reversed(list(qa.items()))))
    assert first == replay


def test_adapter_fails_closed_when_pinned_contract_checker_rejects():
    def reject(_contract):
        raise ValidationError("synthetic contract rejection")

    with pytest.raises(MediaAssetAdapterError, match="MEDIA_PLATFORM_CONTRACT_INVALID"):
        adapt(validator=reject)
