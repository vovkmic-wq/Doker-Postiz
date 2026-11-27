from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


SPEC = importlib.util.spec_from_file_location(
    "postiz_paused_readback", Path(__file__).with_name("postiz_paused_readback.py"))
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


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
