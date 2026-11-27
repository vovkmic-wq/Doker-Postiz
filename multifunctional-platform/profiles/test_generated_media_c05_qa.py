"""Synthetic C05 read-back and media byte-QA handoff regressions."""

import base64
import io
import hashlib
import json
from pathlib import Path
import tempfile
import subprocess

from PIL import Image
import pytest

from artifact_store import AssetError, VolumeAssetStore
from generated_media_c05_qa import GeneratedMediaC05QAError, persist_and_inspect
from media_qa_runner import inspect
import media_qa_docker
from media_candidate_gate import verify_image_bytes
from media_qa_docker import make_executor


PREPARATION = {"subject": "media-writer", "read_scopes": ["preparation"],
               "write_scopes": ["preparation"]}


def _png(color=(20, 90, 140)):
    stream = io.BytesIO()
    Image.new("RGB", (32, 24), color=color).save(stream, format="PNG")
    return stream.getvalue()


def _validate(asset):
    assert asset["contract"] == "MediaAsset/v1"
    assert asset["rights"]["status"] == "unknown"
    assert asset["qa"] == "pending"


def _test_qa(record, content, width, height):
    candidate = {**record["asset"], "media_type": record["media_type"],
                 "byte_length": len(content), "width": width, "height": height}
    kind = "image" if record["metadata"]["kind"] == "photo" else "video"
    if kind == "video":
        candidate["duration_seconds"] = None
    with tempfile.TemporaryDirectory(prefix="test-media-qa-") as directory:
        root = Path(directory)
        (root / "candidate.json").write_text(
            json.dumps({"kind": kind, "candidate": candidate}), encoding="utf-8")
        (root / "asset.bin").write_bytes(content)
        return inspect(root)


def test_generated_media_is_finalized_read_back_then_byte_qa_and_replay(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    raw = _png()
    first = persist_and_inspect(store, PREPARATION, raw, instance_id="news-a",
                                request_id="req-1", width=32, height=24,
                                validate_contract=_validate, qa_executor=_test_qa)
    replay = persist_and_inspect(store, PREPARATION, raw, instance_id="news-a",
                                 request_id="req-1", width=32, height=24,
                                 validate_contract=_validate, qa_executor=_test_qa)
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
                            validate_contract=_validate, qa_executor=_test_qa)


def test_generated_media_rejects_unsupported_bytes(tmp_path):
    with pytest.raises(GeneratedMediaC05QAError, match="GENERATED_MEDIA_TYPE_REJECTED"):
        persist_and_inspect(VolumeAssetStore(tmp_path / "c05"), PREPARATION, b"abc",
                            instance_id="news-a", request_id="req-3", width=1,
                            height=1, validate_contract=_validate, qa_executor=_test_qa)


