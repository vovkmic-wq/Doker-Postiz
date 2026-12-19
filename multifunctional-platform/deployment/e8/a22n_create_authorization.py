"""Offline Ed25519 verification and durable one-use consume for A22-N authorization.

This module verifies a signed authorization against an out-of-band public-key pin
and can record a one-use consume before any effect. It never executes Docker or
changes candidate-only plan gates.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sqlite3
import stat
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any, Callable, Mapping
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from jsonschema import Draft202012Validator


class CreateAuthorizationError(ValueError):
    """Stable fail-closed error for malformed or untrusted authorization."""


class CreateConsumeUnavailable(RuntimeError):
    """Fail-closed durable consume failure or unknown commit outcome."""


REQUIRED_BINDINGS = {
    "candidate_sha256", "lock_sha256", "manifest_sha256", "merged_compose_sha256",
    "policy_sha256", "owner_lock_sha256", "source_inputs", "image_receipts", "networks", "volume_uuid",
}
HASH_RE = re.compile(r"^[a-f0-9]{64}$")
TRUST_PINS_PATH = Path("/run/secrets/a22n-owner-trust-pins.json")
MAX_ENVELOPE_BYTES = 64 * 1024
MAX_TRUST_PINS_BYTES = 16 * 1024
MAX_JSON_DEPTH = 32
VM113_AUTHORIZATION_MAX_LIFETIME_SECONDS = 300
TRUST_MOUNTPOINT = "/run/secrets"
CONSUME_VOLUME_MOUNTPOINT = Path("/srv/max-postiz-e1")
CONSUME_PRIVATE_DIRECTORY = CONSUME_VOLUME_MOUNTPOINT / "a22n-consume"
CONSUME_JOURNAL_PATH = CONSUME_PRIVATE_DIRECTORY / "authorization.sqlite3"
CONSUME_POISON_PATH = CONSUME_PRIVATE_DIRECTORY / "unknown-outcome.poison"
CONSUME_APPLICATION_ID = 0x4132324E
CONSUME_SCHEMA_VERSION = 1
CONSUME_COLUMNS = ("authorization_id", "nonce", "raw_sha256", "bindings_sha256", "volume_uuid", "consumed_at")
CONSUME_CREATE_SQL = (
    "CREATE TABLE consumed_authorizations (authorization_id TEXT NOT NULL PRIMARY KEY, "
    "nonce TEXT NOT NULL UNIQUE, raw_sha256 TEXT NOT NULL, bindings_sha256 TEXT NOT NULL, "
    "volume_uuid TEXT NOT NULL, consumed_at TEXT NOT NULL)"
)
CONSUME_INDEX_NAMES = frozenset({
    "sqlite_autoindex_consumed_authorizations_1",
    "sqlite_autoindex_consumed_authorizations_2",
})
CONSUME_LOCK_TIMEOUT_SECONDS = 5.0
_CONSUME_POISONED_IN_PROCESS = False
_TEST_CONSUME_LOCK = threading.Lock()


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


def parse_authorization_json(raw: bytes, *, max_bytes: int = MAX_ENVELOPE_BYTES) -> dict[str, Any]:
    """Parse bounded raw UTF-8 JSON, rejecting deep or duplicate-key input."""
    if not isinstance(raw, bytes):
        _fail("A22N_AUTH_RAW_JSON_REQUIRED")
    if len(raw) > max_bytes:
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


def _canonical_vm113_path(value: Any) -> bool:
    return (
        isinstance(value, str) and value.startswith("/") and "//" not in value
        and "\\" not in value and str(PurePosixPath(value)) == value
        and not any(part in {".", ".."} for part in value.split("/"))
        and not any(ord(char) < 32 or ord(char) == 127 for char in value)
    )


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


def _validate_schema(
    envelope: dict[str, Any], *, vm113: bool = False, vm113_version: int | None = None,
) -> None:
    try:
        version = vm113_version if vm113_version is not None else (3 if vm113 else None)
        schema_name = (
            f"a22n-vm113-create-authorization-v{version}.schema.json"
            if version is not None else "a22n-create-authorization.schema.json"
        )
        schema_path = Path(__file__).with_name(schema_name)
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


def _validate_payload(
    payload: Any, *, now: datetime, expected_vmid: int = 102,
    authorization_version: int | None = None,
) -> None:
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
    if (authorization_version == 4
            and (expires - issued).total_seconds() > VM113_AUTHORIZATION_MAX_LIFETIME_SECONDS):
        _fail("A22N_AUTH_LIFETIME_TOO_LONG")

    target = payload["target"]
    if (not isinstance(target, dict) or set(target) != {"vmid", "host_id", "daemon_id", "instance_id", "project", "agent_version", "volume_uuid"}
            or target.get("vmid") != expected_vmid or target.get("instance_id") != "news" or target.get("agent_version") != "0.15.28"
            or not all(isinstance(target.get(k), str) and target[k] for k in ("host_id", "daemon_id", "project"))):
        _fail("A22N_AUTH_TARGET_MISMATCH")
    try:
        target_volume = str(UUID(target["volume_uuid"]))
    except (ValueError, TypeError, AttributeError):
        _fail("A22N_AUTH_VOLUME_INVALID")

    bindings = payload["bindings"]
    expected_bindings = REQUIRED_BINDINGS
    vm113_version = authorization_version or (3 if expected_vmid == 113 else None)
    if expected_vmid == 113 and vm113_version == 3:
        expected_bindings = REQUIRED_BINDINGS | {"capacity_policy_sha256", "capacity_receipt_sha256"}
    elif expected_vmid == 113 and vm113_version == 4:
        expected_bindings = REQUIRED_BINDINGS | {"capacity_policy_sha256"}
    if not isinstance(bindings, dict) or set(bindings) != expected_bindings:
        _fail("A22N_AUTH_BINDINGS_INVALID")
    if any(not _valid_hash(bindings.get(k)) for k in ("candidate_sha256", "lock_sha256", "manifest_sha256", "merged_compose_sha256", "policy_sha256", "owner_lock_sha256")):
        _fail("A22N_AUTH_BINDINGS_INVALID")
    capacity_hashes = (
        ("capacity_policy_sha256", "capacity_receipt_sha256")
        if expected_vmid == 113 and vm113_version == 3
        else ("capacity_policy_sha256",)
        if expected_vmid == 113 and vm113_version == 4
        else ()
    )
    if capacity_hashes and any(not _valid_hash(bindings.get(k)) for k in capacity_hashes):
        _fail("A22N_AUTH_CAPACITY_BINDING_INVALID")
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
    _verify_owner_signature(envelope["payload"], envelope["signature"], pins)
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo != timezone.utc:
        _fail("A22N_AUTH_CLOCK_INVALID")
    _validate_payload(envelope["payload"], now=instant)
    evidence = envelope["payload"]["bindings"]
    if evidence["policy_sha256"] != pins["policy_sha256"] or evidence["owner_lock_sha256"] != pins["owner_lock_sha256"]:
        _fail("A22N_AUTH_OUT_OF_BAND_POLICY_OR_LOCK_PIN_MISMATCH")
    return {"status": "signed_payload_validated_not_artifact_verified", "payload": json.loads(json.dumps(envelope["payload"]))}


def _verify_owner_signature(payload: dict, signature: dict, pins: dict) -> None:
    if not isinstance(signature, dict) or set(signature) != {"algorithm", "key_id", "value"} or signature.get("algorithm") != "Ed25519" or signature.get("key_id") != pins["key_id"]:
        _fail("A22N_AUTH_SIGNER_MISMATCH")
    try:
        sig = base64.b64decode(signature["value"], validate=True)
        key = Ed25519PublicKey.from_public_bytes(pins["public_key"])
        key.verify(sig, canonical_bytes(payload))
    except (InvalidSignature, ValueError, TypeError, KeyError):
        _fail("A22N_AUTH_SIGNATURE_INVALID")


def verify_vm113_authorization_v4(
    raw_authorization: bytes, *, reported_networks: Mapping[str, str],
) -> dict[str, Any]:
    """Validate stable owner pins and exact network IDs without granting execution.

    V4 binds the owner-approved plan, capacity policy, runtime-binding digest,
    and pre-created Docker network IDs. The nonce-bound capacity receipt is
    intentionally obtained later and is not part of this signed payload.
    ``reported_networks`` is an untrusted caller report matched to the signed
    mapping; it is not proof of a live Docker inspection. This helper does not
    verify/consume a receipt, open the authorization journal, or invoke Docker.
    """
    envelope = parse_authorization_json(raw_authorization)
    if set(envelope) != {"schema_version", "payload", "signature"} or envelope.get("schema_version") != 4:
        _fail("A22N_AUTH_ENVELOPE_INVALID")
    _validate_schema(envelope, vm113_version=4)
    pins = _read_trusted_pins()
    _verify_owner_signature(envelope["payload"], envelope["signature"], pins)
    payload = dict(envelope["payload"])
    payload.pop("vm113_runtime_binding_sha256")
    _validate_payload(
        payload, now=_utc_now(), expected_vmid=113, authorization_version=4,
    )
    bindings = payload["bindings"]
    if any(bindings[key] != pins[key] for key in ("policy_sha256", "owner_lock_sha256")):
        _fail("A22N_AUTH_OUT_OF_BAND_POLICY_OR_LOCK_PIN_MISMATCH")
    if not isinstance(reported_networks, Mapping) or dict(reported_networks) != bindings["networks"]:
        _fail("A22N_AUTH_NETWORK_BINDING_MISMATCH")
    return {
        "status": "vm113_authorization_v4_pins_and_network_claim_matched_not_executable",
        "authorization_id": payload["authorization_id"],
        "capacity_policy_sha256": bindings["capacity_policy_sha256"],
        "networks": dict(bindings["networks"]),
        "runtime_binding_sha256": envelope["payload"]["vm113_runtime_binding_sha256"],
    }


def verify_vm113_runtime_binding(
    raw_binding: bytes, *, identity: dict, merged_compose: bytes, compose_cli: bytes,
    target_artifacts: Mapping[str, bytes] | None = None,
) -> dict:
    """Compare a separate signed VM113 binding to observed facts and exact artifacts."""
    envelope = parse_authorization_json(raw_binding)
    if set(envelope) != {"payload", "signature"}:
        _fail("A22N_VM113_BINDING_ENVELOPE_INVALID")
    payload = envelope["payload"]
    artifacts = {"merged_compose_sha256": merged_compose, "compose_cli_sha256": compose_cli}
    pin_fields = {"policy_sha256", "owner_lock_sha256"}
    runtime_fields = {
        "vmid", "boot_id", "daemon_id", "socket_device", "socket_inode",
        "socket_peer_pid", "socket_peer_uid", "socket_peer_gid",
    }
    if not isinstance(payload, dict):
        _fail("A22N_VM113_BINDING_PAYLOAD_INVALID")
    schema = payload.get("schema")
    if schema in {"a22n-vm113-runtime-binding-v2", "a22n-vm113-runtime-binding-v3"}:
        required = {"owner_compose", "oci_index", "network_inventory", "mount_inventory"}
        if not isinstance(target_artifacts, Mapping) or target_artifacts.keys() != required:
            _fail("A22N_VM113_BINDING_TARGET_ARTIFACTS_REQUIRED")
        artifacts.update({f"{name}_sha256": target_artifacts[name] for name in sorted(required)})
    elif schema != "a22n-vm113-runtime-binding-v1" or target_artifacts is not None:
        _fail("A22N_VM113_BINDING_PAYLOAD_INVALID")
    if schema == "a22n-vm113-runtime-binding-v3":
        runtime_fields = runtime_fields | {"docker_data_root"}
        capacity_trust_fields = {
            "capacity_observer_id", "capacity_observer_key_id",
            "capacity_observer_public_key_b64", "capacity_observer_public_key_sha256",
        }
    else:
        capacity_trust_fields = set()
    if (
        set(payload) != {"schema", "expires_at", "runtime"} | artifacts.keys() | pin_fields | capacity_trust_fields
        or not all(_valid_hash(payload[key]) for key in artifacts.keys() | pin_fields)
    ):
        _fail("A22N_VM113_BINDING_PAYLOAD_INVALID")
    capacity_public_key = None
    if schema == "a22n-vm113-runtime-binding-v3":
        try:
            capacity_public_key = base64.b64decode(payload["capacity_observer_public_key_b64"], validate=True)
        except (ValueError, TypeError, KeyError):
            _fail("A22N_VM113_CAPACITY_TRUST_INVALID")
        if (
            not isinstance(payload["capacity_observer_id"], str)
            or not payload["capacity_observer_id"]
            or not isinstance(payload["capacity_observer_key_id"], str)
            or re.fullmatch(r"[A-Za-z0-9._-]{1,96}", payload["capacity_observer_key_id"]) is None
            or len(capacity_public_key) != 32
            or not _valid_hash(payload["capacity_observer_public_key_sha256"])
            or hashlib.sha256(capacity_public_key).hexdigest() != payload["capacity_observer_public_key_sha256"]
        ):
            _fail("A22N_VM113_CAPACITY_TRUST_INVALID")
    pins = _read_trusted_pins()
    _verify_owner_signature(payload, envelope["signature"], pins)
    if any(payload[key] != pins[key] for key in pin_fields):
        _fail("A22N_AUTH_OUT_OF_BAND_POLICY_OR_LOCK_PIN_MISMATCH")
    if _parse_utc(payload["expires_at"], "A22N_VM113_BINDING_TIME_INVALID") <= _utc_now():
        _fail("A22N_VM113_BINDING_EXPIRED")
    runtime = payload["runtime"]
    if (
        not isinstance(runtime, dict)
        or set(runtime) != runtime_fields
        or type(runtime["vmid"]) is not int
        or runtime["vmid"] != 113
        or not isinstance(runtime["daemon_id"], str)
        or not 1 <= len(runtime["daemon_id"]) <= 128
        or type(runtime["socket_peer_uid"]) is not int
        or runtime["socket_peer_uid"] != 0
        or any(type(runtime[key]) is not int or runtime[key] < 0 for key in (
            "socket_device", "socket_inode", "socket_peer_pid", "socket_peer_gid"
        ))
        or not runtime["socket_inode"]
        or not runtime["socket_peer_pid"]
        or schema == "a22n-vm113-runtime-binding-v3"
        and not _canonical_vm113_path(runtime["docker_data_root"])
    ):
        _fail("A22N_VM113_BINDING_RUNTIME_INVALID")
    try:
        if str(UUID(runtime["boot_id"])) != runtime["boot_id"]:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        _fail("A22N_VM113_BINDING_RUNTIME_INVALID")
    if (
        not isinstance(identity, dict)
        or identity.keys() != runtime.keys()
        or any(type(identity[key]) is not type(value) or identity[key] != value for key, value in runtime.items())
    ):
        _fail("A22N_VM113_BINDING_RUNTIME_MISMATCH")
    if any(
        not isinstance(data, bytes) or hashlib.sha256(data).hexdigest() != payload[key]
        for key, data in artifacts.items()
    ):
        _fail("A22N_VM113_BINDING_ARTIFACT_MISMATCH")
    result = {
        "status": "vm113_runtime_binding_matched_not_authorized",
        "payload_sha256": hashlib.sha256(canonical_bytes(payload)).hexdigest(),
        "runtime_identity": runtime,
    }
    if capacity_public_key is not None:
        result["capacity_trust"] = {
            "observer_id": payload["capacity_observer_id"],
            "key_id": payload["capacity_observer_key_id"],
            "public_key": capacity_public_key,
        }
    return result


def verify_vm113_runtime_binding_signature(
    raw_binding: bytes, *, merged_compose: bytes, compose_cli: bytes,
    target_artifacts: Mapping[str, bytes],
) -> dict:
    """Verify v2 binding signature, pins, expiry and artifact hashes only.

    Runtime values in the signed document remain claims. This function never
    labels them observed or matched; only the held-socket verifier above can.
    """
    envelope = parse_authorization_json(raw_binding)
    if set(envelope) != {"payload", "signature"}:
        _fail("A22N_VM113_BINDING_ENVELOPE_INVALID")
    payload = envelope["payload"]
    artifacts = {
        "merged_compose_sha256": merged_compose,
        "compose_cli_sha256": compose_cli,
    }
    pin_fields = {"policy_sha256", "owner_lock_sha256"}
    runtime_fields = {
        "vmid", "boot_id", "daemon_id", "socket_device", "socket_inode",
        "socket_peer_pid", "socket_peer_uid", "socket_peer_gid",
    }
    required_target = {"owner_compose", "oci_index", "network_inventory", "mount_inventory"}
    if not isinstance(payload, dict) or payload.get("schema") not in {
        "a22n-vm113-runtime-binding-v2", "a22n-vm113-runtime-binding-v3",
    }:
        _fail("A22N_VM113_BINDING_PAYLOAD_INVALID")
    if not isinstance(target_artifacts, Mapping) or target_artifacts.keys() != required_target:
        _fail("A22N_VM113_BINDING_TARGET_ARTIFACTS_REQUIRED")
    artifacts.update({f"{name}_sha256": target_artifacts[name] for name in sorted(required_target)})
    capacity_trust_fields = ({
        "capacity_observer_id", "capacity_observer_key_id",
        "capacity_observer_public_key_b64", "capacity_observer_public_key_sha256",
    } if payload["schema"] == "a22n-vm113-runtime-binding-v3" else set())
    if capacity_trust_fields:
        runtime_fields = runtime_fields | {"docker_data_root"}
    if (set(payload) != {"schema", "expires_at", "runtime"} | artifacts.keys() | pin_fields | capacity_trust_fields
            or not all(_valid_hash(payload.get(key)) for key in artifacts.keys() | pin_fields)):
        _fail("A22N_VM113_BINDING_PAYLOAD_INVALID")
    if capacity_trust_fields:
        try:
            capacity_public_key = base64.b64decode(payload["capacity_observer_public_key_b64"], validate=True)
        except (ValueError, TypeError, KeyError):
            _fail("A22N_VM113_CAPACITY_TRUST_INVALID")
        if (
            not isinstance(payload["capacity_observer_id"], str) or not payload["capacity_observer_id"]
            or not isinstance(payload["capacity_observer_key_id"], str)
            or re.fullmatch(r"[A-Za-z0-9._-]{1,96}", payload["capacity_observer_key_id"]) is None
            or len(capacity_public_key) != 32
            or not _valid_hash(payload["capacity_observer_public_key_sha256"])
            or hashlib.sha256(capacity_public_key).hexdigest() != payload["capacity_observer_public_key_sha256"]
        ):
            _fail("A22N_VM113_CAPACITY_TRUST_INVALID")
    runtime = payload["runtime"]
    if (not isinstance(runtime, dict) or set(runtime) != runtime_fields
            or type(runtime["vmid"]) is not int or runtime["vmid"] != 113
            or not isinstance(runtime["daemon_id"], str) or not 1 <= len(runtime["daemon_id"]) <= 128
            or type(runtime["socket_peer_uid"]) is not int or runtime["socket_peer_uid"] != 0
            or any(type(runtime[key]) is not int or runtime[key] < 0 for key in (
                "socket_device", "socket_inode", "socket_peer_pid", "socket_peer_gid"
            )) or not runtime["socket_inode"] or not runtime["socket_peer_pid"]
            or capacity_trust_fields and not _canonical_vm113_path(runtime["docker_data_root"])):
        _fail("A22N_VM113_BINDING_RUNTIME_INVALID")
    try:
        if str(UUID(runtime["boot_id"])) != runtime["boot_id"]:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        _fail("A22N_VM113_BINDING_RUNTIME_INVALID")
    pins = _read_trusted_pins()
    _verify_owner_signature(payload, envelope["signature"], pins)
    if any(payload[key] != pins[key] for key in pin_fields):
        _fail("A22N_AUTH_OUT_OF_BAND_POLICY_OR_LOCK_PIN_MISMATCH")
    if _parse_utc(payload["expires_at"], "A22N_VM113_BINDING_TIME_INVALID") <= _utc_now():
        _fail("A22N_VM113_BINDING_EXPIRED")
    if any(not isinstance(data, bytes) or hashlib.sha256(data).hexdigest() != payload[key]
           for key, data in artifacts.items()):
        _fail("A22N_VM113_BINDING_ARTIFACT_MISMATCH")
    result = {
        "status": "signed_runtime_binding_validated_not_observed",
        "payload_sha256": hashlib.sha256(canonical_bytes(payload)).hexdigest(),
        "runtime_identity_claim": runtime,
    }
    if capacity_trust_fields:
        result["capacity_trust"] = {
            "observer_id": payload["capacity_observer_id"],
            "key_id": payload["capacity_observer_key_id"],
            "public_key": capacity_public_key,
        }
    return result


def _verify_vm113_capacity_preflight(
    raw_policy: bytes | None,
    raw_first_observation: bytes | None,
    raw_second_observation: bytes | None,
    *,
    runtime_binding: dict[str, Any],
    bindings: dict[str, Any],
    mount_inventory: bytes,
    merged_compose: bytes,
) -> dict[str, str]:
    """Reverify capacity proof from owner-pinned observer key and signed inventory."""
    if any(not isinstance(raw, bytes) for raw in (
        raw_policy, raw_first_observation, raw_second_observation, mount_inventory,
    )):
        _fail("A22N_VM113_CAPACITY_EVIDENCE_REQUIRED")
    trust = runtime_binding.get("capacity_trust")
    if not isinstance(trust, dict) or set(trust) != {"observer_id", "key_id", "public_key"}:
        _fail("A22N_VM113_CAPACITY_TRUST_INVALID")
    if hashlib.sha256(raw_policy).hexdigest() != bindings.get("capacity_policy_sha256"):
        _fail("A22N_VM113_CAPACITY_POLICY_BINDING_MISMATCH")
    try:
        inventory_payload = parse_authorization_json(mount_inventory, max_bytes=256 * 1024)
    except CreateAuthorizationError:
        _fail("A22N_VM113_CAPACITY_INVENTORY_INVALID")
    if (
        set(inventory_payload) != {"schema", "plan_sha256", "filesystems"}
        or inventory_payload.get("schema") != "a22n-vm113-filesystem-inventory-v1"
        or inventory_payload.get("plan_sha256") != bindings.get("candidate_sha256")
        or not isinstance(inventory_payload.get("filesystems"), list)
        or not inventory_payload["filesystems"]
        or len(inventory_payload["filesystems"]) > 64
    ):
        _fail("A22N_VM113_CAPACITY_INVENTORY_INVALID")
    for row in inventory_payload["filesystems"]:
        if (
            not isinstance(row, dict)
            or set(row) != {"paths", "mountpoint", "mount_uuid", "device"}
            or not isinstance(row.get("paths"), list)
            or not row["paths"]
            or any(not isinstance(path, str) for path in row["paths"])
        ):
            _fail("A22N_VM113_CAPACITY_INVENTORY_INVALID")
    try:
        compose_model = parse_authorization_json(merged_compose, max_bytes=1024 * 1024)
    except CreateAuthorizationError:
        _fail("A22N_VM113_CAPACITY_COMPOSE_INVALID")
    services = compose_model.get("services")
    if not isinstance(services, dict) or not services:
        _fail("A22N_VM113_CAPACITY_COMPOSE_INVALID")
    required_paths = {"/"}
    for service in services.values():
        if not isinstance(service, dict):
            _fail("A22N_VM113_CAPACITY_COMPOSE_INVALID")
        mounts = service.get("volumes", [])
        if not isinstance(mounts, list):
            _fail("A22N_VM113_CAPACITY_COMPOSE_INVALID")
        for mount in mounts:
            if isinstance(mount, dict):
                if mount.get("type") == "bind":
                    source = mount.get("source")
                    if not isinstance(source, str) or not source.startswith("/"):
                        _fail("A22N_VM113_CAPACITY_COMPOSE_INVALID")
                    required_paths.add(source)
            elif isinstance(mount, str):
                source = mount.split(":", 1)[0]
                if source.startswith("/"):
                    required_paths.add(source)
                elif source in {".", ".."} or source.startswith(("./", "../")):
                    _fail("A22N_VM113_CAPACITY_COMPOSE_INVALID")
            else:
                _fail("A22N_VM113_CAPACITY_COMPOSE_INVALID")
    inventory_paths = {
        path for row in inventory_payload["filesystems"]
        if isinstance(row, dict) and isinstance(row.get("paths"), list)
        for path in row["paths"]
    }
    if not required_paths.issubset(inventory_paths):
        _fail("A22N_VM113_CAPACITY_INVENTORY_INCOMPLETE")
    try:
        from a22n_capacity_receipt import verify_capacity_preflight

        receipt = verify_capacity_preflight(
            raw_policy, raw_first_observation, raw_second_observation,
            trusted_keys={trust["key_id"]: trust["public_key"]},
            expected_plan_sha256=bindings["candidate_sha256"],
            expected_filesystems={
                "plan_sha256": inventory_payload["plan_sha256"],
                "filesystems": inventory_payload["filesystems"],
            },
            now=_utc_now(),
        )
    except (ValueError, TypeError, KeyError) as exc:
        code = str(exc)
        if code.startswith("A22N_CAPACITY_"):
            _fail(code)
        _fail("A22N_VM113_CAPACITY_PREFLIGHT_INVALID")
    runtime_identity = runtime_binding.get("runtime_identity") or runtime_binding.get("runtime_identity_claim")
    if not isinstance(runtime_identity, dict):
        _fail("A22N_VM113_CAPACITY_RUNTIME_BINDING_INVALID")
    expected_guest = {key: runtime_identity.get(key) for key in ("vmid", "boot_id")}
    expected_docker = {
        "daemon_id": runtime_identity.get("daemon_id"),
        "data_root": runtime_identity.get("docker_data_root"),
    }
    if (
        receipt.get("status") != "capacity_preflight_matched_not_authorized"
        or receipt.get("observer_id") != trust["observer_id"]
        or receipt.get("guest") != expected_guest
        or receipt.get("docker") != expected_docker
        or receipt.get("plan_sha256") != bindings.get("candidate_sha256")
        or receipt.get("policy_sha256") != bindings.get("capacity_policy_sha256")
        or receipt.get("capacity_receipt_sha256") != bindings.get("capacity_receipt_sha256")
    ):
        if receipt.get("observer_id") != trust["observer_id"]:
            _fail("A22N_VM113_CAPACITY_OBSERVER_BINDING_MISMATCH")
        if receipt.get("guest") != expected_guest or receipt.get("docker") != expected_docker:
            _fail("A22N_VM113_CAPACITY_RUNTIME_BINDING_MISMATCH")
        _fail("A22N_VM113_CAPACITY_BINDING_MISMATCH")
    return receipt


def verify_actual_evidence(raw_authorization: bytes, actual: dict[str, Any]) -> dict[str, Any]:
    """Reverify raw authorization, then compare signed bindings to observations.

    ``actual`` must contain artifact bytes for every signed digest plus observed
    network, volume, host, daemon, allowlist, and command facts. Every call
    rechecks signature, pins, schema, and current expiry. Its result is
    informational; it does not consume an authorization or enable execution.
    """
    verified = verify_authorization(raw_authorization)
    return _match_actual_evidence(verified["payload"], actual)


def verify_vm113_create_preflight(
    raw_authorization: bytes, raw_runtime_binding: bytes, actual: dict[str, Any], *,
    runtime_identity: dict[str, Any], target_artifacts: Mapping[str, bytes],
    raw_capacity_policy: bytes | None = None,
    raw_capacity_first_observation: bytes | None = None,
    raw_capacity_second_observation: bytes | None = None,
) -> dict[str, Any]:
    """Verify VM113's signed intent, live capacity proof and runtime without consuming."""
    envelope = parse_authorization_json(raw_authorization)
    if set(envelope) != {"schema_version", "payload", "signature"} or envelope.get("schema_version") != 3:
        _fail("A22N_AUTH_ENVELOPE_INVALID")
    _validate_schema(envelope, vm113=True)
    signed_payload = envelope["payload"]
    pins = _read_trusted_pins()
    _verify_owner_signature(signed_payload, envelope["signature"], pins)
    payload = dict(signed_payload)
    binding_hash = payload.pop("vm113_runtime_binding_sha256")
    _validate_payload(payload, now=_utc_now(), expected_vmid=113)
    evidence = payload["bindings"]
    if any(evidence[key] != pins[key] for key in ("policy_sha256", "owner_lock_sha256")):
        _fail("A22N_AUTH_OUT_OF_BAND_POLICY_OR_LOCK_PIN_MISMATCH")
    if payload["target"]["volume_uuid"] != "53669360-37ee-4259-a109-287c190cb355":
        _fail("A22N_AUTH_TARGET_MISMATCH")
    if not isinstance(runtime_identity, dict) or runtime_identity.get("daemon_id") != payload["target"]["daemon_id"]:
        _fail("A22N_VM113_BINDING_RUNTIME_MISMATCH")
    if not isinstance(raw_runtime_binding, bytes) or hashlib.sha256(raw_runtime_binding).hexdigest() != binding_hash:
        _fail("A22N_VM113_AUTH_RUNTIME_BINDING_HASH_MISMATCH")
    _match_actual_evidence(payload, actual)
    runtime = verify_vm113_runtime_binding(
        raw_runtime_binding, identity=runtime_identity, merged_compose=actual["artifacts"]["merged_compose"],
        compose_cli=actual["artifacts"]["compose_plugin"], target_artifacts=target_artifacts,
    )
    capacity = _verify_vm113_capacity_preflight(
        raw_capacity_policy, raw_capacity_first_observation, raw_capacity_second_observation,
        runtime_binding=runtime, bindings=evidence, mount_inventory=target_artifacts["mount_inventory"],
        merged_compose=actual["artifacts"]["merged_compose"],
    )
    merged = parse_authorization_json(actual["artifacts"]["merged_compose"], max_bytes=1024 * 1024)
    services = merged.get("services")
    images = payload["allowlist"]["images"]
    if (
        merged.get("name") != payload["target"]["project"]
        or not isinstance(services, dict)
        or services.keys() != images.keys()
        or any(
            not isinstance(service, dict) or service.get("image") != f"sha256:{images[name]}"
            for name, service in services.items()
        )
    ):
        _fail("A22N_VM113_AUTH_COMPOSE_ALLOWLIST_MISMATCH")
    return {
        "status": "vm113_create_preflight_matched_not_executable",
        "authorization_id": payload["authorization_id"],
        "runtime_payload_sha256": runtime["payload_sha256"],
        "capacity_policy_sha256": capacity["policy_sha256"],
        "capacity_receipt_sha256": capacity["capacity_receipt_sha256"],
    }


