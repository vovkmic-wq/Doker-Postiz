"""Safety gates for the pinned llama.cpp runtime image builder."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "llama-runtime-context"))
from verify_runtime import install  # noqa: E402


def test_unapproved_candidate_is_rejected_before_asset_access(tmp_path):
    lock = tmp_path / "runtime.lock.json"
    lock.write_text(json.dumps({"approved_for_execution": False}), encoding="utf-8")

    with pytest.raises(ValueError, match="not approved for execution"):
        install(tmp_path / "not-present.tar.gz", tmp_path / "not-present.deb", lock,
                tmp_path / "runtime")


@pytest.mark.parametrize("value", [None, 0, "true", "approved"])
def test_missing_or_non_boolean_approval_is_rejected(tmp_path, value):
    lock = tmp_path / "runtime.lock.json"
    lock.write_text(json.dumps({"approved_for_execution": value}), encoding="utf-8")

    with pytest.raises(ValueError, match="not approved for execution"):
        install(tmp_path / "not-present.tar.gz", tmp_path / "not-present.deb", lock,
                tmp_path / "runtime")
