"""Verify signed source/restored owner-generation receipts; never authorize runtime."""

from __future__ import annotations

import base64
import hashlib
import json

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from storage_governance import _ID, _PROFILES, _SHA256
from storage_snapshot_producer import _unique_pairs, _verify, canonical_json


_SCHEMA = "storage-owner-generation-receipt-v1"
_FIELDS = {
    "schema", "role", "owner_lock_sha256", "fence_id", "checkpoint_id", "instance_id", "profile",
    "deployment_sha256", "runtime_sha256", "sequence", "source_receipt_sha256",
    "restore_receipt_sha256", "signature",
}
_MAX_RECEIPT_BYTES = 256 * 1024
_MAX_KEY_BYTES = 64 * 1024


def _sha(value: object, code: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ValueError(code)
    return value


def _parse_receipt(raw: bytes, *, role: str, public_key: Ed25519PublicKey, key_id: str) -> dict:
    if not isinstance(raw, bytes) or not raw or len(raw) > _MAX_RECEIPT_BYTES:
        raise ValueError("STORAGE_OWNER_GENERATION_RECEIPT_INVALID")
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs)
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError):
        raise ValueError("STORAGE_OWNER_GENERATION_RECEIPT_INVALID") from None
    if not isinstance(document, dict) or set(document) != _FIELDS:
        raise ValueError("STORAGE_OWNER_GENERATION_RECEIPT_INVALID")
    try:
        if canonical_json(document) != raw:
            raise ValueError("STORAGE_OWNER_GENERATION_RECEIPT_NOT_CANONICAL")
    except (TypeError, UnicodeError):
        raise ValueError("STORAGE_OWNER_GENERATION_RECEIPT_INVALID") from None
    try:
        signature_value = document["signature"]["value"]
        signature_raw = base64.b64decode(signature_value, validate=True)
    except (KeyError, TypeError, ValueError):
        raise ValueError("STORAGE_OWNER_GENERATION_SIGNATURE_INVALID") from None
    if base64.b64encode(signature_raw).decode("ascii") != signature_value:
        raise ValueError("STORAGE_OWNER_GENERATION_RECEIPT_NOT_CANONICAL")
    try:
        _verify(document, public_key, key_id, "STORAGE_OWNER_GENERATION_SIGNATURE_INVALID")
    except (TypeError, UnicodeError):
        raise ValueError("STORAGE_OWNER_GENERATION_RECEIPT_INVALID") from None
    if document.get("schema") != _SCHEMA or document.get("role") != role:
        raise ValueError("STORAGE_OWNER_GENERATION_ROLE_INVALID")
    if type(document.get("sequence")) is not int or document["sequence"] < 1:
        raise ValueError("STORAGE_OWNER_GENERATION_SEQUENCE_INVALID")
    return document