def verify_vm113_signed_bundle(
    raw_authorization: bytes, raw_runtime_binding: bytes, *,
    artifact_evidence: dict[str, Any], target_artifacts: Mapping[str, bytes],
    raw_capacity_policy: bytes | None = None,
    raw_capacity_first_observation: bytes | None = None,
    raw_capacity_second_observation: bytes | None = None,
) -> dict[str, Any]:
    """Verify signed authorization and artifact bytes without runtime observations.

    This is deliberately weaker than ``verify_vm113_create_preflight`` and its
    result must never be treated as a measured VM113 or Docker match.
    """
    envelope = parse_authorization_json(raw_authorization)
    if set(envelope) != {"schema_version", "payload", "signature"} or envelope.get("schema_version") != 3:
        _fail("A22N_AUTH_ENVELOPE_INVALID")
    _validate_schema(envelope, vm113=True)
    pins = _read_trusted_pins()
    _verify_owner_signature(envelope["payload"], envelope["signature"], pins)
    payload = dict(envelope["payload"])
    binding_hash = payload.pop("vm113_runtime_binding_sha256")
    _validate_payload(payload, now=_utc_now(), expected_vmid=113)
    bindings = payload["bindings"]
    if any(bindings[key] != pins[key] for key in ("policy_sha256", "owner_lock_sha256")):
        _fail("A22N_AUTH_OUT_OF_BAND_POLICY_OR_LOCK_PIN_MISMATCH")
    if payload["target"]["volume_uuid"] != "53669360-37ee-4259-a109-287c190cb355":
        _fail("A22N_AUTH_TARGET_MISMATCH")
    if not isinstance(raw_runtime_binding, bytes) or hashlib.sha256(raw_runtime_binding).hexdigest() != binding_hash:
        _fail("A22N_VM113_AUTH_RUNTIME_BINDING_HASH_MISMATCH")
    _match_artifact_evidence(payload, artifact_evidence)
    runtime = verify_vm113_runtime_binding_signature(
        raw_runtime_binding,
        merged_compose=artifact_evidence["artifacts"]["merged_compose"],
        compose_cli=artifact_evidence["artifacts"]["compose_plugin"],
        target_artifacts=target_artifacts,
    )
    capacity = _verify_vm113_capacity_preflight(
        raw_capacity_policy, raw_capacity_first_observation, raw_capacity_second_observation,
        runtime_binding=runtime, bindings=bindings, mount_inventory=target_artifacts["mount_inventory"],
        merged_compose=artifact_evidence["artifacts"]["merged_compose"],
    )
    return {
        "status": "signed_bundle_validated_not_runtime_matched",
        "authorization_id": payload["authorization_id"],
        "authorization_sha256": hashlib.sha256(raw_authorization).hexdigest(),
        "runtime_binding_sha256": hashlib.sha256(raw_runtime_binding).hexdigest(),
        "runtime_payload_sha256": runtime["payload_sha256"],
        "capacity_policy_sha256": capacity["policy_sha256"],
        "capacity_receipt_sha256": capacity["capacity_receipt_sha256"],
    }


