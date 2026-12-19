"""Fail-closed checks for the unpublished trend-media native variant stage."""

from argparse import Namespace
from contextlib import nullcontext
import hashlib
from types import SimpleNamespace

import pytest

import soak_trend_media_variants as variants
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


def _prepare_orchestration_fixture(tmp_path, monkeypatch, *, failure=None):
    raw = b"synthetic-reviewed-image"
    digest = hashlib.sha256(raw).hexdigest()
    asset = {"asset_id": "asset-1", "revision": 3, "sha256": digest}
    proof = {
        "profile": "trend-media", "instance_id": "synthetic-trend", "profile_revision": "rev-7",
        "draft_id": "draft-1", "story_id": "story-1", "material_id": "material-1", "hour": 2,
        "draft_revision": 4, "draft_content_sha256": "b" * 64, "evidence_sha256": "c" * 64,
        "media_sha256": [digest], "media_asset_ref": asset,
    }
    prepared = {
        "state": "ready", "publishable": False, "profile": "trend-media",
        "instance_id": "synthetic-trend", "profile_revision": "rev-7", "draft_id": "draft-1",
        "story_id": "story-1", "material_id": "material-1", "observation_id": "observation-1",
        "evidence_sha256": "d" * 64, "draft_revision": 4,
        "draft_content_sha256": "b" * 64, "hour": 2,
    }
    source = SimpleNamespace(id="material-1", url="https://fixture.invalid/story", source_id="feed-1")
    expected_sources = [{"id": source.id, "url": source.url, "source_id": source.source_id}]
    draft = SimpleNamespace(channel_id="synthetic-trend-channel")
    targets = [
        SimpleNamespace(id="max", platform="max", destination="-123", route="max_browser",
                        binding_hash="max-binding"),
        SimpleNamespace(id="telegram", platform="telegram", destination="-1001234567890",
                        route="telegram_api", binding_hash="telegram-binding"),
    ]

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, model, ident):
            if model is variants.Draft:
                return draft if ident == "draft-1" else None
            if model is variants.Target:
                return next((item for item in targets if item.id == ident), None)
            if model is variants.Variant:
                return variant_rows.get(ident)
            return None

        def scalars(self, query):
            entity = query.column_descriptions[0]["entity"]
            if entity is variants.Material:
                return [source]
            if entity is variants.Target:
                return targets
            raise AssertionError(f"unexpected scalar query entity: {entity}")

        def scalar(self, _query):
            return None

        def add(self, row):
            if isinstance(row, variants.Dispatch):
                state["dispatch_calls"] += 1
            elif isinstance(row, variants.TargetApproval):
                state["approval_calls"] += 1
            raise AssertionError("prepare orchestration attempted a dispatch or approval write")

    variant_rows = {}
    database = SimpleNamespace(session=lambda: FakeSession())
    state = {"make_calls": 0, "revise_calls": [], "transport_calls": 0,
             "approval_calls": 0, "dispatch_calls": 0}

    def reject_transport(*_args, **_kwargs):
        state["transport_calls"] += 1
        raise AssertionError("prepare orchestration attempted an external send")

    def make_variants(draft_id):
        assert draft_id == "draft-1"
        state["make_calls"] += 1
        for ident, target_id in (("variant-max", "max"), ("variant-telegram", "telegram")):
            variant_rows[ident] = SimpleNamespace(
                id=ident, target_id=target_id, source_revision=4, title="Reviewed title",
                body="Reviewed text", sources=expected_sources, revision=1, media=[], state="draft",
            )
        return ["variant-max", "variant-telegram"]

    def revise_variant(ident, expected_revision, body, *, title, media, actor):
        variant = variant_rows[ident]
        state["revise_calls"].append((ident, expected_revision, actor))
        if failure == "partial_update" and variant.target_id == "telegram":
            raise ValueError("synthetic partial update")
        assert expected_revision == variant.revision
        variant.revision += 1
        variant.body = body
        variant.title = title
        variant.media = media
        variant.state = "review_pending"
        return {"revision": variant.revision, "media": media, "state": variant.state}

    settings = SimpleNamespace(root=tmp_path, app={"media_dir": "data/media"}, hash="config-hash")
    hub = SimpleNamespace(
        db=database, settings=settings, make_variants=make_variants, revise_variant=revise_variant,
        publisher=SimpleNamespace(send=reject_transport, publish=reject_transport),
        approve_variant=reject_transport, dispatch_variant=reject_transport,
        check_media=lambda media, _target: media,
        snapshot=lambda variant, target: {
            "source_revision": variant.source_revision, "title": variant.title, "body": variant.body,
            "sources": variant.sources, "config_hash": settings.hash,
            "binding_hash": "wrong-binding" if failure == "readback_mismatch" and target.id == "telegram"
            else target.binding_hash,
            "target_id": target.id, "media": variant.media,
        },
    )
    args = Namespace(
        token_file=tmp_path / "synthetic-token", instance="synthetic-trend", profile_revision="rev-7",
        selection_id="selection-1", job_id="job-1", draft_id="draft-1", hour=2,
    )
    monkeypatch.setattr(variants, "_require_native_fixture", lambda _hub: None)
    monkeypatch.setattr(variants, "verify", lambda _args: proof)
    monkeypatch.setattr(variants, "draft_pin", lambda _session, _draft_id: {
        "draft_revision": 4, "draft_content_sha256": "b" * 64,
        "draft": {"source_ids": ["material-1"], "title": "Reviewed title", "body": "Reviewed text"},
    })
    monkeypatch.setattr(variants, "require_editorial_readiness", lambda _pin: None)
    monkeypatch.setattr(variants, "open_store", lambda _token_file: nullcontext(object()))
    monkeypatch.setattr(variants, "read_asset", lambda _store, _ref, _limit: (
        {"media_type": "image/png", "asset": asset, "integrity": "verified", "byte_length": len(raw)}, raw,
    ))
    return hub, prepared, args, state, variant_rows