def verify_owner_generation_pair(
    *, source_receipt_bytes: bytes, restored_receipt_bytes: bytes,
    restore_receipt_bytes: bytes, expected_restore_receipt_sha256: str,
    authority_public_key_bytes: bytes, authority_key_id: str, authority_public_key_sha256: str,
    expected_owner_lock_sha256: str, expected_fence_id: str, expected_checkpoint_id: str,
    expected_instance_id: str, expected_profile: str, expected_deployment_sha256: str,
    expected_source_runtime_sha256: str, expected_restored_runtime_sha256: str, sequence_floor: int,
) -> dict:
    """Verify two exact, canonical signed receipts and return their raw-byte generation hashes.

    All expected scope, deployment/source-runtime/restored-runtime pins,
    authority key fingerprint and sequence floor must come from an independent
    caller. Runtime digests bind exact environment identity readbacks; by
    themselves they do not prove an isolated restore. This function has no
    signer, runtime admission, persistence, or rollback protection.
    """
    expected_hashes = {
        "authority": authority_public_key_sha256,
        "owner_lock": expected_owner_lock_sha256,
        "deployment": expected_deployment_sha256,
        "source_runtime": expected_source_runtime_sha256,
        "restored_runtime": expected_restored_runtime_sha256,
        "restore": expected_restore_receipt_sha256,
    }
    for value in expected_hashes.values():
        _sha(value, "STORAGE_OWNER_GENERATION_EXPECTED_PIN_INVALID")
    if expected_source_runtime_sha256 == expected_restored_runtime_sha256:
        raise ValueError("STORAGE_OWNER_GENERATION_RUNTIME_IDENTITIES_REPEATED")
    for value in (expected_fence_id, expected_checkpoint_id, expected_instance_id, authority_key_id):
        if not isinstance(value, str) or not _ID.fullmatch(value):
            raise ValueError("STORAGE_OWNER_GENERATION_EXPECTED_SCOPE_INVALID")
    if (not isinstance(expected_profile, str) or expected_profile not in _PROFILES
            or type(sequence_floor) is not int or sequence_floor < 1):
        raise ValueError("STORAGE_OWNER_GENERATION_EXPECTED_SCOPE_INVALID")
    if (not isinstance(restore_receipt_bytes, bytes) or not restore_receipt_bytes
            or len(restore_receipt_bytes) > _MAX_RECEIPT_BYTES):
        raise ValueError("STORAGE_OWNER_GENERATION_RESTORE_RECEIPT_INVALID")
    restore_hash = hashlib.sha256(restore_receipt_bytes).hexdigest()
    if restore_hash != expected_restore_receipt_sha256:
        raise ValueError("STORAGE_OWNER_GENERATION_RESTORE_RECEIPT_PIN_MISMATCH")

    if not isinstance(authority_public_key_bytes, bytes) or len(authority_public_key_bytes) > _MAX_KEY_BYTES:
        raise ValueError("STORAGE_OWNER_GENERATION_AUTHORITY_KEY_INVALID")
    try:
        key = serialization.load_pem_public_key(authority_public_key_bytes)
    except (TypeError, ValueError):
        raise ValueError("STORAGE_OWNER_GENERATION_AUTHORITY_KEY_INVALID") from None
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("STORAGE_OWNER_GENERATION_AUTHORITY_KEY_INVALID")
    raw_key = key.public_bytes_raw()
    if hashlib.sha256(raw_key).hexdigest() != authority_public_key_sha256:
        raise ValueError("STORAGE_OWNER_GENERATION_AUTHORITY_KEY_PIN_MISMATCH")

    source = _parse_receipt(
        source_receipt_bytes, role="source", public_key=key, key_id=authority_key_id,
    )
    restored = _parse_receipt(
        restored_receipt_bytes, role="restored", public_key=key, key_id=authority_key_id,
    )
    expected_scope = {
        "owner_lock_sha256": expected_owner_lock_sha256,
        "fence_id": expected_fence_id,
        "checkpoint_id": expected_checkpoint_id,
        "instance_id": expected_instance_id,
        "profile": expected_profile,
        "deployment_sha256": expected_deployment_sha256,
    }
    for receipt, runtime_pin in (
        (source, expected_source_runtime_sha256),
        (restored, expected_restored_runtime_sha256),
    ):
        if (any(receipt[name] != expected for name, expected in expected_scope.items())
                or receipt["runtime_sha256"] != runtime_pin):
            raise ValueError("STORAGE_OWNER_GENERATION_SCOPE_MISMATCH")
        for field in ("owner_lock_sha256", "deployment_sha256", "runtime_sha256"):
            _sha(receipt[field], "STORAGE_OWNER_GENERATION_RECEIPT_INVALID")
        if receipt["sequence"] < sequence_floor:
            raise ValueError("STORAGE_OWNER_GENERATION_SEQUENCE_BELOW_FLOOR")

    source_hash = hashlib.sha256(source_receipt_bytes).hexdigest()
    if (source["source_receipt_sha256"] is not None or source["restore_receipt_sha256"] is not None
            or restored["source_receipt_sha256"] != source_hash
            or restored["restore_receipt_sha256"] != restore_hash
            or restored["sequence"] <= source["sequence"]):
        raise ValueError("STORAGE_OWNER_GENERATION_LINKAGE_INVALID")

    restored_hash = hashlib.sha256(restored_receipt_bytes).hexdigest()
    return {
        "status": "verified_not_authorized",
        "source_owner_generation": source_hash,
        "restored_owner_generation": restored_hash,
        "source_receipt_sha256": source_hash,
        "restored_receipt_sha256": restored_hash,
        "restore_receipt_sha256": restore_hash,
        "sequence_floor": sequence_floor,
        "source_sequence": source["sequence"],
        "restored_sequence": restored["sequence"],
        "source_runtime_sha256": expected_source_runtime_sha256,
        "restored_runtime_sha256": expected_restored_runtime_sha256,
        "rollback_protection": "not_provided",
        "runtime_admission": "not_performed",
    }