def test_generated_media_rejects_oversized_dimensions_before_c05_write(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    with pytest.raises(GeneratedMediaC05QAError, match="GENERATED_MEDIA_DIMENSIONS_INVALID"):
        persist_and_inspect(store, PREPARATION, _png(), instance_id="news-a",
                            request_id="req-4", width=40_001, height=1_000,
                            validate_contract=_validate, qa_executor=_test_qa)


def test_partial_journal_configuration_rejected_before_c05_side_effect():
    class MustNotWrite:
        def begin(self, *_args):
            pytest.fail("invalid journal arguments must fail before C05 begin")

    with pytest.raises(GeneratedMediaC05QAError, match="MEDIA_JOURNAL_CONFIGURATION_INVALID"):
        persist_and_inspect(MustNotWrite(), PREPARATION, _png(), instance_id="news-a",
                            request_id="req-invalid-journal", width=32, height=24,
                            validate_contract=_validate, qa_executor=_test_qa,
                            journal_connection=object())


def test_missing_isolated_qa_executor_rejected_before_c05_side_effect():
    class MustNotWrite:
        def begin(self, *_args):
            pytest.fail("missing QA executor must fail before C05 begin")

    with pytest.raises(GeneratedMediaC05QAError, match="MEDIA_QA_EXECUTOR_REQUIRED"):
        persist_and_inspect(MustNotWrite(), PREPARATION, _png(), instance_id="trend-media",
                            request_id="req-no-qa", width=32, height=24,
                            validate_contract=_validate, qa_executor=None)


def test_generated_media_rejects_unknown_begin_state(tmp_path):
    class InvalidBegin:
        def begin(self, *_args):
            return {"state": "unknown"}

    with pytest.raises(GeneratedMediaC05QAError, match="C05_BEGIN_RECEIPT_INVALID"):
        persist_and_inspect(InvalidBegin(), PREPARATION, _png(), instance_id="news-a",
                            request_id="req-5", width=32, height=24,
                            validate_contract=_validate, qa_executor=_test_qa)


def test_changed_bytes_for_same_request_conflict_instead_of_new_asset(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    persist_and_inspect(store, PREPARATION, _png(), instance_id="news-a",
                        request_id="same-request", width=32, height=24,
                        validate_contract=_validate, qa_executor=_test_qa)
    with pytest.raises(AssetError):
        persist_and_inspect(store, PREPARATION, _png((180, 20, 50)),
                            instance_id="news-a", request_id="same-request",
                            width=32, height=24, validate_contract=_validate,
                            qa_executor=_test_qa)


def test_lost_finalize_ack_replays_the_same_c05_asset_without_recreating_it(tmp_path):
    backing = VolumeAssetStore(tmp_path / "c05")
    content = _png()
    finalized = {}

    class LoseFirstAck:
        lost = False

        def begin(self, *args):
            return backing.begin(*args)

        def write_chunk(self, *args):
            return backing.write_chunk(*args)

        def finalize(self, *args):
            record = backing.finalize(*args)
            finalized["ref"] = record["asset"]
            if not self.lost:
                self.lost = True
                raise OSError("synthetic lost finalize ACK")
            return record

        def head(self, *args):
            return backing.head(*args)

        def read_chunk(self, *args):
            return backing.read_chunk(*args)

    adapter = LoseFirstAck()
    with pytest.raises(OSError):
        persist_and_inspect(adapter, PREPARATION, content, instance_id="news-a",
                            request_id="lost-finalize-ack", width=32, height=24,
                            validate_contract=_validate, qa_executor=_test_qa)
    replay = persist_and_inspect(adapter, PREPARATION, content, instance_id="news-a",
                                 request_id="lost-finalize-ack", width=32, height=24,
                                 validate_contract=_validate, qa_executor=_test_qa)
    assert replay["asset_ref"] == finalized["ref"]
    assert replay["readback_sha256"] == hashlib.sha256(content).hexdigest()


def test_corrupt_c05_readback_blocks_qa_and_journal(tmp_path):
    backing = VolumeAssetStore(tmp_path / "c05")
    content = _png()
    calls = []

    class CorruptReadback:
        def __getattr__(self, name):
            return getattr(backing, name)

        def read_chunk(self, principal, request):
            result = backing.read_chunk(principal, request)
            data = bytearray(base64.b64decode(result["data_base64"]))
            data[0] ^= 1
            result["data_base64"] = base64.b64encode(data).decode("ascii")
            return result

    with pytest.raises(GeneratedMediaC05QAError, match="C05_READBACK_INVALID"):
        persist_and_inspect(CorruptReadback(), PREPARATION, content,
                            instance_id="news-a", request_id="corrupt-readback",
                            width=32, height=24, validate_contract=_validate,
                            qa_executor=lambda *_args: calls.append("qa"))
    assert calls == []


def test_generated_media_uses_injected_qa_boundary_only_after_c05_readback(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    raw = _png()
    observed = {}

    def qa_boundary(record, exact_bytes, width, height):
        observed["asset"] = record["asset"]
        observed["bytes"] = exact_bytes
        candidate = {**record["asset"], "media_type": record["media_type"],
                     "byte_length": len(exact_bytes), "width": width, "height": height}
        qa_dir = tmp_path / "isolated-input"
        qa_dir.mkdir(exist_ok=True)
        (qa_dir / "candidate.json").write_text(
            json.dumps({"kind": "image", "candidate": candidate}), encoding="utf-8")
        (qa_dir / "asset.bin").write_bytes(exact_bytes)
        return inspect(qa_dir)

    result = persist_and_inspect(store, PREPARATION, raw, instance_id="news-a",
                                 request_id="req-6", width=32, height=24,
                                 validate_contract=_validate, qa_executor=qa_boundary)
    assert observed["bytes"] == raw
    assert observed["asset"] == result["asset_ref"]
    assert result["adapted"]["publishable"] is False


def test_generated_mp4_reuses_c05_and_video_byte_qa_contract(tmp_path):
    content = b"\x00\x00\x00\x18ftypisom" + b"synthetic-mp4-bytes"
    observed = {}

    def video_qa(record, exact_bytes, width, height):
        observed["record"] = record
        assert exact_bytes == content
        digest = hashlib.sha256(content).hexdigest()
        receipt = {"asset_id": record["asset"]["asset_id"],
                   "revision": record["asset"]["revision"], "sha256": digest,
                   "byte_length": len(content), "media_type": "video/mp4",
                   "duration_seconds": 1.0, "width": width, "height": height,
                   "has_audio": False, "decoded": True,
                   "frame_fingerprints": ["a" * 22] * 3, "flags": [],
                   "qa_version": "pinned-video-tools-adapter-v1", "elapsed_seconds": 0.1}
        return {"version": "media-byte-qa-v1", "kind": "video",
                "state": "video_bytes_verified", "publishable": False,
                "receipt": receipt,
                "receipt_sha256": hashlib.sha256(json.dumps(
                    receipt, sort_keys=True, separators=(",", ":")).encode()).hexdigest()}

    result = persist_and_inspect(
        VolumeAssetStore(tmp_path / "c05"), PREPARATION, content,
        instance_id="trend-video", request_id="video-1", width=320, height=180,
        validate_contract=_validate, qa_executor=video_qa,
    )
    assert observed["record"]["metadata"]["kind"] == "video"
    assert result["adapted"]["media_asset"]["mime_type"] == "video/mp4"
    assert result["adapted"]["media_asset"]["duration_ms"] == 1000
    assert result["adapted"]["publishable"] is False


def test_c05_readback_flows_into_the_isolated_docker_boundary(tmp_path, monkeypatch):
    store = VolumeAssetStore(tmp_path / "c05")
    raw = _png()
    seen = {}
    state = {}
    image_id = "sha256:" + "b" * 64
    container_id = "d" * 64
    monkeypatch.setattr(media_qa_docker, "_host_identity", lambda: (1234, 1234))

    def fake_run(command, **kwargs):
        if command[3:5] == ["context", "inspect"]:
            return subprocess.CompletedProcess(command, 0, stdout="unix:///var/run/docker.sock\n", stderr="")
        if command[3:5] == ["image", "inspect"]:
            return subprocess.CompletedProcess(command, 0, stdout=image_id + "\n", stderr="")
        if command[3] == "create":
            source = command[command.index("--mount") + 1].split(",src=", 1)[1].split(",dst=", 1)[0]
            state["source"] = Path(source)
            state["command"] = command
            return subprocess.CompletedProcess(command, 0, stdout=container_id + "\n", stderr="")
        if command[3] == "start":
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if command[3:8] == ["exec", container_id, "/opt/venv/bin/python", "-m", "media_qa_runner"]:
            source = state["source"]
            envelope = json.loads((source / "candidate.json").read_text(encoding="utf-8"))
            mounted = (source / "asset.bin").read_bytes()
            seen["candidate"] = envelope["candidate"]
            seen["bytes"] = mounted
            qa = verify_image_bytes(envelope["candidate"], mounted)
            receipt = {"version": "media-byte-qa-v1", "kind": "image",
                       "state": qa["state"], "publishable": False,
                       "receipt": qa["receipt"], "receipt_sha256": qa["receipt_sha256"]}
            state["receipt"] = json.dumps(receipt).encode("utf-8")
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if command[3:7] == ["exec", container_id, "/opt/venv/bin/python", "-c"]:
            return subprocess.CompletedProcess(command, 0, stdout=state["receipt"], stderr=b"")
        if command[3] == "rm":
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        pytest.fail("unexpected Docker CLI command")

    monkeypatch.setattr(media_qa_docker.subprocess, "run", fake_run)
    result = persist_and_inspect(
        store, PREPARATION, raw, instance_id="news-docker", request_id="req-7",
        width=32, height=24, validate_contract=_validate,
        qa_executor=make_executor(image_id=image_id, validate_contract=_validate),
    )
    assert seen["bytes"] == raw
    assert seen["candidate"]["asset_id"] == result["asset_ref"]["asset_id"]
    assert seen["candidate"]["revision"] == result["asset_ref"]["revision"]
    assert seen["candidate"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert result["adapted"]["publishable"] is False
