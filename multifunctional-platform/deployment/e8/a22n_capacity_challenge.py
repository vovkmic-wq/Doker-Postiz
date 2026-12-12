"""Verify nonce-bound, signed A22-N capacity observations without granting authority.

This module validates challenge and receipt bytes only. The caller must provide an
observer public key pinned by a separate owner-controlled trust path and durable
replay state. It does not contact an observer, persist state, or authorize Docker.
"""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import secrets
from typing import Any, AbstractSet, Mapping, Sequence
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from jsonschema import Draft202012Validator

from a22n_create_authorization import canonical_bytes, parse_authorization_json
from a22n_capacity_receipt import _inventory_filesystems


CHALLENGE_SCHEMA = "a22n-capacity-challenge-v1"
RECEIPT_SCHEMA = "a22n-capacity-receipt-v2"
MAX_CHALLENGE_TTL_SECONDS = 30
MAX_RECEIPT_AGE_SECONDS = 20
MAX_JSON_BYTES = 64 * 1024
MAX_FILESYSTEMS = 128
HASH_RE = re.compile(r"^[a-f0-9]{64}$")
UUID_RE = re.compile(r"^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$")
DEVICE_RE = re.compile(r"^[0-9]+:[0-9]+$")


class CapacityChallengeError(ValueError):
    """Stable fail-closed rejection of a challenge or capacity receipt."""


def _fail(code: str) -> None:
    raise CapacityChallengeError(code)


def _utc(value: Any, code: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        _fail(code)
    try:
        result = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        _fail(code)
    if result.tzinfo != timezone.utc:
        _fail(code)
    return result


def _format_utc(value: datetime) -> str:
    if value.tzinfo != timezone.utc:
        _fail("A22N_CHALLENGE_CLOCK_INVALID")
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")


def _valid_hash(value: Any) -> bool:
    return isinstance(value, str) and HASH_RE.fullmatch(value) is not None


def _validate_schema(raw: bytes, filename: str, *, max_bytes: int = MAX_JSON_BYTES) -> dict[str, Any]:
    if not isinstance(raw, bytes):
        _fail("A22N_CHALLENGE_BYTES_REQUIRED")
    try:
        document = parse_authorization_json(raw, max_bytes=max_bytes)
        schema_path = Path(__file__).with_name(filename)
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        errors = list(Draft202012Validator(schema).iter_errors(document))
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        raise CapacityChallengeError("A22N_CHALLENGE_JSON_OR_SCHEMA_INVALID") from exc
    if errors:
        _fail("A22N_CHALLENGE_SCHEMA_INVALID")
    return document


def create_capacity_challenge(
    *,
    policy_sha256: str,
    plan_sha256: str,
    runtime_binding_sha256: str,
    now: datetime | None = None,
    ttl_seconds: int = MAX_CHALLENGE_TTL_SECONDS,
) -> bytes:
    """Create a bounded VM113 challenge containing no endpoint or command data."""
    if not all(_valid_hash(value) for value in (
        policy_sha256, plan_sha256, runtime_binding_sha256,
    )):
        _fail("A22N_CHALLENGE_BINDING_INVALID")
    if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= MAX_CHALLENGE_TTL_SECONDS:
        _fail("A22N_CHALLENGE_TTL_INVALID")
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo != timezone.utc:
        _fail("A22N_CHALLENGE_CLOCK_INVALID")
    payload = {
        "schema": CHALLENGE_SCHEMA,
        "request_id": str(uuid4()),
        "nonce": secrets.token_bytes(32).hex(),
        "created_at": _format_utc(instant),
        "expires_at": _format_utc(instant + timedelta(seconds=ttl_seconds)),
        "vmid": 113,
        "policy_sha256": policy_sha256,
        "plan_sha256": plan_sha256,
        "runtime_binding_sha256": runtime_binding_sha256,
    }
    raw = canonical_bytes(payload)
    _validate_schema(raw, "a22n-capacity-challenge-v1.schema.json", max_bytes=16 * 1024)
    return raw


def _parse_challenge(raw: bytes, *, now: datetime) -> dict[str, Any]:
    challenge = _validate_schema(raw, "a22n-capacity-challenge-v1.schema.json", max_bytes=16 * 1024)
    if raw != canonical_bytes(challenge):
        _fail("A22N_CHALLENGE_NOT_CANONICAL")
    created = _utc(challenge["created_at"], "A22N_CHALLENGE_TIME_INVALID")
    expires = _utc(challenge["expires_at"], "A22N_CHALLENGE_TIME_INVALID")
    if (not UUID_RE.fullmatch(challenge["request_id"])
            or expires <= created or (expires - created).total_seconds() > MAX_CHALLENGE_TTL_SECONDS
            or created > now or now >= expires):
        _fail("A22N_CHALLENGE_EXPIRED_OR_INVALID_WINDOW")
    return challenge


def _validate_filesystem_expectations(
    rows: Any, *, expected_plan_sha256: str, docker_data_root: str,
) -> list[dict[str, Any]]:
    required = {
        "paths", "mountpoint", "mount_uuid", "device",
        "minimum_available_bytes", "minimum_available_inodes",
    }
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)) or not 1 <= len(rows) <= MAX_FILESYSTEMS:
        _fail("A22N_CHALLENGE_FILESYSTEM_POLICY_INVALID")
    output = []
    identity_rows = []
    for row in rows:
        if not isinstance(row, Mapping) or set(row) != required:
            _fail("A22N_CHALLENGE_FILESYSTEM_POLICY_INVALID")
        paths = row["paths"]
        if (not isinstance(paths, list) or not paths
                or any(not isinstance(path, str) for path in paths)):
            _fail("A22N_CHALLENGE_FILESYSTEM_POLICY_INVALID")
        if (paths != sorted(set(paths))
                or not isinstance(row["mountpoint"], str)
                or not isinstance(row["mount_uuid"], str) or not UUID_RE.fullmatch(row["mount_uuid"])
                or not isinstance(row["device"], str) or not DEVICE_RE.fullmatch(row["device"])
                or type(row["minimum_available_bytes"]) is not int or row["minimum_available_bytes"] < 0
                or type(row["minimum_available_inodes"]) is not int or row["minimum_available_inodes"] < 0):
            _fail("A22N_CHALLENGE_FILESYSTEM_POLICY_INVALID")
        output.append(dict(row))
        identity_rows.append({key: row[key] for key in ("paths", "mountpoint", "mount_uuid", "device")})
    if output != sorted(output, key=lambda row: row["paths"]):
        _fail("A22N_CHALLENGE_FILESYSTEM_POLICY_INVALID")
    try:
        normalized = _inventory_filesystems(
            {"plan_sha256": expected_plan_sha256, "filesystems": identity_rows},
            expected_plan_sha256=expected_plan_sha256,
            docker_data_root=docker_data_root,
        )
    except (StopIteration, ValueError, TypeError) as exc:
        raise CapacityChallengeError("A22N_CHALLENGE_FILESYSTEM_POLICY_INVALID") from exc
    if normalized != identity_rows:
        _fail("A22N_CHALLENGE_FILESYSTEM_POLICY_INVALID")
    return output


