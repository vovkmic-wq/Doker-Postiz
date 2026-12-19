"""Offline tests for the isolated, non-production OpenCode candidate builder."""

import hashlib
import importlib.util
import io
import json
import base64
import os
from pathlib import Path
import shutil
import subprocess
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
    header = bytearray(20)
    header[:4] = b"\x7fELF"
    header[4:7] = b"\x02\x01\x01"
    header[18:20] = (62).to_bytes(2, "little")
    binary = bytes(header) + b"synthetic candidate binary bytes"
    package_metadata = {
        "name": "@opencode/cli-linux-x64-baseline",
        "version": "2.4.2",
        "os": ["linux"],
        "cpu": ["x64"],
    }
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        metadata_bytes = json.dumps(package_metadata).encode()
        info = tarfile.TarInfo("package/package.json")
        info.size = len(metadata_bytes)
        archive.addfile(info, io.BytesIO(metadata_bytes))
        info = tarfile.TarInfo("package/bin/opencode")
        info.size = len(binary)
        archive.addfile(info, io.BytesIO(binary))
    package.write_bytes(buffer.getvalue())

    here = tmp_path / "recipe"
    here.mkdir()
    for name in ("Dockerfile", "Dockerfile.dockerignore", "runtime.lock.json"):
        (here / name).write_text("fixture\n", encoding="utf-8")
    smoke_assets = {
        "candidate-opencode.json": b'{"model":"proxmox/qwen35-9b"}',
        "probe_candidate.py": b"# fixture probe\n",
        "run_candidate_smoke.sh": b"#!/bin/sh\nexit 0\n",
        "verify_build_receipt.py": b"# fixture receipt verifier\n",
    }
    for name, raw in smoke_assets.items():
        (here / name).write_bytes(raw)

    npm_sha512 = hashlib.sha512(package.read_bytes()).hexdigest()
    lock = {
        "source_snapshot_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "npm_sha512": npm_sha512,
        "npm_integrity": "sha512-" + base64.b64encode(bytes.fromhex(npm_sha512)).decode("ascii"),
        "npm_package": package_metadata["name"],
        "wrapper_sha256": hashlib.sha256(wrapper).hexdigest(),
        "binary_sha256": hashlib.sha256(binary).hexdigest(),
        "dockerfile_sha256": hashlib.sha256((here / "Dockerfile").read_bytes()).hexdigest(),
        "dockerignore_sha256": hashlib.sha256((here / "Dockerfile.dockerignore").read_bytes()).hexdigest(),
        "smoke_config_sha256": hashlib.sha256(smoke_assets["candidate-opencode.json"]).hexdigest(),
        "smoke_probe_sha256": hashlib.sha256(smoke_assets["probe_candidate.py"]).hexdigest(),
        "smoke_runner_sha256": hashlib.sha256(smoke_assets["run_candidate_smoke.sh"]).hexdigest(),
        "smoke_receipt_verifier_sha256": hashlib.sha256(smoke_assets["verify_build_receipt.py"]).hexdigest(),
        "agent_version": "0.15.28",
        "opencode_version": "2.4.2",
        "candidate_only": True,
        "image_tag": "max-postiz-opencode-candidate:2.4.2-agent-0.15.28",
        "runtime_accepted": False,
        "production_eligible": False,
    }
    monkeypatch.setattr(MODULE, "LOCK", lock)
    monkeypatch.setattr(MODULE, "HERE", here)
    return source, package, wrapper, binary


def _rewrite_package(package, binaries):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        metadata = json.dumps({
            "name": "@opencode/cli-linux-x64-baseline",
            "version": "2.4.2",
            "os": ["linux"],
            "cpu": ["x64"],
        }).encode()
        info = tarfile.TarInfo("package/package.json")
        info.size = len(metadata)
        archive.addfile(info, io.BytesIO(metadata))
        for binary in binaries:
            info = tarfile.TarInfo("package/bin/opencode")
            info.size = len(binary)
            archive.addfile(info, io.BytesIO(binary))
    package.write_bytes(buffer.getvalue())


