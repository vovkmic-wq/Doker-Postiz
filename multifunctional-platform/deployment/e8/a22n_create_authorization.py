"""Offline Ed25519 verification for the A22-N create-only authorization envelope.

This module verifies a signed authorization against an out-of-band public-key pin.
It does not consume a nonce, execute Docker, or change candidate-only plan gates.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from jsonschema import Draft202012Validator


class CreateAuthorizationError(ValueError):
    """Stable fail-closed error for malformed or untrusted authorization."""


class CreateConsumeUnavailable(RuntimeError):
    """The signed authorization cannot be consumed until durable CAS exists."""


REQUIRED_BINDINGS = {
    "candidate_sha256", "lock_sha256", "manifest_sha256", "merged_compose_sha256",
    "policy_sha256", "owner_lock_sha256", "source_inputs", "image_receipts", "networks", "volume_uuid",
}
HASH_RE = re.compile(r"^[a-f0-9]{64}$")
TRUST_PINS_PATH = Path("/run/secrets/a22n-owner-trust-pins.json")
MAX_ENVELOPE_BYTES = 64 * 1024
MAX_TRUST_PINS_BYTES = 16 * 1024
MAX_JSON_DEPTH = 32
TRUST_MOUNTPOINT = "/run/secrets"


def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise CreateAuthorizationError("A22N_AUTH_DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def canonical_bytes(value: dict[str, Any]) -> bytes:
    """Canonical UTF-8 bytes covered by the detached Ed25519 signature."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _reject_json_constant(value: str) -> None:
    raise CreateAuthorizationError("A22N_AUTH_JSON_INVALID")


def _enforce_json_depth(text: str) -> None:
    depth = 0
    quoted = False
    escaped = False
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "[{":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                _fail("A22N_AUTH_JSON_TOO_DEEP")
        elif char in "]}":
            depth -= 1
            if depth < 0:
                _fail("A22N_AUTH_JSON_INVALID")


def parse_authorization_json(raw: bytes) -> dict[str, Any]:
    """Parse bounded raw UTF-8 JSON, rejecting deep or duplicate-key input."""
    if not isinstance(raw, bytes):
        _fail("A22N_AUTH_RAW_JSON_REQUIRED")
    if len(raw) > MAX_ENVELOPE_BYTES:
        _fail("A22N_AUTH_ENVELOPE_TOO_LARGE")
    try:
        text = raw.decode("utf-8", errors="strict")
        _enforce_json_depth(text)
        parsed = json.loads(
            text,
            object_pairs_hook=_reject_duplicates,
            parse_constant=_reject_json_constant,
        )
    except CreateAuthorizationError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        _fail("A22N_AUTH_JSON_INVALID")
    if not isinstance(parsed, dict):
        _fail("A22N_AUTH_ENVELOPE_INVALID")
    return parsed


def _fail(code: str) -> None:
    raise CreateAuthorizationError(code)


def _valid_hash(value: Any) -> bool:
    return isinstance(value, str) and HASH_RE.fullmatch(value) is not None


def _read_trusted_pins() -> dict[str, Any]:
    """Read pins from the fixed root-owned, read-only Linux secret mount."""
    if os.name != "posix" or TRUST_PINS_PATH.parent != Path(TRUST_MOUNTPOINT):
        _fail("A22N_AUTH_TRUST_PINS_UNAVAILABLE")
    fd = None
    try:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(TRUST_PINS_PATH, flags)
        file_stat = os.fstat(fd)
        if (not stat.S_ISREG(file_stat.st_mode) or file_stat.st_size > MAX_TRUST_PINS_BYTES
                or file_stat.st_uid != 0 or file_stat.st_mode & 0o222 or not _is_read_only_mount(TRUST_PINS_PATH, fd)):
            _fail("A22N_AUTH_TRUST_PINS_PERMISSIONS_INVALID")
        with os.fdopen(fd, "rb", closefd=False) as source:
            raw_pins = source.read(MAX_TRUST_PINS_BYTES + 1)
            if len(raw_pins) > MAX_TRUST_PINS_BYTES:
                _fail("A22N_AUTH_TRUST_PINS_TOO_LARGE")
            pins = json.loads(raw_pins, object_pairs_hook=_reject_duplicates)
    except CreateAuthorizationError:
        raise
    except (OSError, json.JSONDecodeError):
        _fail("A22N_AUTH_TRUST_PINS_UNAVAILABLE")
    finally:
        if fd is not None:
            os.close(fd)
    required = {"schema_version", "key_id", "public_key_b64", "public_key_sha256", "policy_sha256", "owner_lock_sha256"}
    if (not isinstance(pins, dict) or set(pins) != required or pins.get("schema_version") != 1
            or not isinstance(pins.get("key_id"), str)
            or any(not _valid_hash(pins.get(name)) for name in ("public_key_sha256", "policy_sha256", "owner_lock_sha256"))):
        _fail("A22N_AUTH_TRUST_PINS_INVALID")
    try:
        key_bytes = base64.b64decode(pins["public_key_b64"], validate=True)
    except (ValueError, TypeError, KeyError):
        _fail("A22N_AUTH_TRUST_PINS_INVALID")
    if len(key_bytes) != 32 or hashlib.sha256(key_bytes).hexdigest() != pins["public_key_sha256"]:
        _fail("A22N_AUTH_TRUST_PINS_INVALID")
    return {**pins, "public_key": key_bytes}