def verify_capacity_challenge_receipt(
    raw_challenge: bytes,
    raw_receipt: bytes,
    *,
    pinned_observer_public_key: bytes,
    expected_observer_id: str,
    expected_observer_key_id: str,
    expected_policy_sha256: str,
    expected_plan_sha256: str,
    expected_runtime_binding_sha256: str,
    expected_guest_boot_id: str,
    expected_docker_daemon_id: str,
    expected_docker_data_root: str,
    expected_filesystems: Sequence[Mapping[str, Any]],
    last_sequence: int,
    used_nonces: AbstractSet[str],
    used_receipt_sha256: AbstractSet[str],
    now: datetime | None = None,
) -> dict[str, Any]:
    """Verify one signed receipt against an owner-pinned key and durable caller state.

    ``pinned_observer_public_key``, sequence, nonce set and receipt-digest set must
    be supplied by separately authenticated internal storage. This verifier has no
    key discovery, networking, retry, persistence or Docker authorization behavior.
    """
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo != timezone.utc:
        _fail("A22N_CHALLENGE_CLOCK_INVALID")
    if (not isinstance(pinned_observer_public_key, bytes) or len(pinned_observer_public_key) != 32
            or not isinstance(expected_observer_id, str) or not expected_observer_id
            or not isinstance(expected_observer_key_id, str) or not expected_observer_key_id
            or type(last_sequence) is not int or last_sequence < 0
            or not isinstance(used_nonces, AbstractSet)
            or not isinstance(used_receipt_sha256, AbstractSet)):
        _fail("A22N_CHALLENGE_TRUST_OR_REPLAY_STATE_UNAVAILABLE")
    expected_hashes = (expected_policy_sha256, expected_plan_sha256, expected_runtime_binding_sha256)
    if not all(_valid_hash(value) for value in expected_hashes):
        _fail("A22N_CHALLENGE_BINDING_INVALID")
    if not isinstance(expected_guest_boot_id, str) or not UUID_RE.fullmatch(expected_guest_boot_id):
        _fail("A22N_CHALLENGE_GUEST_IDENTITY_INVALID")
    if not isinstance(expected_docker_daemon_id, str) or not expected_docker_daemon_id:
        _fail("A22N_CHALLENGE_DOCKER_IDENTITY_INVALID")
    if not isinstance(expected_docker_data_root, str) or not expected_docker_data_root.startswith("/"):
        _fail("A22N_CHALLENGE_DOCKER_IDENTITY_INVALID")

    challenge = _parse_challenge(raw_challenge, now=instant)
    if (type(challenge["vmid"]) is not int or challenge["vmid"] != 113
            or challenge["policy_sha256"] != expected_policy_sha256
            or challenge["plan_sha256"] != expected_plan_sha256
            or challenge["runtime_binding_sha256"] != expected_runtime_binding_sha256):
        _fail("A22N_CHALLENGE_BINDING_MISMATCH")
    if challenge["nonce"] in used_nonces:
        _fail("A22N_CHALLENGE_NONCE_REPLAY")

    envelope = _validate_schema(raw_receipt, "a22n-capacity-receipt-v2.schema.json")
    payload = envelope["payload"]
    signature = envelope["signature"]
    if (type(payload["sequence"]) is not int or not 1 <= payload["sequence"] <= (1 << 63) - 1
            or type(payload["vmid"]) is not int or payload["vmid"] != 113
            or type(payload["guest"]["vmid"]) is not int or payload["guest"]["vmid"] != 113
            or any(type(row["available_bytes"]) is not int or type(row["available_inodes"]) is not int
                   for row in payload["filesystems"])):
        _fail("A22N_CHALLENGE_SCHEMA_INVALID")
    if signature["algorithm"] != "Ed25519" or signature["key_id"] != expected_observer_key_id:
        _fail("A22N_CHALLENGE_SIGNATURE_INVALID")
    try:
        signature_bytes = base64.b64decode(signature["value"], validate=True)
        if base64.b64encode(signature_bytes).decode("ascii") != signature["value"]:
            _fail("A22N_CHALLENGE_SIGNATURE_INVALID")
        Ed25519PublicKey.from_public_bytes(pinned_observer_public_key).verify(
            signature_bytes, canonical_bytes(payload),
        )
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise CapacityChallengeError("A22N_CHALLENGE_SIGNATURE_INVALID") from exc

    # Hash the canonical signed envelope so JSON whitespace/key ordering cannot
    # create a second digest for the same payload and signature.
    receipt_digest = hashlib.sha256(canonical_bytes(envelope)).hexdigest()
    if receipt_digest in used_receipt_sha256:
        _fail("A22N_CHALLENGE_RECEIPT_REPLAY")
    if (payload["observer_id"] != expected_observer_id
            or payload["challenge_sha256"] != hashlib.sha256(raw_challenge).hexdigest()
            or payload["request_id"] != challenge["request_id"]
            or payload["nonce"] != challenge["nonce"]
            or payload["policy_sha256"] != expected_policy_sha256
            or payload["plan_sha256"] != expected_plan_sha256
            or payload["runtime_binding_sha256"] != expected_runtime_binding_sha256
            or payload["vmid"] != 113):
        _fail("A22N_CHALLENGE_RECEIPT_BINDING_MISMATCH")

    observed_at = _utc(payload["observed_at"], "A22N_CHALLENGE_RECEIPT_TIME_INVALID")
    created = _utc(challenge["created_at"], "A22N_CHALLENGE_TIME_INVALID")
    expires = _utc(challenge["expires_at"], "A22N_CHALLENGE_TIME_INVALID")
    if observed_at < created or observed_at >= expires:
        _fail("A22N_CHALLENGE_RECEIPT_OUTSIDE_WINDOW")
    if observed_at > instant:
        _fail("A22N_CHALLENGE_RECEIPT_FROM_FUTURE")
    if (instant - observed_at).total_seconds() > MAX_RECEIPT_AGE_SECONDS:
        _fail("A22N_CHALLENGE_RECEIPT_STALE")
    if payload["sequence"] <= last_sequence:
        _fail("A22N_CHALLENGE_SEQUENCE_REPLAY")

    guest = payload["guest"]
    docker = payload["docker"]
    if guest != {"vmid": 113, "boot_id": expected_guest_boot_id}:
        _fail("A22N_CHALLENGE_GUEST_IDENTITY_CHANGED")
    if docker != {"daemon_id": expected_docker_daemon_id, "data_root": expected_docker_data_root}:
        _fail("A22N_CHALLENGE_DOCKER_IDENTITY_CHANGED")

    expected_rows = _validate_filesystem_expectations(
        expected_filesystems, expected_plan_sha256=expected_plan_sha256,
        docker_data_root=expected_docker_data_root,
    )
    observed_rows = payload["filesystems"]
    if len(observed_rows) != len(expected_rows):
        _fail("A22N_CHALLENGE_FILESYSTEM_MISMATCH")
    for observed, expected in zip(observed_rows, expected_rows, strict=True):
        identity = {key: observed[key] for key in ("paths", "mountpoint", "mount_uuid", "device")}
        expected_identity = {key: expected[key] for key in identity}
        if identity != expected_identity:
            _fail("A22N_CHALLENGE_FILESYSTEM_MISMATCH")
        if (observed["available_bytes"] < expected["minimum_available_bytes"]
                or observed["available_inodes"] < expected["minimum_available_inodes"]):
            _fail("A22N_CHALLENGE_BELOW_RESERVE")

    return {
        "status": "nonce_bound_capacity_receipt_verified_not_authorized",
        "observer_id": expected_observer_id,
        "sequence": payload["sequence"],
        "request_id": challenge["request_id"],
        "nonce_sha256": hashlib.sha256(challenge["nonce"].encode("ascii")).hexdigest(),
        "receipt_sha256": receipt_digest,
        "observed_at": payload["observed_at"],
        "policy_sha256": expected_policy_sha256,
        "plan_sha256": expected_plan_sha256,
        "runtime_binding_sha256": expected_runtime_binding_sha256,
    }