def _rewrite_package_members(package, metadata, binary):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        metadata_bytes = json.dumps(metadata).encode()
        info = tarfile.TarInfo("package/package.json")
        info.size = len(metadata_bytes)
        archive.addfile(info, io.BytesIO(metadata_bytes))
        info = tarfile.TarInfo("package/bin/opencode")
        info.size = len(binary)
        archive.addfile(info, io.BytesIO(binary))
    package.write_bytes(buffer.getvalue())


def _sync_npm_pins(package):
    digest = hashlib.sha512(package.read_bytes()).digest()
    MODULE.LOCK["npm_sha512"] = digest.hex()
    MODULE.LOCK["npm_integrity"] = "sha512-" + base64.b64encode(digest).decode("ascii")


def test_candidate_context_copies_exact_wrapper_and_archive(tmp_path, monkeypatch):
    source, package, wrapper, binary = _fixture_inputs(tmp_path, monkeypatch)
    output = tmp_path / "context"

    MODULE.assemble(source, package, output)

    assert (output / "baseline.tgz").read_bytes() == package.read_bytes()
    assert (output / "serve_opencode.py").read_bytes() == wrapper
    for name in MODULE.SMOKE_ASSETS:
        assert (output / name).read_bytes() == (MODULE.HERE / name).read_bytes()
    with tarfile.open(output / "baseline.tgz", "r:gz") as archive:
        extracted = archive.extractfile("package/bin/opencode").read()
    assert extracted == binary
    assert {path.name for path in output.iterdir()} == {
        ".dockerignore", "Dockerfile", "baseline.tgz", "runtime.lock.json", "serve_opencode.py",
        "candidate-opencode.json", "probe_candidate.py", "run_candidate_smoke.sh",
        "verify_build_receipt.py",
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


def test_candidate_context_rejects_binary_hash_mismatch_before_output_creation(tmp_path, monkeypatch):
    source, package, _wrapper, _binary = _fixture_inputs(tmp_path, monkeypatch)
    MODULE.LOCK["binary_sha256"] = "f" * 64
    output = tmp_path / "context"

    with pytest.raises(ValueError, match="OPENCODE_CANDIDATE_BINARY_MISMATCH"):
        MODULE.assemble(source, package, output)
    assert not output.exists()


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("name", "@opencode/cli-linux-x64", "OPENCODE_CANDIDATE_PACKAGE_METADATA_MISMATCH"),
        ("version", "2.4.1", "OPENCODE_CANDIDATE_PACKAGE_METADATA_MISMATCH"),
        ("os", ["darwin"], "OPENCODE_CANDIDATE_PACKAGE_METADATA_MISMATCH"),
        ("cpu", ["arm64"], "OPENCODE_CANDIDATE_PACKAGE_METADATA_MISMATCH"),
    ],
)
def test_candidate_context_rejects_unpinned_npm_package_metadata(
        tmp_path, monkeypatch, field, value, message):
    source, package, _wrapper, binary = _fixture_inputs(tmp_path, monkeypatch)
    metadata = {
        "name": "@opencode/cli-linux-x64-baseline",
        "version": "2.4.2",
        "os": ["linux"],
        "cpu": ["x64"],
    }
    metadata[field] = value
    _rewrite_package_members(package, metadata, binary)
    _sync_npm_pins(package)
    output = tmp_path / "context"

    with pytest.raises(ValueError, match=message):
        MODULE.assemble(source, package, output)
    assert not output.exists()


def test_candidate_context_rejects_integrity_that_does_not_bind_tarball_sha512(tmp_path, monkeypatch):
    source, package, _wrapper, _binary = _fixture_inputs(tmp_path, monkeypatch)
    MODULE.LOCK["npm_integrity"] = "sha512-" + base64.b64encode(bytes(64)).decode("ascii")
    output = tmp_path / "context"

    with pytest.raises(ValueError, match="OPENCODE_CANDIDATE_NPM_INTEGRITY_PIN_MISMATCH"):
        MODULE.assemble(source, package, output)
    assert not output.exists()


