from __future__ import annotations

from datetime import datetime, timezone
import importlib.util
from pathlib import Path

import pytest


SPEC = importlib.util.spec_from_file_location(
    "postiz_paused_readback", Path(__file__).with_name("postiz_paused_readback.py"))
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


@pytest.mark.parametrize("change", [None, "id", "state", "integration", "content", "publishDate", "invalid-date"])
def test_draft_recovery_pins_the_application_record(change):
    scheduled = datetime(2026, 12, 31, 12, tzinfo=timezone.utc)
    record = {"id": "fixture-post", "state": "DRAFT", "integration": {"id": "fixture-target"},
              "content": "Fixture", "publishDate": "2026-12-31T12:00:00.000Z", "image": []}
    if change == "invalid-date":
        record["publishDate"] = "2026-12-31T12:00:00"
    elif change:
        record[change] = "changed"

    class Postiz:
        def get_post_fresh(self, post_id):
            assert post_id == "fixture-post"
            return record

    def fingerprint():
        return MODULE.draft_recovery_fingerprint(
            Postiz(), post_id="fixture-post", integration_id="fixture-target",
            expected_content="Fixture", expected_date=scheduled,
        )

    if change is not None:
        with pytest.raises(ValueError, match="E8_POSTIZ_DRAFT_RECOVERY_MISMATCH"):
            fingerprint()
    else:
        original = fingerprint()
        record["image"].append({"path": "/uploads/replaced.png"})
        assert fingerprint() != original


def sample():
    record = {"instance_id": "e3-news", "revision": "revision-news-1", "config": {
        "instance_id": "e3-news", "profile": "news", "state": "paused",
        "approval": {"mode": "manual"}, "sources": [],
        "publication": {"targets": []}}}
    return record, {"state": "paused", "source_ids": []}, []


def test_readback_allows_only_empty_paused_manual_profile():
    output = MODULE.validate_readback("e3-news", *sample())
    assert output["state"] == "safe_to_start_postiz"
    assert output["http_mutations"] == 0
    assert output["target_bindings"] == 0


@pytest.mark.parametrize("change", ["active", "approval", "sources", "targets", "activation", "bindings"])
def test_readback_blocks_non_paused_or_bound_state(change):
    record, activation, bindings = sample()
    if change == "active":
        record["config"]["state"] = "active"
    elif change == "approval":
        record["config"]["approval"]["mode"] = "automatic"
    elif change == "sources":
        record["config"]["sources"].append({"id": "synthetic"})
    elif change == "targets":
        record["config"]["publication"]["targets"].append({"id": "synthetic"})
    elif change == "activation":
        activation["state"] = "active"
    else:
        bindings.append({"platform": "max", "target_id": "synthetic"})
    with pytest.raises(ValueError):
        MODULE.validate_readback("e3-news", record, activation, bindings)
