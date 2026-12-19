"""Verify signed, point-in-time VM113 capacity evidence without granting authority.

Both policy and observations use detached Ed25519 signatures. Trusted public keys
must be supplied by a separately pinned read-only trust source; caller-provided
claimed measurements are never treated as fresh observations.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
from pathlib import PurePosixPath
import re
import unicodedata
from typing import Any, Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from a22n_create_authorization import canonical_bytes, parse_authorization_json


HASH_RE = re.compile(r"^[a-f0-9]{64}$")
UUID_RE = re.compile(r"^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$")
DEVICE_RE = re.compile(r"^[0-9]+:[0-9]+$")
CAPACITY_POLICY_SCHEMA = "a22n-capacity-policy-v1"
CAPACITY_RECEIPT_SCHEMA = "a22n-capacity-receipt-v1"


class CapacityReceiptError(ValueError):
    """Stable fail-closed rejection of untrusted capacity evidence."""


def _fail(code: str) -> None:
    raise CapacityReceiptError(code)


def _signature(payload: Any, signature: Any, trusted_keys: Mapping[str, bytes], code: str) -> None:
    if (not isinstance(payload, dict) or not isinstance(signature, dict)
            or set(signature) != {"algorithm", "key_id", "value"}
            or signature.get("algorithm") != "Ed25519"):
        _fail(code)
    key_id = signature["key_id"]
    key_bytes = trusted_keys.get(key_id) if isinstance(key_id, str) else None
    if not isinstance(key_bytes, bytes) or len(key_bytes) != 32:
        _fail(code)
    try:
        signature_bytes = base64.b64decode(signature["value"], validate=True)
        Ed25519PublicKey.from_public_bytes(key_bytes).verify(signature_bytes, canonical_bytes(payload))
    except (InvalidSignature, ValueError, TypeError, KeyError):
        _fail(code)


def _timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        _fail("A22N_CAPACITY_TIME_INVALID")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        _fail("A22N_CAPACITY_TIME_INVALID")
    if parsed.tzinfo != timezone.utc:
        _fail("A22N_CAPACITY_TIME_INVALID")
    return parsed


def _positive_int(value: Any) -> bool:
    return type(value) is int and value > 0


def _nonnegative_int(value: Any) -> bool:
    return type(value) is int and value >= 0


def _canonical_path(value: Any) -> bool:
    return (
        isinstance(value, str) and value.startswith("/")
        and "//" not in value and "\\" not in value
        and not any(unicodedata.category(char) == "Cc" for char in value)
        and str(PurePosixPath(value)) == value
        and not any(part in {".", ".."} for part in value.split("/"))
    )


def _inventory_filesystems(
    inventory: Any, *, expected_plan_sha256: str, docker_data_root: str,
) -> list[dict[str, Any]]:
    """Normalize an independently derived, plan-bound path-to-mount inventory."""
    if (not isinstance(inventory, Mapping) or set(inventory) != {"plan_sha256", "filesystems"}
            or inventory.get("plan_sha256") != expected_plan_sha256):
        _fail("A22N_CAPACITY_PLAN_FILESYSTEM_INVENTORY_MISMATCH")
    rows = inventory["filesystems"]
    if not isinstance(rows, list) or not rows:
        _fail("A22N_CAPACITY_FILESYSTEM_INVENTORY_INVALID")
    normalized = []
    identities: set[tuple[str, str]] = set()
    path_identity: dict[str, tuple[str, str, str]] = {}
    for row in rows:
        if not isinstance(row, Mapping) or set(row) != {"paths", "mountpoint", "mount_uuid", "device"}:
            _fail("A22N_CAPACITY_FILESYSTEM_INVENTORY_INVALID")
        paths = row["paths"]
        if (not isinstance(paths, list) or not paths
                or any(not _canonical_path(path) for path in paths)
                or paths != sorted(set(paths))
                or not _canonical_path(row["mountpoint"])
                or not isinstance(row["mount_uuid"], str) or not UUID_RE.fullmatch(row["mount_uuid"])
                or not isinstance(row["device"], str) or not DEVICE_RE.fullmatch(row["device"])
                or any(not PurePosixPath(path).is_relative_to(PurePosixPath(row["mountpoint"])) for path in paths)):
            _fail("A22N_CAPACITY_FILESYSTEM_INVENTORY_INVALID")
        identity = (row["mount_uuid"], row["device"])
        if identity in identities or any(path in path_identity for path in paths):
            _fail("A22N_CAPACITY_FILESYSTEM_INVENTORY_INVALID")
        identities.add(identity)
        for path in paths:
            path_identity[path] = (row["mountpoint"], *identity)
        normalized.append({
            "paths": list(paths), "mountpoint": row["mountpoint"],
            "mount_uuid": row["mount_uuid"], "device": row["device"],
        })
    if normalized != sorted(normalized, key=lambda row: row["paths"]):
        _fail("A22N_CAPACITY_FILESYSTEM_INVENTORY_INVALID")
    if "/" not in path_identity or docker_data_root not in path_identity:
        _fail("A22N_CAPACITY_REQUIRED_PATH_MISSING")
    paths = sorted(path_identity, key=lambda path: (len(PurePosixPath(path).parts), path))
    for index, ancestor in enumerate(paths):
        ancestor_identity = path_identity[ancestor]
        ancestor_path = PurePosixPath(ancestor)
        for descendant in paths[index + 1:]:
            descendant_path = PurePosixPath(descendant)
            if not descendant_path.is_relative_to(ancestor_path):
                continue
            descendant_identity = path_identity[descendant]
            if ancestor_identity[1:] == descendant_identity[1:]:
                continue
            child_mount = PurePosixPath(descendant_identity[0])
            if (child_mount == ancestor_path
                    or not child_mount.is_relative_to(ancestor_path)
                    or not descendant_path.is_relative_to(child_mount)):
                _fail("A22N_CAPACITY_PATH_OVERLAP_INVALID")
    return normalized


def _parse_signed(raw: bytes, trusted_keys: Mapping[str, bytes], *, kind: str) -> dict[str, Any]:
    if not isinstance(raw, bytes):
        _fail("A22N_CAPACITY_BYTES_REQUIRED")
    try:
        envelope = parse_authorization_json(raw, max_bytes=256 * 1024)
    except ValueError as exc:
        raise CapacityReceiptError("A22N_CAPACITY_JSON_INVALID") from exc
    if set(envelope) != {"payload", "signature"}:
        _fail("A22N_CAPACITY_ENVELOPE_INVALID")
    payload = envelope["payload"]
    _signature(payload, envelope["signature"], trusted_keys, "A22N_CAPACITY_SIGNATURE_INVALID")
    expected_schema = CAPACITY_POLICY_SCHEMA if kind == "policy" else CAPACITY_RECEIPT_SCHEMA
    if not isinstance(payload, dict) or payload.get("schema") != expected_schema:
        _fail("A22N_CAPACITY_SCHEMA_INVALID")
    return payload


def _validate_policy(policy: dict[str, Any], *, now: datetime) -> None:
    if set(policy) != {
        "schema", "policy_id", "policy_version", "issued_at", "expires_at",
        "max_receipt_age_seconds", "plan_sha256", "observer", "guest", "docker", "filesystems",
    }:
        _fail("A22N_CAPACITY_POLICY_FIELDS_INVALID")
    if (not isinstance(policy["policy_id"], str) or not policy["policy_id"]
            or not isinstance(policy["policy_version"], str) or not policy["policy_version"]
            or not _positive_int(policy["max_receipt_age_seconds"])
            or not isinstance(policy["plan_sha256"], str) or not HASH_RE.fullmatch(policy["plan_sha256"])):
        _fail("A22N_CAPACITY_POLICY_INVALID")
    issued, expires = _timestamp(policy["issued_at"]), _timestamp(policy["expires_at"])
    if issued > now or issued >= expires or now >= expires:
        _fail("A22N_CAPACITY_POLICY_EXPIRED")
    observer, guest, docker = policy["observer"], policy["guest"], policy["docker"]
    if (not isinstance(observer, dict) or set(observer) != {"observer_id"}
            or not isinstance(observer["observer_id"], str) or not observer["observer_id"]):
        _fail("A22N_CAPACITY_POLICY_INVALID")
    if (not isinstance(guest, dict) or set(guest) != {"vmid", "boot_id"}
            or type(guest["vmid"]) is not int or guest["vmid"] != 113
            or not isinstance(guest["boot_id"], str)
            or not UUID_RE.fullmatch(guest["boot_id"])):
        _fail("A22N_CAPACITY_POLICY_INVALID")
    if (not isinstance(docker, dict) or set(docker) != {"daemon_id", "data_root"}
            or not isinstance(docker["daemon_id"], str) or not docker["daemon_id"]
            or not _canonical_path(docker["data_root"])):
        _fail("A22N_CAPACITY_POLICY_INVALID")
    filesystems = policy["filesystems"]
    if not isinstance(filesystems, list) or not filesystems:
        _fail("A22N_CAPACITY_POLICY_INVALID")
    identities: set[tuple[str, str]] = set()
    covered_paths: set[str] = set()
    for row in filesystems:
        if not isinstance(row, dict) or set(row) != {
            "paths", "mountpoint", "mount_uuid", "device", "minimum_available_bytes", "minimum_available_inodes",
        }:
            _fail("A22N_CAPACITY_POLICY_INVALID")
        paths = row["paths"]
        if (not isinstance(paths, list) or not paths
                or any(not _canonical_path(path) for path in paths)
                or paths != sorted(set(paths))
                or not _canonical_path(row["mountpoint"])
                or not isinstance(row["mount_uuid"], str) or not UUID_RE.fullmatch(row["mount_uuid"])
                or not isinstance(row["device"], str) or not DEVICE_RE.fullmatch(row["device"])
                or not _nonnegative_int(row["minimum_available_bytes"])
                or not _nonnegative_int(row["minimum_available_inodes"])
                or any(not PurePosixPath(path).is_relative_to(PurePosixPath(row["mountpoint"])) for path in paths)):
            _fail("A22N_CAPACITY_POLICY_INVALID")
        identity = (row["mount_uuid"], row["device"])
        if identity in identities or covered_paths.intersection(paths):
            _fail("A22N_CAPACITY_FILESYSTEM_NOT_DEDUPLICATED")
        identities.add(identity)
        covered_paths.update(paths)
    if policy["filesystems"] != sorted(policy["filesystems"], key=lambda row: row["paths"]):
        _fail("A22N_CAPACITY_POLICY_INVALID")


def _match_policy_inventory(policy: dict[str, Any], inventory: list[dict[str, Any]]) -> None:
    projected = [{key: row[key] for key in ("paths", "mountpoint", "mount_uuid", "device")}
                 for row in policy["filesystems"]]
    if projected != inventory:
        _fail("A22N_CAPACITY_PLAN_FILESYSTEM_INVENTORY_MISMATCH")


def _validate_observation(
    receipt: dict[str, Any], policy: dict[str, Any], *, now: datetime,
    expected_plan_sha256: str, expected_policy_sha256: str,
) -> None:
    if set(receipt) != {
        "schema", "policy_sha256", "plan_sha256", "observed_at", "observer_id",
        "guest", "docker", "filesystems",
    }:
        _fail("A22N_CAPACITY_RECEIPT_FIELDS_INVALID")
    if (receipt["policy_sha256"] != expected_policy_sha256
            or receipt["plan_sha256"] != expected_plan_sha256
            or receipt["plan_sha256"] != policy["plan_sha256"]):
        _fail("A22N_CAPACITY_POLICY_OR_PLAN_MISMATCH")
    observed_at = _timestamp(receipt["observed_at"])
    if observed_at > now:
        _fail("A22N_CAPACITY_RECEIPT_FROM_FUTURE")
    age = (now - observed_at).total_seconds()
    if age < 0 or age > policy["max_receipt_age_seconds"]:
        _fail("A22N_CAPACITY_RECEIPT_STALE")
    if receipt["observer_id"] != policy["observer"]["observer_id"]:
        _fail("A22N_CAPACITY_OBSERVER_MISMATCH")
    if receipt["guest"] != policy["guest"]:
        _fail("A22N_CAPACITY_GUEST_IDENTITY_CHANGED")
    if receipt["docker"] != policy["docker"]:
        _fail("A22N_CAPACITY_DOCKER_IDENTITY_CHANGED")
    rows = receipt["filesystems"]
    expected_rows = policy["filesystems"]
    if not isinstance(rows, list) or len(rows) != len(expected_rows):
        _fail("A22N_CAPACITY_MOUNT_MISSING_OR_CHANGED")
    for row, expected in zip(rows, expected_rows, strict=True):
        if not isinstance(row, dict) or set(row) != {
            "paths", "mountpoint", "mount_uuid", "device", "available_bytes", "available_inodes",
        }:
            _fail("A22N_CAPACITY_RECEIPT_INVALID")
        for field in ("paths", "mountpoint", "mount_uuid", "device"):
            if row[field] != expected[field]:
                _fail("A22N_CAPACITY_MOUNT_MISSING_OR_CHANGED")
        if (not _nonnegative_int(row["available_bytes"])
                or not _nonnegative_int(row["available_inodes"])):
            _fail("A22N_CAPACITY_RECEIPT_INVALID")
        if (row["available_bytes"] < expected["minimum_available_bytes"]
                or row["available_inodes"] < expected["minimum_available_inodes"]):
            _fail("A22N_CAPACITY_BELOW_RESERVE")


def verify_capacity_preflight(
    raw_policy: bytes,
    raw_observation: bytes,
    raw_reobservation: bytes,
    *,
    trusted_keys: Mapping[str, bytes],
    expected_plan_sha256: str,
    expected_filesystems: Mapping[str, Any],
    now: datetime | None = None,
) -> dict[str, str]:
    """Verify a signed policy and two fresh observations; grant no execution authority.

    ``trusted_keys`` must come from an independently pinned, read-only trust source.
    The returned digest covers the exact bytes of the final measurement and is the
    digest a future signed create authorization must bind. Missing re-observation
    is always a refusal.
    """
    if (not isinstance(expected_plan_sha256, str) or not HASH_RE.fullmatch(expected_plan_sha256)
            or not isinstance(trusted_keys, Mapping) or not trusted_keys):
        _fail("A22N_CAPACITY_TRUST_OR_PLAN_UNAVAILABLE")
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo != timezone.utc:
        _fail("A22N_CAPACITY_CLOCK_INVALID")
    policy = _parse_signed(raw_policy, trusted_keys, kind="policy")
    policy_sha256 = hashlib.sha256(raw_policy).hexdigest()
    _validate_policy(policy, now=instant)
    inventory = _inventory_filesystems(
        expected_filesystems, expected_plan_sha256=expected_plan_sha256,
        docker_data_root=policy["docker"]["data_root"],
    )
    _match_policy_inventory(policy, inventory)
    first = _parse_signed(raw_observation, trusted_keys, kind="receipt")
    second = _parse_signed(raw_reobservation, trusted_keys, kind="receipt")
    _validate_observation(
        first, policy, now=instant, expected_plan_sha256=expected_plan_sha256,
        expected_policy_sha256=policy_sha256,
    )
    _validate_observation(
        second, policy, now=instant, expected_plan_sha256=expected_plan_sha256,
        expected_policy_sha256=policy_sha256,
    )
    if _timestamp(second["observed_at"]) <= _timestamp(first["observed_at"]):
        _fail("A22N_CAPACITY_REOBSERVATION_INVALID")
    return {
        "status": "capacity_preflight_matched_not_authorized",
        "observer_id": policy["observer"]["observer_id"],
        "guest": policy["guest"],
        "docker": policy["docker"],
        "policy_sha256": policy_sha256,
        "capacity_receipt_sha256": hashlib.sha256(raw_reobservation).hexdigest(),
        "plan_sha256": expected_plan_sha256,
    }
