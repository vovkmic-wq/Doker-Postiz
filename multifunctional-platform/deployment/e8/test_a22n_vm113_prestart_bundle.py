"""Synthetic offline tests for the non-executable VM113 bundle loader."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import a22n_create_authorization as authorization
import a22n_vm113_prestart_bundle as bundle
import a22n_capacity_receipt as capacity_policy
import a22n_capacity_challenge as capacity_challenge
from a22n_capacity_receipt_v3 import sign_capacity_receipt_v3


PRIVATE = Ed25519PrivateKey.generate()
PUBLIC = PRIVATE.public_key().public_bytes(
    serialization.Encoding.Raw, serialization.PublicFormat.Raw
)
KEY_ID = "synthetic-vm113-owner-v1"
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
POLICY = b"policy bytes"
OWNER_LOCK = b"owner lock bytes"
VOLUME_UUID = "53669360-37ee-4259-a109-287c190cb355"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def signed(payload: dict, *, auth: bool = False) -> bytes:
    signature = base64.b64encode(PRIVATE.sign(authorization.canonical_bytes(payload))).decode(
        "ascii"
    )
    envelope = {
        "payload": payload,
        "signature": {"algorithm": "Ed25519", "key_id": KEY_ID, "value": signature},
    }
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
        "vmid": 113,
        "boot_id": str(UUID(int=113)),
        "daemon_id": "claimed-daemon-id",
        "socket_device": 1,
        "socket_inode": 2,
        "socket_peer_pid": 3,
        "socket_peer_uid": 0,
        "socket_peer_gid": 0,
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
            "vmid": 113,
            "host_id": "claimed-host-id",
            "daemon_id": "claimed-daemon-id",
            "instance_id": "news",
            "project": "news-vm113",
            "agent_version": "0.15.28",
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
            "argv": [
                "/usr/bin/docker",
                "compose",
                "--project-name",
                "news-vm113",
                "--file",
                "/srv/max-postiz-e1/a22n/news/compose.merged.yaml",
                "create",
                "--pull",
                "never",
                "--no-build",
                "news",
            ],
            "cwd": "/srv/max-postiz-e1/a22n/news",
            "merged_compose_path": "/srv/max-postiz-e1/a22n/news/compose.merged.yaml",
            "env": {
                "PATH": "/usr/bin:/bin",
                "HOME": "/nonexistent",
                "DOCKER_HOST": "unix:///var/run/docker.sock",
                "COMPOSE_DISABLE_ENV_FILE": "1",
                "COMPOSE_PROJECT_NAME": "news-vm113",
            },
            "docker_cli_path": "/usr/bin/docker",
            "docker_cli_version": "29.0.0",
            "docker_cli_sha256": sha(evidence["docker_cli"]),
            "compose_plugin_path": "/usr/libexec/docker/cli-plugins/docker-compose",
            "compose_plugin_version": "2.5.0",
            "compose_plugin_sha256": sha(evidence["compose_plugin"]),
        },
    }
    auth_payload["vm113_runtime_binding_sha256"] = sha(raw_binding)
    raw_auth = signed(auth_payload, auth=True)

    files = {
        "authorization.json": raw_auth,
        "runtime-binding.json": raw_binding,
        "capacity-policy.json": b"historical capacity policy",
        "capacity-challenge.json": b"historical capacity challenge",
        "capacity-receipt.json": b"historical capacity receipt",
        **{f"artifacts/{name}.bin": raw for name, raw in evidence.items()},
        **{f"sources/{index}.yaml": raw for index, raw in enumerate(source_inputs.values())},
        **{f"receipts/{name}.json": raw for name, raw in image_receipts.items()},
        **{f"targets/{name}.json": raw for name, raw in target_artifacts.items()},
    }
    manifest = {
        "schema_version": 2,
        "authorization": "authorization.json",
        "runtime_binding": "runtime-binding.json",
        "capacity_policy": "capacity-policy.json",
        "capacity_challenge": "capacity-challenge.json",
        "capacity_receipt": "capacity-receipt.json",
        "artifacts": {name: f"artifacts/{name}.bin" for name in evidence},
        "source_inputs": {
            path: f"sources/{index}.yaml" for index, path in enumerate(source_inputs)
        },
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
    return {
        path.relative_to(root).as_posix(): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file()
    }


def test_bundle_fails_closed_on_historical_v2_authorization(tmp_path, trust_pins):
    manifest, _ = make_bundle(tmp_path)
    schema = json.loads(
        (Path(bundle.__file__).with_name("a22n-vm113-prestart-bundle.schema.json")).read_text()
    )
    authorization.Draft202012Validator.check_schema(schema)
    assert authorization.Draft202012Validator(schema).is_valid(manifest)
    before = tree_snapshot(tmp_path)
    with pytest.raises(
        bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_AUTH_VERSION_UNSUPPORTED"
    ):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)
    assert tree_snapshot(tmp_path) == before


@pytest.mark.skipif(
    sys.platform != "linux" or not hasattr(os, "geteuid") or os.geteuid() != 0,
    reason="default POSIX root-FD path requires Linux root",
)
def test_default_root_fd_path_rejects_legacy_bundle_and_rejects_symlink_or_writable_root(
    tmp_path, trust_pins
):
    make_bundle(tmp_path)
    tmp_path.chmod(0o700)
    before = tree_snapshot(tmp_path)

    with pytest.raises(
        bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_AUTH_VERSION_UNSUPPORTED"
    ):
        bundle.verify_bundle(tmp_path, "bundle.json")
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
            bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_ROOT_PERMISSIONS_INVALID"
        ):
            bundle.verify_bundle(tmp_path, "bundle.json")
        assert tree_snapshot(tmp_path) == before
    finally:
        tmp_path.chmod(0o700)


def test_cli_rejects_historical_v2_bundle_without_creating_or_modifying_files(
    tmp_path, trust_pins, capsys
):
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
    assert response == {
        "reason": "A22N_PRESTART_BUNDLE_AUTH_VERSION_UNSUPPORTED",
        "status": "rejected",
    }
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


def test_bundle_rejects_historical_v2_before_checking_binding_without_writes(tmp_path, trust_pins):
    make_bundle(tmp_path)
    path = tmp_path / "runtime-binding.json"
    path.write_bytes(path.read_bytes() + b" ")
    before = tree_snapshot(tmp_path)
    with pytest.raises(
        bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_AUTH_VERSION_UNSUPPORTED"
    ):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)
    assert tree_snapshot(tmp_path) == before


CAPACITY_PRIVATE = Ed25519PrivateKey.generate()
CAPACITY_PUBLIC = CAPACITY_PRIVATE.public_key().public_bytes(
    serialization.Encoding.Raw,
    serialization.PublicFormat.Raw,
)
CAPACITY_KEY_ID = "synthetic-capacity-observer-v1"
OBSERVER_ID = "synthetic-omv-vm113"
DATA_ROOT = "/srv/max-postiz-e1/docker"
NETWORKS = {"news-control": "a" * 64, "news-default": "b" * 64}
FILESYSTEMS = [
    {
        "paths": ["/"],
        "mountpoint": "/",
        "mount_uuid": "00000000-0000-0000-0000-000000000001",
        "device": "8:1",
        "minimum_available_bytes": 100,
        "minimum_available_inodes": 10,
    },
    {
        "paths": [DATA_ROOT],
        "mountpoint": "/srv/max-postiz-e1",
        "mount_uuid": "00000000-0000-0000-0000-000000000032",
        "device": "8:32",
        "minimum_available_bytes": 200,
        "minimum_available_inodes": 20,
    },
]


def signed_by_capacity(payload: dict) -> bytes:
    signature = base64.b64encode(
        CAPACITY_PRIVATE.sign(authorization.canonical_bytes(payload))
    ).decode()
    return authorization.canonical_bytes(
        {
            "payload": payload,
            "signature": {"algorithm": "Ed25519", "key_id": CAPACITY_KEY_ID, "value": signature},
        }
    )


def make_v4_bundle(
    root: Path, *, max_receipt_age_seconds: int = 900, observed_age_seconds: int = 0,
) -> dict:
    """Create a complete synthetic v4/v3 bundle without live claims or effects."""
    now = NOW
    evidence = {
        "candidate": b"candidate plan v4",
        "lock": b"full stack lock v4",
        "manifest": b"manifest v4",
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
    }
    runtime = {
        "vmid": 113,
        "boot_id": str(UUID(int=113)),
        "daemon_id": "claimed-daemon-id",
        "socket_device": 1,
        "socket_inode": 2,
        "socket_peer_pid": 3,
        "socket_peer_uid": 0,
        "socket_peer_gid": 0,
        "docker_data_root": DATA_ROOT,
    }
    candidate_sha = sha(evidence["candidate"])
    mount_rows = [
        {key: row[key] for key in ("paths", "mountpoint", "mount_uuid", "device")}
        for row in FILESYSTEMS
    ]
    target_artifacts["mount_inventory"] = authorization.canonical_bytes(
        {
            "schema": "a22n-vm113-filesystem-inventory-v1",
            "plan_sha256": candidate_sha,
            "filesystems": mount_rows,
        }
    )
    policy_payload = {
        "schema": capacity_policy.CAPACITY_POLICY_SCHEMA,
        "policy_id": "synthetic-vm113-policy",
        "policy_version": "test-v1",
        "issued_at": "2026-12-06T11:59:00Z",
        "expires_at": "2026-12-06T13:00:00Z",
        "max_receipt_age_seconds": max_receipt_age_seconds,
        "plan_sha256": candidate_sha,
        "observer": {"observer_id": OBSERVER_ID},
        "guest": {"vmid": 113, "boot_id": runtime["boot_id"]},
        "docker": {"daemon_id": runtime["daemon_id"], "data_root": DATA_ROOT},
        "filesystems": FILESYSTEMS,
    }
    raw_policy = signed_by_capacity(policy_payload)
    policy_sha = sha(raw_policy)
    binding_payload = {
        "schema": "a22n-vm113-runtime-binding-v3",
        "expires_at": "2030-01-01T00:00:00Z",
        "runtime": runtime,
        "policy_sha256": sha(POLICY),
        "owner_lock_sha256": sha(OWNER_LOCK),
        "merged_compose_sha256": sha(evidence["merged_compose"]),
        "compose_cli_sha256": sha(evidence["compose_plugin"]),
        **{f"{name}_sha256": sha(raw) for name, raw in target_artifacts.items()},
        "capacity_observer_id": OBSERVER_ID,
        "capacity_observer_key_id": CAPACITY_KEY_ID,
        "capacity_observer_public_key_b64": base64.b64encode(CAPACITY_PUBLIC).decode(),
        "capacity_observer_public_key_sha256": sha(CAPACITY_PUBLIC),
    }
    raw_binding = signed(binding_payload)
    auth_payload = {
        "authorization_id": str(UUID(int=4)),
        "nonce": "n" * 32,
        "issued_at": "2026-12-06T11:59:00Z",
        "expires_at": "2026-12-06T12:04:00Z",
        "target": {
            "vmid": 113,
            "host_id": "claimed-host-id",
            "daemon_id": runtime["daemon_id"],
            "instance_id": "news",
            "project": "news-vm113",
            "agent_version": "0.15.28",
            "volume_uuid": VOLUME_UUID,
        },
        "bindings": {
            "candidate_sha256": candidate_sha,
            "lock_sha256": sha(evidence["lock"]),
            "manifest_sha256": sha(evidence["manifest"]),
            "merged_compose_sha256": sha(evidence["merged_compose"]),
            "policy_sha256": sha(POLICY),
            "owner_lock_sha256": sha(OWNER_LOCK),
            "capacity_policy_sha256": policy_sha,
            "source_inputs": {path: sha(raw) for path, raw in source_inputs.items()},
            "image_receipts": {key: sha(raw) for key, raw in image_receipts.items()},
            "networks": NETWORKS,
            "volume_uuid": VOLUME_UUID,
        },
        "allowlist": {"services": ["news"], "images": {"news": "b" * 64}},
        "create_command": {
            "argv": [
                "/usr/bin/docker",
                "compose",
                "--project-name",
                "news-vm113",
                "--file",
                "/srv/max-postiz-e1/a22n/news/compose.merged.yaml",
                "create",
                "--pull",
                "never",
                "--no-build",
                "news",
            ],
            "cwd": "/srv/max-postiz-e1/a22n/news",
            "merged_compose_path": "/srv/max-postiz-e1/a22n/news/compose.merged.yaml",
            "env": {
                "PATH": "/usr/bin:/bin",
                "HOME": "/nonexistent",
                "DOCKER_HOST": "unix:///var/run/docker.sock",
                "COMPOSE_DISABLE_ENV_FILE": "1",
                "COMPOSE_PROJECT_NAME": "news-vm113",
            },
            "docker_cli_path": "/usr/bin/docker",
            "docker_cli_version": "29.0.0",
            "docker_cli_sha256": sha(evidence["docker_cli"]),
            "compose_plugin_path": "/usr/libexec/docker/cli-plugins/docker-compose",
            "compose_plugin_version": "2.5.0",
            "compose_plugin_sha256": sha(evidence["compose_plugin"]),
        },
        "vm113_runtime_binding_sha256": sha(raw_binding),
    }
    raw_auth_value = json.loads(signed(auth_payload))
    raw_auth_value["schema_version"] = 4
    raw_auth = authorization.canonical_bytes(raw_auth_value)
    raw_challenge = capacity_challenge.create_capacity_challenge(
        policy_sha256=policy_sha,
        plan_sha256=candidate_sha,
        runtime_binding_sha256=sha(raw_binding),
        now=now - timedelta(seconds=max(5, observed_age_seconds + 1)),
    )
    sample = {
        "guest": {"vmid": 113, "boot_id": runtime["boot_id"]},
        "docker": {"daemon_id": runtime["daemon_id"], "data_root": DATA_ROOT},
        "filesystems": [
            {
                key: list(row[key]) if key == "paths" else row[key]
                for key in ("paths", "mountpoint", "mount_uuid", "device")
            }
            | {"available_bytes": 5000, "available_inodes": 500}
            for row in FILESYSTEMS
        ],
    }
    raw_receipt = sign_capacity_receipt_v3(
        raw_challenge,
        sample=sample,
        network_ids=NETWORKS,
        observed_at=now - timedelta(seconds=observed_age_seconds),
        sequence=12,
        observer_id=OBSERVER_ID,
        key_id=CAPACITY_KEY_ID,
        signing_key=CAPACITY_PRIVATE,
        expected_policy_sha256=policy_sha,
        expected_plan_sha256=candidate_sha,
        expected_runtime_binding_sha256=sha(raw_binding),
        now=now,
    )
    files = {
        "authorization.json": raw_auth,
        "runtime-binding.json": raw_binding,
        "capacity-policy.json": raw_policy,
        "capacity-challenge.json": raw_challenge,
        "capacity-receipt.json": raw_receipt,
        **{f"artifacts/{name}.bin": raw for name, raw in evidence.items()},
        **{f"sources/{index}.yaml": raw for index, raw in enumerate(source_inputs.values())},
        **{f"receipts/{name}.json": raw for name, raw in image_receipts.items()},
        **{f"targets/{name}.json": raw for name, raw in target_artifacts.items()},
    }
    manifest = {
        "schema_version": 2,
        "authorization": "authorization.json",
        "runtime_binding": "runtime-binding.json",
        "capacity_policy": "capacity-policy.json",
        "capacity_challenge": "capacity-challenge.json",
        "capacity_receipt": "capacity-receipt.json",
        "artifacts": {name: f"artifacts/{name}.bin" for name in evidence},
        "source_inputs": {
            path: f"sources/{index}.yaml" for index, path in enumerate(source_inputs)
        },
        "image_receipts": {name: f"receipts/{name}.json" for name in image_receipts},
        "target_artifacts": {name: f"targets/{name}.json" for name in target_artifacts},
    }
    for relative, raw in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    (root / "bundle.json").write_text(json.dumps(manifest, separators=(",", ":")), encoding="utf-8")
    return manifest


def test_v2_bundle_verifies_v4_v3_static_evidence_without_runtime_or_replay_authority(
    tmp_path, trust_pins
):
    make_v4_bundle(tmp_path)
    first = bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)
    second = bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)
    assert first["status"] == "prestart_bundle_loaded_not_runtime_matched"
    assert first["executable"] is False
    assert (
        first["signed_bundle"]["status"]
        == "signed_bundle_v2_verified_not_runtime_matched_not_replay_consumed"
    )
    assert first["signed_bundle"]["replay_state"] == "not_checked_or_consumed_by_offline_loader"
    assert first["signed_bundle"]["capacity_receipt"]["status"].endswith("verified_not_authorized")
    assert first["capacity_receipt_sha256"] == second["capacity_receipt_sha256"]


def test_v2_bundle_enforces_signed_policy_receipt_age_before_reporting_receipt_verified(
    tmp_path, trust_pins
):
    make_v4_bundle(tmp_path, max_receipt_age_seconds=5, observed_age_seconds=6)
    with pytest.raises(bundle.PrestartBundleError, match="A22N_CHALLENGE_RECEIPT_STALE"):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)


def test_v2_bundle_rejects_receipt_change_without_signature(tmp_path, trust_pins):
    make_v4_bundle(tmp_path)
    receipt = tmp_path / "capacity-receipt.json"
    value = json.loads(receipt.read_text(encoding="utf-8"))
    value["payload"]["docker"]["network_ids"]["news-default"] = "c" * 64
    receipt.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(bundle.PrestartBundleError, match="A22N_CHALLENGE_SIGNATURE_INVALID"):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)


@pytest.mark.parametrize("legacy_version", [2, 3, 5])
def test_v2_bundle_rejects_authorization_downgrade_and_unknown_version(
    tmp_path, trust_pins, legacy_version
):
    make_v4_bundle(tmp_path)
    auth_path = tmp_path / "authorization.json"
    envelope = json.loads(auth_path.read_text(encoding="utf-8"))
    envelope["schema_version"] = legacy_version
    auth_path.write_bytes(authorization.canonical_bytes(envelope))
    with pytest.raises(
        bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_AUTH_VERSION_UNSUPPORTED"
    ):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)


def test_v2_bundle_requires_exact_runtime_binding_v3(tmp_path, trust_pins):
    make_v4_bundle(tmp_path)
    binding_path = tmp_path / "runtime-binding.json"
    binding_payload = json.loads(binding_path.read_text(encoding="utf-8"))["payload"]
    binding_payload["schema"] = "a22n-vm113-runtime-binding-v2"
    raw_binding = signed(binding_payload)
    binding_path.write_bytes(raw_binding)
    auth_path = tmp_path / "authorization.json"
    auth_envelope = json.loads(auth_path.read_text(encoding="utf-8"))
    auth_envelope["payload"]["vm113_runtime_binding_sha256"] = sha(raw_binding)
    auth_envelope["signature"]["value"] = base64.b64encode(
        PRIVATE.sign(authorization.canonical_bytes(auth_envelope["payload"]))
    ).decode()
    auth_path.write_bytes(authorization.canonical_bytes(auth_envelope))
    with pytest.raises(
        bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_BINDING_VERSION_UNSUPPORTED"
    ):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)


def test_v2_bundle_accepts_manifest_at_exact_byte_limit(tmp_path, trust_pins):
    make_v4_bundle(tmp_path)
    manifest_path = tmp_path / "bundle.json"
    raw = manifest_path.read_bytes()
    assert len(raw) < bundle.MAX_MANIFEST_BYTES
    manifest_path.write_bytes(raw + b" " * (bundle.MAX_MANIFEST_BYTES - len(raw)))

    result = bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)

    assert result["status"] == "prestart_bundle_loaded_not_runtime_matched"
    assert result["executable"] is False


def test_v2_bundle_accepts_exact_maximum_total_file_count(tmp_path):
    manifest = make_v4_bundle(tmp_path)
    manifest["source_inputs"] = {
        f"/srv/sources/{index}.yaml": f"sources/{index}.yaml" for index in range(128)
    }
    manifest["image_receipts"] = {
        f"image-{index}": f"receipts/{index}.json" for index in range(110)
    }

    validated = bundle._validate_manifest(manifest)

    assert validated is manifest
    path_count = (
        5
        + len(manifest["artifacts"])
        + len(manifest["target_artifacts"])
        + len(manifest["source_inputs"])
        + len(manifest["image_receipts"])
    )
    assert path_count == bundle.MAX_BUNDLE_FILES - 1
    assert path_count + 1 == bundle.MAX_BUNDLE_FILES  # includes bundle.json


def test_v2_bundle_file_reader_accepts_exact_per_file_byte_limit(tmp_path):
    payload = tmp_path / "max-file.bin"
    with payload.open("wb") as stream:
        stream.truncate(bundle.MAX_BUNDLE_FILE_BYTES)

    raw = bundle._read_file(
        tmp_path,
        "max-file.bin",
        limit=bundle.MAX_BUNDLE_FILE_BYTES,
        code="TEST_FILE_UNSAFE",
        test_filesystem=True,
        root_fd=None,
    )

    assert len(raw) == bundle.MAX_BUNDLE_FILE_BYTES


def test_v2_bundle_accepts_exact_aggregate_byte_limit_before_artifact_validation(
    tmp_path, trust_pins
):
    manifest = make_v4_bundle(tmp_path)
    manifest_path = tmp_path / "bundle.json"
    raw_manifest = manifest_path.read_bytes()
    relative_paths = [
        manifest["authorization"],
        manifest["runtime_binding"],
        manifest["capacity_policy"],
        manifest["capacity_challenge"],
        manifest["capacity_receipt"],
        *manifest["artifacts"].values(),
        *manifest["source_inputs"].values(),
        *manifest["image_receipts"].values(),
        *manifest["target_artifacts"].values(),
    ]
    artifact_names = ("candidate", "lock", "manifest", "merged_compose")
    artifact_paths = [tmp_path / manifest["artifacts"][name] for name in artifact_names]
    other_bytes = len(raw_manifest) + sum(
        (tmp_path / relative).stat().st_size
        for relative in relative_paths
        if relative not in {manifest["artifacts"][name] for name in artifact_names}
    )
    remaining = bundle.MAX_BUNDLE_TOTAL_BYTES - other_bytes
    base_size, remainder = divmod(remaining, len(artifact_paths))
    artifact_sizes = [base_size + (index < remainder) for index in range(len(artifact_paths))]
    for path, size in zip(artifact_paths, artifact_sizes, strict=True):
        with path.open("wb") as stream:
            stream.truncate(size)

    measured_total = len(raw_manifest) + sum(
        (tmp_path / relative).stat().st_size for relative in relative_paths
    )
    assert measured_total == bundle.MAX_BUNDLE_TOTAL_BYTES
    assert all(size <= bundle.MAX_BUNDLE_FILE_BYTES for size in artifact_sizes)
    with pytest.raises(bundle.PrestartBundleError, match="A22N_AUTH_ACTUAL_ARTIFACT_HASH_MISMATCH"):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)


def test_v2_bundle_rejects_malformed_receipt_signature_encoding(tmp_path, trust_pins):
    make_v4_bundle(tmp_path)
    receipt_path = tmp_path / "capacity-receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["signature"]["value"] = "!not-base64!"
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

    with pytest.raises(bundle.PrestartBundleError, match="A22N_CHALLENGE_SCHEMA_INVALID"):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)


def test_v2_bundle_rejects_manifest_over_byte_limit_before_parsing(tmp_path, trust_pins):
    manifest_path = tmp_path / "bundle.json"
    manifest_path.write_bytes(b" " * (bundle.MAX_MANIFEST_BYTES + 1))
    with pytest.raises(bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_MANIFEST_UNSAFE"):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)


def test_v2_bundle_rejects_single_file_over_byte_limit(tmp_path, trust_pins):
    make_v4_bundle(tmp_path)
    oversized = tmp_path / "artifacts" / "candidate.bin"
    with oversized.open("wb") as stream:
        stream.truncate(bundle.MAX_BUNDLE_FILE_BYTES + 1)
    with pytest.raises(bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_FILE_UNSAFE"):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)


def test_v2_bundle_rejects_aggregate_over_byte_limit(tmp_path, trust_pins):
    make_v4_bundle(tmp_path)
    for name in ("candidate", "lock", "manifest", "merged_compose"):
        oversized = tmp_path / "artifacts" / f"{name}.bin"
        with oversized.open("wb") as stream:
            stream.truncate(bundle.MAX_BUNDLE_FILE_BYTES)
    with pytest.raises(bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_TOO_LARGE"):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)


def test_v2_bundle_rejects_one_over_total_file_limit_before_opening_files(tmp_path, trust_pins):
    manifest = make_v4_bundle(tmp_path)
    manifest["source_inputs"] = {
        f"/srv/sources/{index}": f"sources/{index}.yaml" for index in range(128)
    }
    manifest["image_receipts"] = {
        f"image-{index}": f"receipts/{index}.json" for index in range(111)
    }
    (tmp_path / "bundle.json").write_text(json.dumps(manifest), encoding="utf-8")
    payload_path_count = (
        5
        + len(manifest["artifacts"])
        + len(manifest["target_artifacts"])
        + len(manifest["source_inputs"])
        + len(manifest["image_receipts"])
    )
    assert payload_path_count == bundle.MAX_BUNDLE_FILES
    with pytest.raises(bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_MANIFEST_INVALID"):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)


def test_v2_bundle_rejects_path_identity_swap_after_file_read(tmp_path, trust_pins, monkeypatch):
    make_v4_bundle(tmp_path)
    replacement = tmp_path / "replacement.bin"
    replacement.write_bytes(b"replacement inode with different bytes")
    original = bundle.secure_paths._open_host_path
    target_path = "/artifacts/candidate.bin"
    calls = 0

    def swapped_on_recheck(path, *args, **kwargs):
        nonlocal calls
        if path == target_path:
            calls += 1
            if calls == 2:
                fd = os.open(replacement, os.O_RDONLY)
                return fd, os.fstat(fd), replacement
        return original(path, *args, **kwargs)

    monkeypatch.setattr(bundle.secure_paths, "_open_host_path", swapped_on_recheck)
    with pytest.raises(bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_FILE_UNSAFE"):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)


def test_v2_bundle_rejects_authorization_policy_binding_drift(tmp_path, trust_pins):
    make_v4_bundle(tmp_path)
    auth_path = tmp_path / "authorization.json"
    envelope = json.loads(auth_path.read_text(encoding="utf-8"))
    envelope["payload"]["bindings"]["capacity_policy_sha256"] = "f" * 64
    envelope["signature"]["value"] = base64.b64encode(
        PRIVATE.sign(authorization.canonical_bytes(envelope["payload"]))
    ).decode()
    auth_path.write_bytes(authorization.canonical_bytes(envelope))
    with pytest.raises(
        bundle.PrestartBundleError, match="A22N_PRESTART_BUNDLE_CAPACITY_TRUST_INVALID"
    ):
        bundle.verify_bundle(tmp_path, "bundle.json", test_filesystem=True)
