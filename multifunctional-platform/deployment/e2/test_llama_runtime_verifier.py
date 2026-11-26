"""Safety gates for the pinned llama.cpp runtime image builder."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "llama-runtime-context"))
from verify_runtime import install, load_approved_lock  # noqa: E402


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


def test_provenance_mismatch_is_rejected_even_if_approval_flag_is_true(tmp_path):
    lock = tmp_path / "runtime.lock.json"
    lock.write_text(json.dumps({
        "approved_for_execution": True,
        "attestation_verified": True,
        "release_tag_matches_attestation_source": False,
        "release_tag_commit": "a" * 40,
        "attestation_source_commit": "b" * 40,
    }), encoding="utf-8")

    with pytest.raises(ValueError, match="provenance is not approved"):
        load_approved_lock(lock)


def test_runtime_dockerfile_checks_lock_before_copying_unapproved_archive():
    dockerfile = Path(__file__).with_name("llama-runtime-context") / "Dockerfile"
    text = dockerfile.read_text(encoding="utf-8")
    assert text.index("--check-lock") < text.index("COPY llama-b12711-bin-ubuntu-x64.tar.gz")


@pytest.mark.parametrize("dockerfile", [
    "Dockerfile.madlad", "Dockerfile.supervisor", "Dockerfile.recovery-test",
    "llama-runtime-context/Dockerfile",
])
def test_every_e2_image_rejects_non_01528_base_before_adding_payload(dockerfile):
    path = Path(__file__).parent / dockerfile
    text = path.read_text(encoding="utf-8")
    guard = ("importlib.metadata as m, max_postiz_agent as p; "
             "assert p.__version__ == '0.15.28'; "
             "assert m.version('max-postiz-agent') == '0.15.28'")
    assert guard in text
    assert text.index(guard) < text.index("COPY ")