def _match_actual_evidence(payload: dict[str, Any], actual: dict[str, Any]) -> dict[str, Any]:
    required = {
        "artifacts", "source_inputs", "compose_files", "image_receipts", "networks", "volume_uuid",
        "vmid", "host_id", "daemon_id", "instance_id", "project", "agent_version",
        "services", "images", "tool_paths", "tool_versions", "create_command",
    }
    if not isinstance(actual, dict) or set(actual) != required:
        _fail("A22N_AUTH_ACTUAL_EVIDENCE_INVALID")
    _match_artifact_evidence(payload, {key: actual[key] for key in (
        "artifacts", "source_inputs", "compose_files", "image_receipts",
    )})
    bindings = payload["bindings"]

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


def _match_artifact_evidence(payload: dict[str, Any], actual: dict[str, Any]) -> None:
    """Check only artifact bytes from a bundle; no runtime claim is interpreted."""
    required = {"artifacts", "source_inputs", "compose_files", "image_receipts"}
    if not isinstance(actual, dict) or set(actual) != required:
        _fail("A22N_AUTH_ACTUAL_EVIDENCE_INVALID")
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


def _consume_fail(code: str) -> None:
    raise CreateConsumeUnavailable(code)


def _mount_fields(expected_uuid: str) -> tuple[Path, int, int]:
    """Verify the exact dedicated ext4 mount and its UUID-backed block source."""
    if os.name != "posix" or str(UUID(expected_uuid)) != expected_uuid:
        _consume_fail("A22N_AUTH_CONSUME_VOLUME_INVALID")
    mount = CONSUME_VOLUME_MOUNTPOINT
    try:
        mount_stat = mount.lstat()
        if (not stat.S_ISDIR(mount_stat.st_mode) or mount.is_symlink()
                or mount_stat.st_uid != 0 or mount_stat.st_mode & 0o022):
            _consume_fail("A22N_AUTH_CONSUME_VOLUME_PERMISSIONS_INVALID")
        mount_rows: list[tuple[str, str, str, str]] = []
        for line in Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines():
            before, separator, after = line.partition(" - ")
            left = before.split()
            right = after.split()
            if separator and len(left) >= 6 and len(right) >= 2:
                path = left[4].replace("\\040", " ")
                if path == str(mount):
                    mount_rows.append((left[2], left[5], right[0], right[1]))
        if len(mount_rows) != 1:
            _consume_fail("A22N_AUTH_CONSUME_VOLUME_MOUNT_INVALID")
        device_number, options, fs_type, source = mount_rows[0]
        if fs_type != "ext4" or "rw" not in options.split(",") or source == "-":
            _consume_fail("A22N_AUTH_CONSUME_VOLUME_MOUNT_INVALID")
        uuid_device = os.stat(f"/dev/disk/by-uuid/{expected_uuid}")
        source_device = os.stat(source)
        if (not stat.S_ISBLK(uuid_device.st_mode) or not stat.S_ISBLK(source_device.st_mode)
                or uuid_device.st_rdev != source_device.st_rdev):
            _consume_fail("A22N_AUTH_CONSUME_VOLUME_UUID_MISMATCH")
        major_text, minor_text = device_number.split(":", 1)
        expected_dev = os.makedev(int(major_text), int(minor_text))
        if mount_stat.st_dev != expected_dev or source_device.st_rdev != expected_dev:
            _consume_fail("A22N_AUTH_CONSUME_VOLUME_DEVICE_MISMATCH")
        return mount, expected_dev, uuid_device.st_rdev
    except CreateConsumeUnavailable:
        raise
    except (OSError, ValueError, IndexError):
        _consume_fail("A22N_AUTH_CONSUME_VOLUME_UNAVAILABLE")


