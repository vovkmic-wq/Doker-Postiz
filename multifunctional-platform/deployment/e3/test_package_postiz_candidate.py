"""Offline safety checks for the Postiz test-only bundle builder."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

import package_postiz_candidate as bundle


def _set_project_root(monkeypatch, tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "project"
    output_root = project / "data" / "check-runs"
    output_root.mkdir(parents=True)
    monkeypatch.setattr(bundle, "PROJECT_ROOT", project)
    monkeypatch.setattr(bundle, "SAFE_OUTPUT_ROOT", output_root)
    return project, output_root


def test_existing_destination_is_refused_without_replacing_contents(monkeypatch, tmp_path):
    _, output_root = _set_project_root(monkeypatch, tmp_path)
    destination = output_root / "bundle"
    destination.mkdir()
    sentinel = destination / "sentinel.txt"
    sentinel.write_text("keep", encoding="utf-8")
    monkeypatch.setattr(bundle, "_checked_source_root", lambda _source: "pinned")

    with pytest.raises(ValueError, match="E3_BUNDLE_OUTPUT_ALREADY_EXISTS"):
        bundle.create_bundle(tmp_path / "source", destination)

    assert sentinel.read_text(encoding="utf-8") == "keep"
    assert list(destination.iterdir()) == [sentinel]


def test_output_outside_ignored_root_is_refused(monkeypatch, tmp_path):
    _, output_root = _set_project_root(monkeypatch, tmp_path)
    monkeypatch.setattr(bundle, "_checked_source_root", lambda _source: "pinned")

    with pytest.raises(ValueError, match="E3_BUNDLE_OUTPUT_OUTSIDE_IGNORED_DATA"):
        bundle.create_bundle(tmp_path / "source", tmp_path / "outside")

    assert not (tmp_path / "outside").exists()
    assert output_root.is_dir()


def test_adapter_allowlist_comes_from_committed_dockerfile(monkeypatch):
    monkeypatch.setattr(
        bundle,
        "_git_show",
        lambda path: b"COPY committed-adapter.ts /app/adapter.ts\n",
    )

    names = bundle._committed_source_files()

    assert "committed-adapter.ts" in names
    assert "Dockerfile.production" in names
    assert "dirty-adapter.ts" not in names
    assert "migrations/2.26.0/run_disposable_migration.py" in names
    assert "migrations/2.26.0/disposable-migration-receipt.schema.json" in names
    assert "migrations/2.26.0/disposable-target-identity.schema.json" in names


def test_reparse_component_in_output_root_is_refused(monkeypatch, tmp_path):
    project = tmp_path / "project"
    data = project / "data"
    data.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    output_root = data / "check-runs"
    if os.name == "nt":
        result = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(output_root), str(outside)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            pytest.skip(f"directory junctions are unavailable: {result.stderr}")
    else:
        try:
            output_root.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"directory symlinks are unavailable: {exc}")
    monkeypatch.setattr(bundle, "PROJECT_ROOT", project)
    monkeypatch.setattr(bundle, "SAFE_OUTPUT_ROOT", output_root)

    with pytest.raises(ValueError, match="E3_BUNDLE_OUTPUT_PATH_INVALID"):
        bundle._check_output_path(output_root / "bundle")