def test_candidate_context_rejects_non_object_package_metadata(tmp_path, monkeypatch):
    source, package, _wrapper, binary = _fixture_inputs(tmp_path, monkeypatch)
    _rewrite_package_members(package, [], binary)
    _sync_npm_pins(package)
    output = tmp_path / "context"

    with pytest.raises(ValueError, match="OPENCODE_CANDIDATE_PACKAGE_METADATA_INVALID"):
        MODULE.assemble(source, package, output)
    assert not output.exists()


def test_candidate_context_rejects_non_x86_64_binary_before_output_creation(tmp_path, monkeypatch):
    source, package, _wrapper, binary = _fixture_inputs(tmp_path, monkeypatch)
    changed = bytearray(binary)
    changed[18:20] = (3).to_bytes(2, "little")
    changed = bytes(changed)
    _rewrite_package(package, [changed])
    _sync_npm_pins(package)
    MODULE.LOCK["binary_sha256"] = hashlib.sha256(changed).hexdigest()
    output = tmp_path / "context"

    with pytest.raises(ValueError, match="OPENCODE_CANDIDATE_BINARY_ARCHITECTURE_INVALID"):
        MODULE.assemble(source, package, output)
    assert not output.exists()


@pytest.mark.parametrize("binaries", [[], [b"duplicate one", b"duplicate two"]], ids=["missing", "duplicate"])
def test_candidate_context_rejects_missing_or_duplicate_binary_member(tmp_path, monkeypatch, binaries):
    source, package, _wrapper, _binary = _fixture_inputs(tmp_path, monkeypatch)
    _rewrite_package(package, binaries)
    MODULE.LOCK["npm_sha512"] = hashlib.sha512(package.read_bytes()).hexdigest()
    output = tmp_path / "context"

    with pytest.raises(ValueError, match="OPENCODE_CANDIDATE_BINARY_MEMBER_INVALID"):
        MODULE.assemble(source, package, output)
    assert not output.exists()


def test_candidate_context_rejects_malformed_archive_before_output_creation(tmp_path, monkeypatch):
    source, package, _wrapper, _binary = _fixture_inputs(tmp_path, monkeypatch)
    package.write_bytes(b"not a gzip archive")
    MODULE.LOCK["npm_sha512"] = hashlib.sha512(package.read_bytes()).hexdigest()
    output = tmp_path / "context"

    with pytest.raises(ValueError, match="OPENCODE_CANDIDATE_BINARY_ARCHIVE_INVALID"):
        MODULE.assemble(source, package, output)
    assert not output.exists()


