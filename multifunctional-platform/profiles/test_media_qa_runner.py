"""Offline tests for the isolated, non-publishing media QA runner."""

import json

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
