"""Issue a D10 checkpoint boundary only after independently pinned evidence verifies.

This offline issuer signs the immutable boundary-v1 contract plus a signed
lineage companion. Cooperative capture claims do not prove the absence of
external writers; the companion preserves that limitation explicitly.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import re

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from storage_coordinated_recovery import OwnerGenerationEvidence, verify_coordinated_recovery
from storage_governance import _ID, _PROFILES, _SHA256
from storage_governance_runtime import _time
from storage_owner_generation import verify_owner_generation_pair
from storage_recovery_evidence import verify_storage_recovery
from storage_snapshot_producer import _unique_pairs, canonical_json


_CAPTURE_V2_FIELDS = {
    "schema", "state", "capture_authorization", "instance_id", "profile", "checkpoint_id", "fence_id",
    "approved_component_ids", "approved_component_set_sha256", "writer_roster", "capture_interval",
    "captures", "quiescence_checks", "boundary_signature", "owner_generation_evidence",
}
_CAPTURE_FIELDS = {"component_id", "started_at", "finished_at", "facts"}
_FACTS_FIELDS = {"facts", "facts_sha256"}
_QUIESCENCE_FIELDS = {"component_id", "phase", "checked_at"}
_WRITER_FIELDS = {"project", "service", "container_id", "image_id", "network_mode"}
_BOUNDARY_FIELDS = {
    "schema", "instance_id", "profile", "checkpoint_id", "backup_sha256", "restore_sha256", "fence_id",
    "source_owner_generation", "restored_owner_generation", "opened_at", "closed_at", "writers", "captures",
}
_COMPANION_FIELDS = {
    "schema", "status", "instance_id", "profile", "checkpoint_id", "fence_id", "boundary_sha256",
    "capture_evidence_sha256", "writer_roster_sha256", "required_components_sha256", "backup_sha256",
    "restore_sha256", "source_owner_generation", "restored_owner_generation", "source_sequence",
    "restored_sequence", "issued_at", "trusted_pin_provenance", "external_writer_exclusion",
    "runtime_admission", "signature",
}
_MAX_CAPTURE_BYTES = 4 * 1024 * 1024
_MAX_ROSTER_BYTES = 256 * 1024
_MAX_RECOVERY_RECEIPT_BYTES = 1024 * 1024
_MAX_OWNER_RECEIPT_BYTES = 256 * 1024
_MAX_PUBLIC_KEY_BYTES = 4096
_IDENTIFIER_TEXT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$")


def _sha(value: object, code: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ValueError(code)
    return value


def _parse_canonical(raw: bytes, *, maximum: int, code: str) -> dict:
    if not isinstance(raw, bytes) or not raw or len(raw) > maximum:
        raise ValueError(code)
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs)
        if not isinstance(document, dict) or canonical_json(document) != raw:
            raise ValueError(code)
    except (UnicodeError, json.JSONDecodeError, RecursionError, TypeError, ValueError):
        raise ValueError(code) from None
    return document


def _public_key(raw: bytes, *, key_id: str, expected_sha256: str) -> Ed25519PublicKey:
    if (not isinstance(raw, bytes) or not raw or len(raw) > _MAX_PUBLIC_KEY_BYTES
            or not isinstance(key_id, str) or not _ID.fullmatch(key_id)):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_BOUNDARY_KEY_INVALID")
    try:
        key = serialization.load_pem_public_key(raw)
    except (TypeError, ValueError):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_BOUNDARY_KEY_INVALID") from None
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_BOUNDARY_KEY_INVALID")
    actual = hashlib.sha256(key.public_bytes_raw()).hexdigest()
    if actual != expected_sha256:
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_BOUNDARY_KEY_PIN_MISMATCH")
    return key


def _roster(raw: bytes, expected_sha256: str) -> tuple[list[dict], str]:
    _sha(expected_sha256, "STORAGE_CHECKPOINT_ISSUER_ROSTER_PIN_INVALID")
    if not isinstance(raw, bytes) or not raw or len(raw) > _MAX_ROSTER_BYTES:
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_ROSTER_INVALID")
    try:
        rows = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs)
        if not isinstance(rows, list) or not rows or len(rows) > 256 or canonical_json(rows) != raw:
            raise ValueError("STORAGE_CHECKPOINT_ISSUER_ROSTER_INVALID")
    except (UnicodeError, json.JSONDecodeError, RecursionError, TypeError, ValueError):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_ROSTER_INVALID") from None
    checked = []
    writer_ids = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != _WRITER_FIELDS:
            raise ValueError("STORAGE_CHECKPOINT_ISSUER_ROSTER_INVALID")
        if (not isinstance(row["project"], str) or not _ID.fullmatch(row["project"])
                or not isinstance(row["service"], str) or not _ID.fullmatch(row["service"])):
            raise ValueError("STORAGE_CHECKPOINT_ISSUER_ROSTER_INVALID")
        identity = (row["project"], row["service"])
        if identity in seen or row["service"] in writer_ids:
            raise ValueError("STORAGE_CHECKPOINT_ISSUER_ROSTER_AMBIGUOUS")
        seen.add(identity)
        writer_ids.append(row["service"])
        for field in ("container_id", "image_id", "network_mode"):
            value = row[field]
            if not isinstance(value, str) or not value or len(value) > 256 or any(ord(char) < 0x20 for char in value):
                raise ValueError("STORAGE_CHECKPOINT_ISSUER_ROSTER_INVALID")
        checked.append(row)
    if checked != sorted(checked, key=lambda row: (row["project"], row["service"])):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_ROSTER_INVALID")
    return checked, hashlib.sha256(raw).hexdigest()


def _component_set(values: set[str], expected_sha256: str) -> tuple[list[str], str]:
    if (not isinstance(values, set) or not 1 <= len(values) <= 64
            or any(not isinstance(value, str) or not _ID.fullmatch(value) for value in values)):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_COMPONENT_SET_INVALID")
    ordered = sorted(values)
    digest = hashlib.sha256(json.dumps(ordered, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
    if digest != expected_sha256:
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_COMPONENT_PIN_MISMATCH")
    return ordered, digest


def _capture_evidence(
    raw: bytes, *, expected_sha256: str, expected_fence_id: str, expected_checkpoint_id: str,
    instance_id: str, profile: str, components: list[str], component_sha256: str,
    roster: list[dict], roster_sha256: str,
) -> tuple[dict, list[dict], dict]:
    _sha(expected_sha256, "STORAGE_CHECKPOINT_ISSUER_CAPTURE_PIN_INVALID")
    if not isinstance(raw, bytes) or len(raw) > _MAX_CAPTURE_BYTES or hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_CAPTURE_PIN_MISMATCH")
    evidence = _parse_canonical(raw, maximum=_MAX_CAPTURE_BYTES,
                                code="STORAGE_CHECKPOINT_ISSUER_CAPTURE_INVALID")
    if (set(evidence) != _CAPTURE_V2_FIELDS
            or evidence["schema"] != "storage-checkpoint-capture-evidence-v2"
            or evidence["state"] != "captured_unsigned"
            or evidence["capture_authorization"] != "caller_supplied_unverified"
            or evidence["boundary_signature"] != "absent"
            or evidence["owner_generation_evidence"] != "absent"
            or (evidence["instance_id"], evidence["profile"], evidence["checkpoint_id"], evidence["fence_id"])
            != (instance_id, profile, expected_checkpoint_id, expected_fence_id)
            or evidence["approved_component_ids"] != components
            or evidence["approved_component_set_sha256"] != component_sha256
            or evidence["writer_roster"] != roster):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_CAPTURE_SCOPE_MISMATCH")
    if hashlib.sha256(canonical_json(evidence["writer_roster"])).hexdigest() != roster_sha256:
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_ROSTER_MISMATCH")
    interval = evidence["capture_interval"]
    if not isinstance(interval, dict) or set(interval) != {"opened_at", "closed_at"}:
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_CAPTURE_INVALID")
    opened = _time(interval["opened_at"], "STORAGE_CHECKPOINT_ISSUER_CAPTURE_TIME_INVALID")
    closed = _time(interval["closed_at"], "STORAGE_CHECKPOINT_ISSUER_CAPTURE_TIME_INVALID")
    captures = evidence["captures"]
    if (not isinstance(captures, list) or len(captures) != len(components)
            or any(not isinstance(row, dict) or set(row) != _CAPTURE_FIELDS for row in captures)
            or [row.get("component_id") for row in captures] != components):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_CAPTURES_INCOMPLETE")
    previous_finished = None
    for row in captures:
        component_id = row["component_id"]
        started = _time(row["started_at"], "STORAGE_CHECKPOINT_ISSUER_CAPTURE_TIME_INVALID")
        finished = _time(row["finished_at"], "STORAGE_CHECKPOINT_ISSUER_CAPTURE_TIME_INVALID")
        facts = row["facts"]
        if (not opened <= started <= finished <= closed or not isinstance(facts, dict)
                or previous_finished is not None and started < previous_finished
                or set(facts) != _FACTS_FIELDS or not isinstance(facts["facts"], dict)
                or facts["facts"].get("component_id") != component_id
                or hashlib.sha256(canonical_json(facts["facts"])).hexdigest() != facts["facts_sha256"]):
            raise ValueError("STORAGE_CHECKPOINT_ISSUER_CAPTURE_FACTS_INVALID")
        previous_finished = finished
    if (captures[0]["started_at"] != interval["opened_at"]
            or captures[-1]["finished_at"] != interval["closed_at"]):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_CAPTURE_INTERVAL_MISMATCH")
    checks = evidence["quiescence_checks"]
    if not isinstance(checks, list) or len(checks) != 2 * len(captures):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_QUIESCENCE_INCOMPLETE")
    expected_checks = []
    for row in captures:
        expected_checks.extend((
            {"component_id": row["component_id"], "phase": "before", "checked_at": row["started_at"]},
            {"component_id": row["component_id"], "phase": "after", "checked_at": row["finished_at"]},
        ))
    if checks != expected_checks or any(not isinstance(row, dict) or set(row) != _QUIESCENCE_FIELDS for row in checks):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_QUIESCENCE_MISMATCH")
    return evidence, captures, interval


def _sign(payload: dict, *, signer: Ed25519PrivateKey, key_id: str) -> dict:
    unsigned = canonical_json(payload)
    signature = base64.b64encode(signer.sign(unsigned)).decode("ascii")
    return {**payload, "signature": {"algorithm": "Ed25519", "key_id": key_id, "value": signature}}


def issue_checkpoint_boundary(
    *, capture_evidence_bytes: bytes, expected_capture_evidence_sha256: str,
    approved_writer_roster_bytes: bytes, expected_writer_roster_sha256: str,
    required_components: set[str], expected_component_set_sha256: str,
    expected_instance_id: str, expected_profile: str, expected_checkpoint_id: str, expected_fence_id: str,
    backup_bytes: bytes, expected_backup_sha256: str, restore_bytes: bytes, expected_restore_sha256: str,
    archive, owner_generation_evidence: OwnerGenerationEvidence,
    boundary_key_id: str, boundary_private_key: Ed25519PrivateKey,
    boundary_public_key_bytes: bytes, expected_boundary_public_key_sha256: str,
    now: datetime | None = None,
) -> dict:
    """Verify pinned capture, complete roster, recovery and owner pair before signing.

    The caller must supply all expected hashes and IDs from independent approved
    inputs. The signature proves the issuer checked those inputs; it does not
    prove those pins' provenance or the absence of uncooperative external writers.
    """
    if (not isinstance(expected_instance_id, str) or not _ID.fullmatch(expected_instance_id)
            or expected_profile not in _PROFILES
            or not isinstance(expected_checkpoint_id, str) or not _ID.fullmatch(expected_checkpoint_id)
            or not isinstance(expected_fence_id, str) or not _ID.fullmatch(expected_fence_id)):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_SCOPE_INVALID")
    _sha(expected_backup_sha256, "STORAGE_CHECKPOINT_ISSUER_BACKUP_PIN_INVALID")
    _sha(expected_restore_sha256, "STORAGE_CHECKPOINT_ISSUER_RESTORE_PIN_INVALID")
    boundary_public_key = _public_key(
        boundary_public_key_bytes, key_id=boundary_key_id,
        expected_sha256=expected_boundary_public_key_sha256,
    )
    if (not isinstance(boundary_private_key, Ed25519PrivateKey)
            or boundary_private_key.public_key().public_bytes_raw() != boundary_public_key.public_bytes_raw()):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_SIGNER_MISMATCH")
    components, component_sha = _component_set(required_components, expected_component_set_sha256)
    roster, roster_sha = _roster(approved_writer_roster_bytes, expected_writer_roster_sha256)
    _, captures, interval = _capture_evidence(
        capture_evidence_bytes, expected_sha256=expected_capture_evidence_sha256,
        expected_fence_id=expected_fence_id, expected_checkpoint_id=expected_checkpoint_id,
        instance_id=expected_instance_id, profile=expected_profile, components=components,
        component_sha256=component_sha, roster=roster, roster_sha256=roster_sha,
    )
    writer_ids = {row["service"] for row in roster}
    if not writer_ids:
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_ROSTER_INVALID")
    if not isinstance(owner_generation_evidence, OwnerGenerationEvidence):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_OWNER_EVIDENCE_REQUIRED")
    if (owner_generation_evidence.authority_key_id == boundary_key_id
            or owner_generation_evidence.authority_public_key_sha256 == expected_boundary_public_key_sha256):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_OWNER_KEY_NOT_INDEPENDENT")
    generation = verify_owner_generation_pair(
        source_receipt_bytes=owner_generation_evidence.source_receipt_bytes,
        restored_receipt_bytes=owner_generation_evidence.restored_receipt_bytes,
        restore_receipt_bytes=restore_bytes,
        expected_restore_receipt_sha256=expected_restore_sha256,
        authority_public_key_bytes=owner_generation_evidence.authority_public_key_bytes,
        authority_key_id=owner_generation_evidence.authority_key_id,
        authority_public_key_sha256=owner_generation_evidence.authority_public_key_sha256,
        expected_owner_lock_sha256=owner_generation_evidence.owner_lock_sha256,
        expected_fence_id=expected_fence_id, expected_checkpoint_id=expected_checkpoint_id,
        expected_instance_id=expected_instance_id, expected_profile=expected_profile,
        expected_deployment_sha256=owner_generation_evidence.deployment_sha256,
        expected_source_runtime_sha256=owner_generation_evidence.source_runtime_sha256,
        expected_restored_runtime_sha256=owner_generation_evidence.restored_runtime_sha256,
        sequence_floor=owner_generation_evidence.sequence_floor,
    )
    if (not isinstance(backup_bytes, bytes) or len(backup_bytes) > _MAX_RECOVERY_RECEIPT_BYTES
            or not isinstance(restore_bytes, bytes) or len(restore_bytes) > _MAX_RECOVERY_RECEIPT_BYTES):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_RECOVERY_RECEIPT_INVALID")
    backup_sha = hashlib.sha256(backup_bytes).hexdigest()
    restore_sha = hashlib.sha256(restore_bytes).hexdigest()
    if (backup_sha != expected_backup_sha256 or restore_sha != expected_restore_sha256):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_RECOVERY_PIN_MISMATCH")
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_TIME_INVALID")
    verify_storage_recovery(
        backup_bytes=backup_bytes, backup_pin=expected_backup_sha256,
        restore_bytes=restore_bytes, restore_pin=expected_restore_sha256,
        instance_id=expected_instance_id, profile=expected_profile,
        required_components=set(components), archive=archive, now=now,
    )
    backup = json.loads(backup_bytes, object_pairs_hook=_unique_pairs)
    if backup.get("checkpoint_id") != expected_checkpoint_id:
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_CHECKPOINT_MISMATCH")
    captures_for_boundary = [
        {"component_id": row["component_id"], "started_at": row["started_at"], "finished_at": row["finished_at"]}
        for row in captures
    ]
    unsigned_boundary = {
        "schema": "storage-checkpoint-boundary-v1", "instance_id": expected_instance_id,
        "profile": expected_profile, "checkpoint_id": expected_checkpoint_id,
        "backup_sha256": expected_backup_sha256, "restore_sha256": expected_restore_sha256,
        "fence_id": expected_fence_id,
        "source_owner_generation": generation["source_owner_generation"],
        "restored_owner_generation": generation["restored_owner_generation"],
        "opened_at": interval["opened_at"], "closed_at": interval["closed_at"],
        "writers": sorted(writer_ids), "captures": captures_for_boundary,
    }
    if set(unsigned_boundary) != _BOUNDARY_FIELDS:
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_BOUNDARY_CONSTRUCTION_INVALID")
    signed_boundary = _sign(unsigned_boundary, signer=boundary_private_key, key_id=boundary_key_id)
    boundary_bytes = canonical_json(signed_boundary)
    # Existing verifier remains the final acceptance path for the exact issued contract.
    verified = verify_coordinated_recovery(
        boundary_bytes=boundary_bytes, boundary_key=boundary_public_key, boundary_key_id=boundary_key_id,
        expected_writers=writer_ids, required_components=set(components),
        backup_bytes=backup_bytes, restore_bytes=restore_bytes, instance_id=expected_instance_id,
        profile=expected_profile, archive=archive, now=now, owner_generation_evidence=owner_generation_evidence,
    )
    if (verified["backup_receipt_sha256"], verified["restore_receipt_sha256"],
            verified["boundary_sha256"]) != (expected_backup_sha256, expected_restore_sha256,
                                              hashlib.sha256(boundary_bytes).hexdigest()):
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_FINAL_VERIFY_MISMATCH")
    issued_at = now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    companion_unsigned = {
        "schema": "storage-checkpoint-boundary-issuance-v1", "status": "verified_not_authorized",
        "instance_id": expected_instance_id, "profile": expected_profile,
        "checkpoint_id": expected_checkpoint_id, "fence_id": expected_fence_id,
        "boundary_sha256": hashlib.sha256(boundary_bytes).hexdigest(),
        "capture_evidence_sha256": expected_capture_evidence_sha256,
        "writer_roster_sha256": roster_sha, "required_components_sha256": component_sha,
        "backup_sha256": expected_backup_sha256, "restore_sha256": expected_restore_sha256,
        "source_owner_generation": generation["source_owner_generation"],
        "restored_owner_generation": generation["restored_owner_generation"],
        "source_sequence": generation["source_sequence"], "restored_sequence": generation["restored_sequence"],
        "issued_at": issued_at, "trusted_pin_provenance": "caller_supplied_unverified",
        "external_writer_exclusion": "not_proven", "runtime_admission": "not_performed",
    }
    companion = _sign(companion_unsigned, signer=boundary_private_key, key_id=boundary_key_id)
    if set(companion) != _COMPANION_FIELDS:
        raise ValueError("STORAGE_CHECKPOINT_ISSUER_COMPANION_CONSTRUCTION_INVALID")
    return {"boundary": signed_boundary, "boundary_bytes": boundary_bytes,
            "issuance": companion, "issuance_bytes": canonical_json(companion),
            "verification": {"status": "verified_not_authorized", "runtime_admission": "not_performed",
                             "external_writer_exclusion": "not_proven"}}
