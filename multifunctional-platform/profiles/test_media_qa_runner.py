"""Offline tests for the isolated, non-publishing media QA runner."""

import json
import os

import pytest

import media_qa_runner
from media_candidate_gate import MediaCandidateError


def test_runner_caps_input_and_never_overwrites_existing_receipt(tmp_path, monkeypatch):
    source = tmp_path / "input"
    output = tmp_path / "output"
    source.mkdir()
    (source / "candidate.json").write_text('{"kind":"image","candidate":{}}', encoding="utf-8")
    (source / "asset.bin").write_bytes(b"synthetic-image")
    monkeypatch.setattr(
        media_qa_runner,
        "verify_image_bytes",
        lambda candidate, content, **kwargs: {
            "state": "image_bytes_verified",
            "receipt": {"byte_length": len(content)},
            "receipt_sha256": "c" * 64,
        },
    )

    result = media_qa_runner.run(source, output)
    saved = json.loads((output / "qa-receipt.json").read_text(encoding="utf-8"))
    assert result == {"state": "image_bytes_verified", "receipt_sha256": "c" * 64}
    assert saved["publishable"] is False
    with pytest.raises(MediaCandidateError, match="MEDIA_RECEIPT_ALREADY_EXISTS"):
        media_qa_runner.run(source, output)


def test_runner_rejects_malformed_or_unsupported_candidate_before_qa(tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    (source / "candidate.json").write_text('{"kind":"audio","candidate":{}}', encoding="utf-8")
    (source / "asset.bin").write_bytes(b"x")
    monkeypatch.setattr(
        media_qa_runner,
        "verify_image_bytes",
        lambda *args, **kwargs: pytest.fail("QA must not run for unsupported media"),
    )
    with pytest.raises(MediaCandidateError, match="MEDIA_KIND_UNSUPPORTED"):
        media_qa_runner.inspect(source)


def test_runner_rejects_non_regular_input_file(tmp_path):
    source = tmp_path / "input"
    source.mkdir()
    (source / "candidate.json").mkdir()
    with pytest.raises(MediaCandidateError, match="MEDIA_INPUT_READ_FAILED"):
        media_qa_runner.inspect(source)


def test_receipt_write_failure_leaves_no_final_file_or_temporary_artifact(tmp_path, monkeypatch):
    output = tmp_path / "output"
    original_fsync = os.fsync

    def fail_fsync(_descriptor):
        raise OSError("synthetic fsync failure")

    monkeypatch.setattr(media_qa_runner.os, "fsync", fail_fsync)
    with pytest.raises(MediaCandidateError, match="MEDIA_RECEIPT_WRITE_FAILED"):
        media_qa_runner.write_receipt(output, {"state": "verified"})

    assert not (output / "qa-receipt.json").exists()
    assert list(output.iterdir()) == []

    monkeypatch.setattr(media_qa_runner.os, "fsync", original_fsync)
    path = media_qa_runner.write_receipt(output, {"state": "verified"})
    assert json.loads(path.read_text(encoding="utf-8")) == {"state": "verified"}


def test_receipt_publish_failure_cleans_temporary_file_and_preserves_existing(tmp_path, monkeypatch):
    output = tmp_path / "output"
    output.mkdir()
    destination = output / "qa-receipt.json"
    destination.write_text("prior receipt", encoding="utf-8")

    def fail_link(_source, _destination):
        raise OSError("synthetic link failure")

    monkeypatch.setattr(media_qa_runner.os, "link", fail_link)
    with pytest.raises(MediaCandidateError, match="MEDIA_RECEIPT_WRITE_FAILED"):
        media_qa_runner.write_receipt(output, {"state": "verified"})
    assert destination.read_text(encoding="utf-8") == "prior receipt"
    assert list(output.iterdir()) == [destination]


def test_receipt_cleanup_failure_keeps_successful_final_receipt_unambiguous(tmp_path, monkeypatch):
    output = tmp_path / "output"
    original_unlink = type(output).unlink

    def fail_temporary_cleanup(path, *args, **kwargs):
        if path.name.startswith(".qa-receipt-"):
            raise OSError("synthetic cleanup failure")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(type(output), "unlink", fail_temporary_cleanup)
    result = media_qa_runner.write_receipt(output, {"state": "verified"})

    assert result == output / "qa-receipt.json"
    assert json.loads(result.read_text(encoding="utf-8")) == {"state": "verified"}
    assert len(list(output.glob(".qa-receipt-*.tmp"))) == 1
