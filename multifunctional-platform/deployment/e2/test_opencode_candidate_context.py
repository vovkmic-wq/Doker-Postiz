"""Offline tests for the isolated, non-production OpenCode candidate builder."""

import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import zipfile

import pytest


ROOT = Path(__file__).parent / "opencode-runtime" / "candidate-2.4.2"
SPEC = importlib.util.spec_from_file_location("opencode_candidate_prepare_context",
                                              ROOT / "prepare_context.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def _fixture_inputs(tmp_path, monkeypatch):
    source = tmp_path / "source.zip"
    wrapper = b"# exact synthetic source wrapper fixture\n"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("scripts/serve_opencode.py", wrapper)

    package = tmp_path / "baseline.tgz"
    binary = b"synthetic candidate binary bytes"
    buffer = io.BytesIO()
    info = tarfile.TarInfo("package/bin/opencode")
    info.size = len(binary)
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        archive.addfile(info, io.BytesIO(binary))
    package.write_bytes(buffer.getvalue())

    here = tmp_path / "recipe"
    here.mkdir()
    for name in ("Dockerfile", "Dockerfile.dockerignore", "runtime.lock.json"):
        (here / name).write_text("fixture\n", encoding="utf-8")

    lock = {
        "source_snapshot_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "npm_sha512": hashlib.sha512(package.read_bytes()).hexdigest(),
        "wrapper_sha256": hashlib.sha256(wrapper).hexdigest(),
        "binary_sha256": hashlib.sha256(binary).hexdigest(),
        "dockerfile_sha256": hashlib.sha256((here / "Dockerfile").read_bytes()).hexdigest(),
        "dockerignore_sha256": hashlib.sha256((here / "Dockerfile.dockerignore").read_bytes()).hexdigest(),
        "agent_version": "0.15.28",
        "opencode_version": "2.4.2",
        "image_tag": "max-postiz-opencode-candidate:2.4.2-agent-0.15.28",
        "runtime_accepted": False,
        "production_eligible": False,
    }
    monkeypatch.setattr(MODULE, "LOCK", lock)
    monkeypatch.setattr(MODULE, "HERE", here)
    return source, package, wrapper, binary


def test_candidate_context_copies_exact_wrapper_and_archive(tmp_path, monkeypatch):
    source, package, wrapper, binary = _fixture_inputs(tmp_path, monkeypatch)
    output = tmp_path / "context"

    MODULE.assemble(source, package, output)

    assert (output / "baseline.tgz").read_bytes() == package.read_bytes()
    assert (output / "serve_opencode.py").read_bytes() == wrapper
    with tarfile.open(output / "baseline.tgz", "r:gz") as archive:
        extracted = archive.extractfile("package/bin/opencode").read()
    assert extracted == binary
    assert {path.name for path in output.iterdir()} == {
        ".dockerignore", "Dockerfile", "baseline.tgz", "runtime.lock.json", "serve_opencode.py",
    }


@pytest.mark.parametrize("input_name", ["source", "package"])
def test_candidate_context_rejects_unpinned_input_before_output_creation(
        tmp_path, monkeypatch, input_name):
    source, package, _wrapper, _binary = _fixture_inputs(tmp_path, monkeypatch)
    bad = tmp_path / "tampered"
    bad.write_bytes(b"tampered input")
    if input_name == "source":
        source = bad
    else:
        package = bad
    output = tmp_path / "context"

    with pytest.raises(ValueError, match="OPENCODE_CANDIDATE_(SOURCE|TARBALL)_MISMATCH"):
        MODULE.assemble(source, package, output)
    assert not output.exists()


def test_candidate_context_rejects_changed_dockerfile(tmp_path, monkeypatch):
    source, package, _wrapper, _binary = _fixture_inputs(tmp_path, monkeypatch)
    (MODULE.HERE / "Dockerfile").write_text("changed fixture\n", encoding="utf-8")
    output = tmp_path / "context"

    with pytest.raises(ValueError, match="OPENCODE_CANDIDATE_DOCKERFILE_MISMATCH"):
        MODULE.assemble(source, package, output)
    assert not output.exists()


def test_candidate_context_rejects_changed_dockerignore(tmp_path, monkeypatch):
    source, package, _wrapper, _binary = _fixture_inputs(tmp_path, monkeypatch)
    (MODULE.HERE / "Dockerfile.dockerignore").write_text("changed fixture\n", encoding="utf-8")
    output = tmp_path / "context"

    with pytest.raises(ValueError, match="OPENCODE_CANDIDATE_DOCKERIGNORE_MISMATCH"):
        MODULE.assemble(source, package, output)
    assert not output.exists()


def test_candidate_lock_is_provenance_pinned_and_not_runtime_accepted():
    lock = json.loads((ROOT / "runtime.lock.json").read_bytes())
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    build_helper = (ROOT / "build_candidate.ps1").read_text(encoding="utf-8")

    assert lock["candidate_only"] is True
    assert lock["agent_version"] == "0.15.28"
    assert lock["opencode_version"] == "2.4.2"
    assert lock["image_tag"] == "max-postiz-opencode-candidate:2.4.2-agent-0.15.28"
    assert lock["base_image_id"] == "sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971"
    assert lock["base_image_tag"] == "max-postiz-e1-01528:locked"
    assert lock["dockerfile_sha256"] == hashlib.sha256((ROOT / "Dockerfile").read_bytes()).hexdigest()
    assert lock["dockerignore_sha256"] == hashlib.sha256((ROOT / "Dockerfile.dockerignore").read_bytes()).hexdigest()
    assert lock["npm_sha512"] == (
        "32bbd467c52d83f90aa6c20846eecdad2870db408b6e26f0e3cda5a6b307c09b"
        "532cb25fa11aababd9f5d9e5782c57bb893b43df91a403fab8a67e3fcc8a56cf"
    )
    assert lock["provenance"]["source_commit"] == "55b3550c77dcfbd4e5d63dad932d7e0c3f3b714a"
    assert "FROM ${EDITORIAL_BASE}" in dockerfile
    assert "max-postiz-e1-01528:locked" in dockerfile
    assert "sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971" in build_helper
    assert "Assert-LayerPrefix" in build_helper
    assert lock["wrapper_sha256"] in dockerfile
    assert lock["runtime_accepted"] is False
    assert lock["production_eligible"] is False
