"""Host-side invocation tests for the isolated pinned media QA image."""

import hashlib
import io
import json
from pathlib import Path
import subprocess

from PIL import Image
import pytest

import media_qa_docker
from media_candidate_gate import verify_image_bytes
from media_qa_docker import MediaQADockerError, run_isolated


IMAGE_ID = "sha256:" + "a" * 64


def _asset():
    stream = io.BytesIO()
    Image.new("RGB", (20, 12), (60, 80, 100)).save(stream, "PNG")
    content = stream.getvalue()
    digest = hashlib.sha256(content).hexdigest()
    record = {"asset": {"asset_id": "asset-1", "revision": 1, "sha256": digest},
              "byte_length": len(content), "media_type": "image/png",
              "metadata": {"kind": "photo", "scope": "preparation", "privacy": "internal",
                           "rights_evidence": []}, "metadata_revision": 1,
              "integrity": "verified", "receipt_id": "receipt-1",
              "finalized_at": "2026-11-27T10:00:00Z"}
    return record, content


def _video_asset():
    content = b"\x00\x00\x00\x18ftypisom" + b"synthetic-video"
    digest = hashlib.sha256(content).hexdigest()
    record = {"asset": {"asset_id": "video-1", "revision": 1, "sha256": digest},
              "byte_length": len(content), "media_type": "video/mp4",
              "metadata": {"kind": "video", "scope": "preparation", "privacy": "internal",
                           "rights_evidence": []}, "metadata_revision": 1,
              "integrity": "verified", "receipt_id": "receipt-video",
              "finalized_at": "2026-11-27T10:00:00Z"}
    return record, content


def _validate(asset):
    assert asset["contract"] == "MediaAsset/v1"


def test_runs_exact_image_id_with_isolated_docker_flags_and_binds_receipt(tmp_path, monkeypatch):
    record, content = _asset()
    calls = []
    source_state = {}
    container_id = "c" * 64
    monkeypatch.setattr(media_qa_docker, "_host_identity", lambda: (1234, 1234))

    def fake_run(command, **kwargs):
        calls.append(command)
        if command[3:5] == ["context", "inspect"]:
            return subprocess.CompletedProcess(command, 0, stdout="unix:///var/run/docker.sock\n", stderr="")
        if command[3:5] == ["image", "inspect"]:
            return subprocess.CompletedProcess(command, 0, stdout=IMAGE_ID + "\n", stderr="")
        if command[3] == "create":
            mount_in = command[command.index("--mount") + 1]
            source_state["input"] = Path(mount_in.split(",src=", 1)[1].split(",dst=", 1)[0])
            source_state["command"] = command
            return subprocess.CompletedProcess(command, 0, stdout=container_id + "\n", stderr="")
        if command[3] == "start":
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if command[3] == "exec" and "-m" in command:
            input_path = source_state["input"]
            envelope = json.loads((input_path / "candidate.json").read_text())
            raw = (input_path / "asset.bin").read_bytes()
            if envelope["kind"] == "image":
                qa = verify_image_bytes(envelope["candidate"], raw)
                receipt, state, kind = qa["receipt"], qa["state"], "image"
            else:
                candidate = envelope["candidate"]
                receipt = {key: candidate[key] for key in
                           ("asset_id", "revision", "sha256", "byte_length", "media_type")}
                receipt.update({"duration_seconds": 1.0, "width": 640, "height": 360,
                                "has_audio": False, "decoded": True,
                                "frame_fingerprints": ["a" * 22] * 3, "flags": [],
                                "qa_version": "pinned-video-tools-adapter-v1",
                                "elapsed_seconds": 0.1})
                state, kind = "video_bytes_verified", "video"
            result = {"version": "media-byte-qa-v1", "kind": kind,
                      "state": state, "publishable": False,
                      "receipt": receipt,
                      "receipt_sha256": hashlib.sha256(json.dumps(
                          receipt, sort_keys=True, separators=(",", ":")).encode()).hexdigest()}
            source_state["receipt_bytes"] = json.dumps(result).encode()
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if command[3] == "exec" and "-c" in command:
            assert "262145" in command[-1] and "O_NOFOLLOW" in command[-1]
            return subprocess.CompletedProcess(command, 0, stdout=source_state["receipt_bytes"], stderr=b"")
        if command[3] == "rm":
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        pytest.fail("unexpected Docker CLI command")

    monkeypatch.setattr(media_qa_docker.subprocess, "run", fake_run)
    result = run_isolated(image_id=IMAGE_ID, c05_record=record, content=content,
                          width=20, height=12, validate_contract=_validate)
    command = source_state["command"]
    assert [cmd[3] for cmd in calls][-5:] == ["create", "start", "exec", "exec", "rm"]
    assert "--rm" in command and command[command.index("--entrypoint") + 1] == "/bin/sleep"
    assert "--network=none" in command and "--read-only" in command
    assert "--cap-drop=ALL" in command and "--pull=never" in command
    assert any(item.startswith("--tmpfs") for item in command)
    assert not any("/run/output" in item and item.startswith("type=bind") for item in command)
    assert any(item.startswith("--user=1234:1234") for item in command)
    assert result["adapted"]["publishable"] is False
    assert result["adapted"]["media_asset"]["qa"] == "pending"
    assert result["adapted"]["media_asset"]["rights"]["status"] == "unknown"


