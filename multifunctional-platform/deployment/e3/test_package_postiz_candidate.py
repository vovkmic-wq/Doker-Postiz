"""Offline safety checks for the Postiz test-only bundle builder."""

from __future__ import annotations

import json
import os
import subprocess
import tarfile
from pathlib import Path

import pytest

import package_postiz_candidate as bundle


def _git(root, *args):
    return subprocess.check_output(
        ["git", "-C", str(root), "-c", "user.name=E3 fixture",
         "-c", "user.email=fixture@example.invalid", *args],
    ).decode().strip()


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
        lambda _commit, _path: b"COPY committed-adapter.ts /app/adapter.ts\n",
    )

    names = bundle._committed_source_files("a" * 40)

    assert "committed-adapter.ts" in names
    assert "Dockerfile.production" in names
    assert "dirty-adapter.ts" not in names
    assert "migrations/2.26.0/run_disposable_migration.py" in names
    assert "migrations/2.26.0/disposable-migration-receipt.schema.json" in names
    assert "migrations/2.26.0/disposable-target-identity.schema.json" in names


def test_head_change_cannot_mix_adapter_bytes_and_receipt(monkeypatch, tmp_path):
    project, output_root = _set_project_root(monkeypatch, tmp_path)
    monkeypatch.setattr(bundle, "SUPPORT_FILES", ())
    _git(project, "init", "-q")
    adapter = project / "deployment" / "postiz-max"
    adapter.mkdir(parents=True)
    (adapter / "Dockerfile.production").write_bytes(b"COPY adapter.ts /app/adapter.ts\n")
    source_file = adapter / "adapter.ts"
    source_file.write_bytes(b"first revision")
    _git(project, "add", "deployment")
    _git(project, "commit", "-qm", "first")
    first = _git(project, "rev-parse", "HEAD")
    source_file.write_bytes(b"second revision")
    _git(project, "commit", "-qam", "second")
    second = _git(project, "rev-parse", "HEAD")
    _git(project, "switch", "--detach", "-q", first)

    upstream = tmp_path / "upstream"
    upstream.mkdir()
    _git(upstream, "init", "-q")
    (upstream / "README.md").write_bytes(b"synthetic upstream fixture")
    _git(upstream, "add", "README.md")
    _git(upstream, "commit", "-qm", "fixture")
    _git(upstream, "tag", "v2.26.0")
    monkeypatch.setattr(bundle, "UPSTREAM_COMMIT", _git(upstream, "rev-parse", "HEAD"))

    original_show = bundle._git_show
    reads = 0

    def show(*args):
        nonlocal reads
        data = original_show(*args)
        if reads == 0:
            _git(project, "switch", "--detach", "-q", second)
        reads += 1
        return data

    monkeypatch.setattr(bundle, "_git_show", show)
    output = output_root / "bundle"
    receipt = bundle.create_bundle(upstream, output)

    assert _git(project, "rev-parse", "HEAD") == second
    assert receipt["project_head"] == first
    with tarfile.open(output / receipt["archive_file"]) as archive:
        prefix = receipt["archive_file"].removesuffix(".tar.xz")
        assert archive.extractfile(f"{prefix}/adapter/adapter.ts").read() == b"first revision"
        assert json.load(archive.extractfile(f"{prefix}/bundle-manifest.json"))["project_head"] == first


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
