"""Reject incomplete or mutable model artifact pins."""

import json
from pathlib import Path
import re


LOCK = Path(__file__).with_name("models.lock.json")


def test_model_artifact_lock_has_exact_revisions_and_hashes():
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    assert lock["schema_version"] == 1
    assert lock["vm113_staged"] is True
    assert lock["vm113_staging_verified_on"] == "2026-11-27"
    assert lock["inference_approved"] is False
    assert set(lock["artifacts"]) == {
        "qwen35-9b", "ministral3-8b-abliterated-k2200", "hy-mt2-7b-q8"}
    for artifact in lock["artifacts"].values():
        assert re.fullmatch(r"[0-9a-f]{40}", artifact["revision"])
        assert re.fullmatch(r"[0-9a-f]{64}", artifact["sha256"])
        assert artifact["size_bytes"] > 0
        assert artifact["license"] == "apache-2.0"
        receipt = artifact["vm113_synthetic_completion"]
        assert re.fullmatch(r"sha256:[0-9a-f]{64}", receipt["image_id"])
        for field in ("intent_sha256", "completion_sha256"):
            assert re.fullmatch(r"[0-9a-f]{64}", receipt[field])
