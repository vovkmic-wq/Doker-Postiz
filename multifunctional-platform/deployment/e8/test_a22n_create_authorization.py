"""Offline-only tests for signed A22-N create authorization."""

from __future__ import annotations

import base64
import hashlib
import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import a22n_create_authorization as authorization
from a22n_create_authorization import (
    CreateAuthorizationError,
    CreateConsumeUnavailable,
    canonical_bytes,
    require_durable_consumption,
    verify_actual_evidence,
    verify_authorization,
)
READ_TRUSTED_PINS = authorization._read_trusted_pins


NOW = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
PRIVATE = Ed25519PrivateKey.generate()
PUBLIC = PRIVATE.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
KEY_ID = "a22n-test-owner-v1"


def sha(char: str) -> str:
    return char * 64


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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


def test_authorization_is_never_consumed_or_executable_here(tmp_path):
    validated = verify(signed())
    with pytest.raises(CreateConsumeUnavailable, match="A22N_AUTH_DURABLE_CONSUME_UNIMPLEMENTED"):
        require_durable_consumption(validated, journal_path=tmp_path / "journal.json")
    assert not (tmp_path / "journal.json").exists()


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
