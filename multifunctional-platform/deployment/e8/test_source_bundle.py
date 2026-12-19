"""Offline security and reproducibility tests for the E8 source bundle."""

import hashlib
import io
import json
import os
import stat
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

import source_bundle
from source_bundle import BundleError, build_bundle, verify_bundle


def make_fixture(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "bundle@example.test"],
                   check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Bundle Test"], check=True)
    overlay = repo / "multifunctional-platform" / "profiles" / "fixture.py"
    overlay.parent.mkdir(parents=True)
    overlay.write_text("VALUE = 'offline fixture'\n", encoding="utf-8")
    for name in source_bundle.POSTIZ_OVERLAY:
        adapter = repo / name
        adapter.parent.mkdir(parents=True, exist_ok=True)
        adapter.write_bytes(b"adapted Postiz fixture")
    subprocess.run(["git", "-C", str(repo), "add", "multifunctional-platform", "deployment"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "fixture"], check=True)
    commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"],
                                     text=True).strip()

    source = tmp_path / "pinned-source.zip"
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in {
            "pyproject.toml": b'[project]\nname="fixture"\nversion="0.15.28"\n',
            "src/max_postiz_agent/__init__.py": b'__version__ = "0.15.28"\n',
            "src/max_postiz_agent/runtime.py": b"PINNED_RUNTIME = True\n",
            "deployment/postiz-max/editorial.controller.ts": b"pinned Postiz fixture",
        }.items():
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, content)
    monkeypatch.setattr(source_bundle, "PINNED_SOURCE_SHA256",
                        hashlib.sha256(source.read_bytes()).hexdigest())
    return repo, source, commit


def read_sidecar(path):
    return json.loads(Path(str(path) + ".manifest.json").read_text(encoding="utf-8"))


def rewrite_consistent_archive(archive_path, sidecar_path, *, remove=(), replace=None):
    """Rebuild a bundle with matching manifest/receipt hashes for verifier edge cases."""
    replace = {} if replace is None else replace
    with tarfile.open(archive_path, "r:xz") as archive:
        files = {member.name: archive.extractfile(member).read()
                 for member in archive.getmembers() if member.isfile()}
    internal = json.loads(files.pop(source_bundle.INTERNAL_MANIFEST))
    for name in remove:
        files.pop(name)
    files.update(replace)
    rows = []
    for row in internal["files"]:
        name = row["path"]
        if name in files:
            rows.append({"path": name, "size": len(files[name]),
                         "sha256": hashlib.sha256(files[name]).hexdigest(),
                         "origin": row["origin"]})
    internal["files"] = rows
    internal["file_count"] = len(rows)
    internal["total_bytes"] = sum(row["size"] for row in rows)
    internal_content = source_bundle._canonical(internal) + b"\n"
    files[source_bundle.INTERNAL_MANIFEST] = internal_content

    directory_names = set()
    for name in files:
        source_bundle._add_parents(directory_names, name)
    with tarfile.open(archive_path, "w:xz", format=tarfile.PAX_FORMAT, preset=6) as archive:
        for name in sorted(directory_names):
            member = tarfile.TarInfo(name + "/")
            member.type = tarfile.DIRTYPE
            member.mode = 0o755
            archive.addfile(member)
        for name, content in sorted(files.items()):
            member = tarfile.TarInfo(name)
            member.size = len(content)
            member.mode = 0o644
            archive.addfile(member, io.BytesIO(content))

    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    archive_bytes = archive_path.read_bytes()
    with tarfile.open(archive_path, "r:xz") as archive:
        member_count = len(archive.getmembers())
    sidecar.update({"archive_name": archive_path.name, "archive_size": len(archive_bytes),
                    "archive_sha256": hashlib.sha256(archive_bytes).hexdigest(),
                    "member_count": member_count,
                    "internal_manifest_sha256": hashlib.sha256(internal_content).hexdigest()})
    sidecar_path.write_text(json.dumps(sidecar), encoding="utf-8")
    return sidecar["archive_sha256"]


