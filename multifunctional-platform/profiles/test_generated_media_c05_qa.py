"""Synthetic C05 read-back and media byte-QA handoff regressions."""

import io

from PIL import Image
import pytest

from artifact_store import AssetError, VolumeAssetStore
from generated_media_c05_qa import GeneratedMediaC05QAError, persist_and_inspect


PREPARATION = {"subject": "media-writer", "read_scopes": ["preparation"],
               "write_scopes": ["preparation"]}


def _png():
    stream = io.BytesIO()
    Image.new("RGB", (32, 24), color=(20, 90, 140)).save(stream, format="PNG")
    return stream.getvalue()


def _validate(asset):
    assert asset["contract"] == "MediaAsset/v1"
    assert asset["rights"]["status"] == "unknown"
    assert asset["qa"] == "pending"


def test_generated_media_is_finalized_read_back_then_byte_qa_and_replay(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    raw = _png()
    first = persist_and_inspect(store, PREPARATION, raw, instance_id="news-a",
                                request_id="req-1", width=32, height=24,
                                validate_contract=_validate)
    replay = persist_and_inspect(store, PREPARATION, raw, instance_id="news-a",
                                 request_id="req-1", width=32, height=24,
                                 validate_contract=_validate)
    assert first["asset_ref"] == replay["asset_ref"]
    assert first["readback_sha256"] == first["qa_result"]["receipt"]["sha256"]
    assert first["adapted"]["publishable"] is False
    assert first["adapted"]["media_asset"]["rights"]["status"] == "unknown"
    assert first["adapted"]["media_asset"]["qa"] == "pending"


def test_generated_media_c05_scope_is_enforced(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    outsider = {"subject": "outsider", "read_scopes": [], "write_scopes": []}
    with pytest.raises(AssetError, match="ACCESS_DENIED"):
        persist_and_inspect(store, outsider, _png(), instance_id="news-a",
                            request_id="req-2", width=32, height=24,
                            validate_contract=_validate)


def test_generated_media_rejects_unsupported_bytes(tmp_path):
    with pytest.raises(GeneratedMediaC05QAError, match="GENERATED_MEDIA_TYPE_REJECTED"):
        persist_and_inspect(VolumeAssetStore(tmp_path / "c05"), PREPARATION, b"abc",
                            instance_id="news-a", request_id="req-3", width=1,
                            height=1, validate_contract=_validate)


def test_generated_media_rejects_oversized_dimensions_before_c05_write(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    with pytest.raises(GeneratedMediaC05QAError, match="GENERATED_MEDIA_INPUT_INVALID"):
        persist_and_inspect(store, PREPARATION, _png(), instance_id="news-a",
                            request_id="req-4", width=40_001, height=1_000,
                            validate_contract=_validate)


def test_generated_media_rejects_unknown_begin_state(tmp_path):
    class InvalidBegin:
        def begin(self, *_args):
            return {"state": "unknown"}

    with pytest.raises(GeneratedMediaC05QAError, match="C05_BEGIN_RECEIPT_INVALID"):
        persist_and_inspect(InvalidBegin(), PREPARATION, _png(), instance_id="news-a",
                            request_id="req-5", width=32, height=24,
                            validate_contract=_validate)