def test_candidate_context_removes_unpublished_staging_after_keyboard_interrupt(tmp_path, monkeypatch):
    source, package, _wrapper, _binary = _fixture_inputs(tmp_path, monkeypatch)
    output = tmp_path / "context"

    def interrupt_copy(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(MODULE.shutil, "copyfile", interrupt_copy)
    with pytest.raises(KeyboardInterrupt):
        MODULE.assemble(source, package, output)

    assert not output.exists()
    assert list(tmp_path.glob(".context.*")) == []


def test_candidate_context_does_not_replace_existing_output(tmp_path, monkeypatch):
    source, package, _wrapper, _binary = _fixture_inputs(tmp_path, monkeypatch)
    output = tmp_path / "context"
    output.mkdir()
    marker = output / "keep.txt"
    marker.write_text("keep", encoding="utf-8")

    with pytest.raises(FileExistsError, match="OPENCODE_CANDIDATE_OUTPUT_EXISTS"):
        MODULE.assemble(source, package, output)

    assert marker.read_text(encoding="utf-8") == "keep"
    assert list(tmp_path.glob(".context.*")) == []


def test_candidate_context_rejects_dangling_output_symlink(tmp_path, monkeypatch):
    source, package, _wrapper, _binary = _fixture_inputs(tmp_path, monkeypatch)
    output = tmp_path / "context"
    try:
        output.symlink_to(tmp_path / "missing-target", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("filesystem does not permit creating symlinks")

    with pytest.raises(FileExistsError, match="OPENCODE_CANDIDATE_OUTPUT_EXISTS"):
        MODULE.assemble(source, package, output)

    assert output.is_symlink()
    assert list(tmp_path.glob(".context.*")) == []


def test_candidate_context_fails_if_another_builder_holds_publish_lock(tmp_path, monkeypatch):
    source, package, _wrapper, _binary = _fixture_inputs(tmp_path, monkeypatch)
    output = tmp_path / "context"
    lock = tmp_path / ".context.publish.lock"
    lock.write_text("", encoding="ascii")

    with pytest.raises(FileExistsError, match="OPENCODE_CANDIDATE_OUTPUT_LOCKED"):
        MODULE.assemble(source, package, output)

    assert not output.exists()
    assert list(tmp_path.glob(".context.*")) == [lock]


def test_candidate_context_publishes_only_complete_staging_directory(tmp_path, monkeypatch):
    source, package, _wrapper, _binary = _fixture_inputs(tmp_path, monkeypatch)
    output = tmp_path / "context"
    rename = MODULE._rename_directory_no_replace
    observed = []

    def check_and_rename(staging, destination):
        assert destination == output
        assert not output.exists()
        assert {path.name for path in Path(staging).iterdir()} == {
            ".dockerignore", "Dockerfile", "baseline.tgz", "runtime.lock.json", "serve_opencode.py",
            "candidate-opencode.json", "probe_candidate.py", "run_candidate_smoke.sh",
            "verify_build_receipt.py",
        }
        observed.append(True)
        rename(staging, destination)

    monkeypatch.setattr(MODULE, "_rename_directory_no_replace", check_and_rename)
    MODULE.assemble(source, package, output)

    assert observed == [True]
    assert output.is_dir()


def test_no_replace_publish_preserves_empty_destination_created_at_publish(tmp_path):
    source = tmp_path / "staging"
    destination = tmp_path / "context"
    source.mkdir()
    destination.mkdir()

    with pytest.raises(FileExistsError):
        MODULE._rename_directory_no_replace(source, destination)

    assert source.is_dir()
    assert destination.is_dir()


def test_build_helper_rejects_jointly_changed_lock_and_dockerfile_before_docker(tmp_path):
    powershell = shutil.which("pwsh") or shutil.which("powershell")
    if powershell is None:
        pytest.skip("PowerShell is required for the build-helper preflight regression")
    lock = json.loads((ROOT / "runtime.lock.json").read_bytes())
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8") + "\n# changed\n"
    lock["dockerfile_sha256"] = hashlib.sha256(dockerfile.encode()).hexdigest()
    context = tmp_path / "context"
    context.mkdir()
    (context / "Dockerfile").write_text(dockerfile, encoding="utf-8")
    shutil.copyfile(ROOT / "Dockerfile.dockerignore", context / ".dockerignore")
    (context / "runtime.lock.json").write_text(json.dumps(lock), encoding="utf-8")

    completed = subprocess.run(
        [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
         str(ROOT / "build_candidate.ps1"), "-ContextPath", str(context),
         "-ReceiptPath", str(tmp_path / "preflight-receipt.json")],
        capture_output=True, text=True, check=False, timeout=30,
    )
    combined = completed.stdout + completed.stderr
    assert completed.returncode != 0
    assert "CANDIDATE_RUNTIME_LOCK_HASH_MISMATCH" in combined
    assert "DOCKER_IMAGE_INSPECT_FAILED" not in combined


def test_build_helper_refuses_missing_receipt_parent_before_docker(tmp_path):
    powershell = shutil.which("pwsh") or shutil.which("powershell")
    if powershell is None:
        pytest.skip("PowerShell is required for the receipt-path preflight regression")
    completed = subprocess.run(
        [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
         str(ROOT / "build_candidate.ps1"), "-ContextPath", str(ROOT),
         "-ReceiptPath", str(tmp_path / "absent" / "receipt.json")],
        capture_output=True, text=True, check=False, timeout=30,
    )
    assert completed.returncode != 0
    assert "CANDIDATE_RECEIPT_PARENT_MISSING" in completed.stdout + completed.stderr


def _run_build_helper_with_fake_docker(tmp_path, scenario="success"):
    powershell = shutil.which("pwsh") or shutil.which("powershell")
    if powershell is None:
        pytest.skip("PowerShell is required for the build-helper fake-Docker tests")
    context = tmp_path / "context"
    context.mkdir()
    shutil.copyfile(ROOT / "Dockerfile", context / "Dockerfile")
    shutil.copyfile(ROOT / "Dockerfile.dockerignore", context / ".dockerignore")
    shutil.copyfile(ROOT / "runtime.lock.json", context / "runtime.lock.json")
    log = tmp_path / "docker-calls.txt"
    marker = tmp_path / "docker-state.txt"
    driver = tmp_path / "run-build-helper.ps1"
    driver.write_text(
        r'''$ErrorActionPreference = "Stop"
function docker {
    $command = $args -join " "
    Add-Content -LiteralPath $env:FAKE_DOCKER_LOG -Value $command
    $baseId = $env:FAKE_BASE_IMAGE_ID
    $baseTag = $env:FAKE_BASE_IMAGE_TAG
    $candidateTag = $env:FAKE_CANDIDATE_IMAGE_TAG
    $marker = $env:FAKE_DOCKER_MARKER
    $base = @{ Id = $baseId; RootFS = @{ Layers = @("sha256:layer-one", "sha256:layer-two") } } |
        ConvertTo-Json -Compress -Depth 5
    $candidateLayers = @("sha256:layer-one", "sha256:layer-two", "sha256:candidate-layer")
    if ($env:FAKE_DOCKER_SCENARIO -eq "layer-mismatch") {
        $candidateLayers[0] = "sha256:wrong-layer"
    }
    $candidate = @{ Id = "sha256:candidate-image"; RootFS = @{ Layers = $candidateLayers } } |
        ConvertTo-Json -Compress -Depth 5
    if ($command -eq "image inspect $baseId" -or
        ($command -eq "image inspect $baseTag" -and (Test-Path -LiteralPath $marker))) {
        $global:LASTEXITCODE = 0
        return $base
    }
    $candidateExists = (Test-Path -LiteralPath $marker) -and
        ((Get-Content -Raw -LiteralPath $marker).Trim() -eq "candidate-built")
    if ($command -eq "image inspect $baseTag" -or
        ($command -eq "image inspect $candidateTag" -and -not $candidateExists)) {
        $global:LASTEXITCODE = 1
        return
    }
    if ($command -eq "image inspect $candidateTag") {
        if ($env:FAKE_DOCKER_SCENARIO -eq "receipt-race") {
            Set-Content -LiteralPath $env:CANDIDATE_RECEIPT -Value "created concurrently"
        }
        $global:LASTEXITCODE = 0
        return $candidate
    }
    if ($command -eq "image tag $baseId $baseTag") {
        Set-Content -LiteralPath $marker -Value "base-tagged"
        $global:LASTEXITCODE = 0
        return
    }
    if ($command.StartsWith("build --network=none ")) {
        if ($env:FAKE_DOCKER_SCENARIO -eq "build-failure") {
            $global:LASTEXITCODE = 1
            return
        }
        Set-Content -LiteralPath $marker -Value "candidate-built"
        $global:LASTEXITCODE = 0
        return
    }
    throw "UNEXPECTED_FAKE_DOCKER_COMMAND"
}
& $env:CANDIDATE_BUILD_HELPER -ContextPath $env:CANDIDATE_CONTEXT -ReceiptPath $env:CANDIDATE_RECEIPT
''',
        encoding="utf-8",
    )
    if scenario == "existing-candidate":
        marker.write_text("candidate-built", encoding="ascii")
    if scenario == "receipt-existing":
        (tmp_path / "build-receipt.json").write_text("preserve-me", encoding="ascii")
    env = {
        name: os.environ[name]
        for name in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP")
        if name in os.environ
    }
    env.update({
        "CANDIDATE_BUILD_HELPER": str(ROOT / "build_candidate.ps1"),
        "CANDIDATE_CONTEXT": str(context),
        "CANDIDATE_RECEIPT": str(tmp_path / "build-receipt.json"),
        "FAKE_DOCKER_LOG": str(log),
        "FAKE_DOCKER_MARKER": str(marker),
        "FAKE_DOCKER_SCENARIO": scenario,
        "FAKE_BASE_IMAGE_ID": "sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971",
        "FAKE_BASE_IMAGE_TAG": "max-postiz-e1-01528:locked",
        "FAKE_CANDIDATE_IMAGE_TAG": "max-postiz-opencode-candidate:2.4.2-agent-0.15.28",
    })
    completed = subprocess.run(
        [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(driver)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        env=env,
    )
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return completed, calls


def test_build_helper_runs_networkless_path_and_checks_candidate_layers(tmp_path):
    completed, calls = _run_build_helper_with_fake_docker(tmp_path)

    assert completed.returncode == 0, completed.stdout + completed.stderr
    result = json.loads(completed.stdout.strip().splitlines()[-1])
    assert result["candidate_image_id"] == "sha256:candidate-image"
    assert result["base_layers_verified"] == 2
    assert result["runtime_accepted"] is False
    assert result["production_eligible"] is False
    receipt = json.loads((tmp_path / "build-receipt.json").read_bytes())
    assert receipt["contract"] == "opencode-candidate-build-v1"
    assert receipt["candidate_image_id"] == result["candidate_image_id"]
    assert receipt["candidate_tag"] == result["candidate_tag"]
    assert receipt["layer_prefix_verified"] is True
    assert receipt["runtime_accepted"] is False
    assert receipt["production_eligible"] is False
    build_call = next(call for call in calls if call.startswith("build "))
    assert "--network=none" in build_call
    assert "--build-arg EDITORIAL_BASE=max-postiz-e1-01528:locked" in build_call
    assert "max-postiz-opencode-candidate:2.4.2-agent-0.15.28" in build_call


def test_build_helper_refuses_existing_candidate_tag_before_build(tmp_path):
    completed, calls = _run_build_helper_with_fake_docker(tmp_path, "existing-candidate")

    assert completed.returncode != 0
    assert "CANDIDATE_IMAGE_TAG_ALREADY_EXISTS" in completed.stdout + completed.stderr
    assert not any(call.startswith("build ") for call in calls)
    assert not (tmp_path / "build-receipt.json").exists()


def test_build_helper_preserves_preexisting_receipt_without_running_docker(tmp_path):
    completed, calls = _run_build_helper_with_fake_docker(tmp_path, "receipt-existing")

    assert completed.returncode != 0
    assert "CANDIDATE_RECEIPT_ALREADY_EXISTS" in completed.stdout + completed.stderr
    assert calls == []
    assert (tmp_path / "build-receipt.json").read_text(encoding="ascii") == "preserve-me"


def test_build_helper_cleans_temporary_receipt_when_destination_appears_during_build(tmp_path):
    completed, _calls = _run_build_helper_with_fake_docker(tmp_path, "receipt-race")

    assert completed.returncode != 0
    assert (tmp_path / "build-receipt.json").read_text(encoding="utf-8").strip() == "created concurrently"
    assert list(tmp_path.glob("build-receipt.json.tmp-*")) == []


def test_build_helper_rejects_candidate_layer_prefix_mismatch(tmp_path):
    completed, calls = _run_build_helper_with_fake_docker(tmp_path, "layer-mismatch")

    assert completed.returncode != 0
    assert "CANDIDATE_BASE_LAYER_MISMATCH" in completed.stdout + completed.stderr
    assert any(call.startswith("build --network=none ") for call in calls)
    assert not (tmp_path / "build-receipt.json").exists()


def test_build_helper_preserves_docker_build_failure(tmp_path):
    completed, calls = _run_build_helper_with_fake_docker(tmp_path, "build-failure")

    assert completed.returncode != 0
    assert "CANDIDATE_IMAGE_BUILD_FAILED" in completed.stdout + completed.stderr
    assert any(call.startswith("build --network=none ") for call in calls)
    assert sum(call.startswith("image inspect max-postiz-opencode-candidate:") for call in calls) == 1
    assert not (tmp_path / "build-receipt.json").exists()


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


def test_candidate_context_rejects_changed_smoke_probe_before_output_creation(tmp_path, monkeypatch):
    source, package, _wrapper, _binary = _fixture_inputs(tmp_path, monkeypatch)
    (MODULE.HERE / "probe_candidate.py").write_text("changed fixture\n", encoding="utf-8")
    output = tmp_path / "context"

    with pytest.raises(ValueError, match="OPENCODE_CANDIDATE_SMOKE_ASSET_MISMATCH"):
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
    assert lock["npm_package"] == "@opencode/cli-linux-x64-baseline"
    assert lock["npm_integrity"] == "sha512-MrvUZ8Utg/kKpsIIRu7NrShw20CLbibw482lprMHwJtTLLJfoRqrq9n12eV4LFe7iTtD35GkA/q4pn4/zIpWzw=="
    assert lock["smoke_config_sha256"] == hashlib.sha256((ROOT / "candidate-opencode.json").read_bytes()).hexdigest()
    assert lock["smoke_probe_sha256"] == hashlib.sha256((ROOT / "probe_candidate.py").read_bytes()).hexdigest()
    assert lock["smoke_runner_sha256"] == hashlib.sha256((ROOT / "run_candidate_smoke.sh").read_bytes()).hexdigest()
    assert lock["smoke_receipt_verifier_sha256"] == hashlib.sha256((ROOT / "verify_build_receipt.py").read_bytes()).hexdigest()
    assert lock["dockerfile_sha256"] == hashlib.sha256((ROOT / "Dockerfile").read_bytes()).hexdigest()
    assert lock["dockerignore_sha256"] == hashlib.sha256((ROOT / "Dockerfile.dockerignore").read_bytes()).hexdigest()
    assert lock["npm_sha512"] == (
        "32bbd467c52d83f90aa6c20846eecdad2870db408b6e26f0e3cda5a6b307c09b"
        "532cb25fa11aababd9f5d9e5782c57bb893b43df91a403fab8a67e3fcc8a56cf"
    )
    assert lock["provenance"] == {
        "predicate_type": "https://slsa.dev/provenance/v1",
        "repository": "anomalyco/opencode",
        "workflow": ".github/workflows/release.yml",
        "workflow_ref": "refs/heads/dev",
        "source_commit": "55b3550c77dcfbd4e5d63dad932d7e0c3f3b714a",
        "run_id": "45724605698",
        "runner": "github-hosted",
        "attestation_bundle_sha256": "5ffb368d6092436eca5a486915cf97385aeda1ff763c4180acede9935be739a4",
        "verification": (
            "gh attestation verify --bundle; exact source, signer workflow, ref, digest, and runner policy passed"
        ),
    }
    assert "FROM ${EDITORIAL_BASE}" in dockerfile
    assert "max-postiz-e1-01528:locked" in dockerfile
    assert "sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971" in build_helper
    assert "Assert-LayerPrefix" in build_helper
    assert "963bde7f426b2e162f53f8db42d869270e5ab5b9a1018b78a49fda12e0facb0a" in build_helper
    assert "$lock.candidate_only -ne $true" in build_helper
    assert "$lock.runtime_accepted -ne $false" in build_helper
    assert "CANDIDATE_RUNTIME_LOCK_HASH_MISMATCH" in build_helper
    assert lock["wrapper_sha256"] in dockerfile
    assert lock["runtime_accepted"] is False
    assert lock["production_eligible"] is False
