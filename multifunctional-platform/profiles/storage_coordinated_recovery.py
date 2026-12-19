"""Verify an archived checkpoint against a signed exclusive-writer boundary."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from storage_governance import _ID
from storage_governance_runtime import _time
from storage_owner_generation import verify_owner_generation_pair
from storage_recovery_evidence import verify_storage_recovery
from storage_snapshot_producer import _unique_pairs, _verify


_FIELDS = {"schema", "instance_id", "profile", "checkpoint_id", "backup_sha256", "restore_sha256",
           "fence_id", "source_owner_generation", "restored_owner_generation", "opened_at", "closed_at",
           "writers", "captures", "signature"}
_CAPTURE_FIELDS = {"component_id", "started_at", "finished_at"}


@dataclass(frozen=True)
class OwnerGenerationEvidence:
    """Signed receipts and pins read from the independently trusted authority."""

    source_receipt_bytes: bytes
    restored_receipt_bytes: bytes
    authority_public_key_bytes: bytes
    authority_key_id: str
    authority_public_key_sha256: str
    owner_lock_sha256: str
    deployment_sha256: str
    source_runtime_sha256: str
    restored_runtime_sha256: str
    sequence_floor: int


def verify_coordinated_recovery(
    *, boundary_bytes: bytes, boundary_key, boundary_key_id: str, expected_writers: set[str],
    required_components: set[str], backup_bytes: bytes, restore_bytes: bytes, instance_id: str,
    profile: str, archive: Path, now: datetime | None = None,
    owner_generation_evidence: OwnerGenerationEvidence | None = None,
) -> dict:
    """Bind the byte-verified recovery pair to one independently held source fence."""
    if not isinstance(boundary_bytes, bytes) or len(boundary_bytes) > 1024 * 1024:
        raise ValueError("STORAGE_CHECKPOINT_BOUNDARY_INVALID")
    boundary = json.loads(boundary_bytes, object_pairs_hook=_unique_pairs)
    _verify(boundary, boundary_key, boundary_key_id, "STORAGE_CHECKPOINT_SIGNATURE_INVALID")
    if (set(boundary) != _FIELDS or boundary["schema"] != "storage-checkpoint-boundary-v1"
            or (boundary["instance_id"], boundary["profile"]) != (instance_id, profile)
            or any(not isinstance(boundary[name], str) or not _ID.fullmatch(boundary[name])
                   for name in ("checkpoint_id", "fence_id", "source_owner_generation", "restored_owner_generation"))
            or boundary["source_owner_generation"] == boundary["restored_owner_generation"]):
        raise ValueError("STORAGE_CHECKPOINT_BOUNDARY_SCOPE_INVALID")
    writers = boundary["writers"]
    if (not expected_writers or not isinstance(writers, list) or len(writers) != len(expected_writers)
            or any(not isinstance(name, str) or not _ID.fullmatch(name) for name in writers)
            or set(writers) != expected_writers):
        raise ValueError("STORAGE_CHECKPOINT_WRITER_SET_MISMATCH")
    opened = _time(boundary["opened_at"], "STORAGE_CHECKPOINT_TIME_INVALID")
    closed = _time(boundary["closed_at"], "STORAGE_CHECKPOINT_TIME_INVALID")
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None or not opened <= closed <= now:
        raise ValueError("STORAGE_CHECKPOINT_TIME_INVALID")
    captures = boundary["captures"]
    if (not isinstance(captures, list) or len(captures) != len(required_components)
            or any(not isinstance(row, dict) or set(row) != _CAPTURE_FIELDS
                   or not isinstance(row["component_id"], str) for row in captures)
            or {row["component_id"] for row in captures} != required_components):
        raise ValueError("STORAGE_CHECKPOINT_CAPTURES_INCOMPLETE")
    for row in captures:
        started = _time(row["started_at"], "STORAGE_CHECKPOINT_TIME_INVALID")
        finished = _time(row["finished_at"], "STORAGE_CHECKPOINT_TIME_INVALID")
        if not opened <= started <= finished <= closed:
            raise ValueError("STORAGE_CHECKPOINT_CAPTURE_OUTSIDE_FENCE")

    if owner_generation_evidence is not None:
        evidence = owner_generation_evidence
        if (evidence.authority_key_id == boundary_key_id
                or evidence.authority_public_key_sha256 == hashlib.sha256(
                    boundary_key.public_bytes_raw()
                ).hexdigest()):
            raise ValueError("STORAGE_CHECKPOINT_OWNER_AUTHORITY_NOT_INDEPENDENT")
        generation = verify_owner_generation_pair(
            source_receipt_bytes=evidence.source_receipt_bytes,
            restored_receipt_bytes=evidence.restored_receipt_bytes,
            restore_receipt_bytes=restore_bytes,
            expected_restore_receipt_sha256=boundary["restore_sha256"],
            authority_public_key_bytes=evidence.authority_public_key_bytes,
            authority_key_id=evidence.authority_key_id,
            authority_public_key_sha256=evidence.authority_public_key_sha256,
            expected_owner_lock_sha256=evidence.owner_lock_sha256,
            expected_fence_id=boundary["fence_id"],
            expected_checkpoint_id=boundary["checkpoint_id"],
            expected_instance_id=instance_id,
            expected_profile=profile,
            expected_deployment_sha256=evidence.deployment_sha256,
            expected_source_runtime_sha256=evidence.source_runtime_sha256,
            expected_restored_runtime_sha256=evidence.restored_runtime_sha256,
            sequence_floor=evidence.sequence_floor,
        )
        if any(boundary[field] != generation[field]
               for field in ("source_owner_generation", "restored_owner_generation")):
            raise ValueError("STORAGE_CHECKPOINT_OWNER_GENERATION_MISMATCH")

    recovery = verify_storage_recovery(
        backup_bytes=backup_bytes, backup_pin=boundary["backup_sha256"],
        restore_bytes=restore_bytes, restore_pin=boundary["restore_sha256"],
        instance_id=instance_id, profile=profile, required_components=required_components, archive=archive, now=now,
    )
    backup = json.loads(backup_bytes)
    if backup["checkpoint_id"] != boundary["checkpoint_id"]:
        raise ValueError("STORAGE_CHECKPOINT_RECEIPT_MISMATCH")
    backup_verified = _time(recovery["backup_restore"]["last_verified_backup_at"], "STORAGE_CHECKPOINT_TIME_INVALID")
    if backup_verified < max(_time(row["finished_at"], "STORAGE_CHECKPOINT_TIME_INVALID") for row in captures):
        raise ValueError("STORAGE_CHECKPOINT_RECEIPT_TIME_MISMATCH")
    return {**recovery, "checkpoint_id": boundary["checkpoint_id"], "fence_id": boundary["fence_id"],
            "source_owner_generation": boundary["source_owner_generation"],
            "restored_owner_generation": boundary["restored_owner_generation"],
            "boundary_sha256": hashlib.sha256(boundary_bytes).hexdigest()}
