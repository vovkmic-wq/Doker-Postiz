"""Offline safety tests for the A22 current-input manifest refresher."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

import a22n_candidate_manifest_refresh as refresh


ROOT = Path(__file__).resolve().parents[3]
PLATFORM = ROOT / "multifunctional-platform"
MANIFEST_PATH = PLATFORM / "deployment/e8/a22n-canonical-input-manifest.json"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_current_manifest_candidate_refresh_captures_all_declared_groups():
    original_bytes = MANIFEST_PATH.read_bytes()
    original = json.loads(original_bytes)
    candidate = refresh.build_candidate(original_bytes, ROOT)
    probe = candidate["offline_full_merge_probe"]
    provenance = probe["provenance"]

    assert candidate["status"] == "incomplete"
    assert candidate["production_acceptance_compose_inputs"]["status"] == "not_established"
    assert probe["status"] == "rendered_candidate_only_not_production_acceptance"
    assert probe["provenance"]["generated_compose_artifacts"] == original[
        "offline_full_merge_probe"
    ]["provenance"]["generated_compose_artifacts"]
    assert provenance["effective_config_sha256"] == original[
        "offline_full_merge_probe"
    ]["provenance"]["effective_config_sha256"]
    assert candidate["vm113_source_bundle_probe"] == original["vm113_source_bundle_probe"]

    for group, paths in refresh.HASH_GROUPS.items():
        records = provenance[group]
        assert [row["path"] for row in records] == list(paths)
        root = ROOT if group in refresh.ROOT_RELATIVE_GROUPS else PLATFORM
        for row in records:
            data = (root / row["path"]).read_bytes()
            assert row["sha256"] == _sha(data)
    assert probe["runtime_file_inputs"] == provenance["runtime_file_inputs"]
    assert [row["path"] for row in provenance["compose_inputs_in_order"][3:]] == list(
        refresh.COMPOSE_SOURCE_PATHS
    )
    for row in provenance["compose_inputs_in_order"][3:]:
        assert row["sha256"] == _sha((PLATFORM / row["path"]).read_bytes())


def _small_fixture(tmp_path, monkeypatch):
    groups = {
        "generator_inputs": ("profiles/generator.py",),
        "contract_artifacts": ("contracts/schema.json",),
        "profile_examples": ("profiles/examples/news.json",),
        "runtime_file_inputs": ("deployment/e8/runtime.py",),
        "source_contract_inputs": ("deployment/postiz-max/source.ts",),
        "image_evidence_inputs": ("deployment/e3/README.md",),
        "environment_inputs": ("pyproject.toml",),
    }
    compose_sources = ("deployment/e8/compose.yaml",)
    monkeypatch.setattr(refresh, "HASH_GROUPS", groups)
    monkeypatch.setattr(refresh, "COMPOSE_SOURCE_PATHS", compose_sources)

    manifest = json.loads(MANIFEST_PATH.read_bytes())
    probe = manifest["offline_full_merge_probe"]
    provenance = probe["provenance"]
    for group, paths in groups.items():
        provenance[group] = [{"path": path, "sha256": "0" * 64} for path in paths]
    probe["runtime_file_inputs"] = [
        {"path": path, "sha256": "0" * 64} for path in groups["runtime_file_inputs"]
    ]
    provenance["compose_inputs_in_order"] = copy.deepcopy(
        provenance["compose_inputs_in_order"][:3]
    ) + [{"kind": "source", "path": compose_sources[0], "sha256": "0" * 64}]

    for group, paths in groups.items():
        base = tmp_path if group in refresh.ROOT_RELATIVE_GROUPS else tmp_path / "multifunctional-platform"
        for path in paths:
            target = base / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(f"fixture:{group}:{path}".encode())
    for path in compose_sources:
        target = tmp_path / "multifunctional-platform" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"fixture:compose")
    return json.dumps(manifest).encode(), tmp_path


def test_candidate_refresh_rejects_missing_input(tmp_path, monkeypatch):
    manifest_bytes, root = _small_fixture(tmp_path, monkeypatch)
    (root / "multifunctional-platform/profiles/generator.py").unlink()
    with pytest.raises(refresh.RefreshError, match="INPUT_MISSING"):
        refresh.build_candidate(manifest_bytes, root)


def test_candidate_refresh_rejects_symlink_or_reparse_input(tmp_path, monkeypatch):
    manifest_bytes, root = _small_fixture(tmp_path, monkeypatch)
    target = root / "multifunctional-platform/profiles/generator.py"
    info = target.lstat()
    identity = (info.st_dev, info.st_ino)
    original = refresh._is_reparse
    monkeypatch.setattr(
        refresh,
        "_is_reparse",
        lambda value: (value.st_dev, value.st_ino) == identity or original(value),
    )
    with pytest.raises(refresh.RefreshError, match="INPUT_SYMLINK_FORBIDDEN"):
        refresh.build_candidate(manifest_bytes, root)


def test_candidate_refresh_rejects_reparse_platform_base(tmp_path, monkeypatch):
    manifest_bytes, root = _small_fixture(tmp_path, monkeypatch)
    platform_base = root / "multifunctional-platform"
    info = platform_base.lstat()
    identity = (info.st_dev, info.st_ino)
    original = refresh._is_reparse
    monkeypatch.setattr(
        refresh,
        "_is_reparse",
        lambda value: (value.st_dev, value.st_ino) == identity or original(value),
    )
    with pytest.raises(refresh.RefreshError, match="INPUT_SYMLINK_FORBIDDEN"):
        refresh.build_candidate(manifest_bytes, root)


def test_candidate_refresh_rejects_input_changed_after_capture(tmp_path, monkeypatch):
    manifest_bytes, root = _small_fixture(tmp_path, monkeypatch)
    target = root / "multifunctional-platform/profiles/generator.py"
    mutated = False

    def replace_after_read(path, content):
        nonlocal mutated
        if path == target and not mutated:
            target.write_bytes(content + b"-changed")
            mutated = True

    with pytest.raises(refresh.RefreshError, match="INPUT_CHANGED_DURING_CAPTURE"):
        refresh.build_candidate(manifest_bytes, root, after_read=replace_after_read)
    assert mutated


def test_candidate_refresh_rejects_extra_group_record(tmp_path, monkeypatch):
    manifest_bytes, root = _small_fixture(tmp_path, monkeypatch)
    manifest = json.loads(manifest_bytes)
    manifest["offline_full_merge_probe"]["provenance"]["generator_inputs"].append(
        {"path": "profiles/unexpected.py", "sha256": "0" * 64}
    )
    with pytest.raises(refresh.RefreshError, match="INPUT_INVENTORY_MISMATCH:generator_inputs"):
        refresh.build_candidate(json.dumps(manifest).encode(), root)


@pytest.mark.parametrize("exclude_47news", [False, True])
def test_candidate_refresh_render_test_can_use_candidate_manifest(tmp_path, monkeypatch, exclude_47news):
    import test_news_full_merge_inventory as full_merge

    candidate = refresh.build_candidate(MANIFEST_PATH.read_bytes(), ROOT)
    candidate_path = tmp_path / "candidate.json"
    candidate_path.write_text(json.dumps(candidate, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(full_merge, "_TEST_CANDIDATE_MANIFEST_PATH", candidate_path)
    render_receipt = full_merge._reviewed_candidate_render_receipt(candidate, exclude_47news=exclude_47news)
    monkeypatch.setattr(full_merge, "_TEST_CANDIDATE_RENDER_RECEIPT", render_receipt)
    # This is the existing full offline render assertion, exercised against the
    # candidate before changing the checked-in manifest.
    full_merge.test_synthetic_single_project_model_fixture_renders_but_is_not_production(
        tmp_path / "full-merge"
    )



def test_refresh_v6_inventory_pins_the_v7_prompt():
    candidate = refresh.build_candidate(MANIFEST_PATH.read_bytes(), ROOT)
    probe = candidate["offline_full_merge_probe"]
    current = probe["runtime_file_inputs"]
    assert current[-1]["path"] == "profiles/prompts/NEWS_RU_DRAFT_V7.md"
    assert current[-1]["sha256"] == _sha((PLATFORM / current[-1]["path"]).read_bytes())
    probe["runtime_file_inputs"] = probe["provenance"]["runtime_file_inputs"] = current[:-1]
    restored = refresh.build_candidate(json.dumps(candidate).encode(), ROOT)
    assert restored["offline_full_merge_probe"]["runtime_file_inputs"] == current


def test_candidate_refresh_rejects_mixed_runtime_inventories():
    historical = json.loads(MANIFEST_PATH.read_bytes())
    probe = historical["offline_full_merge_probe"]
    probe["runtime_file_inputs"].append({"path": refresh.V6_RUNTIME_ADDITIONS[0], "sha256": "0" * 64})
    with pytest.raises(refresh.RefreshError, match="INPUT_INVENTORY_MISMATCH:offline_runtime_file_inputs"):
        refresh.build_candidate(json.dumps(historical).encode(), ROOT)
    probe["provenance"]["runtime_file_inputs"] = probe["runtime_file_inputs"]
    with pytest.raises(refresh.RefreshError, match="INPUT_INVENTORY_MISMATCH:runtime_file_inputs"):
        refresh.build_candidate(json.dumps(historical).encode(), ROOT)



def test_candidate_render_receipt_rejects_unreviewed_compose_bytes():
    import test_news_full_merge_inventory as full_merge

    candidate = refresh.build_candidate(MANIFEST_PATH.read_bytes(), ROOT)
    altered = copy.deepcopy(candidate)
    altered["offline_full_merge_probe"]["provenance"]["compose_inputs_in_order"][-1]["sha256"] = "0" * 64
    with pytest.raises(AssertionError, match="unreviewed candidate Compose input"):
        full_merge._reviewed_candidate_render_receipt(altered)