def _is_read_only_mount(path: Path, fd: int) -> bool:
    """Require this open fd to belong to the sole read-only /run/secrets mount."""
    try:
        fdinfo = Path(f"/proc/self/fdinfo/{fd}").read_text(encoding="ascii")
        mount_id = _fdinfo_mount_id(fdinfo)
        mountinfo = Path("/proc/self/mountinfo").read_text(encoding="utf-8")
        return _mountinfo_has_exact_read_only_mount(mountinfo, TRUST_MOUNTPOINT, str(path), mount_id)
    except OSError:
        return False


def _fdinfo_mount_id(fdinfo: str) -> int | None:
    matches = re.findall(r"^mnt_id:\s*(\d+)\s*$", fdinfo, flags=re.MULTILINE)
    return int(matches[0]) if len(matches) == 1 else None


def _mountinfo_has_exact_read_only_mount(
    mountinfo: str, expected_mountpoint: str, pins_path: str, fd_mount_id: int | None,
) -> bool:
    if fd_mount_id is None:
        return False
    rows: list[tuple[int, str, bool]] = []
    for line in mountinfo.splitlines():
        fields = line.split()
        if len(fields) >= 7 and "-" in fields:
            try:
                mount_id = int(fields[0])
            except ValueError:
                return False
            mountpoint = fields[4].replace("\\040", " ")
            rows.append((mount_id, mountpoint, "ro" in fields[5].split(",")))
    matching = [row for row in rows if row[1] == expected_mountpoint]
    # Reject stacked mounts and file-specific mounts, even if an ancestor is RO.
    if (len(matching) != 1 or any(row[1] == pins_path for row in rows)
            or sum(row[0] == fd_mount_id for row in rows) != 1):
        return False
    return matching[0][0] == fd_mount_id and matching[0][2]


def _validate_schema(envelope: dict[str, Any]) -> None:
    try:
        schema_path = Path(__file__).with_name("a22n-create-authorization.schema.json")
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        errors = list(Draft202012Validator(schema).iter_errors(envelope))
    except (OSError, json.JSONDecodeError, ValueError):
        _fail("A22N_AUTH_SCHEMA_UNAVAILABLE")
    if errors:
        _fail("A22N_AUTH_SCHEMA_INVALID")