def test_bundle_build_verify_and_extract_are_exact(tmp_path, monkeypatch):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    receipt = build_bundle(repo, archive, source_archive=source)
    report = verify_bundle(archive, Path(str(archive) + ".manifest.json"),
                           expected_commit=commit, expected_sha256=receipt["archive_sha256"],
                           extract_to=tmp_path / "extracted")

    extracted = tmp_path / "extracted"
    adapter = "deployment/postiz-max/editorial.controller.ts"
    assert (extracted / adapter).read_bytes() == b"adapted Postiz fixture"
    assert (extracted / source_bundle.NESTED_SOURCE_PREFIX / adapter).read_bytes() == b"pinned Postiz fixture"
    assert (extracted / source_bundle.PINNED_SOURCE_RELATIVE).read_bytes() == source.read_bytes()
    assert receipt["package_version"] == "0.15.28"
    assert report["state"] == "verified"
    assert (tmp_path / "extracted" / "src/max_postiz_agent/runtime.py").read_bytes() == (
        b"PINNED_RUNTIME = True\n"
    )
    assert (tmp_path / "extracted" / "data/platform-e0/build-source-20261125/pyproject.toml").exists()
    assert (tmp_path / "extracted" / "multifunctional-platform/profiles/fixture.py").exists()


def test_packaging_requires_all_native_profile_ui_inputs(tmp_path, monkeypatch):
    repo, source, _ = make_fixture(tmp_path, monkeypatch)
    subprocess.run(["git", "-C", str(repo), "rm", "deployment/postiz-max/profiles.page.tsx"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "missing page"], check=True)
    with pytest.raises(BundleError, match="BUNDLE_POSTIZ_OVERLAY_MISSING"):
        build_bundle(repo, tmp_path / "bundle.tar.xz", source_archive=source)


def test_new_bundle_requires_original_snapshot_for_instance_bootstrap(tmp_path, monkeypatch):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    build_bundle(repo, archive, source_archive=source)
    sidecar = Path(str(archive) + ".manifest.json")
    digest = rewrite_consistent_archive(
        archive, sidecar, replace={source_bundle.PINNED_SOURCE_RELATIVE.as_posix(): b"other source"}
    )
    with pytest.raises(BundleError, match="BUNDLE_PINNED_SOURCE_HASH_MISMATCH"):
        verify_bundle(archive, sidecar, expected_commit=commit, expected_sha256=digest)


def test_dirty_worktree_is_refused(tmp_path, monkeypatch):
    repo, source, _ = make_fixture(tmp_path, monkeypatch)
    (repo / "untracked.txt").write_text("private local file", encoding="utf-8")
    with pytest.raises(BundleError, match="BUNDLE_WORKTREE_DIRTY"):
        build_bundle(repo, tmp_path / "bundle.tar.xz", source_archive=source)


def test_existing_reservation_prevents_a_concurrent_writer(tmp_path, monkeypatch):
    repo, source, _ = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    lock = Path(str(archive) + ".lock")
    lock.write_text("held by another build", encoding="utf-8")
    with pytest.raises(BundleError, match="BUNDLE_OUTPUT_RESERVED"):
        build_bundle(repo, archive, source_archive=source)
    assert lock.read_text(encoding="utf-8") == "held by another build"
    assert not archive.exists()


def test_failed_second_publish_removes_only_this_builds_receipt(tmp_path, monkeypatch):
    repo, source, _ = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    link = os.link
    calls = 0

    def fail_archive_link(source_path, destination):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("synthetic concurrent destination")
        return link(source_path, destination)

    monkeypatch.setattr(source_bundle.os, "link", fail_archive_link)
    with pytest.raises(BundleError, match="BUNDLE_OUTPUT_PUBLISH_FAILED"):
        build_bundle(repo, archive, source_archive=source)
    assert not archive.exists()
    assert not Path(str(archive) + ".manifest.json").exists()
    assert not Path(str(archive) + ".lock").exists()