def test_rejects_mutable_or_nonmatching_image_identity_before_run(monkeypatch):
    monkeypatch.setattr(media_qa_docker.subprocess, "run", lambda *args, **kwargs:
                        pytest.fail("invalid image reference must fail before Docker"))
    record, content = _asset()
    with pytest.raises(MediaQADockerError, match="MEDIA_QA_CONFIGURATION_INVALID"):
        run_isolated(image_id="max-postiz-media-qa:0.15.28", c05_record=record,
                     content=content, width=20, height=12, validate_contract=_validate)


def test_rejects_remote_default_context_before_any_container_operation(monkeypatch):
    monkeypatch.setattr(media_qa_docker, "_host_identity", lambda: (1234, 1234))
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0,
                                           stdout="ssh://operator@remote-host\n", stderr="")

    monkeypatch.setattr(media_qa_docker.subprocess, "run", fake_run)
    record, content = _asset()
    with pytest.raises(MediaQADockerError, match="MEDIA_QA_REMOTE_DOCKER_REJECTED"):
        run_isolated(image_id=IMAGE_ID, c05_record=record, content=content,
                     width=20, height=12, validate_contract=_validate)
    assert len(calls) == 1


def test_video_media_uses_the_same_constrained_docker_boundary(tmp_path, monkeypatch):
    record, content = _video_asset()
    monkeypatch.setattr(media_qa_docker, "_host_identity", lambda: (1234, 1234))
    state = {}

    def fake_run(command, **kwargs):
        if command[3:5] == ["context", "inspect"]:
            return subprocess.CompletedProcess(command, 0, stdout="unix:///var/run/docker.sock\n", stderr="")
        if command[3:5] == ["image", "inspect"]:
            return subprocess.CompletedProcess(command, 0, stdout=IMAGE_ID + "\n", stderr="")
        if command[3] == "create":
            source = command[command.index("--mount") + 1].split(",src=", 1)[1].split(",dst=", 1)[0]
            state["source"] = Path(source)
            return subprocess.CompletedProcess(command, 0, stdout="e" * 64 + "\n", stderr="")
        if command[3] == "start":
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if command[3] == "exec" and "-m" in command:
            envelope = json.loads((state["source"] / "candidate.json").read_text())
            assert envelope["kind"] == "video"
            assert (state["source"] / "asset.bin").read_bytes() == content
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if command[3] == "exec" and "-c" in command:
            candidate = json.loads((state["source"] / "candidate.json").read_text())["candidate"]
            receipt = {key: candidate[key] for key in
                       ("asset_id", "revision", "sha256", "byte_length", "media_type")}
            receipt.update({"duration_seconds": 1.0, "width": 640, "height": 360,
                            "has_audio": False, "decoded": True,
                            "frame_fingerprints": ["a" * 22] * 3, "flags": [],
                            "qa_version": "pinned-video-tools-adapter-v1", "elapsed_seconds": 0.1})
            qa = {"version": "media-byte-qa-v1", "kind": "video",
                  "state": "video_bytes_verified", "publishable": False,
                  "receipt": receipt, "receipt_sha256": hashlib.sha256(json.dumps(
                      receipt, sort_keys=True, separators=(",", ":")).encode()).hexdigest()}
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps(qa).encode(), stderr=b"")
        if command[3] == "rm":
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        pytest.fail("unexpected Docker CLI command")

    monkeypatch.setattr(media_qa_docker.subprocess, "run", fake_run)
    result = run_isolated(image_id=IMAGE_ID, c05_record=record, content=content,
                          width=640, height=360, validate_contract=_validate)
    assert result["qa_result"]["kind"] == "video"
    assert result["adapted"]["media_asset"]["duration_ms"] == 1000
    assert result["adapted"]["publishable"] is False


