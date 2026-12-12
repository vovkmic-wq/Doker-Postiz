"""Build a nonce-bound VM113 capacity receipt from a validated observation.

This module is a pure signer primitive. It performs no probing, key discovery,
network I/O, persistence, replay-state management, or Docker authorization.
Callers must supply a separately trusted observer key and durable sequence state;
consumers must still verify the signature against an owner-pinned public key.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
from itertools import islice
import re
from types import MappingProxyType
from typing import Any, Mapping

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from a22n_capacity_challenge import (
    MAX_JSON_BYTES,
    MAX_RECEIPT_AGE_SECONDS,
    RECEIPT_SCHEMA,
    _parse_challenge,
    _validate_schema,
)
from a22n_create_authorization import canonical_bytes


_HASH_RE = re.compile(r"^[a-f0-9]{64}$")
_UUID_RE = re.compile(r"^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$")
_DEVICE_RE = re.compile(r"^[0-9]+:[0-9]+$")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9._-]{1,96}$")
_ABSOLUTE_PATH_RE = re.compile(r"^/(?:[^/]+(?:/[^/]+)*)?$")
_SAMPLE_KEYS = frozenset({"guest", "docker", "filesystems"})
MAX_FILESYSTEMS = 128
MAX_PATHS_PER_FILESYSTEM = 64
MAX_PATH_BYTES = 4096
MAX_TOTAL_PATH_BYTES = 48 * 1024
MAX_DAEMON_ID_LENGTH = 256
MAX_DEVICE_LENGTH = 32
MAX_CAPACITY_VALUE = (1 << 63) - 1
MAX_SEQUENCE = (1 << 63) - 1
_FILESYSTEM_KEYS = frozenset(
    {
        "paths",
        "mountpoint",
        "mount_uuid",
        "device",
        "available_bytes",
        "available_inodes",
    }
)


class CapacityReceiptSigningError(ValueError):
    """Stable fail-closed rejection of an invalid challenge or sample."""


def _fail(code: str) -> None:
    raise CapacityReceiptSigningError(code)


def _valid_utc(value: datetime) -> bool:
    return isinstance(value, datetime) and value.tzinfo is timezone.utc


def _snapshot_mapping(value: Any, keys: frozenset[str], code: str) -> dict[str, Any]:
    """Copy only the expected bounded keys from an exact built-in dict."""
    if type(value) is not dict or len(value) > len(keys):
        _fail(code)
    observed_keys = list(islice(value, len(keys) + 1))
    if len(observed_keys) != len(keys) or len(value) != len(keys) or set(observed_keys) != keys:
        _fail(code)
    try:
        return {key: value[key] for key in keys}
    except KeyError:
        _fail(code)


def _bounded_list_snapshot(value: Any, *, limit: int, minimum: int, code: str) -> list[Any]:
    """Copy at most ``limit + 1`` elements, then reject concurrent growth/shrinkage."""
    if type(value) is not list or len(value) > limit:
        _fail(code)
    snapshot = list(islice(value, limit + 1))
    if len(snapshot) > limit or len(value) != len(snapshot) or len(snapshot) < minimum:
        _fail(code)
    return snapshot


def _validate_sample(sample: Any) -> Mapping[str, Any]:
    """Return a bounded immutable snapshot of normalized observation fields."""
    sample_snapshot = _snapshot_mapping(sample, _SAMPLE_KEYS, "A22N_RECEIPT_SIGNER_SAMPLE_INVALID")

    guest_source = sample_snapshot["guest"]
    guest = _snapshot_mapping(
        guest_source,
        frozenset({"vmid", "boot_id"}),
        "A22N_RECEIPT_SIGNER_GUEST_INVALID",
    )
    if (
        type(guest["vmid"]) is not int
        or guest["vmid"] != 113
        or not isinstance(guest["boot_id"], str)
        or not _UUID_RE.fullmatch(guest["boot_id"])
    ):
        _fail("A22N_RECEIPT_SIGNER_GUEST_INVALID")

    docker_source = sample_snapshot["docker"]
    docker = _snapshot_mapping(
        docker_source,
        frozenset({"daemon_id", "data_root"}),
        "A22N_RECEIPT_SIGNER_DOCKER_INVALID",
    )
    if (
        not isinstance(docker["daemon_id"], str)
        or not docker["daemon_id"]
        or len(docker["daemon_id"]) > MAX_DAEMON_ID_LENGTH
        or not isinstance(docker["data_root"], str)
        or len(docker["data_root"]) > MAX_PATH_BYTES
        or not _ABSOLUTE_PATH_RE.fullmatch(docker["data_root"])
    ):
        _fail("A22N_RECEIPT_SIGNER_DOCKER_INVALID")
    try:
        total_path_bytes = len(docker["data_root"].encode("utf-8"))
    except UnicodeEncodeError:
        _fail("A22N_RECEIPT_SIGNER_DOCKER_INVALID")
    if total_path_bytes > MAX_TOTAL_PATH_BYTES:
        _fail("A22N_RECEIPT_SIGNER_SAMPLE_TOO_LARGE")

    rows_source = sample_snapshot["filesystems"]
    rows = _bounded_list_snapshot(
        rows_source,
        limit=MAX_FILESYSTEMS,
        minimum=1,
        code="A22N_RECEIPT_SIGNER_FILESYSTEMS_INVALID",
    )
    normalized_rows: list[Mapping[str, Any]] = []
    seen_filesystems: set[tuple[Any, ...]] = set()
    for row_source in rows:
        row = _snapshot_mapping(
            row_source,
            _FILESYSTEM_KEYS,
            "A22N_RECEIPT_SIGNER_FILESYSTEM_INVALID",
        )
        paths_source = row["paths"]
        paths = _bounded_list_snapshot(
            paths_source,
            limit=MAX_PATHS_PER_FILESYSTEM,
            minimum=1,
            code="A22N_RECEIPT_SIGNER_FILESYSTEM_INVALID",
        )
        if any(not isinstance(path, str) or len(path) > MAX_PATH_BYTES for path in paths):
            _fail("A22N_RECEIPT_SIGNER_FILESYSTEM_INVALID")
        for path in paths:
            try:
                total_path_bytes += len(path.encode("utf-8"))
            except UnicodeEncodeError:
                _fail("A22N_RECEIPT_SIGNER_FILESYSTEM_INVALID")
            if total_path_bytes > MAX_TOTAL_PATH_BYTES:
                _fail("A22N_RECEIPT_SIGNER_SAMPLE_TOO_LARGE")
        if (
            not paths
            or any(not _ABSOLUTE_PATH_RE.fullmatch(path) for path in paths)
            or paths != sorted(set(paths))
            or not isinstance(row["mountpoint"], str)
            or len(row["mountpoint"]) > MAX_PATH_BYTES
            or not _ABSOLUTE_PATH_RE.fullmatch(row["mountpoint"])
            or not isinstance(row["mount_uuid"], str)
            or not _UUID_RE.fullmatch(row["mount_uuid"])
            or not isinstance(row["device"], str)
            or len(row["device"]) > MAX_DEVICE_LENGTH
            or not _DEVICE_RE.fullmatch(row["device"])
            or type(row["available_bytes"]) is not int
            or row["available_bytes"] < 0
            or row["available_bytes"] > MAX_CAPACITY_VALUE
            or type(row["available_inodes"]) is not int
            or row["available_inodes"] < 0
            or row["available_inodes"] > MAX_CAPACITY_VALUE
        ):
            _fail("A22N_RECEIPT_SIGNER_FILESYSTEM_INVALID")
        try:
            total_path_bytes += len(row["mountpoint"].encode("utf-8"))
        except UnicodeEncodeError:
            _fail("A22N_RECEIPT_SIGNER_FILESYSTEM_INVALID")
        if total_path_bytes > MAX_TOTAL_PATH_BYTES:
            _fail("A22N_RECEIPT_SIGNER_SAMPLE_TOO_LARGE")
        identity = (
            tuple(paths),
            row["mountpoint"],
            row["mount_uuid"],
            row["device"],
        )
        if identity in seen_filesystems:
            _fail("A22N_RECEIPT_SIGNER_FILESYSTEMS_INVALID")
        seen_filesystems.add(identity)
        normalized_rows.append(
            MappingProxyType(
                {
                    "paths": tuple(paths),
                    "mountpoint": row["mountpoint"],
                    "mount_uuid": row["mount_uuid"],
                    "device": row["device"],
                    "available_bytes": row["available_bytes"],
                    "available_inodes": row["available_inodes"],
                }
            )
        )
    if normalized_rows != sorted(normalized_rows, key=lambda row: row["paths"]):
        _fail("A22N_RECEIPT_SIGNER_FILESYSTEMS_INVALID")

    return MappingProxyType(
        {
            "guest": MappingProxyType(guest),
            "docker": MappingProxyType(docker),
            "filesystems": tuple(normalized_rows),
        }
    )


def sign_capacity_receipt(
    raw_challenge: bytes,
    *,
    sample: Mapping[str, Any],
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
    """Sign one short-lived challenge against a normalized read-only sample.

    This function does not assert that the sample was honestly collected. That
    responsibility belongs to the external observer process and its transport.
    It also does not persist ``sequence`` or reject replays; the observer must
    allocate it from durable replay state, and the consumer independently checks
    nonce, sequence, digest, key pin, runtime identity and capacity thresholds.
    """
    if not isinstance(raw_challenge, bytes):
        _fail("A22N_RECEIPT_SIGNER_CHALLENGE_INVALID")
    instant = now or datetime.now(timezone.utc)
    if not _valid_utc(instant) or not _valid_utc(observed_at):
        _fail("A22N_RECEIPT_SIGNER_CLOCK_INVALID")
    if type(sequence) is not int or not 1 <= sequence <= MAX_SEQUENCE:
        _fail("A22N_RECEIPT_SIGNER_SEQUENCE_INVALID")
    if (
        not isinstance(observer_id, str)
        or not _IDENTIFIER_RE.fullmatch(observer_id)
        or not isinstance(key_id, str)
        or not _IDENTIFIER_RE.fullmatch(key_id)
    ):
        _fail("A22N_RECEIPT_SIGNER_ID_INVALID")
    if not isinstance(signing_key, Ed25519PrivateKey):
        _fail("A22N_RECEIPT_SIGNER_KEY_OBJECT_REQUIRED")
    hashes = (expected_policy_sha256, expected_plan_sha256, expected_runtime_binding_sha256)
    if not all(isinstance(value, str) and _HASH_RE.fullmatch(value) for value in hashes):
        _fail("A22N_RECEIPT_SIGNER_BINDING_INVALID")

    try:
        challenge = _parse_challenge(raw_challenge, now=instant)
    except ValueError as exc:
        raise CapacityReceiptSigningError("A22N_RECEIPT_SIGNER_CHALLENGE_INVALID") from exc
    if (
        challenge["vmid"] != 113
        or challenge["policy_sha256"] != expected_policy_sha256
        or challenge["plan_sha256"] != expected_plan_sha256
        or challenge["runtime_binding_sha256"] != expected_runtime_binding_sha256
    ):
        _fail("A22N_RECEIPT_SIGNER_BINDING_MISMATCH")
    created = datetime.fromisoformat(challenge["created_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(challenge["expires_at"].replace("Z", "+00:00"))
    if (
        observed_at > instant
        or observed_at < created
        or observed_at >= expires
        or (instant - observed_at).total_seconds() > MAX_RECEIPT_AGE_SECONDS
    ):
        _fail("A22N_RECEIPT_SIGNER_OBSERVATION_STALE_OR_OUTSIDE_WINDOW")

    observation = _validate_sample(sample)
    payload = {
        "schema": RECEIPT_SCHEMA,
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
        "docker": dict(observation["docker"]),
        "filesystems": [
            {**dict(row), "paths": list(row["paths"])} for row in observation["filesystems"]
        ],
    }
    payload_bytes = canonical_bytes(payload)
    placeholder_envelope = {
        "payload": payload,
        "signature": {"algorithm": "Ed25519", "key_id": key_id, "value": "A" * 88},
    }
    if len(canonical_bytes(placeholder_envelope)) > MAX_JSON_BYTES:
        _fail("A22N_RECEIPT_SIGNER_OUTPUT_TOO_LARGE")
    signature = base64.b64encode(signing_key.sign(payload_bytes)).decode("ascii")
    envelope = {
        "payload": payload,
        "signature": {"algorithm": "Ed25519", "key_id": key_id, "value": signature},
    }
    raw_receipt = canonical_bytes(envelope)
    try:
        _validate_schema(raw_receipt, "a22n-capacity-receipt-v2.schema.json")
    except ValueError as exc:
        raise CapacityReceiptSigningError("A22N_RECEIPT_SIGNER_OUTPUT_INVALID") from exc
    return raw_receipt