def _secure_consume_files(journal_path: Path, poison_path: Path, expected_dev: int,
                          *, test_mode: bool = False) -> tuple[int, int]:
    """Open pre-provisioned root-only files without following links or creating paths."""
    flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    journal_fd = poison_fd = None
    try:
        if not journal_path.is_absolute() or not poison_path.is_absolute():
            _consume_fail("A22N_AUTH_CONSUME_PATH_INVALID")
        parent = journal_path.parent
        parent_info = parent.lstat()
        if (not stat.S_ISDIR(parent_info.st_mode) or parent.is_symlink()
                or (not test_mode and (parent_info.st_uid != 0 or parent_info.st_mode & 0o077))
                or parent_info.st_dev != expected_dev):
            _consume_fail("A22N_AUTH_CONSUME_PATH_PERMISSIONS_INVALID")
        if parent.resolve(strict=True) != parent:
            _consume_fail("A22N_AUTH_CONSUME_PATH_INVALID")
        journal_fd = os.open(journal_path, flags)
        poison_fd = os.open(poison_path, flags)
        journal_info = os.fstat(journal_fd)
        poison_info = os.fstat(poison_fd)
        if test_mode:
            if not stat.S_ISREG(journal_info.st_mode) or not stat.S_ISREG(poison_info.st_mode):
                _consume_fail("A22N_AUTH_CONSUME_FILE_INVALID")
            return journal_fd, poison_fd
        for info in (journal_info, poison_info):
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077
                    or info.st_nlink != 1 or info.st_dev != expected_dev):
                _consume_fail("A22N_AUTH_CONSUME_FILE_PERMISSIONS_INVALID")
        return journal_fd, poison_fd
    except CreateConsumeUnavailable:
        if journal_fd is not None:
            os.close(journal_fd)
        if poison_fd is not None:
            os.close(poison_fd)
        raise
    except OSError:
        if journal_fd is not None:
            os.close(journal_fd)
        if poison_fd is not None:
            os.close(poison_fd)
        _consume_fail("A22N_AUTH_CONSUME_JOURNAL_UNAVAILABLE")


