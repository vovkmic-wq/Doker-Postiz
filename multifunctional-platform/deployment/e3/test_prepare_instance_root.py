"""Offline contract checks for the exact-version E3 instance-root helper."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import prepare_instance_root as prep


def test_prepares_exact_01528_synthetic_runtime_tree(tmp_path):
    target = tmp_path / "instance-root"
    receipt = prep.prepare_instance_root("e3-synthetic", target)

    assert receipt["state"] == "verified"
    assert receipt["package_version"] == "0.15.28"
    assert receipt["source_archive_sha256"] == "7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab"
    assert receipt["source_count"] == 0
    assert receipt["target_count"] == 0
    assert receipt["migration_file_count"] >= 1
    assert receipt["schema_file_count"] >= 3
    assert (target / "alembic.ini").is_file()
    assert (target / "migrations/env.py").is_file()
    assert (target / "schemas/publishing.schema.json").is_file()
    assert json.loads((target / "config/sources.json").read_text(encoding="utf-8"))["sources"] == []
    publishing = json.loads((target / "config/publishing.json").read_text(encoding="utf-8"))
    assert publishing["postiz"] == {} and publishing["targets"] == [] and publishing["tasks"] == []
    assert {path.name for path in target.iterdir()} == {
        "TOPIC.md", "alembic.ini", "config", "data", "migrations", "schemas",
    }
    with pytest.raises(prep.PrepareError, match="E3_OUTPUT_NOT_EMPTY"):
        prep.prepare_instance_root("e3-synthetic", target)


def test_populates_an_existing_empty_mount_source_without_replacing_it(tmp_path):
    target = tmp_path / "empty-mounted-root"
    target.mkdir()
    receipt = prep.prepare_instance_root("e3-synthetic", target)
    assert receipt["state"] == "verified"
    assert (target / "schemas/publishing.schema.json").is_file()
    assert not any(path.name.startswith(".empty-mounted-root.e3-") for path in target.iterdir())


def test_refuses_legacy_source_checkout_output_and_invalid_instance_id():
    with pytest.raises(prep.PrepareError, match="E3_LEGACY_PROJECT_PATH_FORBIDDEN"):
        prep._check_target(Path("C:/script/multifunctional-platform"), "e3-synthetic")
    with pytest.raises(prep.PrepareError, match="E3_INSTANCE_ID_INVALID"):
        prep._check_target(Path("D:/safe/new-root"), "../old-project")


def test_reuse_manifest_pin_matches_e8_pin():
    module = prep._load_e8_source_bundle()
    prep._check_manifest(module)
    assert module.PINNED_SOURCE_RELATIVE == Path("data/platform-e0/source-snapshot.zip")
