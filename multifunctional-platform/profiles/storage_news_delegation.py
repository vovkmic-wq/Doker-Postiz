"""Verify delegated VM113 NEWS cycle pins without expanding runtime authority."""

import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import re

from storage_governance_runtime import _identity, _time
from storage_news_renewal import INSTANCE, next_checkpoint
from storage_snapshot_producer import _verify, canonical_json


_VERIFIER = "news-storage-verifier"
_FIXED_PINS = {"policy", "tables", "readiness", "plan", "boundary"}
_DIGEST = re.compile(r"[a-f0-9]{64}")
_OPERATIONS = ["new_collection", "new_preparation", "new_send"]
_FIELDS = {
    "schema", "instance_id", "profile", "project", "image_digest", "policy_key_id",
    "sequence", "previous_manifest_sha256", "renewal_sequence", "renewal_sha256",
    "mandate_sha256", "issued_at", "expires_at", "pins", "signature",
}


@dataclass(frozen=True)
class DelegationContext:
    """Arguments supplied by the trusted local issuer, never by a remote request.

    Fixed pins include a separately approved policy and plan and a boundary
    already checked by the native coordinated-recovery verifier. This module
    only delegates the choice of the next backup/restore pair.
    """

    project: str
    policy_key_id: str
    policy_expires_at: datetime | None
    fixed_pins: dict
    pinned_rules: dict
    previous_pins_sequence: int
    previous_manifest_sha256: str
    previous_renewal_sequence: int
    previous_renewal_sha256: str


def _digest(document):
    return sha256(canonical_json(document)).hexdigest()


