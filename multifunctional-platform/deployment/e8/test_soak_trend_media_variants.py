"""Fail-closed checks for the unpublished trend-media native variant stage."""

from argparse import Namespace
import hashlib

import pytest

from soak_trend_media_variants import _stage_bytes, validate_prepared


def test_prepare_receipt_must_match_signed_trend_evidence():
    args = Namespace(instance="synthetic-trend", profile_revision="rev-7", draft_id="draft-1", hour=2,
                     selection_id="selection-1", job_id="job-1")
    ref = {"asset_id":"asset-1", "revision":3, "sha256":"a" * 64}
    proof = {"profile":"trend-media", "instance_id":args.instance, "profile_revision":args.profile_revision,
             "draft_id":args.draft_id, "story_id":"story-1", "material_id":"material-1", "hour":args.hour,
             "draft_revision":4, "draft_content_sha256":"b" * 64, "evidence_sha256":"c" * 64,
             "media_sha256":[ref["sha256"]], "media_asset_ref":ref}
    prepared = {"state":"ready", "publishable":False, "profile":"trend-media", "instance_id":args.instance,
                "profile_revision":args.profile_revision, "draft_id":args.draft_id, "story_id":"story-1",
                "material_id":"material-1", "observation_id":"observation-1", "evidence_sha256":"d" * 64,
                "draft_revision":4, "draft_content_sha256":"b" * 64, "hour":2}
    assert validate_prepared(prepared, proof, args) == ref
    with pytest.raises(ValueError, match="PREPARED_DRAFT_MISMATCH"):
        validate_prepared({**prepared, "draft_revision":5}, proof, args)
    with pytest.raises(ValueError, match="VERIFIED_ASSET_REQUIRED"):
        validate_prepared(prepared, {**proof, "media_sha256":[ref["sha256"], "d" * 64]}, args)


def test_c05_bytes_are_staged_once_by_digest_and_conflicts_stop(tmp_path):
    root = tmp_path.resolve()
    raw = b"synthetic verified media bytes"
    ref = {"asset_id":"fixture-asset", "revision":1, "sha256":hashlib.sha256(raw).hexdigest()}
    head = {"media_type":"image/png", "asset":ref, "integrity":"verified", "byte_length":len(raw)}
    staged = _stage_bytes(root, "data/media", ref, head, raw)
    path = root / staged["path"]
    assert path.read_bytes() == raw
    assert staged == {"path":f"data/media/{ref['sha256']}.png", "sha256":ref["sha256"], "mime":"image/png"}
    assert _stage_bytes(root, "data/media", ref, head, raw) == staged
    path.write_bytes(b"replaced")
    with pytest.raises(ValueError, match="ASSET_STAGE_CONFLICT"):
        _stage_bytes(root, "data/media", ref, head, raw)


def test_c05_asset_digest_and_mime_are_required(tmp_path):
    root = tmp_path.resolve()
    raw = b"unverified"
    ref = {"asset_id":"fixture-asset", "revision":1, "sha256":"0" * 64}
    with pytest.raises(ValueError, match="ASSET_BYTES_INVALID"):
        _stage_bytes(root, "data/media", ref, {"media_type":"image/png"}, raw)
    ref["sha256"] = hashlib.sha256(raw).hexdigest()
    with pytest.raises(ValueError, match="ASSET_BYTES_INVALID"):
        _stage_bytes(root, "data/media", ref, {"media_type":"application/octet-stream"}, raw)
    with pytest.raises(ValueError, match="ASSET_PATH_INVALID"):
        _stage_bytes(root, "../outside", ref, {"media_type":"image/png"}, raw)


def test_trend_media_prepare_claim_is_single_attempt(tmp_path):
    from types import SimpleNamespace

    from soak_native_prepare import prepare_item

    hub = SimpleNamespace(ingest=lambda *_args: (_ for _ in ()).throw(RuntimeError("interrupted")))
    values = {"item":None, "source_id":"feed-00", "profile":"trend-media", "instance":"synthetic",
              "revision":"sha256:" + "a" * 64, "observation_id":"observation-1",
              "expected_evidence":"b" * 64, "hour":3, "journal":tmp_path}
    with pytest.raises(RuntimeError, match="interrupted"):
        prepare_item(hub, **values)
    with pytest.raises(ValueError, match="CLAIM_REQUIRES_RECONCILIATION"):
        prepare_item(hub, **values)