def test_rejects_oversized_receipt_and_still_removes_container(monkeypatch):
    record, content = _asset()
    monkeypatch.setattr(media_qa_docker, "_host_identity", lambda: (1234, 1234))
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if command[3:5] == ["context", "inspect"]:
            return subprocess.CompletedProcess(command, 0, stdout="unix:///var/run/docker.sock\n", stderr="")
        if command[3:5] == ["image", "inspect"]:
            return subprocess.CompletedProcess(command, 0, stdout=IMAGE_ID + "\n", stderr="")
        if command[3] == "create":
            return subprocess.CompletedProcess(command, 0, stdout="f" * 64 + "\n", stderr="")
        if command[3] == "exec" and "-c" in command:
            return subprocess.CompletedProcess(command, 0, stdout=b"x" * (256 * 1024 + 1), stderr=b"")
        if command[3] in {"start", "exec"}:
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if command[3] == "rm":
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        pytest.fail("unexpected Docker CLI command")

    monkeypatch.setattr(media_qa_docker.subprocess, "run", fake_run)
    with pytest.raises(MediaQADockerError, match="MEDIA_QA_RECEIPT_INVALID"):
        run_isolated(image_id=IMAGE_ID, c05_record=record, content=content,
                     width=20, height=12, validate_contract=_validate)
    assert calls[-1][3] == "rm"


def test_rejects_unusual_receipt_file_and_still_removes_container(monkeypatch):
    record, content = _asset()
    monkeypatch.setattr(media_qa_docker, "_host_identity", lambda: (1234, 1234))
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if command[3:5] == ["context", "inspect"]:
            return subprocess.CompletedProcess(command, 0, stdout="unix:///var/run/docker.sock\n", stderr="")
        if command[3:5] == ["image", "inspect"]:
            return subprocess.CompletedProcess(command, 0, stdout=IMAGE_ID + "\n", stderr="")
        if command[3] == "create":
            return subprocess.CompletedProcess(command, 0, stdout="d" * 64 + "\n", stderr="")
        if command[3] == "exec" and "-c" in command:
            assert "S_ISREG" in command[-1] and "O_NOFOLLOW" in command[-1]
            raise subprocess.CalledProcessError(3, command)
        if command[3] in {"start", "exec"}:
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if command[3] == "rm":
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        pytest.fail("unexpected Docker CLI command")

    monkeypatch.setattr(media_qa_docker.subprocess, "run", fake_run)
    with pytest.raises(MediaQADockerError, match="MEDIA_QA_RECEIPT_INVALID"):
        run_isolated(image_id=IMAGE_ID, c05_record=record, content=content,
                     width=20, height=12, validate_contract=_validate)
    assert calls[-1][3] == "rm"
