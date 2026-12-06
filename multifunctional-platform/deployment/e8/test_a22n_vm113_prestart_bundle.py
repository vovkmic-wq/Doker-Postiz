"""Synthetic offline tests for the non-executable VM113 bundle loader."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import a22n_create_authorization as authorization
import a22n_vm113_prestart_bundle as bundle


PRIVATE = Ed25519PrivateKey.generate()
PUBLIC = PRIVATE.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
KEY_ID = "synthetic-vm113-owner-v1"
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
POLICY = b"policy bytes"
OWNER_LOCK = b"owner lock bytes"
VOLUME_UUID = "53669360-37ee-4259-a109-287c190cb355"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def signed(payload: dict, *, auth: bool = False) -> bytes:
    signature = base64.b64encode(PRIVATE.sign(authorization.canonical_bytes(payload))).decode("ascii")
    envelope = {"payload": payload, "signature": {"algorithm": "Ed25519", "key_id": KEY_ID, "value": signature}}
    if auth:
        envelope = {"schema_version": 2, **envelope}
    return json.dumps(envelope, separators=(",", ":")).encode()


@pytest.fixture
def trust_pins(monkeypatch):
    pins = {
        "schema_version": 1,
        "key_id": KEY_ID,
        "public_key_b64": base64.b64encode(PUBLIC).decode("ascii"),
        "public_key_sha256": sha(PUBLIC),
        "policy_sha256": sha(POLICY),
        "owner_lock_sha256": sha(OWNER_LOCK),
        "public_key": PUBLIC,
    }
    monkeypatch.setattr(authorization, "_read_trusted_pins", lambda: pins)
    monkeypatch.setattr(authorization, "_utc_now", lambda: NOW)
    return pins


def make_bundle(root: Path) -> tuple[dict, dict[str, bytes]]:
    evidence = {
        "candidate": b"candidate plan",
        "lock": b"full stack lock",
        "manifest": b"candidate manifest",
        "merged_compose": b'{"name":"news-vm113","services":{"news":"locked"}}',
        "policy": POLICY,
        "owner_lock": OWNER_LOCK,
        "docker_cli": b"pinned docker cli",
        "compose_plugin": b"pinned compose plugin",
    }
    source_inputs = {"/srv/max-postiz-e1/a22n/news/compose.yaml": b"source compose"}
    image_receipts = {"news": b"image receipt"}
    target_artifacts = {
        "owner_compose": b"owner compose render",
        "oci_index": b"OCI index bytes",
        "network_inventory": b"network inventory",
        "mount_inventory": b"mount inventory",
    }
    runtime = {
        "vmid": 113, "boot_id": str(UUID(int=113)), "daemon_id": "claimed-daemon-id",
        "socket_device": 1, "socket_inode": 2, "socket_peer_pid": 3,
        "socket_peer_uid": 0, "socket_peer_gid": 0,
    }
    binding_payload = {
        "schema": "a22n-vm113-runtime-binding-v2",
        "expires_at": "2030-01-01T00:00:00Z",
        "runtime": runtime,
        "policy_sha256": sha(POLICY),
        "owner_lock_sha256": sha(OWNER_LOCK),
        "merged_compose_sha256": sha(evidence["merged_compose"]),
        "compose_cli_sha256": sha(evidence["compose_plugin"]),
        **{f"{name}_sha256": sha(raw) for name, raw in target_artifacts.items()},
    }
    raw_binding = signed(binding_payload)
    auth_payload = {
        "authorization_id": str(UUID(int=1)),
        "nonce": "n" * 32,
        "issued_at": "2026-12-06T10:00:00Z",
        "expires_at": "2030-01-01T00:00:00Z",
        "target": {
            "vmid": 113, "host_id": "claimed-host-id", "daemon_id": "claimed-daemon-id",
            "instance_id": "news", "project": "news-vm113", "agent_version": "0.15.28",
            "volume_uuid": VOLUME_UUID,
        },
        "bindings": {
            "candidate_sha256": sha(evidence["candidate"]),
            "lock_sha256": sha(evidence["lock"]),
            "manifest_sha256": sha(evidence["manifest"]),
            "merged_compose_sha256": sha(evidence["merged_compose"]),
            "policy_sha256": sha(POLICY),
            "owner_lock_sha256": sha(OWNER_LOCK),
            "source_inputs": {path: sha(raw) for path, raw in source_inputs.items()},
            "image_receipts": {key: sha(raw) for key, raw in image_receipts.items()},
            "networks": {"news_internal": "a" * 64},
            "volume_uuid": VOLUME_UUID,
        },
        "allowlist": {"services": ["news"], "images": {"news": "b" * 64}},
        "create_command": {
            "argv": ["/usr/bin/docker", "compose", "--project-name", "news-vm113", "--file",
                     "/srv/max-postiz-e1/a22n/news/compose.merged.yaml", "create", "--pull", "never",
                     "--no-build", "news"],
            "cwd": "/srv/max-postiz-e1/a22n/news",
            "merged_compose_path": "/srv/max-postiz-e1/a22n/news/compose.merged.yaml",
            "env": {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent",
                    "DOCKER_HOST": "unix:///var/run/docker.sock", "COMPOSE_DISABLE_ENV_FILE": "1",
                    "COMPOSE_PROJECT_NAME": "news-vm113"},
            "docker_cli_path": "/usr/bin/docker", "docker_cli_version": "29.0.0",
            "docker_cli_sha256": sha(evidence["docker_cli"]),
            "compose_plugin_path": "/usr/libexec/docker/cli-plugins/docker-compose",
            "compose_plugin_version": "2.5.0", "compose_plugin_sha256": sha(evidence["compose_plugin"]),
        },
    }
    auth_payload["vm113_runtime_binding_sha256"] = sha(raw_binding)
    raw_auth = signed(auth_payload, auth=True)

    files = {
        "authorization.json": raw_auth,
        "runtime-binding.json": raw_binding,
        **{f"artifacts/{name}.bin": raw for name, raw in evidence.items()},
        **{f"sources/{index}.yaml": raw for index, raw in enumerate(source_inputs.values())},
        **{f"receipts/{name}.json": raw for name, raw in image_receipts.items()},
        **{f"targets/{name}.json": raw for name, raw in target_artifacts.items()},
    }
    manifest = {
        "schema_version": 1,
        "authorization": "authorization.json",
        "runtime_binding": "runtime-binding.json",
        "artifacts": {name: f"artifacts/{name}.bin" for name in evidence},
        "source_inputs": {path: f"sources/{index}.yaml" for index, path in enumerate(source_inputs)},
        "image_receipts": {name: f"receipts/{name}.json" for name in image_receipts},
        "target_artifacts": {name: f"targets/{name}.json" for name in target_artifacts},
    }
    for relative, raw in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    (root / "bundle.json").write_text(json.dumps(manifest, separators=(",", ":")), encoding="utf-8")
    return manifest, files


def tree_snapshot(root: Path) -> dict[str, tuple[int, int]]:
    return {path.relative_to(root).as_posix(): (path.stat().st_size, path.stat().st_mtime_ns)
            for path in root.rglob("*") if path.is_file()}


def test_bundle_verifies_signed_bytes_but_never_claims_runtime_match(tmp_path, trust_pins):
    manifest, _ = make_bundle(tmp_path)
    schema = json.loads((Path(bundle.__file__).with_name("a22n-vm113-prestart-bundle.schema.json")).read_text())
    authorization.Draft202012Validator.check_schema(schema)
    assert authorization.Draft202012Validator(schema).is_valid(manifest)
    result = bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)
    assert result["status"] == "prestart_bundle_loaded_not_runtime_matched"
    assert result["executable"] is False
    assert result["runtime_observation"] == "not_performed"
    assert result["signed_bundle"]["status"] == "signed_bundle_validated_not_runtime_matched"
    assert result["missing_runtime_evidence"]


@pytest.mark.skipif(
    sys.platform != "linux" or not hasattr(os, "geteuid") or os.geteuid() != 0,
    reason="default POSIX root-FD path requires Linux root",
)
def test_default_root_fd_path_accepts_signed_bundle_and_rejects_symlink_or_writable_root(
        tmp_path, trust_pins):
    make_bundle(tmp_path)
    tmp_path.chmod(0o700)
    before = tree_snapshot(tmp_path)

    result = bundle.verify_bundle(tmp_path, "bundle.json")

    assert result["status"] == "prestart_bundle_loaded_not_runtime_matched"
    assert result["executable"] is False
    assert tree_snapshot(tmp_path) == before

    symlink_root = tmp_path.parent / f"{tmp_path.name}-root-symlink"
    symlink_root.symlink_to(tmp_path, target_is_directory=True)
    try:
        with pytest.raises(bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_ROOT_INVALID"):
            bundle.verify_bundle(symlink_root, "bundle.json")
        assert tree_snapshot(tmp_path) == before
    finally:
        symlink_root.unlink(missing_ok=True)

    try:
        tmp_path.chmod(0o777)
        with pytest.raises(
                bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_ROOT_PERMISSIONS_INVALID"):
            bundle.verify_bundle(tmp_path, "bundle.json")
        assert tree_snapshot(tmp_path) == before
    finally:
        tmp_path.chmod(0o700)


def test_cli_tampered_bundle_fails_without_creating_or_modifying_files(tmp_path, trust_pins, capsys):
    make_bundle(tmp_path)
    target = tmp_path / "artifacts" / "lock.bin"
    target.write_bytes(b"tampered lock")
    before = tree_snapshot(tmp_path)
    verify = bundle.verify_bundle
    bundle.verify_bundle = lambda root, manifest: verify(root, manifest, test_filesystem=True)
    try:
        exit_code = bundle.main(["--bundle-root", str(tmp_path), "--manifest", "bundle.json"])
    finally:
        bundle.verify_bundle = verify
    assert exit_code == 2
    response = json.loads(capsys.readouterr().out)
    assert response == {"reason": "A22N_AUTH_ACTUAL_ARTIFACT_HASH_MISMATCH", "status": "rejected"}
    assert tree_snapshot(tmp_path) == before


def test_bundle_rejects_traversal_and_extra_runtime_claims_before_mutation(tmp_path, trust_pins):
    manifest, _ = make_bundle(tmp_path)
    manifest["artifacts"]["lock"] = "../outside"
    (tmp_path / "bundle.json").write_text(json.dumps(manifest), encoding="utf-8")
    changed = tree_snapshot(tmp_path)
    with pytest.raises(bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_PATH_INVALID"):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)
    assert tree_snapshot(tmp_path) == changed
    manifest["artifacts"]["lock"] = "artifacts/lock.bin"
    manifest["observed_runtime"] = {"daemon_id": "forged"}
    (tmp_path / "bundle.json").write_text(json.dumps(manifest), encoding="utf-8")
    changed = tree_snapshot(tmp_path)
    with pytest.raises(bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_MANIFEST_INVALID"):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)
    assert tree_snapshot(tmp_path) == changed


def test_bundle_rejects_symlink_input(tmp_path, trust_pins):
    make_bundle(tmp_path)
    file_path = tmp_path / "artifacts" / "candidate.bin"
    real_path = tmp_path / "candidate-real.bin"
    file_path.replace(real_path)
    try:
        file_path.symlink_to(real_path)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is unavailable on this Windows test host")
    before = tree_snapshot(tmp_path)
    with pytest.raises(bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_FILE_UNSAFE"):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)
    assert tree_snapshot(tmp_path) == before


def test_bundle_rejects_bad_signed_binding_without_writing_receipts(tmp_path, trust_pins):
    make_bundle(tmp_path)
    path = tmp_path / "runtime-binding.json"
    path.write_bytes(path.read_bytes() + b" ")
    before = tree_snapshot(tmp_path)
    with pytest.raises(bundle.PrestartBundleError, match="A22N_VM113_AUTH_RUNTIME_BINDING_HASH_MISMATCH"):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)
    assert tree_snapshot(tmp_path) == before