def _utc(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _expect_pins(mandate, renewal, *, context, owner_key, verifier_key, archive, backup, restore, now):
    rules = context.pinned_rules
    if (
        not isinstance(rules, dict)
        or rules.get("instance_id") != INSTANCE
        or rules.get("profile") != "news"
        or rules.get("publication_authority") is not False
        or rules.get("allowed_operations") != _OPERATIONS
        or not isinstance(rules.get("observer_image_digest"), str)
        or not re.fullmatch(r"sha256:[a-f0-9]{64}", rules["observer_image_digest"])
        or not isinstance(context.fixed_pins, dict)
        or set(context.fixed_pins) != _FIXED_PINS
        or not all(isinstance(value, str) and _DIGEST.fullmatch(value)
                   for value in context.fixed_pins.values())
        or type(context.previous_pins_sequence) is not int
        or context.previous_pins_sequence < 1
        or type(context.previous_renewal_sequence) is not int
        or context.previous_renewal_sequence < 0
        or any(not isinstance(value, str) or not _DIGEST.fullmatch(value) for value in (
            context.previous_manifest_sha256, context.previous_renewal_sha256,
            rules.get("baseline_manifest_sha256"),
        ))
        or context.previous_renewal_sequence == 0
        and context.previous_manifest_sha256 != rules["baseline_manifest_sha256"]
        or context.policy_key_id == _VERIFIER
        or not isinstance(now, datetime) or now.utcoffset() is None
        or context.policy_expires_at is not None
        and (not isinstance(context.policy_expires_at, datetime)
             or context.policy_expires_at.utcoffset() is None)
    ):
        raise ValueError("STORAGE_DELEGATION_SCOPE_INVALID")
    _identity(context.project, "STORAGE_DELEGATION_SCOPE_INVALID")
    _identity(context.policy_key_id, "STORAGE_DELEGATION_SCOPE_INVALID")
    proof = next_checkpoint(
        mandate, renewal, owner_key=owner_key, verifier_key=verifier_key,
        pinned_rules=rules, previous_sequence=context.previous_renewal_sequence,
        previous_digest=context.previous_renewal_sha256, archive=archive,
        backup=backup, restore=restore, now=now,
    )
    recovery_times = proof["backup_restore"]
    backup_at = _time(recovery_times["last_verified_backup_at"], "STORAGE_DELEGATION_TIME_INVALID")
    restore_at = _time(recovery_times["last_restore_test_at"], "STORAGE_DELEGATION_TIME_INVALID")
    expires = min(
        backup_at + timedelta(seconds=rules["backup_max_age_seconds"]),
        restore_at + timedelta(seconds=rules["restore_max_age_seconds"]),
    )
    if context.policy_expires_at is not None:
        expires = min(expires, context.policy_expires_at)
    if now >= expires:
        raise ValueError("STORAGE_DELEGATION_RENEWAL_STALE")
    return {
        "schema": "storage-cycle-pins-v3",
        "instance_id": INSTANCE,
        "profile": "news",
        "project": context.project,
        "image_digest": rules["observer_image_digest"],
        "policy_key_id": context.policy_key_id,
        "sequence": context.previous_pins_sequence + 1,
        "previous_manifest_sha256": context.previous_manifest_sha256,
        "renewal_sequence": proof["sequence"],
        "renewal_sha256": proof["digest"],
        "mandate_sha256": _digest(mandate),
        "pins": {**context.fixed_pins, "backup": renewal["backup_sha256"], "restore": renewal["restore_sha256"]},
    }, max(backup_at, restore_at), expires, proof["backup_due"]


def _lifetime(mandate: dict) -> timedelta:
    """Only verified owner mandates can extend the legacy interval."""
    return timedelta(seconds=mandate.get("delegation_ttl_seconds", mandate["interval_seconds"]))


def verify_delegated_cycle_pins(
    document: dict, *, mandate: dict, renewal: dict, context: DelegationContext,
    owner_key, verifier_key, archive: Path, backup: bytes, restore: bytes, now: datetime,
) -> dict:
    """Return the existing D11 pins reader shape after independent verification."""
    _verify(document, verifier_key, _VERIFIER, "STORAGE_DELEGATION_PINS_SIGNATURE_INVALID")
    if set(document) != _FIELDS:
        raise ValueError("STORAGE_DELEGATION_PINS_INVALID")
    expected, evidence_at, deadline, _ = _expect_pins(
        mandate, renewal, context=context, owner_key=owner_key, verifier_key=verifier_key,
        archive=archive, backup=backup, restore=restore, now=now,
    )
    actual = {name: document[name] for name in expected}
    if canonical_json(actual) != canonical_json(expected):
        raise ValueError("STORAGE_DELEGATION_PINS_MISMATCH")
    issued = _time(document["issued_at"], "STORAGE_DELEGATION_TIME_INVALID")
    expires = _time(document["expires_at"], "STORAGE_DELEGATION_TIME_INVALID")
    if not evidence_at <= issued <= now < expires <= min(
            deadline, issued + _lifetime(mandate)):
        raise ValueError("STORAGE_DELEGATION_TIME_INVALID")
    return {key: document[key] for key in ("sequence", "pins", "policy_key_id")} | {
        "manifest_sha256": _digest(document),
    }


def build_delegated_cycle_pins(
    *, mandate: dict, renewal: dict, context: DelegationContext, owner_key,
    verifier_key, signer, archive: Path, backup: bytes, restore: bytes, now: datetime,
) -> dict:
    """Issue only one exact successor with the mandate's independent verifier."""
    expected, _, deadline, backup_due = _expect_pins(
        mandate, renewal, context=context, owner_key=owner_key, verifier_key=verifier_key,
        archive=archive, backup=backup, restore=restore, now=now,
    )
    if backup_due:
        raise ValueError("STORAGE_DELEGATION_RENEWAL_STALE")
    if signer.public_key().public_bytes_raw() != verifier_key.public_bytes_raw():
        raise ValueError("STORAGE_DELEGATION_SIGNER_MISMATCH")
    expires = min(deadline, now + _lifetime(mandate))
    expected.update(issued_at=_utc(now), expires_at=_utc(expires))
    return {**expected, "signature": {
        "algorithm": "Ed25519", "key_id": _VERIFIER,
        "value": base64.b64encode(signer.sign(canonical_json(expected))).decode("ascii"),
    }}
