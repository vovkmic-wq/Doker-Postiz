"""Offline-only tests for signed A22-N create authorization."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import threading
from uuid import UUID

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import a22n_create_authorization as authorization
from a22n_create_authorization import (
    CreateAuthorizationError,
    CreateConsumeUnavailable,
    canonical_bytes,
    _consume_authorization_for_test,
    _initialize_test_consume_journal,
    CONSUME_COLUMNS,
    CONSUME_APPLICATION_ID,
    CONSUME_SCHEMA_VERSION,
    verify_actual_evidence,
    verify_authorization,
)
READ_TRUSTED_PINS = authorization._read_trusted_pins


NOW = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
PRIVATE = Ed25519PrivateKey.generate()
PUBLIC = PRIVATE.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
KEY_ID = "a22n-test-owner-v1"
CAPACITY_KEY_ID = "a22n-capacity-test-v1"
CAPACITY_PRIVATE = Ed25519PrivateKey.generate()
CAPACITY_PUBLIC = CAPACITY_PRIVATE.public_key().public_bytes(
    serialization.Encoding.Raw, serialization.PublicFormat.Raw,
)


def sha(char: str) -> str:
    return char * 64


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_authorization_schemas_are_immutable_versioned_contracts() -> None:
    schema_dir = Path(authorization.__file__).parent
    v1 = json.loads((schema_dir / "a22n-create-authorization.schema.json").read_text(encoding="utf-8"))
    v2 = json.loads((schema_dir / "a22n-vm113-create-authorization-v2.schema.json").read_text(encoding="utf-8"))
    v3 = json.loads((schema_dir / "a22n-vm113-create-authorization-v3.schema.json").read_text(encoding="utf-8"))
    v4 = json.loads((schema_dir / "a22n-vm113-create-authorization-v4.schema.json").read_text(encoding="utf-8"))

    assert v1["$id"].endswith("a22n-create-authorization-v1.json")
    assert v1["properties"]["schema_version"]["const"] == 1
    assert v1["$defs"]["payload"]["properties"]["target"]["properties"]["vmid"]["const"] == 102
    assert v2["properties"]["schema_version"]["const"] == 2
    assert "vm113_runtime_binding_sha256" in v2["$defs"]["payload"]["required"]
    assert v2["$defs"]["payload"]["properties"]["target"]["properties"]["vmid"]["const"] == 113
    assert v3["properties"]["schema_version"]["const"] == 3
    assert {"capacity_policy_sha256", "capacity_receipt_sha256"} <= set(
        v3["$defs"]["payload"]["properties"]["bindings"]["required"]
    )
    assert v3["$defs"]["payload"]["properties"]["target"]["properties"]["vmid"]["const"] == 113
    v4_bindings = v4["$defs"]["payload"]["properties"]["bindings"]
    assert v4["properties"]["schema_version"]["const"] == 4
    assert "capacity_policy_sha256" in v4_bindings["required"]
    assert "capacity_receipt_sha256" not in v4_bindings["required"]
    assert "capacity_receipt_sha256" not in v4_bindings["properties"]
    assert v4["$defs"]["payload"]["properties"]["target"]["properties"]["vmid"]["const"] == 113
    for schema in (v1, v2, v3, v4):
        authorization.Draft202012Validator.check_schema(schema)


def payload() -> dict:
    return {
        "authorization_id": str(UUID(int=1)),
        "nonce": "n" * 32,
        "issued_at": "2026-12-03T09:00:00Z",
        "expires_at": "2026-12-03T11:00:00Z",
        "target": {
            "vmid": 102, "host_id": "pve-test-node", "daemon_id": "docker-test-daemon",
            "instance_id": "news", "project": "news-a22n", "agent_version": "0.15.28",
            "volume_uuid": str(UUID(int=2)),
        },
        "bindings": {
            "candidate_sha256": sha_bytes(b"candidate"), "lock_sha256": sha_bytes(b"lock"), "manifest_sha256": sha_bytes(b"manifest"),
            "merged_compose_sha256": sha_bytes(b"merged-compose"), "policy_sha256": sha_bytes(b"policy"), "owner_lock_sha256": sha_bytes(b"owner-lock"),
            "source_inputs": {"/srv/max-postiz-e1/a22n/news/compose.yaml": sha_bytes(b"source-input")},
            "image_receipts": {"news-api": sha_bytes(b"image-receipt")}, "networks": {"news_internal": "a" * 64},
            "volume_uuid": str(UUID(int=2)),
        },
        "allowlist": {"services": ["news-api"], "images": {"news-api": sha("f")}},
        "create_command": {
            "argv": ["/usr/bin/docker", "compose", "--project-name", "news-a22n", "--file", "/srv/max-postiz-e1/a22n/news/compose.merged.yaml", "create", "--pull", "never", "--no-build", "news-api"],
            "cwd": "/srv/max-postiz-e1/a22n/news", "merged_compose_path": "/srv/max-postiz-e1/a22n/news/compose.merged.yaml",
            "env": {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "DOCKER_HOST": "unix:///var/run/docker.sock", "COMPOSE_DISABLE_ENV_FILE": "1", "COMPOSE_PROJECT_NAME": "news-a22n"},
            "docker_cli_path": "/usr/bin/docker", "docker_cli_version": "27.5.1", "docker_cli_sha256": sha_bytes(b"docker-cli"),
            "compose_plugin_path": "/usr/libexec/docker/cli-plugins/docker-compose",
            "compose_plugin_version": "v2.4.2", "compose_plugin_sha256": sha_bytes(b"compose-plugin"),
        },
    }


def signed(payload_value: dict | None = None) -> dict:
    body = payload_value or payload()
    return {
        "schema_version": 1,
        "payload": body,
        "signature": {"algorithm": "Ed25519", "key_id": KEY_ID, "value": base64.b64encode(PRIVATE.sign(canonical_bytes(body))).decode("ascii")},
    }


def _capacity_sign(payload_value: dict) -> bytes:
    return json.dumps({
        "payload": payload_value,
        "signature": {
            "algorithm": "Ed25519", "key_id": CAPACITY_KEY_ID,
            "value": base64.b64encode(CAPACITY_PRIVATE.sign(canonical_bytes(payload_value))).decode("ascii"),
        },
    }, separators=(",", ":")).encode("utf-8")


def _capacity_evidence(intent: dict, identity: dict):
    import a22n_capacity_receipt as capacity

    plan_sha = intent["bindings"]["candidate_sha256"]
    filesystems = [
        {"paths": ["/"], "mountpoint": "/", "mount_uuid": str(UUID(int=101)), "device": "8:1",
         "minimum_available_bytes": 1000, "minimum_available_inodes": 100},
        {"paths": ["/srv/a22n/docker"], "mountpoint": "/srv/a22n",
         "mount_uuid": str(UUID(int=102)), "device": "8:32",
         "minimum_available_bytes": 1000, "minimum_available_inodes": 100},
    ]
    raw_inventory = canonical_bytes({
        "schema": "a22n-vm113-filesystem-inventory-v1", "plan_sha256": plan_sha,
        "filesystems": [{key: row[key] for key in ("paths", "mountpoint", "mount_uuid", "device")}
                        for row in filesystems],
    })
    raw_policy = _capacity_sign({
        "schema": capacity.CAPACITY_POLICY_SCHEMA, "policy_id": "synthetic-vm113-capacity",
        "policy_version": "test-v1", "issued_at": "2026-12-03T09:00:00Z",
        "expires_at": "2026-12-03T11:00:00Z", "max_receipt_age_seconds": 900,
        "plan_sha256": plan_sha, "observer": {"observer_id": "synthetic-observer"},
        "guest": {"vmid": 113, "boot_id": identity["boot_id"]},
        "docker": {"daemon_id": intent["target"]["daemon_id"], "data_root": "/srv/a22n/docker"},
        "filesystems": filesystems,
    })
    policy_sha = sha_bytes(raw_policy)

    def observation(observed_at):
        return _capacity_sign({
            "schema": capacity.CAPACITY_RECEIPT_SCHEMA, "policy_sha256": policy_sha,
            "plan_sha256": plan_sha, "observed_at": observed_at,
            "observer_id": "synthetic-observer",
            "guest": {"vmid": 113, "boot_id": identity["boot_id"]},
            "docker": {"daemon_id": intent["target"]["daemon_id"], "data_root": "/srv/a22n/docker"},
            "filesystems": [
                {key: row[key] for key in ("paths", "mountpoint", "mount_uuid", "device")}
                | {"available_bytes": 5000, "available_inodes": 500}
                for row in filesystems
            ],
        })

    first, second = observation("2026-12-03T09:59:00Z"), observation("2026-12-03T09:59:30Z")
    intent["bindings"]["capacity_policy_sha256"] = policy_sha
    intent["bindings"]["capacity_receipt_sha256"] = sha_bytes(second)
    return raw_policy, first, second, raw_inventory


def auth_bytes(envelope: dict | None = None) -> bytes:
    return json.dumps(envelope or signed(), separators=(",", ":")).encode("utf-8")


@pytest.fixture(autouse=True)
def operator_trust_pins(monkeypatch):
    test_pins = {
        "schema_version": 1,
        "key_id": KEY_ID,
        "public_key_b64": base64.b64encode(PUBLIC).decode("ascii"),
        "public_key_sha256": hashlib.sha256(PUBLIC).hexdigest(),
        "policy_sha256": sha_bytes(b"policy"),
        "owner_lock_sha256": sha_bytes(b"owner-lock"),
        "public_key": PUBLIC,
    }
    monkeypatch.setattr(authorization, "_read_trusted_pins", lambda: test_pins)
    monkeypatch.setattr(authorization, "_utc_now", lambda: NOW)


def verify(envelope: dict):
    return authorization._verify_authorization(auth_bytes(envelope), now=NOW)


def _v4_authorization_payload() -> dict:
    value = payload()
    value["issued_at"] = "2026-12-03T09:59:00Z"
    value["expires_at"] = "2026-12-03T10:04:00Z"
    value["target"].update(vmid=113, volume_uuid="53669360-37ee-4259-a109-287c190cb355")
    value["bindings"]["volume_uuid"] = value["target"]["volume_uuid"]
    value["bindings"]["capacity_policy_sha256"] = sha_bytes(b"capacity policy")
    value["vm113_runtime_binding_sha256"] = sha_bytes(b"owner-pinned runtime binding")
    return value


def _signed_v4(payload_value: dict | None = None) -> bytes:
    envelope = signed(payload_value or _v4_authorization_payload())
    envelope["schema_version"] = 4
    return auth_bytes(envelope)


def actual_evidence(envelope: dict) -> dict:
    return {
        "artifacts": {
            "candidate": b"candidate", "lock": b"lock", "manifest": b"manifest",
            "merged_compose": b"merged-compose", "policy": b"policy", "owner_lock": b"owner-lock",
            "docker_cli": b"docker-cli", "compose_plugin": b"compose-plugin",
        },
        "source_inputs": {"/srv/max-postiz-e1/a22n/news/compose.yaml": b"source-input"},
        "compose_files": {
            "/srv/max-postiz-e1/a22n/news/compose.yaml": b"source-input",
            "/srv/max-postiz-e1/a22n/news/compose.merged.yaml": b"merged-compose",
        },
        "image_receipts": {"news-api": b"image-receipt"},
        "networks": {"news_internal": "a" * 64},
        "volume_uuid": str(UUID(int=2)), "vmid": 102, "host_id": "pve-test-node",
        "daemon_id": "docker-test-daemon", "instance_id": "news", "project": "news-a22n",
        "agent_version": "0.15.28", "services": ["news-api"], "images": {"news-api": sha("f")},
        "tool_paths": {"docker_cli": "/usr/bin/docker", "compose_plugin": "/usr/libexec/docker/cli-plugins/docker-compose"},
        "tool_versions": {"docker_cli": "27.5.1", "compose_plugin": "v2.4.2"},
        "create_command": envelope["payload"]["create_command"],
    }


def test_signature_pin_and_full_create_bindings_verify_offline():
    result = verify(signed())
    assert result["status"] == "signed_payload_validated_not_artifact_verified"
    assert result["payload"]["target"]["vmid"] == 102
    assert result["payload"]["create_command"]["argv"][6:] == ["create", "--pull", "never", "--no-build", "news-api"]


def test_vm113_authorization_v4_matches_stable_pins_and_exact_networks_but_not_execution():
    value = _v4_authorization_payload()
    networks = dict(value["bindings"]["networks"])
    result = authorization.verify_vm113_authorization_v4(
        _signed_v4(value), reported_networks=networks,
    )
    assert result["status"] == "vm113_authorization_v4_pins_and_network_claim_matched_not_executable"
    assert result["capacity_policy_sha256"] == value["bindings"]["capacity_policy_sha256"]
    assert result["networks"] == networks


@pytest.mark.parametrize("mutation", ["missing_capacity_policy", "extra_binding", "future_receipt_hash"])
def test_vm113_authorization_v4_rejects_missing_or_unstable_binding(mutation):
    value = _v4_authorization_payload()
    if mutation == "missing_capacity_policy":
        del value["bindings"]["capacity_policy_sha256"]
    elif mutation == "extra_binding":
        value["bindings"]["unexpected"] = sha("a")
    else:
        value["bindings"]["capacity_receipt_sha256"] = sha("b")
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_SCHEMA_INVALID"):
        authorization.verify_vm113_authorization_v4(
                _signed_v4(value), reported_networks={"news_internal": "a" * 64},
        )


@pytest.mark.parametrize("network_case", ["changed", "missing", "extra"])
def test_vm113_authorization_v4_rejects_network_drift_and_signature_tampering(network_case):
    raw = _signed_v4()
    observed = {"news_internal": "b" * 64}
    if network_case == "missing":
        observed = {}
    elif network_case == "extra":
        observed = {"news_internal": "a" * 64, "unapproved": "c" * 64}
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_NETWORK_BINDING_MISMATCH"):
        authorization.verify_vm113_authorization_v4(
            raw, reported_networks=observed,
        )
    envelope = json.loads(raw)
    envelope["payload"]["bindings"]["networks"]["news_internal"] = "b" * 64
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_SIGNATURE_INVALID"):
        authorization.verify_vm113_authorization_v4(
            auth_bytes(envelope), reported_networks={"news_internal": "b" * 64},
        )


def test_vm113_authorization_v4_rejects_pin_mismatch_and_expiry():
    value = _v4_authorization_payload()
    value["bindings"]["policy_sha256"] = sha("0")
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_OUT_OF_BAND_POLICY_OR_LOCK_PIN_MISMATCH"):
        authorization.verify_vm113_authorization_v4(
            _signed_v4(value), reported_networks=value["bindings"]["networks"],
        )
    expired = _v4_authorization_payload()
    expired["expires_at"] = "2026-12-03T09:58:00Z"
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_EXPIRED_OR_NOT_YET_VALID"):
        authorization.verify_vm113_authorization_v4(
            _signed_v4(expired), reported_networks=expired["bindings"]["networks"],
        )


def test_vm113_authorization_v4_rejects_lifetime_over_five_minutes():
    value = _v4_authorization_payload()
    value["expires_at"] = "2026-12-03T10:05:00Z"
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_LIFETIME_TOO_LONG"):
        authorization.verify_vm113_authorization_v4(
            _signed_v4(value), reported_networks=value["bindings"]["networks"],
        )


@pytest.mark.parametrize("wrong_image", [False, True])
def test_vm113_create_preflight_links_signed_runtime_without_enabling_executor(wrong_image, tmp_path, monkeypatch):
    volume = "53669360-37ee-4259-a109-287c190cb355"
    intent = payload()
    intent["target"].update(vmid=113, volume_uuid=volume)
    intent["bindings"]["volume_uuid"] = volume
    identity = {
        "vmid": 113, "boot_id": str(UUID(int=113)), "daemon_id": intent["target"]["daemon_id"],
        "docker_data_root": "/srv/a22n/docker",
        "socket_device": 25, "socket_inode": 1214, "socket_peer_pid": 1,
        "socket_peer_uid": 0, "socket_peer_gid": 0,
    }
    raw_capacity_policy, raw_capacity_first, raw_capacity_second, raw_inventory = _capacity_evidence(intent, identity)
    compose = authorization.canonical_bytes({
        "name": intent["target"]["project"],
        "services": {
            name: {"image": "sha256:" + (sha_bytes(b"different-image") if wrong_image else digest)}
            for name, digest in intent["allowlist"]["images"].items()
        },
    })
    intent["bindings"]["merged_compose_sha256"] = sha_bytes(compose)
    artifacts = dict(owner_compose=b"control", oci_index=b"index", network_inventory=b"network", mount_inventory=raw_inventory)
    binding = signed({
        "schema": "a22n-vm113-runtime-binding-v3", "expires_at": intent["expires_at"],
        "runtime": identity, "policy_sha256": intent["bindings"]["policy_sha256"],
        "owner_lock_sha256": intent["bindings"]["owner_lock_sha256"],
        "merged_compose_sha256": intent["bindings"]["merged_compose_sha256"],
        "compose_cli_sha256": intent["create_command"]["compose_plugin_sha256"],
        "capacity_observer_id": "synthetic-observer", "capacity_observer_key_id": CAPACITY_KEY_ID,
        "capacity_observer_public_key_b64": base64.b64encode(CAPACITY_PUBLIC).decode("ascii"),
        "capacity_observer_public_key_sha256": sha_bytes(CAPACITY_PUBLIC),
        **{f"{name}_sha256": sha_bytes(data) for name, data in artifacts.items()},
    })
    del binding["schema_version"]
    raw_binding = auth_bytes(binding)
    intent["vm113_runtime_binding_sha256"] = sha_bytes(raw_binding)
    envelope = signed(intent)
    envelope["schema_version"] = 3
    raw = auth_bytes(envelope)
    actual = actual_evidence(envelope)
    actual.update(vmid=113, volume_uuid=volume)
    actual["artifacts"]["merged_compose"] = compose
    actual["compose_files"][intent["create_command"]["merged_compose_path"]] = compose
    verify_vm113 = authorization.verify_vm113_create_preflight
    args = {
        "runtime_identity": identity, "target_artifacts": artifacts,
        "raw_capacity_policy": raw_capacity_policy,
        "raw_capacity_first_observation": raw_capacity_first,
        "raw_capacity_second_observation": raw_capacity_second,
    }
    if wrong_image:
        with pytest.raises(CreateAuthorizationError, match="A22N_VM113_AUTH_COMPOSE_ALLOWLIST_MISMATCH"):
            verify_vm113(raw, raw_binding, actual, **args)
        return
    assert verify_vm113(raw, raw_binding, actual, **args)["status"] == "vm113_create_preflight_matched_not_executable"
    different_observer_binding = json.loads(raw_binding)["payload"]
    different_observer_binding["capacity_observer_id"] = "different-observer"
    signed_binding = signed(different_observer_binding)
    del signed_binding["schema_version"]
    raw_different_binding = auth_bytes(signed_binding)
    different_intent = deepcopy(envelope["payload"])
    different_intent["vm113_runtime_binding_sha256"] = sha_bytes(raw_different_binding)
    signed_intent = signed(different_intent)
    signed_intent["schema_version"] = 3
    with pytest.raises(CreateAuthorizationError, match="A22N_VM113_CAPACITY_OBSERVER_BINDING_MISMATCH"):
        verify_vm113(
            auth_bytes(signed_intent), raw_different_binding, actual, **args,
        )
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_ENVELOPE_INVALID"):
        verify_authorization(raw)
    with pytest.raises(CreateAuthorizationError, match="A22N_VM113_AUTH_RUNTIME_BINDING_HASH_MISMATCH"):
        verify_vm113(raw, raw_binding + b" ", actual, **args)
    with pytest.raises(CreateAuthorizationError, match="A22N_VM113_BINDING_RUNTIME_MISMATCH"):
        verify_vm113(raw, raw_binding, actual, **{**args, "runtime_identity": {**identity, "socket_inode": 9}})
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_ACTUAL_STATE_MISMATCH"):
        verify_vm113(raw, raw_binding, {**actual, "vmid": 102}, **args)
    with pytest.raises(CreateAuthorizationError, match="A22N_VM113_CAPACITY_EVIDENCE_REQUIRED"):
        verify_vm113(raw, raw_binding, actual, runtime_identity=identity, target_artifacts=artifacts)
    changed_observation = json.loads(raw_capacity_second)
    changed_observation["payload"]["observed_at"] = "2026-12-03T08:00:00Z"
    stale = _capacity_sign(changed_observation["payload"])
    with pytest.raises(CreateAuthorizationError, match="A22N_CAPACITY_RECEIPT_STALE"):
        verify_vm113(
            raw, raw_binding, actual, runtime_identity=identity, target_artifacts=artifacts,
            raw_capacity_policy=raw_capacity_policy,
            raw_capacity_first_observation=raw_capacity_first,
            raw_capacity_second_observation=stale,
        )
    changed_second = json.loads(raw_capacity_second)
    changed_second["payload"]["filesystems"][0]["available_bytes"] = 4999
    digest_mismatch = _capacity_sign(changed_second["payload"])
    with pytest.raises(CreateAuthorizationError, match="A22N_VM113_CAPACITY_BINDING_MISMATCH"):
        verify_vm113(
            raw, raw_binding, actual, runtime_identity=identity, target_artifacts=artifacts,
            raw_capacity_policy=raw_capacity_policy,
            raw_capacity_first_observation=raw_capacity_first,
            raw_capacity_second_observation=digest_mismatch,
        )

    journal = tmp_path / "authorization.sqlite3"
    poison = tmp_path / "unknown-outcome.poison"
    monkeypatch.setattr(authorization, "CONSUME_JOURNAL_PATH", journal)
    monkeypatch.setattr(authorization, "CONSUME_POISON_PATH", poison)
    calls = []
    monkeypatch.setattr(authorization, "_consume_with_paths", lambda *a, **k: calls.append("consume"))
    monkeypatch.setattr(authorization, "_secure_consume_files", lambda *a, **k: calls.append("open"))
    with pytest.raises(authorization.CreateConsumeUnavailable, match="A22N_AUTH_FINAL_CAPACITY_GATE_UNAVAILABLE"):
        authorization.consume_vm113_authorization(
            raw, raw_binding, actual, observe_identity=lambda: identity,
            target_artifacts=artifacts, raw_capacity_policy=raw_capacity_policy,
            raw_capacity_first_observation=raw_capacity_first,
            raw_capacity_second_observation=raw_capacity_second,
        )
    assert calls == []
    assert not journal.exists()
    assert not poison.exists()


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        ("", None),
        ("signature", "A22N_AUTH_SIGNATURE_INVALID"),
        ("socket", "A22N_VM113_BINDING_RUNTIME_MISMATCH"),
        ("boot", "A22N_VM113_BINDING_RUNTIME_MISMATCH"),
        ("compose", "A22N_VM113_BINDING_ARTIFACT_MISMATCH"),
        ("binary", "A22N_VM113_BINDING_ARTIFACT_MISMATCH"),
        ("owner_lock", "A22N_AUTH_OUT_OF_BAND_POLICY_OR_LOCK_PIN_MISMATCH"),
        ("expired", "A22N_VM113_BINDING_EXPIRED"),
        ("v2", None),
        ("v2_owner_compose", "A22N_VM113_BINDING_ARTIFACT_MISMATCH"),
        ("v2_oci_index", "A22N_VM113_BINDING_ARTIFACT_MISMATCH"),
        ("v2_network_inventory", "A22N_VM113_BINDING_ARTIFACT_MISMATCH"),
        ("v2_mount_inventory", "A22N_VM113_BINDING_ARTIFACT_MISMATCH"),
        ("v2_missing_inventory", "A22N_VM113_BINDING_TARGET_ARTIFACTS_REQUIRED"),
        ("v2_extra_inventory", "A22N_VM113_BINDING_TARGET_ARTIFACTS_REQUIRED"),
    ],
)
def test_vm113_binding_reuses_owner_pins_and_requires_exact_runtime(failure, expected):
    compose, cli = b"compose input", b"standalone CLI"
    identity = {
        "vmid": 113, "boot_id": str(UUID(int=113)), "daemon_id": "test-daemon",
        "socket_device": 25, "socket_inode": 1214, "socket_peer_pid": 1,
        "socket_peer_uid": 0, "socket_peer_gid": 0,
    }
    binding = {
        "schema": "a22n-vm113-runtime-binding-v1", "expires_at": "2026-12-03T11:00:00Z",
        "runtime": identity.copy(), "policy_sha256": sha_bytes(b"policy"),
        "owner_lock_sha256": sha_bytes(b"owner-lock"),
        "merged_compose_sha256": sha_bytes(compose), "compose_cli_sha256": sha_bytes(cli),
    }
    artifacts = None
    if failure.startswith("v2"):
        artifacts = {
            "owner_compose": b"owner render",
            "oci_index": b"OCI index",
            "network_inventory": b"actual network IDs",
            "mount_inventory": b"actual mount devices",
        }
        binding["schema"] = "a22n-vm113-runtime-binding-v2"
        binding.update({f"{name}_sha256": sha_bytes(data) for name, data in artifacts.items()})
    if failure == "owner_lock":
        binding["owner_lock_sha256"] = sha_bytes(b"wrong lock")
    if failure == "expired":
        binding["expires_at"] = "2026-12-03T09:00:00Z"
    envelope = signed(binding)
    del envelope["schema_version"]
    if failure == "signature":
        binding["runtime"]["daemon_id"] = "other daemon"
    if failure == "socket":
        identity["socket_inode"] += 1
    if failure == "boot":
        identity["boot_id"] = str(UUID(int=114))
    if failure == "compose":
        compose += b" changed"
    if failure == "binary":
        cli += b" changed"
    if artifacts is not None:
        artifact = failure.removeprefix("v2_")
        if artifact in artifacts:
            artifacts[artifact] += b" changed"
        elif failure == "v2_missing_inventory":
            del artifacts["mount_inventory"]
        elif failure == "v2_extra_inventory":
            artifacts["unexpected"] = b"unexpected"
    kwargs = {
        "identity": identity, "merged_compose": compose, "compose_cli": cli,
        "target_artifacts": artifacts,
    }
    if expected:
        with pytest.raises(CreateAuthorizationError, match=expected):
            authorization.verify_vm113_runtime_binding(auth_bytes(envelope), **kwargs)
        return
    result = authorization.verify_vm113_runtime_binding(auth_bytes(envelope), **kwargs)
    assert result["status"] == "vm113_runtime_binding_matched_not_authorized"
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_ENVELOPE_INVALID"):
        verify(envelope)


def test_payload_change_after_signing_fails_signature():
    envelope = signed()
    envelope["payload"]["bindings"]["candidate_sha256"] = sha("0")
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_SIGNATURE_INVALID"):
        verify(envelope)


def test_wrong_out_of_band_pin_and_signer_fail_closed():
    envelope = signed()
    envelope["signature"]["key_id"] = "other"
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_SIGNER_MISMATCH"):
        verify(envelope)


@pytest.mark.parametrize("mutate,code", [
    (lambda value: value["target"].update(vmid=113), "A22N_AUTH_SCHEMA_INVALID"),
    (lambda value: value["target"].update(agent_version="0.15.29"), "A22N_AUTH_SCHEMA_INVALID"),
    (lambda value: value["bindings"].update(volume_uuid=str(UUID(int=3))), "A22N_AUTH_VOLUME_BINDING_MISMATCH"),
    (lambda value: value["bindings"].update(policy_sha256=sha("0")), "A22N_AUTH_OUT_OF_BAND_POLICY_OR_LOCK_PIN_MISMATCH"),
    (lambda value: value["bindings"].update(owner_lock_sha256=sha("0")), "A22N_AUTH_OUT_OF_BAND_POLICY_OR_LOCK_PIN_MISMATCH"),
    (lambda value: value["create_command"].update(argv=["/usr/bin/docker", "compose", "up"]), "A22N_AUTH_SCHEMA_INVALID"),
    (lambda value: value["create_command"]["argv"].__setitem__(8, "always"), "A22N_AUTH_COMMAND_NOT_EXACT_CREATE"),
    (lambda value: value["create_command"].update(merged_compose_path="/var/lib/outside/compose.yaml", argv=["/usr/bin/docker", "compose", "--project-name", "news-a22n", "--file", "/var/lib/outside/compose.yaml", "create", "--pull", "never", "--no-build", "news-api"]), "A22N_AUTH_COMMAND_PATH_INVALID"),
    (lambda value: value["create_command"].update(cwd="/srv/max-postiz-e1/a22n/../outside"), "A22N_AUTH_COMMAND_PATH_INVALID"),
    (lambda value: value["create_command"].update(merged_compose_path="/srv/max-postiz-e1/a22n/news/sub/../compose.yaml"), "A22N_AUTH_COMMAND_PATH_INVALID"),
    (lambda value: value["bindings"]["source_inputs"].update({"/srv/max-postiz-e1/a22n/news/../.env": sha("2")}), "A22N_AUTH_SOURCE_PATH_INVALID"),
    (lambda value: value["create_command"]["argv"].__setitem__(5, "/srv/max-postiz-e1/a22n/news/other.yaml"), "A22N_AUTH_COMMAND_NOT_EXACT_CREATE"),
    (lambda value: value["create_command"].update(env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "DOCKER_HOST": "npipe:////./pipe/docker_engine", "COMPOSE_DISABLE_ENV_FILE": "1", "COMPOSE_PROJECT_NAME": "news-a22n"}), "A22N_AUTH_ENV_INVALID"),
    (lambda value: value["create_command"].update(env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "DOCKER_HOST": "unix:///var/run/docker.sock", "DOCKER_CONTEXT": "default", "COMPOSE_PROJECT_NAME": "news-a22n"}), "A22N_AUTH_ENV_INVALID"),
    (lambda value: value["create_command"].update(env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "DOCKER_HOST": "unix:///var/run/docker.sock", "DOCKER_CONFIG": "/untrusted/docker-config", "COMPOSE_PROJECT_NAME": "news-a22n"}), "A22N_AUTH_ENV_INVALID"),
    (lambda value: value["create_command"].update(env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "DOCKER_HOST": "unix:///var/run/docker.sock", "COMPOSE_DISABLE_ENV_FILE": "0", "COMPOSE_PROJECT_NAME": "news-a22n"}), "A22N_AUTH_ENV_INVALID"),
    (lambda value: value["create_command"].update(env={"PATH": "x", "HOME": "/nonexistent", "DOCKER_HOST": "unix:///var/run/docker.sock", "COMPOSE_DISABLE_ENV_FILE": "1", "COMPOSE_PROJECT_NAME": "news-a22n"}), "A22N_AUTH_ENV_INVALID"),
])
def test_signed_but_invalid_bindings_are_rejected(mutate, code):
    value = payload()
    mutate(value)
    with pytest.raises(CreateAuthorizationError, match=code):
        verify(signed(value))


def test_expired_authorization_is_rejected():
    value = payload()
    value["expires_at"] = "2026-12-03T10:00:00Z"
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_EXPIRED_OR_NOT_YET_VALID"):
        verify(signed(value))


def _consume_test_paths(tmp_path):
    journal = tmp_path / "fixture" / "consume.sqlite3"
    poison = tmp_path / "fixture" / "consume.poison"
    _initialize_test_consume_journal(journal, poison)
    return journal, poison


def test_durable_consume_records_exact_raw_and_signed_binding_hashes(tmp_path):
    envelope = signed()
    raw = auth_bytes(envelope)
    actual = actual_evidence(envelope)
    journal, poison = _consume_test_paths(tmp_path)
    result = _consume_authorization_for_test(raw, actual, journal, poison)
    assert result["status"] == "synthetic_journal_consume_only_not_linux_mount_acceptance"
    assert result["raw_sha256"] == sha_bytes(raw)
    assert result["bindings_sha256"] == sha_bytes(canonical_bytes(envelope["payload"]["bindings"]))
    connection = sqlite3.connect(journal)
    try:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert connection.execute("PRAGMA application_id").fetchone() == (CONSUME_APPLICATION_ID,)
        assert connection.execute("PRAGMA user_version").fetchone() == (CONSUME_SCHEMA_VERSION,)
        assert tuple(row[1] for row in connection.execute("PRAGMA table_info(consumed_authorizations)")) == CONSUME_COLUMNS
    finally:
        connection.close()


def test_consumed_authorization_id_replay_is_blocked(tmp_path):
    envelope = signed()
    raw = auth_bytes(envelope)
    actual = actual_evidence(envelope)
    journal, poison = _consume_test_paths(tmp_path)
    _consume_authorization_for_test(raw, actual, journal, poison)
    with pytest.raises(CreateConsumeUnavailable, match="A22N_AUTH_CONSUME_REPLAY_ID"):
        _consume_authorization_for_test(raw, actual, journal, poison)


def test_duplicate_nonce_with_different_authorization_id_is_blocked(tmp_path):
    first = signed()
    second_payload = payload()
    second_payload["authorization_id"] = str(UUID(int=3))
    second = signed(second_payload)
    journal, poison = _consume_test_paths(tmp_path)
    _consume_authorization_for_test(auth_bytes(first), actual_evidence(first), journal, poison)
    with pytest.raises(CreateConsumeUnavailable, match="A22N_AUTH_CONSUME_REPLAY_NONCE"):
        _consume_authorization_for_test(auth_bytes(second), actual_evidence(second), journal, poison)


def test_concurrent_consume_has_exactly_one_durable_winner(tmp_path):
    envelope = signed()
    raw = auth_bytes(envelope)
    actual = actual_evidence(envelope)
    journal, poison = _consume_test_paths(tmp_path)
    barrier = threading.Barrier(2)

    def consume():
        barrier.wait()
        try:
            return _consume_authorization_for_test(raw, actual, journal, poison)["status"]
        except CreateConsumeUnavailable as error:
            return error.args[0]

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _index: consume(), range(2)))
    assert results.count("synthetic_journal_consume_only_not_linux_mount_acceptance") == 1
    assert results.count("A22N_AUTH_CONSUME_REPLAY_ID") == 1


def test_corrupt_or_unavailable_consume_journal_fails_closed(tmp_path):
    journal, poison = _consume_test_paths(tmp_path / "corrupt")
    journal.write_bytes(b"not a sqlite database")
    envelope = signed()
    with pytest.raises(CreateConsumeUnavailable):
        _consume_authorization_for_test(auth_bytes(envelope), actual_evidence(envelope), journal, poison)

    missing_journal = tmp_path / "missing" / "consume.sqlite3"
    missing_poison = tmp_path / "missing" / "consume.poison"
    missing_poison.parent.mkdir(parents=True)
    missing_poison.write_bytes(b"0")
    with pytest.raises(CreateConsumeUnavailable, match="A22N_AUTH_CONSUME_JOURNAL_UNAVAILABLE"):
        _consume_authorization_for_test(auth_bytes(envelope), actual_evidence(envelope), missing_journal, missing_poison)


def test_unknown_commit_marker_blocks_all_later_consumes(tmp_path):
    journal, poison = _consume_test_paths(tmp_path)
    fd = os.open(poison, os.O_RDWR)
    try:
        with pytest.raises(CreateConsumeUnavailable, match="A22N_AUTH_CONSUME_OUTCOME_UNKNOWN"):
            authorization._poison_consume_journal(fd, poison.parent, test_mode=True)
    finally:
        os.close(fd)
    envelope = signed()
    with pytest.raises(CreateConsumeUnavailable, match="A22N_AUTH_CONSUME_JOURNAL_POISONED"):
        _consume_authorization_for_test(auth_bytes(envelope), actual_evidence(envelope), journal, poison)


def test_waiting_consumer_rechecks_poison_marker_after_writer_lock(tmp_path, monkeypatch):
    envelope = signed()
    raw = auth_bytes(envelope)
    actual = actual_evidence(envelope)
    journal, poison = _consume_test_paths(tmp_path)
    writer = sqlite3.connect(journal, isolation_level=None)
    writer.execute("BEGIN IMMEDIATE")
    real_connect = sqlite3.connect
    begin_attempted = threading.Event()

    class ConnectionProxy:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, sql, *args):
            if sql.strip().upper() == "BEGIN IMMEDIATE":
                begin_attempted.set()
            return self.connection.execute(sql, *args)

        def __getattr__(self, name):
            return getattr(self.connection, name)

    def observed_connect(*args, **kwargs):
        return ConnectionProxy(real_connect(*args, **kwargs))

    monkeypatch.setattr(authorization.sqlite3, "connect", observed_connect)

    def waiting_consumer():
        try:
            return _consume_authorization_for_test(raw, actual, journal, poison)["status"]
        except CreateConsumeUnavailable as error:
            return error.args[0]

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(waiting_consumer)
        assert begin_attempted.wait(timeout=5)
        poison_fd = os.open(poison, os.O_RDWR)
        try:
            os.lseek(poison_fd, 0, os.SEEK_SET)
            os.write(poison_fd, b"1")
            os.fsync(poison_fd)
        finally:
            os.close(poison_fd)
        writer.rollback()
        writer.close()
        assert future.result(timeout=5) == "A22N_AUTH_CONSUME_JOURNAL_POISONED"
    reader = real_connect(journal)
    try:
        assert reader.execute("SELECT count(*) FROM consumed_authorizations").fetchone() == (0,)
    finally:
        reader.close()


def test_post_commit_ambiguity_poison_blocks_waiter_until_finalization(tmp_path, monkeypatch):
    envelope = signed()
    raw = auth_bytes(envelope)
    actual = actual_evidence(envelope)
    journal, poison = _consume_test_paths(tmp_path)
    underlying_lock = threading.Lock()
    second_lock_attempt = threading.Event()
    attempts_lock = threading.Lock()
    attempts = 0

    class ObservedLock:
        def acquire(self, *, timeout):
            nonlocal attempts
            with attempts_lock:
                attempts += 1
                if attempts == 2:
                    second_lock_attempt.set()
            return underlying_lock.acquire(timeout=timeout)

        def release(self):
            underlying_lock.release()

    monkeypatch.setattr(authorization, "_TEST_CONSUME_LOCK", ObservedLock())
    committed = threading.Event()
    finish_finalization = threading.Event()

    def ambiguous_after_commit():
        committed.set()
        assert finish_finalization.wait(timeout=5)
        raise OSError("simulated fsync ambiguity")

    def consume_a():
        try:
            return _consume_authorization_for_test(
                raw, actual, journal, poison, after_commit=ambiguous_after_commit,
            )["status"]
        except CreateConsumeUnavailable as error:
            return error.args[0]

    def consume_b():
        try:
            return _consume_authorization_for_test(raw, actual, journal, poison)["status"]
        except CreateConsumeUnavailable as error:
            return error.args[0]

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(consume_a)
        assert committed.wait(timeout=5)
        second = pool.submit(consume_b)
        assert second_lock_attempt.wait(timeout=5)
        finish_finalization.set()
        assert first.result(timeout=5) == "A22N_AUTH_CONSUME_OUTCOME_UNKNOWN"
        assert second.result(timeout=5) == "A22N_AUTH_CONSUME_JOURNAL_POISONED"

    connection = sqlite3.connect(journal)
    try:
        assert connection.execute("SELECT count(*) FROM consumed_authorizations").fetchone() == (1,)
    finally:
        connection.close()


def test_consume_rejects_journal_triggers_that_could_mutate_claims(tmp_path):
    journal, poison = _consume_test_paths(tmp_path)
    connection = sqlite3.connect(journal)
    try:
        connection.execute(
            "CREATE TRIGGER mutate_nonce AFTER INSERT ON consumed_authorizations "
            "BEGIN UPDATE consumed_authorizations SET nonce='changed' "
            "WHERE authorization_id=NEW.authorization_id; END"
        )
        connection.commit()
    finally:
        connection.close()
    envelope = signed()
    with pytest.raises(CreateConsumeUnavailable, match="A22N_AUTH_CONSUME_JOURNAL_CORRUPT"):
        _consume_authorization_for_test(auth_bytes(envelope), actual_evidence(envelope), journal, poison)


def test_invalid_actual_and_expired_at_consume_do_not_reserve(tmp_path, monkeypatch):
    envelope = signed()
    raw = auth_bytes(envelope)
    actual = actual_evidence(envelope)
    journal, poison = _consume_test_paths(tmp_path)
    changed = deepcopy(actual)
    changed["artifacts"]["candidate"] = b"wrong"
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_ACTUAL_ARTIFACT_HASH_MISMATCH"):
        _consume_authorization_for_test(raw, changed, journal, poison)
    monkeypatch.setattr(authorization, "_utc_now", lambda: NOW + timedelta(hours=2))
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_EXPIRED_OR_NOT_YET_VALID"):
        _consume_authorization_for_test(raw, actual, journal, poison)
    connection = sqlite3.connect(journal)
    try:
        assert connection.execute("SELECT count(*) FROM consumed_authorizations").fetchone() == (0,)
    finally:
        connection.close()


def test_self_selected_attacker_key_is_rejected_by_separate_operator_pin(tmp_path, monkeypatch):
    attacker = Ed25519PrivateKey.generate()
    forged_payload = payload()
    forged = {
        "schema_version": 1,
        "payload": forged_payload,
        "signature": {"algorithm": "Ed25519", "key_id": "attacker", "value": base64.b64encode(attacker.sign(canonical_bytes(forged_payload))).decode("ascii")},
    }
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_SIGNER_MISMATCH"):
        verify(forged)


def test_missing_operator_trust_pins_fail_closed(monkeypatch):
    monkeypatch.setattr(authorization, "TRUST_PINS_PATH", Path("/run/secrets/a22n-test-missing-pins.json"))
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_TRUST_PINS_UNAVAILABLE"):
        READ_TRUSTED_PINS()


def test_actual_evidence_hashes_are_compared_before_status_advances():
    envelope = signed()
    raw_authorization = auth_bytes(envelope)
    actual = {
        "artifacts": {
            "candidate": b"candidate", "lock": b"lock", "manifest": b"manifest",
            "merged_compose": b"merged-compose", "policy": b"policy", "owner_lock": b"owner-lock",
            "docker_cli": b"docker-cli", "compose_plugin": b"compose-plugin",
        },
        "source_inputs": {"/srv/max-postiz-e1/a22n/news/compose.yaml": b"source-input"},
        "compose_files": {
            "/srv/max-postiz-e1/a22n/news/compose.yaml": b"source-input",
            "/srv/max-postiz-e1/a22n/news/compose.merged.yaml": b"merged-compose",
        },
        "image_receipts": {"news-api": b"image-receipt"},
        "networks": {"news_internal": "a" * 64},
        "volume_uuid": str(UUID(int=2)), "vmid": 102, "host_id": "pve-test-node", "daemon_id": "docker-test-daemon",
        "instance_id": "news", "project": "news-a22n", "agent_version": "0.15.28",
        "services": ["news-api"], "images": {"news-api": sha("f")},
        "tool_paths": {"docker_cli": "/usr/bin/docker", "compose_plugin": "/usr/libexec/docker/cli-plugins/docker-compose"},
        "tool_versions": {"docker_cli": "27.5.1", "compose_plugin": "v2.4.2"},
        "create_command": envelope["payload"]["create_command"],
    }
    assert verify_actual_evidence(raw_authorization, actual)["status"] == "actual_evidence_matched_not_consumed"
    changed = deepcopy(actual)
    changed["artifacts"]["candidate"] = b"different candidate"
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_ACTUAL_ARTIFACT_HASH_MISMATCH"):
        verify_actual_evidence(raw_authorization, changed)


def test_authorization_payload_is_checked_against_versioned_json_schema():
    envelope = signed()
    authorization._validate_schema(envelope)
    envelope["payload"]["unexpected"] = True
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_SCHEMA_INVALID"):
        authorization._validate_schema(envelope)


def test_authorization_rejects_oversized_envelope_before_signature_processing():
    envelope = signed()
    envelope["payload"]["target"]["host_id"] = "x" * (authorization.MAX_ENVELOPE_BYTES + 1)
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_ENVELOPE_TOO_LARGE"):
        verify(envelope)


def test_schema_bounds_signed_maps_and_arrays():
    value = payload()
    value["bindings"]["source_inputs"] = {f"/srv/max-postiz-e1/a22n/news/{i}.yaml": sha("a") for i in range(65)}
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_SCHEMA_INVALID"):
        verify(signed(value))


@pytest.mark.parametrize("mountinfo,mount_id,expected", [
    ("1 0 0:1 / / ro - ext4 /dev/root ro", 1, False),
    ("36 25 0:34 / /run/secrets rw,nosuid - tmpfs tmpfs rw", 36, False),
    ("36 25 0:34 / /run/secrets ro,nosuid - tmpfs tmpfs ro", 36, True),
    ("36 25 0:34 / /run/secrets ro,nosuid - tmpfs tmpfs ro\n37 36 0:35 / /run/secrets rw - tmpfs tmpfs rw", 36, False),
    ("36 25 0:34 / /run/secrets ro,nosuid - tmpfs tmpfs ro\n37 36 0:35 / /run/secrets/a22n-owner-trust-pins.json rw - tmpfs tmpfs rw", 36, False),
    ("36 25 0:34 / /run/secrets ro,nosuid - tmpfs tmpfs ro", 37, False),
])
def test_trust_mount_requires_open_fd_id_and_single_exact_read_only_mount(mountinfo, mount_id, expected):
    assert authorization._mountinfo_has_exact_read_only_mount(
        mountinfo, "/run/secrets", "/run/secrets/a22n-owner-trust-pins.json", mount_id
    ) is expected


def test_fdinfo_mount_id_parser_rejects_missing_or_duplicated_fields():
    assert authorization._fdinfo_mount_id("pos: 0\nmnt_id:\t42\nflags: 0100000\n") == 42
    assert authorization._fdinfo_mount_id("pos: 0\n") is None
    assert authorization._fdinfo_mount_id("mnt_id: 42\nmnt_id: 42\n") is None


def test_raw_json_parser_rejects_duplicate_keys_and_excessive_depth():
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_DUPLICATE_JSON_KEY"):
        verify_authorization(b'{"schema_version":1,"schema_version":1}')
    nested = b"[" * (authorization.MAX_JSON_DEPTH + 1) + b"0" + b"]" * (authorization.MAX_JSON_DEPTH + 1)
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_JSON_TOO_DEEP"):
        authorization.parse_authorization_json(nested)


def test_raw_json_parser_limits_bytes_before_parsing():
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_ENVELOPE_TOO_LARGE"):
        authorization.parse_authorization_json(b" " * (authorization.MAX_ENVELOPE_BYTES + 1))


@pytest.mark.parametrize("raw", [b"\xff", b'{"schema_version":1} trailing'])
def test_raw_json_parser_rejects_invalid_utf8_and_trailing_data(raw):
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_JSON_INVALID"):
        authorization.parse_authorization_json(raw)


@pytest.mark.parametrize("constant", [b"NaN", b"Infinity", b"-Infinity"])
def test_raw_json_parser_rejects_nonstandard_json_numeric_constants(constant):
    raw = b'{"unsupported":' + constant + b"}"
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_JSON_INVALID"):
        authorization.parse_authorization_json(raw)


@pytest.mark.parametrize("network_id", ["a" * 63, "a" * 65, "A" * 64, "not-a-network-id"])
def test_network_ids_require_exact_lowercase_full_id(network_id):
    value = payload()
    value["bindings"]["networks"] = {"news_internal": network_id}
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_SCHEMA_INVALID"):
        verify(signed(value))


def test_schema_rejects_signed_unhashable_service_before_manual_validation():
    value = payload()
    value["allowlist"]["services"] = [{}]
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_SCHEMA_INVALID"):
        verify(signed(value))


def test_actual_evidence_requires_runtime_vm_and_project_identity():
    envelope = signed()
    raw_authorization = auth_bytes(envelope)
    actual = {
        "artifacts": {
            "candidate": b"candidate", "lock": b"lock", "manifest": b"manifest",
            "merged_compose": b"merged-compose", "policy": b"policy", "owner_lock": b"owner-lock",
            "docker_cli": b"docker-cli", "compose_plugin": b"compose-plugin",
        },
        "source_inputs": {"/srv/max-postiz-e1/a22n/news/compose.yaml": b"source-input"},
        "compose_files": {
            "/srv/max-postiz-e1/a22n/news/compose.yaml": b"source-input",
            "/srv/max-postiz-e1/a22n/news/compose.merged.yaml": b"merged-compose",
        },
        "image_receipts": {"news-api": b"image-receipt"},
        "networks": {"news_internal": "a" * 64},
        "volume_uuid": str(UUID(int=2)), "vmid": 102, "host_id": "pve-test-node",
        "daemon_id": "docker-test-daemon", "instance_id": "news", "project": "news-a22n",
        "agent_version": "0.15.28", "services": ["news-api"], "images": {"news-api": sha("f")},
        "tool_paths": {"docker_cli": "/usr/bin/docker", "compose_plugin": "/usr/libexec/docker/cli-plugins/docker-compose"},
        "tool_versions": {"docker_cli": "27.5.1", "compose_plugin": "v2.4.2"},
        "create_command": envelope["payload"]["create_command"],
    }
    assert verify_actual_evidence(raw_authorization, actual)["status"] == "actual_evidence_matched_not_consumed"
    for field, wrong in (("vmid", 113), ("project", "other-project"), ("agent_version", "0.15.29")):
        changed = deepcopy(actual)
        changed[field] = wrong
        with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_ACTUAL_STATE_MISMATCH"):
            verify_actual_evidence(raw_authorization, changed)


def test_actual_evidence_rejects_forged_dict_status_input():
    forged = {"status": "signed_payload_validated_not_artifact_verified", "payload": payload()}
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_RAW_JSON_REQUIRED"):
        verify_actual_evidence(forged, {})


def test_actual_evidence_rechecks_expiry_after_initial_validation(monkeypatch):
    value = payload()
    value["expires_at"] = (NOW + timedelta(seconds=1)).isoformat().replace("+00:00", "Z")
    raw_authorization = auth_bytes(signed(value))
    authorization._verify_authorization(raw_authorization, now=NOW)
    monkeypatch.setattr(authorization, "_utc_now", lambda: NOW + timedelta(seconds=2))
    with pytest.raises(CreateAuthorizationError, match="A22N_AUTH_EXPIRED_OR_NOT_YET_VALID"):
        verify_actual_evidence(raw_authorization, actual_evidence(signed(value)))