def _check_consume_poison(poison_fd: int) -> None:
    os.lseek(poison_fd, 0, os.SEEK_SET)
    if os.read(poison_fd, 2) != b"0":
        _consume_fail("A22N_AUTH_CONSUME_JOURNAL_POISONED")


def _acquire_consume_serialization(journal_fd: int, *, test_mode: bool) -> None:
    """Serialize complete consume finalization on the already-verified journal inode."""
    if test_mode:
        if not _TEST_CONSUME_LOCK.acquire(timeout=CONSUME_LOCK_TIMEOUT_SECONDS):
            _consume_fail("A22N_AUTH_CONSUME_LOCK_TIMEOUT")
        return
    if os.name != "posix":
        _consume_fail("A22N_AUTH_CONSUME_LOCK_UNAVAILABLE")
    try:
        import fcntl
    except ImportError:
        _consume_fail("A22N_AUTH_CONSUME_LOCK_UNAVAILABLE")
    deadline = time.monotonic() + CONSUME_LOCK_TIMEOUT_SECONDS
    while True:
        try:
            fcntl.flock(journal_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                _consume_fail("A22N_AUTH_CONSUME_LOCK_TIMEOUT")
            time.sleep(min(0.02, max(0.0, deadline - time.monotonic())))
        except OSError:
            _consume_fail("A22N_AUTH_CONSUME_LOCK_UNAVAILABLE")


def _release_consume_serialization(journal_fd: int, *, test_mode: bool) -> None:
    if test_mode:
        _TEST_CONSUME_LOCK.release()
        return
    try:
        import fcntl
        fcntl.flock(journal_fd, fcntl.LOCK_UN)
    except (ImportError, OSError):
        # Closing the verified fd in the caller's finally also releases the lock.
        pass


def _database_uri(path: Path) -> str:
    return path.resolve(strict=True).as_uri() + "?mode=rw"


def _validate_consume_database(connection: sqlite3.Connection) -> None:
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchall()
        app_id = connection.execute("PRAGMA application_id").fetchone()[0]
        schema_version = connection.execute("PRAGMA user_version").fetchone()[0]
        schema_objects = connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master "
            "WHERE type IN ('table', 'index', 'trigger', 'view') ORDER BY type, name",
        ).fetchall()
        table_objects = [row for row in schema_objects if row[0] == "table"]
        index_objects = [row for row in schema_objects if row[0] == "index"]
        valid_schema_objects = (
            table_objects == [("table", "consumed_authorizations", "consumed_authorizations", CONSUME_CREATE_SQL)]
            and {row[1] for row in index_objects} == CONSUME_INDEX_NAMES
            and all(row[2] == "consumed_authorizations" and row[3] is None for row in index_objects)
            and not any(row[0] in {"trigger", "view"} for row in schema_objects)
        )
        column_rows = connection.execute("PRAGMA table_info(consumed_authorizations)").fetchall()
        columns = tuple(row[1] for row in column_rows)
        indexes = connection.execute("PRAGMA index_list(consumed_authorizations)").fetchall()
        unique_nonce = False
        for index in indexes:
            if not index[2] or re.fullmatch(r"[A-Za-z0-9_]{1,128}", index[1]) is None:
                continue
            indexed_columns = connection.execute(f"PRAGMA index_info('{index[1]}')").fetchall()
            if tuple(info[2] for info in indexed_columns) == ("nonce",):
                unique_nonce = True
        has_primary_id = bool(column_rows) and column_rows[0][1] == "authorization_id" and column_rows[0][5] == 1
        strict_columns = all(row[2] == "TEXT" and row[3] == 1 for row in column_rows)
        if (integrity != [("ok",)] or app_id != CONSUME_APPLICATION_ID
                or schema_version != CONSUME_SCHEMA_VERSION or columns != CONSUME_COLUMNS
                or not unique_nonce or not has_primary_id or not strict_columns
                or not valid_schema_objects):
            _consume_fail("A22N_AUTH_CONSUME_JOURNAL_CORRUPT")
    except CreateConsumeUnavailable:
        raise
    except sqlite3.DatabaseError:
        _consume_fail("A22N_AUTH_CONSUME_JOURNAL_CORRUPT")