def test_wrong_commit_and_corrupt_archive_are_refused(tmp_path, monkeypatch):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    receipt = build_bundle(repo, archive, source_archive=source)
    sidecar = Path(str(archive) + ".manifest.json")
    with pytest.raises(BundleError, match="BUNDLE_RECEIPT_INVALID"):
        verify_bundle(archive, sidecar, expected_commit="0" * 40,
                      expected_sha256=receipt["archive_sha256"])
    archive.write_bytes(archive.read_bytes()[:-8])
    with pytest.raises(BundleError, match="BUNDLE_EXPECTED_HASH_MISMATCH"):
        verify_bundle(archive, sidecar, expected_commit=commit,
                      expected_sha256=receipt["archive_sha256"])


def test_non_object_sidecar_json_returns_stable_error(tmp_path, monkeypatch):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    receipt = build_bundle(repo, archive, source_archive=source)
    sidecar_path = Path(str(archive) + ".manifest.json")
    sidecar_path.write_text("[]", encoding="utf-8")
    with pytest.raises(BundleError, match="BUNDLE_RECEIPT_INVALID"):
        verify_bundle(archive, sidecar_path, expected_commit=commit,
                      expected_sha256=receipt["archive_sha256"])


def test_oversized_archive_is_rejected_before_reading_file_bytes(tmp_path, monkeypatch):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    receipt = build_bundle(repo, archive, source_archive=source)
    monkeypatch.setattr(source_bundle, "MAX_ARCHIVE_BYTES", 32)

    def forbidden_read(*_args, **_kwargs):
        raise AssertionError("oversized archive bytes must not be read")

    monkeypatch.setattr(source_bundle.os, "read", forbidden_read)
    with pytest.raises(BundleError, match="BUNDLE_ARCHIVE_TOO_LARGE"):
        verify_bundle(archive, Path(str(archive) + ".manifest.json"), expected_commit=commit,
                      expected_sha256=receipt["archive_sha256"])


def test_oversized_sidecar_is_rejected_from_file_size_before_read(tmp_path, monkeypatch):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    receipt = build_bundle(repo, archive, source_archive=source)
    monkeypatch.setattr(source_bundle, "MAX_SIDECAR_BYTES", 16)
    with pytest.raises(BundleError, match="BUNDLE_SIDECAR_TOO_LARGE"):
        verify_bundle(archive, Path(str(archive) + ".manifest.json"), expected_commit=commit,
                      expected_sha256=receipt["archive_sha256"])


@pytest.mark.parametrize("input_name", ["archive", "sidecar"])
def test_verifier_rejects_symlink_inputs(tmp_path, monkeypatch, input_name):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    receipt = build_bundle(repo, archive, source_archive=source)
    sidecar = Path(str(archive) + ".manifest.json")
    target = archive if input_name == "archive" else sidecar
    link = tmp_path / f"{input_name}.link"
    try:
        link.symlink_to(target)
    except OSError as error:
        pytest.skip(f"symlink privilege unavailable: {error}")
    archive_arg = link if input_name == "archive" else archive
    sidecar_arg = link if input_name == "sidecar" else sidecar
    with pytest.raises(BundleError, match="BUNDLE_INPUT_NOT_REGULAR"):
        verify_bundle(archive_arg, sidecar_arg, expected_commit=commit,
                      expected_sha256=receipt["archive_sha256"])


@pytest.mark.parametrize("input_name", ["archive", "sidecar"])
def test_verifier_rejects_non_regular_inputs(tmp_path, monkeypatch, input_name):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    receipt = build_bundle(repo, archive, source_archive=source)
    directory = tmp_path / f"{input_name}-directory"
    directory.mkdir()
    archive_arg = directory if input_name == "archive" else archive
    sidecar_arg = directory if input_name == "sidecar" else Path(str(archive) + ".manifest.json")
    with pytest.raises(BundleError, match="BUNDLE_INPUT_NOT_REGULAR"):
        verify_bundle(archive_arg, sidecar_arg, expected_commit=commit,
                      expected_sha256=receipt["archive_sha256"])