def _parse_utc(value: Any, code: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        _fail(code)
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        _fail(code)
    if parsed.tzinfo != timezone.utc:
        _fail(code)
    return parsed


def _validate_payload(payload: Any, *, now: datetime) -> None:
    if not isinstance(payload, dict):
        _fail("A22N_AUTH_PAYLOAD_INVALID")
    expected_top = {"authorization_id", "nonce", "issued_at", "expires_at", "target", "bindings", "allowlist", "create_command"}
    if set(payload) != expected_top:
        _fail("A22N_AUTH_PAYLOAD_FIELDS_INVALID")
    try:
        UUID(payload["authorization_id"])
    except (ValueError, TypeError, AttributeError):
        _fail("A22N_AUTH_ID_INVALID")
    nonce = payload["nonce"]
    if not isinstance(nonce, str) or re.fullmatch(r"[A-Za-z0-9_-]{32,128}", nonce) is None:
        _fail("A22N_AUTH_NONCE_INVALID")
    issued = _parse_utc(payload["issued_at"], "A22N_AUTH_TIME_INVALID")
    expires = _parse_utc(payload["expires_at"], "A22N_AUTH_TIME_INVALID")
    if issued >= expires or issued > now or now >= expires:
        _fail("A22N_AUTH_EXPIRED_OR_NOT_YET_VALID")

    target = payload["target"]
    if (not isinstance(target, dict) or set(target) != {"vmid", "host_id", "daemon_id", "instance_id", "project", "agent_version", "volume_uuid"}
            or target.get("vmid") != 102 or target.get("instance_id") != "news" or target.get("agent_version") != "0.15.28"
            or not all(isinstance(target.get(k), str) and target[k] for k in ("host_id", "daemon_id", "project"))):
        _fail("A22N_AUTH_TARGET_MISMATCH")
    try:
        target_volume = str(UUID(target["volume_uuid"]))
    except (ValueError, TypeError, AttributeError):
        _fail("A22N_AUTH_VOLUME_INVALID")

    bindings = payload["bindings"]
    if not isinstance(bindings, dict) or set(bindings) != REQUIRED_BINDINGS:
        _fail("A22N_AUTH_BINDINGS_INVALID")
    if any(not _valid_hash(bindings.get(k)) for k in ("candidate_sha256", "lock_sha256", "manifest_sha256", "merged_compose_sha256", "policy_sha256", "owner_lock_sha256")):
        _fail("A22N_AUTH_BINDINGS_INVALID")
    for field in ("source_inputs", "image_receipts"):
        records = bindings[field]
        if not isinstance(records, dict) or not records or any(not isinstance(k, str) or not _valid_hash(v) for k, v in records.items()):
            _fail("A22N_AUTH_BINDINGS_INVALID")
    networks = bindings["networks"]
    if not isinstance(networks, dict) or not networks or any(
        not isinstance(k, str) or not isinstance(v, str) or re.fullmatch(r"[a-f0-9]{64}", v) is None
        for k, v in networks.items()
    ):
        _fail("A22N_AUTH_NETWORK_BINDING_INVALID")
    try:
        binding_volume = str(UUID(bindings["volume_uuid"]))
    except (ValueError, TypeError, AttributeError):
        _fail("A22N_AUTH_VOLUME_INVALID")
    if binding_volume != target_volume:
        _fail("A22N_AUTH_VOLUME_BINDING_MISMATCH")

    allowlist = payload["allowlist"]
    if not isinstance(allowlist, dict) or set(allowlist) != {"services", "images"}:
        _fail("A22N_AUTH_ALLOWLIST_INVALID")
    services = allowlist["services"]
    images = allowlist["images"]
    if not isinstance(services, list) or not services or len(set(services)) != len(services) or any(not isinstance(v, str) for v in services):
        _fail("A22N_AUTH_ALLOWLIST_INVALID")
    if not isinstance(images, dict) or set(images) != set(services) or any(not _valid_hash(v) for v in images.values()):
        _fail("A22N_AUTH_ALLOWLIST_INVALID")

    command = payload["create_command"]
    if not isinstance(command, dict) or set(command) != {
        "argv", "cwd", "merged_compose_path", "env", "docker_cli_path", "docker_cli_version",
        "docker_cli_sha256", "compose_plugin_path", "compose_plugin_version", "compose_plugin_sha256",
    }:
        _fail("A22N_AUTH_COMMAND_INVALID")
    cwd = command.get("cwd")
    merged_path = command.get("merged_compose_path")
    if (not isinstance(cwd, str) or not PurePosixPath(cwd).is_absolute() or str(PurePosixPath(cwd)) != cwd
            or any(part in {".", ".."} for part in cwd.split("/"))
            or not PurePosixPath(cwd).is_relative_to(PurePosixPath("/srv/max-postiz-e1"))
            or not isinstance(merged_path, str) or not PurePosixPath(merged_path).is_absolute()
            or not PurePosixPath(merged_path).is_relative_to(PurePosixPath(cwd))):
        _fail("A22N_AUTH_COMMAND_PATH_INVALID")
    for source_path in bindings["source_inputs"]:
        parsed_source = PurePosixPath(source_path)
        if (not parsed_source.is_absolute() or str(parsed_source) != source_path or any(part in {".", ".."} for part in source_path.split("/"))
                or not parsed_source.is_relative_to(PurePosixPath(cwd))
                or source_path == merged_path):
            _fail("A22N_AUTH_SOURCE_PATH_INVALID")
    merged_parsed = PurePosixPath(merged_path)
    if str(merged_parsed) != merged_path or any(part in {".", ".."} for part in merged_path.split("/")):
        _fail("A22N_AUTH_COMMAND_PATH_INVALID")
    expected_argv = [
        command.get("docker_cli_path"), "compose", "--project-name", target["project"],
        "--file", merged_path, "create", "--pull", "never", "--no-build", *services,
    ]
    argv = command["argv"]
    if not isinstance(argv, list) or argv != expected_argv:
        _fail("A22N_AUTH_COMMAND_NOT_EXACT_CREATE")
    expected_env = {
        "PATH": "/usr/bin:/bin",
        "HOME": "/nonexistent",
        "DOCKER_HOST": "unix:///var/run/docker.sock",
        "COMPOSE_DISABLE_ENV_FILE": "1",
        "COMPOSE_PROJECT_NAME": target["project"],
    }
    if command["env"] != expected_env:
        _fail("A22N_AUTH_ENV_INVALID")
    if not all(isinstance(command.get(k), str) and command[k] for k in ("cwd", "docker_cli_version", "compose_plugin_version")):
        _fail("A22N_AUTH_COMMAND_INVALID")
    if (command["docker_cli_path"] != "/usr/bin/docker"
            or command["compose_plugin_path"] not in {
                "/usr/libexec/docker/cli-plugins/docker-compose",
                "/usr/lib/docker/cli-plugins/docker-compose",
            }
            or not all(isinstance(command.get(name), str) and command[name] for name in ("docker_cli_version", "compose_plugin_version"))
            or not all(_valid_hash(command.get(name)) for name in ("docker_cli_sha256", "compose_plugin_sha256"))):
        _fail("A22N_AUTH_TOOL_DIGEST_INVALID")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def verify_authorization(raw_authorization: bytes) -> dict[str, Any]:
    """Verify authorization using the current UTC clock, without caller time override."""
    return _verify_authorization(raw_authorization, now=_utc_now())


def _verify_authorization(raw_authorization: bytes, *, now: datetime) -> dict[str, Any]:
    """Verify signature, schema, independent trust pins, and expiry only.

    Actual artifact/runtime equality requires ``verify_actual_evidence``. This
    result is not acceptance, cannot be consumed, and cannot execute Docker.
    """
    envelope = parse_authorization_json(raw_authorization)
    if set(envelope) != {"schema_version", "payload", "signature"} or envelope.get("schema_version") != 1:
        _fail("A22N_AUTH_ENVELOPE_INVALID")
    _validate_schema(envelope)
    pins = _read_trusted_pins()
    signature = envelope["signature"]
    if not isinstance(signature, dict) or set(signature) != {"algorithm", "key_id", "value"} or signature.get("algorithm") != "Ed25519" or signature.get("key_id") != pins["key_id"]:
        _fail("A22N_AUTH_SIGNER_MISMATCH")
    try:
        sig = base64.b64decode(signature["value"], validate=True)
        key = Ed25519PublicKey.from_public_bytes(pins["public_key"])
        key.verify(sig, canonical_bytes(envelope["payload"]))
    except (InvalidSignature, ValueError, TypeError, KeyError):
        _fail("A22N_AUTH_SIGNATURE_INVALID")
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo != timezone.utc:
        _fail("A22N_AUTH_CLOCK_INVALID")
    _validate_payload(envelope["payload"], now=instant)
    evidence = envelope["payload"]["bindings"]
    if evidence["policy_sha256"] != pins["policy_sha256"] or evidence["owner_lock_sha256"] != pins["owner_lock_sha256"]:
        _fail("A22N_AUTH_OUT_OF_BAND_POLICY_OR_LOCK_PIN_MISMATCH")
    return {"status": "signed_payload_validated_not_artifact_verified", "payload": json.loads(json.dumps(envelope["payload"]))}


def verify_actual_evidence(raw_authorization: bytes, actual: dict[str, Any]) -> dict[str, Any]:
    """Reverify raw authorization, then compare signed bindings to observations.

    ``actual`` must contain artifact bytes for every signed digest plus observed
    network, volume, host, daemon, allowlist, and command facts. Every call
    rechecks signature, pins, schema, and current expiry. Its result is
    informational; it does not consume an authorization or enable execution.
    """
    verified = verify_authorization(raw_authorization)
    required = {
        "artifacts", "source_inputs", "compose_files", "image_receipts", "networks", "volume_uuid",
        "vmid", "host_id", "daemon_id", "instance_id", "project", "agent_version",
        "services", "images", "tool_paths", "tool_versions", "create_command",
    }
    if not isinstance(actual, dict) or set(actual) != required:
        _fail("A22N_AUTH_ACTUAL_EVIDENCE_INVALID")
    payload = verified["payload"]
    bindings = payload["bindings"]

    def digest(raw: Any) -> str:
        if not isinstance(raw, bytes):
            _fail("A22N_AUTH_ACTUAL_EVIDENCE_INVALID")
        return hashlib.sha256(raw).hexdigest()

    expected_artifacts = {
        "candidate": bindings["candidate_sha256"], "lock": bindings["lock_sha256"],
        "manifest": bindings["manifest_sha256"], "merged_compose": bindings["merged_compose_sha256"],
        "policy": bindings["policy_sha256"], "owner_lock": bindings["owner_lock_sha256"],
        "docker_cli": payload["create_command"]["docker_cli_sha256"],
        "compose_plugin": payload["create_command"]["compose_plugin_sha256"],
    }
    artifacts = actual["artifacts"]
    if not isinstance(artifacts, dict) or set(artifacts) != set(expected_artifacts) or any(
        digest(artifacts[name]) != expected_artifacts[name] for name in expected_artifacts
    ):
        _fail("A22N_AUTH_ACTUAL_ARTIFACT_HASH_MISMATCH")
    for name in ("source_inputs", "image_receipts"):
        expected = bindings[name]
        supplied = actual[name]
        if not isinstance(supplied, dict) or set(supplied) != set(expected) or any(
            digest(supplied[key]) != expected[key] for key in expected
        ):
            _fail("A22N_AUTH_ACTUAL_ARTIFACT_HASH_MISMATCH")
    compose_files = actual["compose_files"]
    expected_compose_paths = set(bindings["source_inputs"]) | {payload["create_command"]["merged_compose_path"]}
    if not isinstance(compose_files, dict) or set(compose_files) != expected_compose_paths:
        _fail("A22N_AUTH_ACTUAL_COMPOSE_PATH_MISMATCH")
    for path, raw in compose_files.items():
        expected_hash = bindings["merged_compose_sha256"] if path == payload["create_command"]["merged_compose_path"] else bindings["source_inputs"][path]
        if digest(raw) != expected_hash:
            _fail("A22N_AUTH_ACTUAL_ARTIFACT_HASH_MISMATCH")
    if compose_files[payload["create_command"]["merged_compose_path"]] != artifacts["merged_compose"]:
        _fail("A22N_AUTH_ACTUAL_COMPOSE_PATH_MISMATCH")
    if (
        actual["networks"] != bindings["networks"]
        or actual["volume_uuid"] != bindings["volume_uuid"]
        or actual["vmid"] != payload["target"]["vmid"]
        or actual["host_id"] != payload["target"]["host_id"]
        or actual["daemon_id"] != payload["target"]["daemon_id"]
        or actual["instance_id"] != payload["target"]["instance_id"]
        or actual["project"] != payload["target"]["project"]
        or actual["agent_version"] != payload["target"]["agent_version"]
        or actual["services"] != payload["allowlist"]["services"]
        or actual["images"] != payload["allowlist"]["images"]
        or actual["tool_paths"] != {
            "docker_cli": payload["create_command"]["docker_cli_path"],
            "compose_plugin": payload["create_command"]["compose_plugin_path"],
        }
        or actual["tool_versions"] != {
            "docker_cli": payload["create_command"]["docker_cli_version"],
            "compose_plugin": payload["create_command"]["compose_plugin_version"],
        }
        or actual["create_command"] != payload["create_command"]
    ):
        _fail("A22N_AUTH_ACTUAL_STATE_MISMATCH")
    return {"status": "actual_evidence_matched_not_consumed", "authorization_id": payload["authorization_id"]}


def require_durable_consumption(_verified: dict[str, Any], *, journal_path: str | Path) -> None:
    """Fail closed until cross-platform durable atomic CAS is implemented and audited."""
    del journal_path
    raise CreateConsumeUnavailable("A22N_AUTH_DURABLE_CONSUME_UNIMPLEMENTED")
