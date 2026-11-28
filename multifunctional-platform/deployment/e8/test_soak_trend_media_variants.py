"""Fail-closed checks for the unpublished trend-media native variant stage."""

from argparse import Namespace
import hashlib
from types import SimpleNamespace

import pytest

from soak_trend_media_variants import _media_descriptor, _stage_bytes, classify_variant_history, validate_prepared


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


def test_variant_inspection_classifies_only_exact_native_history():
    base = {"variant_id": "variant-1", "revision": 1, "title": "title", "body": "body",
            "metadata": {}, "media": [], "sources": [{"id": "source-1"}],
            "source_revision": 4, "config_hash": "draft-config", "binding_hash": "target-binding",
            "target_id": "max", "platform": "max", "route": "max_browser", "destination": "-123"}
    applied = {**base, "revision": 2, "media": [{"path": "data/media/" + "a" * 64 + ".png",
                                                    "sha256": "a" * 64, "mime": "image/png"}],
               "config_hash": "settings-hash"}
    initial = {"revision": 1, "actor": "editorial_core", "payload": base}
    revised = {"revision": 2, "actor": "synthetic-trend-media-prepare", "payload": applied}

    assert classify_variant_history(None, [], base, applied) == "unchanged"
    assert classify_variant_history(base, [initial], base, applied) == "unchanged"
    assert classify_variant_history(applied, [initial, revised], base, applied) == "exactly_applied"
    assert classify_variant_history(applied, [initial], base, applied) == "conflict"
    assert classify_variant_history({**applied, "body": "changed"}, [initial, revised], base, applied) == "conflict"
    assert classify_variant_history(applied, [initial, {**revised, "actor": "other"}], base, applied) == "conflict"
    assert classify_variant_history(applied, [initial, revised, revised], base, applied) == "conflict"


def test_media_descriptor_requires_hex_sha256_and_only_reads_paths(tmp_path):
    digest = "a" * 64
    descriptor, target, folder = _media_descriptor(tmp_path, "data/media", {"sha256": digest}, "image/png")
    assert descriptor == {"path": f"data/media/{digest}.png", "sha256": digest, "mime": "image/png"}
    assert not target.exists()
    assert not folder.exists()
    with pytest.raises(ValueError, match="ASSET_BYTES_INVALID"):
        _media_descriptor(tmp_path, "data/media", {"sha256": "../" + "a" * 61}, "image/png")


def test_read_only_fixture_open_requires_existing_state_dir(tmp_path):
    from soak_dispatch import require_existing_state_dir

    settings = SimpleNamespace(root=tmp_path, app={"state_dir": "data/state"})
    with pytest.raises(ValueError, match="EXISTING_STATE_DIR_REQUIRED"):
        require_existing_state_dir(settings)
    assert not (tmp_path / "data").exists()
    expected = tmp_path / "data" / "state"
    expected.mkdir(parents=True)
    assert require_existing_state_dir(settings) == expected.resolve()