def test_duplicate_sidecar_json_keys_are_rejected(tmp_path, monkeypatch):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    receipt = build_bundle(repo, archive, source_archive=source)
    sidecar = Path(str(archive) + ".manifest.json")
    sidecar.write_text('{"format":"wrong","format":"multifunctional-platform-source-bundle-receipt-v1"}',
                       encoding="utf-8")
    with pytest.raises(BundleError, match="BUNDLE_RECEIPT_INVALID"):
        verify_bundle(archive, sidecar, expected_commit=commit,
                      expected_sha256=receipt["archive_sha256"])


def test_duplicate_internal_manifest_json_keys_are_rejected(tmp_path, monkeypatch):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    build_bundle(repo, archive, source_archive=source)
    files = {}
    with tarfile.open(archive, "r:xz") as packed:
        for member in packed.getmembers():
            if member.isfile():
                stream = packed.extractfile(member)
                assert stream is not None
                files[member.name] = stream.read()
    manifest = files[source_bundle.INTERNAL_MANIFEST]
    files[source_bundle.INTERNAL_MANIFEST] = b'{"format":"conflicting",' + manifest[1:]
    rebuilt = tmp_path / "duplicate-key.tar.xz"
    source_bundle._write_tar(rebuilt, files, epoch=0)
    sidecar = read_sidecar(archive)
    with tarfile.open(rebuilt, "r:xz") as packed:
        sidecar.update({"archive_name": rebuilt.name, "archive_size": rebuilt.stat().st_size,
                        "archive_sha256": hashlib.sha256(rebuilt.read_bytes()).hexdigest(),
                        "member_count": len(packed.getmembers()),
                        "internal_manifest_sha256": hashlib.sha256(
                            files[source_bundle.INTERNAL_MANIFEST]).hexdigest()})
    sidecar_path = Path(str(rebuilt) + ".manifest.json")
    sidecar_path.write_text(json.dumps(sidecar), encoding="utf-8")
    with pytest.raises(BundleError, match="BUNDLE_INTERNAL_MANIFEST_INVALID"):
        verify_bundle(rebuilt, sidecar_path, expected_commit=commit,
                      expected_sha256=sidecar["archive_sha256"])


def test_independent_digest_rejects_self_consistent_rebuilt_bundle(tmp_path, monkeypatch):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    original = build_bundle(repo, archive, source_archive=source)
    sidecar = Path(str(archive) + ".manifest.json")
    new_digest = rewrite_consistent_archive(
        archive, sidecar,
        replace={"multifunctional-platform/profiles/fixture.py": b"different valid fixture"},
    )
    assert new_digest != original["archive_sha256"]
    with pytest.raises(BundleError, match="BUNDLE_EXPECTED_HASH_MISMATCH"):
        verify_bundle(archive, sidecar, expected_commit=commit,
                      expected_sha256=original["archive_sha256"])


def test_pinned_source_reader_rejects_symlink(tmp_path, monkeypatch):
    _repo, source, _commit = make_fixture(tmp_path, monkeypatch)
    link = tmp_path / "pinned-source.link"
    try:
        link.symlink_to(source)
    except OSError as error:
        pytest.skip(f"symlink privilege unavailable: {error}")
    with pytest.raises(BundleError, match="BUNDLE_INPUT_NOT_REGULAR"):
        source_bundle._zip_source(link)