def _set_journal_pragmas(connection: sqlite3.Connection) -> None:
    try:
        mode = connection.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
        connection.execute("PRAGMA synchronous=EXTRA")
        synchronous = connection.execute("PRAGMA synchronous").fetchone()[0]
        connection.execute("PRAGMA trusted_schema=OFF")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=1000")
        if str(mode).lower() != "delete" or synchronous != 3:
            _consume_fail("A22N_AUTH_CONSUME_DURABILITY_UNAVAILABLE")
    except CreateConsumeUnavailable:
        raise
    except sqlite3.DatabaseError:
        _consume_fail("A22N_AUTH_CONSUME_JOURNAL_UNAVAILABLE")


def _poison_consume_journal(poison_fd: int, parent: Path, *, test_mode: bool = False) -> None:
    """Persist a global stop bit if commit/fsync outcome is ambiguous."""
    global _CONSUME_POISONED_IN_PROCESS
    _CONSUME_POISONED_IN_PROCESS = True
    try:
        os.lseek(poison_fd, 0, os.SEEK_SET)
        written = os.write(poison_fd, b"1")
        if written != 1:
            _consume_fail("A22N_AUTH_CONSUME_OUTCOME_UNKNOWN")
        os.fsync(poison_fd)
        if not test_mode:
            directory_fd = os.open(parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    except OSError:
        _consume_fail("A22N_AUTH_CONSUME_OUTCOME_UNKNOWN")
    _consume_fail("A22N_AUTH_CONSUME_OUTCOME_UNKNOWN")


def _verified_consume_payload(raw_authorization: bytes, actual: dict[str, Any]) -> dict[str, Any]:
    matched = verify_actual_evidence(raw_authorization, actual)
    payload = parse_authorization_json(raw_authorization)["payload"]
    if matched["authorization_id"] != payload["authorization_id"]:
        _consume_fail("A22N_AUTH_CONSUME_VERIFICATION_MISMATCH")
    return payload


def _consume_with_paths(raw_authorization: bytes, actual: dict[str, Any],
                        journal_path: Path, poison_path: Path,
                        *, expected_dev: int | None, test_mode: bool = False,
                        after_commit_for_test: Any = None,
                        verify_payload: Callable[[bytes, dict[str, Any]], dict[str, Any]] = _verified_consume_payload,
                        ) -> dict[str, Any]:
    """Consume through a pre-provisioned SQLite DB; no effect executor exists."""
    if _CONSUME_POISONED_IN_PROCESS and not test_mode:
        _consume_fail("A22N_AUTH_CONSUME_JOURNAL_POISONED")
    # This function independently re-verifies raw authorization and runtime evidence.
    payload = verify_payload(raw_authorization, actual)
    if not test_mode:
        _mount, expected_dev, _uuid_dev = _mount_fields(payload["target"]["volume_uuid"])
    if expected_dev is None:
        _consume_fail("A22N_AUTH_CONSUME_VOLUME_UNAVAILABLE")
    journal_fd, poison_fd = _secure_consume_files(
        journal_path, poison_path, expected_dev, test_mode=test_mode,
    )
    connection = None
    commit_attempted = False
    serialization_locked = False
    try:
        _acquire_consume_serialization(journal_fd, test_mode=test_mode)
        serialization_locked = True
        if _CONSUME_POISONED_IN_PROCESS and not test_mode:
            _consume_fail("A22N_AUTH_CONSUME_JOURNAL_POISONED")
        _check_consume_poison(poison_fd)
        connection = sqlite3.connect(_database_uri(journal_path), uri=True, timeout=1.0, isolation_level=None)
        opened = connection.execute("PRAGMA database_list").fetchone()[2]
        if Path(opened).resolve(strict=True) != journal_path.resolve(strict=True):
            _consume_fail("A22N_AUTH_CONSUME_PATH_INVALID")
        path_stat = journal_path.lstat()
        fd_stat = os.fstat(journal_fd)
        parent_info = journal_path.parent.lstat()
        if (not stat.S_ISDIR(parent_info.st_mode) or journal_path.parent.is_symlink()
                or parent_info.st_dev != expected_dev
                or (not test_mode and (parent_info.st_uid != 0 or parent_info.st_mode & 0o077))
                or journal_path.parent.resolve(strict=True) != journal_path.parent):
            _consume_fail("A22N_AUTH_CONSUME_PATH_CHANGED")
        if (not stat.S_ISREG(path_stat.st_mode)
                or (not test_mode and (path_stat.st_uid != 0 or path_stat.st_mode & 0o077
                                       or path_stat.st_nlink != 1 or path_stat.st_dev != expected_dev))
                or (path_stat.st_dev, path_stat.st_ino) != (fd_stat.st_dev, fd_stat.st_ino)):
            _consume_fail("A22N_AUTH_CONSUME_PATH_CHANGED")
        _set_journal_pragmas(connection)
        _validate_consume_database(connection)
        connection.execute("BEGIN IMMEDIATE")
        # Another process may have poisoned the marker while this one waited for
        # the SQLite writer lock. Re-read only after acquiring that lock.
        _check_consume_poison(poison_fd)
        # Recheck signature, pins, and current expiry while holding the writer lock.
        payload = verify_payload(raw_authorization, actual)
        authorization_id = payload["authorization_id"]
        nonce = payload["nonce"]
        raw_sha = hashlib.sha256(raw_authorization).hexdigest()
        binding_sha = hashlib.sha256(canonical_bytes(payload["bindings"])).hexdigest()
        volume_uuid = payload["target"]["volume_uuid"]
        if expected_dev is not None and not test_mode:
            _mount, current_dev, _uuid_dev = _mount_fields(volume_uuid)
            if current_dev != expected_dev:
                _consume_fail("A22N_AUTH_CONSUME_VOLUME_CHANGED")
        if connection.execute(
            "SELECT 1 FROM consumed_authorizations WHERE authorization_id=?", (authorization_id,),
        ).fetchone():
            _consume_fail("A22N_AUTH_CONSUME_REPLAY_ID")
        if connection.execute(
            "SELECT 1 FROM consumed_authorizations WHERE nonce=?", (nonce,),
        ).fetchone():
            _consume_fail("A22N_AUTH_CONSUME_REPLAY_NONCE")
        consumed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        connection.execute(
            "INSERT INTO consumed_authorizations "
            "(authorization_id, nonce, raw_sha256, bindings_sha256, volume_uuid, consumed_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (authorization_id, nonce, raw_sha, binding_sha, volume_uuid, consumed_at),
        )
        commit_attempted = True
        connection.commit()
        if after_commit_for_test is not None:
            if not test_mode:
                _consume_fail("A22N_AUTH_CONSUME_TEST_HOOK_FORBIDDEN")
            after_commit_for_test()
        if not test_mode:
            os.fsync(journal_fd)
            parent_fd = os.open(journal_path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(parent_fd)
            finally:
                os.close(parent_fd)
        _validate_consume_database(connection)
        row = connection.execute(
            "SELECT nonce, raw_sha256, bindings_sha256, volume_uuid "
            "FROM consumed_authorizations WHERE authorization_id=?",
            (authorization_id,),
        ).fetchone()
        if row != (nonce, raw_sha, binding_sha, volume_uuid):
            _consume_fail("A22N_AUTH_CONSUME_OUTCOME_UNKNOWN")
        result_status = "synthetic_journal_consume_only_not_linux_mount_acceptance" if test_mode else "consumed_before_effect_no_executor"
        return {
            "status": result_status, "authorization_id": authorization_id,
            "raw_sha256": raw_sha, "bindings_sha256": binding_sha,
            "volume_uuid": volume_uuid,
        }
    except CreateConsumeUnavailable:
        if commit_attempted:
            _poison_consume_journal(poison_fd, journal_path.parent, test_mode=test_mode)
        if connection is not None and connection.in_transaction:
            connection.rollback()
        raise
    except (sqlite3.DatabaseError, OSError):
        if commit_attempted:
            _poison_consume_journal(poison_fd, journal_path.parent, test_mode=test_mode)
        if connection is not None and connection.in_transaction:
            connection.rollback()
        _consume_fail("A22N_AUTH_CONSUME_JOURNAL_UNAVAILABLE")
    finally:
        try:
            if connection is not None:
                connection.close()
        finally:
            try:
                if serialization_locked:
                    _release_consume_serialization(journal_fd, test_mode=test_mode)
            finally:
                try:
                    os.close(journal_fd)
                finally:
                    os.close(poison_fd)


def consume_authorization(raw_authorization: bytes, actual: dict[str, Any]) -> dict[str, Any]:
    """Durably consume verified authorization before any effect; never executes it."""
    if CONSUME_JOURNAL_PATH.parent != CONSUME_PRIVATE_DIRECTORY or CONSUME_POISON_PATH.parent != CONSUME_PRIVATE_DIRECTORY:
        _consume_fail("A22N_AUTH_CONSUME_PATH_INVALID")
    return _consume_with_paths(
        raw_authorization, actual, CONSUME_JOURNAL_PATH, CONSUME_POISON_PATH,
        expected_dev=None,
    )


def consume_vm113_authorization(
    raw_authorization: bytes, raw_runtime_binding: bytes, actual: dict[str, Any], *,
    observe_identity: Callable[[], dict[str, Any]], target_artifacts: Mapping[str, bytes],
    raw_capacity_policy: bytes,
    raw_capacity_first_observation: bytes,
    raw_capacity_second_observation: bytes,
) -> dict[str, Any]:
    """Refuse VM113 consumption until the final capacity gate exists."""
    del (
        raw_authorization, raw_runtime_binding, actual, observe_identity,
        target_artifacts, raw_capacity_policy, raw_capacity_first_observation,
        raw_capacity_second_observation,
    )
    _consume_fail("A22N_AUTH_FINAL_CAPACITY_GATE_UNAVAILABLE")


def _initialize_test_consume_journal(journal_path: Path, poison_path: Path) -> None:
    """Private test fixture only; production requires pre-provisioned files."""
    global _CONSUME_POISONED_IN_PROCESS
    _CONSUME_POISONED_IN_PROCESS = False
    journal_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(journal_path)
    try:
        connection.execute("PRAGMA journal_mode=DELETE")
        connection.execute("PRAGMA synchronous=EXTRA")
        connection.execute(f"PRAGMA application_id={CONSUME_APPLICATION_ID}")
        connection.execute(f"PRAGMA user_version={CONSUME_SCHEMA_VERSION}")
        connection.execute(CONSUME_CREATE_SQL)
        connection.commit()
    finally:
        connection.close()
    poison_path.write_bytes(b"0")


def _consume_authorization_for_test(raw_authorization: bytes, actual: dict[str, Any],
                                    journal_path: Path, poison_path: Path,
                                    *, after_commit: Any = None) -> dict[str, Any]:
    """Private SQLite semantics seam; bypasses Linux mount acceptance only."""
    return _consume_with_paths(
        raw_authorization, actual, journal_path, poison_path,
        expected_dev=journal_path.parent.stat().st_dev, test_mode=True,
        after_commit_for_test=after_commit,
    )
