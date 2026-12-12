"""Sign and verify nonce-bound A22-N receipts with exact Docker network IDs.

This module is a pure contract helper. It does not collect observations, load
trust pins, persist replay state, contact an observer, authorize or execute Docker.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
from itertools import islice
import re
from typing import AbstractSet, Any, Mapping, Sequence

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from a22n_capacity_challenge import (
    MAX_JSON_BYTES,
    MAX_RECEIPT_AGE_SECONDS,
    CapacityChallengeError,
    _parse_challenge,
    _validate_filesystem_expectations,
    _validate_schema,
)
from a22n_capacity_receipt_signer import (
    CapacityReceiptSigningError,
    _validate_sample,
)
from a22n_create_authorization import canonical_bytes


RECEIPT_SCHEMA_V3 = "a22n-capacity-receipt-v3"
MAX_NETWORKS = 32
MAX_NETWORK_NAME_LENGTH = 63
MAX_NETWORK_ID_LENGTH = 64
_HASH_RE = re.compile(r"^[a-f0-9]{64}$")
_NETWORK_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,62}$")
_NETWORK_ID_RE = re.compile(r"^[a-f0-9]{64}$")


def _fail_sign(code: str) -> None:
    raise CapacityReceiptSigningError(code)


def _fail_verify(code: str) -> None:
    raise CapacityChallengeError(code)


def _network_ids(value: Any, *, signing: bool) -> dict[str, str]:
    """Take a bounded, stable snapshot of logical network names and Docker IDs."""
    fail = _fail_sign if signing else _fail_verify
    code = "A22N_RECEIPT_SIGNER_NETWORK_IDS_INVALID" if signing else "A22N_CHALLENGE_NETWORK_IDS_INVALID"
    if type(value) is not dict or not 1 <= len(value) <= MAX_NETWORKS:
        fail(code)
    try:
        pairs = list(islice(value.items(), MAX_NETWORKS + 1))
    except RuntimeError as exc:
        raise (CapacityReceiptSigningError if signing else CapacityChallengeError)(code) from exc
    if len(pairs) != len(value) or len(pairs) > MAX_NETWORKS:
        fail(code)
    output: dict[str, str] = {}
    for name, network_id in pairs:
        if (not isinstance(name, str) or len(name) > MAX_NETWORK_NAME_LENGTH
                or not _NETWORK_NAME_RE.fullmatch(name)
                or not isinstance(network_id, str) or len(network_id) != MAX_NETWORK_ID_LENGTH
                or not _NETWORK_ID_RE.fullmatch(network_id)):
            fail(code)
        output[name] = network_id
    if len(output) != len(pairs):
        fail(code)
    return dict(sorted(output.items()))


def _utc(value: Any, code: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        _fail_verify(code)
    try:
        result = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise CapacityChallengeError(code) from exc
    if result.tzinfo != timezone.utc:
        _fail_verify(code)
    return result


def sign_capacity_receipt_v3(
    raw_challenge: bytes,
    *,
    sample: Mapping[str, Any],
    network_ids: Mapping[str, str],
    observed_at: datetime,
    sequence: int,
    observer_id: str,
    key_id: str,
    signing_key: Ed25519PrivateKey,
    expected_policy_sha256: str,
    expected_plan_sha256: str,
    expected_runtime_binding_sha256: str,
    now: datetime | None = None,
) -> bytes:
    """Sign a v3 receipt containing the networks observed for one daemon.

    Callers are responsible for obtaining a genuine Docker observation and
    allocating ``sequence`` durably. This helper has no I/O or trust discovery.
    """
    if not isinstance(raw_challenge, bytes):
        _fail_sign("A22N_RECEIPT_SIGNER_CHALLENGE_INVALID")
    instant = now or datetime.now(timezone.utc)
    if (instant.tzinfo != timezone.utc or not isinstance(observed_at, datetime)
            or observed_at.tzinfo != timezone.utc):
        _fail_sign("A22N_RECEIPT_SIGNER_CLOCK_INVALID")
    if type(sequence) is not int or sequence < 1:
        _fail_sign("A22N_RECEIPT_SIGNER_SEQUENCE_INVALID")
    if (not isinstance(observer_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,96}", observer_id)
            or not isinstance(key_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,96}", key_id)
            or not isinstance(signing_key, Ed25519PrivateKey)):
        _fail_sign("A22N_RECEIPT_SIGNER_ID_INVALID")
    if not all(isinstance(value, str) and _HASH_RE.fullmatch(value) for value in (
        expected_policy_sha256, expected_plan_sha256, expected_runtime_binding_sha256,
    )):
        _fail_sign("A22N_RECEIPT_SIGNER_BINDING_INVALID")
    try:
        challenge = _parse_challenge(raw_challenge, now=instant)
    except ValueError as exc:
        raise CapacityReceiptSigningError("A22N_RECEIPT_SIGNER_CHALLENGE_INVALID") from exc
    if (challenge["vmid"] != 113 or challenge["policy_sha256"] != expected_policy_sha256
            or challenge["plan_sha256"] != expected_plan_sha256
            or challenge["runtime_binding_sha256"] != expected_runtime_binding_sha256):
        _fail_sign("A22N_RECEIPT_SIGNER_BINDING_MISMATCH")
    created = datetime.fromisoformat(challenge["created_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(challenge["expires_at"].replace("Z", "+00:00"))
    if (observed_at > instant or observed_at < created or observed_at >= expires
            or (instant - observed_at).total_seconds() > MAX_RECEIPT_AGE_SECONDS):
        _fail_sign("A22N_RECEIPT_SIGNER_OBSERVATION_STALE_OR_OUTSIDE_WINDOW")

    if type(sample) is not dict or set(sample) != {"guest", "docker", "filesystems"}:
        _fail_sign("A22N_RECEIPT_SIGNER_SAMPLE_INVALID")
    observation = _validate_sample(sample)
    network_snapshot = _network_ids(network_ids, signing=True)
    payload = {
        "schema": RECEIPT_SCHEMA_V3,
        "observer_id": observer_id,
        "sequence": sequence,
        "request_id": challenge["request_id"],
        "challenge_sha256": hashlib.sha256(raw_challenge).hexdigest(),
        "nonce": challenge["nonce"],
        "policy_sha256": challenge["policy_sha256"],
        "plan_sha256": challenge["plan_sha256"],
        "runtime_binding_sha256": challenge["runtime_binding_sha256"],
        "vmid": 113,
        "observed_at": observed_at.isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "guest": dict(observation["guest"]),
        "docker": {
            **dict(observation["docker"]),
            "network_ids": network_snapshot,
        },
        "filesystems": [
            {**dict(row), "paths": list(row["paths"])} for row in observation["filesystems"]
        ],
    }
    envelope = {
        "payload": payload,
        "signature": {"algorithm": "Ed25519", "key_id": key_id, "value": "A" * 88},
    }
    if len(canonical_bytes(envelope)) > MAX_JSON_BYTES:
        _fail_sign("A22N_RECEIPT_SIGNER_OUTPUT_TOO_LARGE")
    signature = base64.b64encode(signing_key.sign(canonical_bytes(payload))).decode("ascii")
    raw_receipt = canonical_bytes({
        "payload": payload,
        "signature": {"algorithm": "Ed25519", "key_id": key_id, "value": signature},
    })
    try:
        _validate_schema(raw_receipt, "a22n-capacity-receipt-v3.schema.json")
    except ValueError as exc:
        raise CapacityReceiptSigningError("A22N_RECEIPT_SIGNER_OUTPUT_INVALID") from exc
    return raw_receipt


def verify_capacity_challenge_receipt_v3(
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
    expected_docker_network_ids: Mapping[str, str],
    expected_filesystems: Sequence[Mapping[str, Any]],
    last_sequence: int,
    used_nonces: AbstractSet[str],
    used_receipt_sha256: AbstractSet[str],
    max_receipt_age_seconds: int = MAX_RECEIPT_AGE_SECONDS,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Verify v3 receipt against separate owner pins and replay snapshots.

    This function is not durable or authorizing; caller-provided pins and replay
    snapshots must originate from separately trusted state.
    """
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo != timezone.utc:
        _fail_verify("A22N_CHALLENGE_CLOCK_INVALID")
    if (not isinstance(pinned_observer_public_key, bytes) or len(pinned_observer_public_key) != 32
            or not isinstance(expected_observer_id, str) or not expected_observer_id
            or not isinstance(expected_observer_key_id, str) or not expected_observer_key_id
            or type(last_sequence) is not int or last_sequence < 0
            or not isinstance(used_nonces, AbstractSet)
            or not isinstance(used_receipt_sha256, AbstractSet)):
        _fail_verify("A22N_CHALLENGE_TRUST_OR_REPLAY_STATE_UNAVAILABLE")
    if (type(max_receipt_age_seconds) is not int
            or not 1 <= max_receipt_age_seconds <= MAX_RECEIPT_AGE_SECONDS):
        _fail_verify("A22N_CHALLENGE_RECEIPT_POLICY_INVALID")
    if not all(isinstance(value, str) and _HASH_RE.fullmatch(value) for value in (
        expected_policy_sha256, expected_plan_sha256, expected_runtime_binding_sha256,
    )):
        _fail_verify("A22N_CHALLENGE_BINDING_INVALID")
    if not isinstance(expected_guest_boot_id, str) or not re.fullmatch(
        r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", expected_guest_boot_id,
    ):
        _fail_verify("A22N_CHALLENGE_GUEST_IDENTITY_INVALID")
    if not isinstance(expected_docker_daemon_id, str) or not expected_docker_daemon_id:
        _fail_verify("A22N_CHALLENGE_DOCKER_IDENTITY_INVALID")
    if not isinstance(expected_docker_data_root, str) or not expected_docker_data_root.startswith("/"):
        _fail_verify("A22N_CHALLENGE_DOCKER_IDENTITY_INVALID")
    expected_networks = _network_ids(expected_docker_network_ids, signing=False)

    challenge = _parse_challenge(raw_challenge, now=instant)
    if (challenge["vmid"] != 113 or challenge["policy_sha256"] != expected_policy_sha256
            or challenge["plan_sha256"] != expected_plan_sha256
            or challenge["runtime_binding_sha256"] != expected_runtime_binding_sha256):
        _fail_verify("A22N_CHALLENGE_BINDING_MISMATCH")
    if challenge["nonce"] in used_nonces:
        _fail_verify("A22N_CHALLENGE_NONCE_REPLAY")

    envelope = _validate_schema(raw_receipt, "a22n-capacity-receipt-v3.schema.json")
    payload, signature = envelope["payload"], envelope["signature"]
    if (type(payload["sequence"]) is not int or not 1 <= payload["sequence"] <= (1 << 63) - 1
            or type(payload["vmid"]) is not int or payload["vmid"] != 113
            or type(payload["guest"]["vmid"]) is not int or payload["guest"]["vmid"] != 113
            or any(type(row["available_bytes"]) is not int or type(row["available_inodes"]) is not int
                   for row in payload["filesystems"])):
        _fail_verify("A22N_CHALLENGE_SCHEMA_INVALID")
    if signature["algorithm"] != "Ed25519" or signature["key_id"] != expected_observer_key_id:
        _fail_verify("A22N_CHALLENGE_SIGNATURE_INVALID")
    try:
        signature_bytes = base64.b64decode(signature["value"], validate=True)
        if base64.b64encode(signature_bytes).decode("ascii") != signature["value"]:
            _fail_verify("A22N_CHALLENGE_SIGNATURE_INVALID")
        Ed25519PublicKey.from_public_bytes(pinned_observer_public_key).verify(
            signature_bytes, canonical_bytes(payload),
        )
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise CapacityChallengeError("A22N_CHALLENGE_SIGNATURE_INVALID") from exc

    receipt_digest = hashlib.sha256(canonical_bytes(envelope)).hexdigest()
    if receipt_digest in used_receipt_sha256:
        _fail_verify("A22N_CHALLENGE_RECEIPT_REPLAY")
    if (payload["observer_id"] != expected_observer_id
            or payload["challenge_sha256"] != hashlib.sha256(raw_challenge).hexdigest()
            or payload["request_id"] != challenge["request_id"]
            or payload["nonce"] != challenge["nonce"]
            or payload["policy_sha256"] != expected_policy_sha256
            or payload["plan_sha256"] != expected_plan_sha256
            or payload["runtime_binding_sha256"] != expected_runtime_binding_sha256
            or payload["vmid"] != 113):
        _fail_verify("A22N_CHALLENGE_RECEIPT_BINDING_MISMATCH")
    observed_at = _utc(payload["observed_at"], "A22N_CHALLENGE_RECEIPT_TIME_INVALID")
    created = _utc(challenge["created_at"], "A22N_CHALLENGE_TIME_INVALID")
    expires = _utc(challenge["expires_at"], "A22N_CHALLENGE_TIME_INVALID")
    if observed_at > instant:
        _fail_verify("A22N_CHALLENGE_RECEIPT_FROM_FUTURE")
    if observed_at < created or observed_at >= expires:
        _fail_verify("A22N_CHALLENGE_RECEIPT_OUTSIDE_WINDOW")
    if (instant - observed_at).total_seconds() > max_receipt_age_seconds:
        _fail_verify("A22N_CHALLENGE_RECEIPT_STALE")
    if payload["sequence"] <= last_sequence:
        _fail_verify("A22N_CHALLENGE_SEQUENCE_REPLAY")

    guest = payload["guest"]
    docker = payload["docker"]
    if guest != {"vmid": 113, "boot_id": expected_guest_boot_id}:
        _fail_verify("A22N_CHALLENGE_GUEST_IDENTITY_CHANGED")
    if (docker.get("daemon_id") != expected_docker_daemon_id
            or docker.get("data_root") != expected_docker_data_root):
        _fail_verify("A22N_CHALLENGE_DOCKER_IDENTITY_CHANGED")
    observed_networks = _network_ids(docker.get("network_ids"), signing=False)
    if observed_networks != expected_networks:
        _fail_verify("A22N_CHALLENGE_DOCKER_NETWORK_IDENTITY_CHANGED")

    expected_rows = _validate_filesystem_expectations(
        expected_filesystems, expected_plan_sha256=expected_plan_sha256,
        docker_data_root=expected_docker_data_root,
    )
    observed_rows = payload["filesystems"]
    if len(observed_rows) != len(expected_rows):
        _fail_verify("A22N_CHALLENGE_FILESYSTEM_MISMATCH")
    for observed, expected in zip(observed_rows, expected_rows, strict=True):
        identity = {key: observed[key] for key in ("paths", "mountpoint", "mount_uuid", "device")}
        expected_identity = {key: expected[key] for key in identity}
        if identity != expected_identity:
            _fail_verify("A22N_CHALLENGE_FILESYSTEM_MISMATCH")
        if (observed["available_bytes"] < expected["minimum_available_bytes"]
                or observed["available_inodes"] < expected["minimum_available_inodes"]):
            _fail_verify("A22N_CHALLENGE_BELOW_RESERVE")

    return {
        "status": "nonce_bound_capacity_receipt_v3_verified_not_authorized",
        "observer_id": expected_observer_id,
        "sequence": payload["sequence"],
        "request_id": challenge["request_id"],
        "nonce_sha256": hashlib.sha256(challenge["nonce"].encode("ascii")).hexdigest(),
        "receipt_sha256": receipt_digest,
        "observed_at": payload["observed_at"],
        "policy_sha256": expected_policy_sha256,
        "plan_sha256": expected_plan_sha256,
        "runtime_binding_sha256": expected_runtime_binding_sha256,
        "docker_network_ids": observed_networks,
    }