def test_truncated_archive_with_updated_outer_receipt_fails_xz_integrity(tmp_path, monkeypatch):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    build_bundle(repo, archive, source_archive=source)
    sidecar_path = Path(str(archive) + ".manifest.json")
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    archive.write_bytes(archive.read_bytes()[:-8])
    sidecar["archive_size"] = archive.stat().st_size
    sidecar["archive_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    sidecar_path.write_text(json.dumps(sidecar), encoding="utf-8")
    with pytest.raises(BundleError, match="BUNDLE_XZ_OR_TAR_INVALID"):
        verify_bundle(archive, sidecar_path, expected_commit=commit,
                      expected_sha256=sidecar["archive_sha256"])


def test_duplicate_internal_manifest_rows_are_rejected(tmp_path, monkeypatch):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    build_bundle(repo, archive, source_archive=source)
    sidecar_path = Path(str(archive) + ".manifest.json")
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    rebuilt = tmp_path / "duplicate.tar.xz"
    with tarfile.open(archive, "r:xz") as source_tar, tarfile.open(rebuilt, "w:xz") as target_tar:
        for member in source_tar.getmembers():
            stream = source_tar.extractfile(member) if member.isfile() else None
            if member.name == source_bundle.INTERNAL_MANIFEST:
                assert stream is not None
                manifest = json.loads(stream.read())
                manifest["files"].append(dict(manifest["files"][0]))
                manifest["file_count"] += 1
                manifest["total_bytes"] += manifest["files"][0]["size"]
                content = source_bundle._canonical(manifest) + b"\n"
                member.size = len(content)
                target_tar.addfile(member, io.BytesIO(content))
            elif stream is not None:
                target_tar.addfile(member, io.BytesIO(stream.read()))
            else:
                target_tar.addfile(member)
    sidecar.update({"archive_name": rebuilt.name, "archive_size": rebuilt.stat().st_size,
                    "archive_sha256": hashlib.sha256(rebuilt.read_bytes()).hexdigest(),
                    "internal_manifest_sha256": hashlib.sha256(content).hexdigest()})
    with tarfile.open(rebuilt, "r:xz") as packed:
        sidecar["member_count"] = len(packed.getmembers())
    receipt_path = tmp_path / "duplicate.receipt.json"
    receipt_path.write_text(json.dumps(sidecar), encoding="utf-8")
    with pytest.raises(BundleError, match="BUNDLE_MANIFEST_INVALID"):
        verify_bundle(rebuilt, receipt_path, expected_commit=commit,
                      expected_sha256=sidecar["archive_sha256"])


@pytest.mark.parametrize("required_path", [
    "pyproject.toml", "src/max_postiz_agent/__init__.py",
])
def test_self_consistent_bundle_missing_pinned_version_file_is_rejected(
    tmp_path, monkeypatch, required_path
):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    build_bundle(repo, archive, source_archive=source)
    sidecar = Path(str(archive) + ".manifest.json")
    expected_sha = rewrite_consistent_archive(archive, sidecar, remove=[required_path])
    with pytest.raises(BundleError, match="BUNDLE_PINNED_VERSION_INVALID"):
        verify_bundle(archive, sidecar, expected_commit=commit, expected_sha256=expected_sha)


@pytest.mark.parametrize(("path", "content"), [
    ("pyproject.toml", b"[project\nversion=\"0.15.28\"\n"),
    ("pyproject.toml", b'project = "not-a-table"\n'),
    ("src/max_postiz_agent/__init__.py", b"__version__ = [\n"),
])
def test_malformed_pinned_version_files_return_stable_rejection(
    tmp_path, monkeypatch, path, content
):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    build_bundle(repo, archive, source_archive=source)
    sidecar = Path(str(archive) + ".manifest.json")
    expected_sha = rewrite_consistent_archive(archive, sidecar, replace={path: content})
    with pytest.raises(BundleError, match="BUNDLE_PINNED_VERSION_INVALID"):
        verify_bundle(archive, sidecar, expected_commit=commit, expected_sha256=expected_sha)


def test_extraction_write_failure_removes_staging_directory(tmp_path, monkeypatch):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    receipt = build_bundle(repo, archive, source_archive=source)
    sidecar = Path(str(archive) + ".manifest.json")
    destination = tmp_path / "extracted"
    original_write = Path.write_bytes
    writes = 0

    def fail_second_write(path, content):
        nonlocal writes
        if any(part.startswith(".extracted.stage-") for part in path.parts):
            writes += 1
            if writes == 2:
                raise OSError("synthetic disk failure")
        return original_write(path, content)

    monkeypatch.setattr(Path, "write_bytes", fail_second_write)
    with pytest.raises(BundleError, match="BUNDLE_EXTRACTION_FAILED"):
        verify_bundle(archive, sidecar, expected_commit=commit,
                      expected_sha256=receipt["archive_sha256"], extract_to=destination)
    assert not destination.exists()
    assert not list(tmp_path.glob(".extracted.stage-*"))


def test_concurrent_extraction_target_is_never_replaced(tmp_path, monkeypatch):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive = tmp_path / "bundle.tar.xz"
    receipt = build_bundle(repo, archive, source_archive=source)
    sidecar = Path(str(archive) + ".manifest.json")
    destination = tmp_path / "extracted"
    original_rename = source_bundle._rename_noreplace

    def create_competitor_then_rename(stage, target):
        target.mkdir()
        (target / "owner-marker.txt").write_text("leave this directory intact", encoding="utf-8")
        return original_rename(stage, target)

    monkeypatch.setattr(source_bundle, "_rename_noreplace", create_competitor_then_rename)
    with pytest.raises(BundleError, match="BUNDLE_EXTRACTION_TARGET_EXISTS"):
        verify_bundle(archive, sidecar, expected_commit=commit,
                      expected_sha256=receipt["archive_sha256"], extract_to=destination)
    assert (destination / "owner-marker.txt").read_text(encoding="utf-8") == (
        "leave this directory intact"
    )
    assert not list(tmp_path.glob(".extracted.stage-*"))


@pytest.mark.parametrize("name", [
    "../escape.txt", "/absolute.txt", "multifunctional-platform/.env",
    "multifunctional-platform/profiles/secrets.json",
    "multifunctional-platform/reports/private-runtime.log",
])
def test_unsafe_paths_are_rejected(name):
    with pytest.raises(BundleError):
        source_bundle._safe_path(name)


def test_forbidden_private_key_marker_is_rejected():
    with pytest.raises(BundleError, match="BUNDLE_SECRET_MARKER_FOUND"):
        source_bundle._scan_bytes(b"-----BEGIN " + b"PRIVATE KEY-----\nfake\n")


@pytest.mark.parametrize("member_kind", ["symlink", "duplicate", "traversal"])
def test_verifier_rejects_unsafe_tar_members(tmp_path, monkeypatch, member_kind):
    repo, source, commit = make_fixture(tmp_path, monkeypatch)
    archive_path = tmp_path / "base.tar.xz"
    build_bundle(repo, archive_path, source_archive=source)
    sidecar = read_sidecar(archive_path)

    crafted = tmp_path / "crafted.tar.xz"
    with tarfile.open(archive_path, "r:xz") as original, tarfile.open(crafted, "w:xz") as output:
        members = original.getmembers()
        for member in members:
            if member.name == "SOURCE-BUNDLE-MANIFEST.json":
                continue
            if member_kind == "duplicate" and member.isfile():
                stream = original.extractfile(member)
                assert stream is not None
                data = stream.read()
                output.addfile(member, io.BytesIO(data))
                output.addfile(member, io.BytesIO(data))
                break
            if member_kind == "traversal" and member.isfile():
                unsafe = tarfile.TarInfo("../outside.txt")
                unsafe.size = 1
                output.addfile(unsafe, io.BytesIO(b"x"))
                break
            if member_kind == "symlink" and member.isfile():
                unsafe = tarfile.TarInfo("multifunctional-platform/link")
                unsafe.type = tarfile.SYMTYPE
                unsafe.linkname = "../../escape"
                output.addfile(unsafe)
                break
        # Keep a valid bundle manifest so rejection is caused by the crafted member.
        with tarfile.open(archive_path, "r:xz") as original_manifest:
            manifest_member = next(item for item in original_manifest.getmembers()
                                   if item.name == "SOURCE-BUNDLE-MANIFEST.json")
            stream = original_manifest.extractfile(manifest_member)
            assert stream is not None
            output.addfile(manifest_member, io.BytesIO(stream.read()))

    sidecar.update({"archive_name": crafted.name, "archive_size": crafted.stat().st_size,
                    "archive_sha256": hashlib.sha256(crafted.read_bytes()).hexdigest()})
    with tarfile.open(crafted, "r:xz") as archive:
        sidecar["member_count"] = len(archive.getmembers())
    receipt_path = tmp_path / "crafted.receipt.json"
    receipt_path.write_text(json.dumps(sidecar), encoding="utf-8")
    with pytest.raises(BundleError):
        verify_bundle(crafted, receipt_path, expected_commit=commit,
                      expected_sha256=sidecar["archive_sha256"])