def test_prepare_reviewed_variants_creates_exactly_two_non_publishable_readback_verified_variants(
    tmp_path, monkeypatch,
):
    hub, prepared, args, state, variant_rows = _prepare_orchestration_fixture(tmp_path, monkeypatch)

    result = variants.prepare_reviewed_variants(hub, prepared, args)

    assert result["state"] == "review_pending"
    assert {item["target"] for item in result["variants"]} == {"max", "telegram"}
    assert {item["revision"] for item in result["variants"]} == {2}
    assert {item["media_sha256"] for item in result["variants"]} == {result["media_sha256"]}
    assert result["approvals"] == 0
    assert result["dispatches"] == 0
    assert result["publishable"] is False
    assert state["make_calls"] == 1
    assert len(state["revise_calls"]) == 2
    assert all(item.state == "review_pending" and item.revision == 2 for item in variant_rows.values())
    assert state["transport_calls"] == state["approval_calls"] == state["dispatch_calls"] == 0


@pytest.mark.parametrize(("failure", "error", "revised_count"), [
    ("readback_mismatch", "SOAK_TREND_VARIANT_READBACK_FAILED", 2),
    ("partial_update", "synthetic partial update", 1),
])
def test_prepare_reviewed_variants_fails_closed_without_retrying_after_partial_or_mismatched_readback(
    tmp_path, monkeypatch, failure, error, revised_count,
):
    hub, prepared, args, state, variant_rows = _prepare_orchestration_fixture(
        tmp_path, monkeypatch, failure=failure,
    )

    with pytest.raises(ValueError, match=error):
        variants.prepare_reviewed_variants(hub, prepared, args)

    assert state["make_calls"] == 1
    assert len(state["revise_calls"]) == 2
    assert sum(item.state == "review_pending" for item in variant_rows.values()) == revised_count
    assert state["transport_calls"] == state["approval_calls"] == state["dispatch_calls"] == 0
