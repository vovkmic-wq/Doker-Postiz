"""Issue or extend a synthetic rotation catalog from a verified D10 archive."""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import tarfile
import tempfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from checkpoint_destination_budget import FIXTURE_ARCHIVE_CAP, load_destination_budget
from coordinated_archive_bundle import restore_checkpoint
from storage_backup_rotation import _CATALOG_LIMIT, build_rotation_report, verify_catalog_predecessor
from storage_coordinated_recovery import verify_coordinated_recovery
from storage_governance_runtime import _identity, _sha, _time
from storage_snapshot_producer import _unique_pairs, _verify, canonical_json
from storage_snapshot_publish import _read_bytes


_RECEIPTS = {
    "backup.json": "backup_receipt_sha256",
    "restore.json": "restore_receipt_sha256",
    "boundary.json": "boundary_sha256",
}
_INVALID = "STORAGE_BACKUP_CATALOG_ISSUE_INVALID"
_ENCRYPTED_FIELDS = {
    "schema", "instance_id", "profile", "store_id", "archive_sha256", "plaintext_sha256", "recipient",
    "witness_id", "witness_sha256", "writers", "components", "checkpoint_id", "created_at",
    "restore_verified_at", "verified_at", "receipt_pins", "receipt_sizes", "signature",
}


def verify_rotation_archive(
    *, archive: Path, archive_pin: str, scratch: Path, boundary_pin: str, witness: Ed25519PublicKey,
    witness_id: str, writer_ids: set[str], component_ids: set[str], instance_id: str, profile: str,
    max_archive_bytes: int, scratch_budget: dict | None, clock,
) -> dict:
    def verify(path):
        source = {name: _read_bytes(path / name, 1024 * 1024) for name in _RECEIPTS}
        if hashlib.sha256(source["boundary.json"]).hexdigest() != boundary_pin:
            raise ValueError("STORAGE_ARCHIVE_BOUNDARY_PIN_MISMATCH")
        proof = verify_coordinated_recovery(
            boundary_bytes=source["boundary.json"], boundary_key=witness, boundary_key_id=witness_id,
            expected_writers=writer_ids, required_components=component_ids,
            backup_bytes=source["backup.json"], restore_bytes=source["restore.json"], archive=path.resolve(strict=True),
            instance_id=instance_id, profile=profile, now=clock(),
        )
        capture_times = [item["finished_at"] for item in json.loads(source["boundary.json"])["captures"]]
        return {**proof, "created_at": max(capture_times, key=lambda value: _time(value, _INVALID)),
                "sizes": {name: len(payload) for name, payload in source.items()}}

    with tempfile.TemporaryDirectory(dir=scratch, prefix=".d10-rotation-") as work:
        return restore_checkpoint(
            archive, archive_pin, Path(work) / "verified", verify,
            max_archive_bytes=max_archive_bytes, destination_budget=scratch_budget,
        )


def _read_encrypted_evidence(objects: Path, pin: str, *, key, key_id: str, expected: dict, now: datetime) -> tuple:
    reason = "STORAGE_BACKUP_ENCRYPTED_EVIDENCE_INVALID"
    raw = _read_bytes(objects / _sha(pin, reason), 8192)
    if hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError("STORAGE_BACKUP_ENCRYPTED_EVIDENCE_PIN_MISMATCH")
    evidence = json.loads(raw, object_pairs_hook=_unique_pairs)
    _verify(evidence, key, key_id, "STORAGE_BACKUP_ENCRYPTED_EVIDENCE_SIGNATURE_INVALID")
    if (set(evidence) != _ENCRYPTED_FIELDS or evidence["schema"] != "storage-backup-encrypted-evidence-v1"
            or any(evidence[name] != value for name, value in expected.items() if name != "boundary_pin")
            or not isinstance(evidence["receipt_pins"], dict)
            or set(evidence["receipt_pins"]) != set(_RECEIPTS.values())
            or evidence["receipt_pins"]["boundary_sha256"] != expected["boundary_pin"]
            or not isinstance(evidence["receipt_sizes"], dict) or set(evidence["receipt_sizes"]) != set(_RECEIPTS)
            or not re.fullmatch(r"[A-F0-9]{40}", evidence["recipient"])):
        raise ValueError(reason)
    _sha(evidence["plaintext_sha256"], reason)
    dated = [_time(evidence[field], reason) for field in ("created_at", "restore_verified_at", "verified_at")]
    if not dated[0] <= dated[1] <= dated[2] <= now:
        raise ValueError(reason)
    return {
        **evidence["receipt_pins"], "sizes": evidence["receipt_sizes"], "checkpoint_id": evidence["checkpoint_id"],
        "backup_restore": {"last_restore_test_at": evidence["restore_verified_at"]}, "created_at": evidence["created_at"],
    }, len(raw)


def issue_catalog(
    *, objects: Path, scratch: Path, archive_pin: str, boundary_pin: str,
    witness: Ed25519PublicKey, witness_id: str, writer_ids: set[str], component_ids: set[str],
    signer: Ed25519PrivateKey, signer_id: str, instance_id: str, profile: str, store_id: str,
    retention_seconds: int, expires_at: str, max_archive_bytes: int = FIXTURE_ARCHIVE_CAP,
    scratch_budget: dict | None = None, previous_bytes: bytes | None = None, previous_pin: str | None = None,
    encrypted_pin: str | None = None, verifier_key: Ed25519PublicKey | None = None,
    verifier_id: str | None = None, recipient: str | None = None,
    clock=lambda: datetime.now(timezone.utc),
) -> bytes:
    """Authenticate the new checkpoint and preserve all rows of any signed predecessor."""
    for path in (objects, scratch):
        if not path.is_absolute() or path.resolve(strict=True) != path:
            raise ValueError("STORAGE_BACKUP_CATALOG_ISSUE_PATH_INVALID")
    if objects.is_relative_to(scratch) or scratch.is_relative_to(objects):
        raise ValueError("STORAGE_BACKUP_CATALOG_ISSUE_PATH_INVALID")
    if (not isinstance(witness, Ed25519PublicKey) or not isinstance(signer, Ed25519PrivateKey)
            or witness.public_bytes_raw() == signer.public_key().public_bytes_raw()):
        raise ValueError("STORAGE_BACKUP_CATALOG_ISSUE_KEYS_INVALID")
    _identity(signer_id, _INVALID)
    _identity(witness_id, _INVALID)
    _sha(archive_pin, _INVALID)
    _sha(boundary_pin, _INVALID)
    if (previous_bytes is None) != (previous_pin is None):
        raise ValueError("STORAGE_BACKUP_PREDECESSOR_PIN_REQUIRED")
    if previous_bytes is not None and (len(previous_bytes) > _CATALOG_LIMIT
                                       or hashlib.sha256(previous_bytes).hexdigest() != previous_pin):
        raise ValueError("STORAGE_BACKUP_CATALOG_PIN_MISMATCH")
    if max_archive_bytes > FIXTURE_ARCHIVE_CAP and scratch_budget is None:
        raise ValueError("STORAGE_ARCHIVE_DESTINATION_BUDGET_REQUIRED")
    if any((encrypted_pin, verifier_key, verifier_id, recipient)) and not all(
        (encrypted_pin, verifier_key, verifier_id, recipient),
    ):
        raise ValueError("STORAGE_BACKUP_ENCRYPTED_EVIDENCE_REQUIRED")
    scope = {"instance_id": instance_id, "profile": profile, "store_id": store_id}
    archive = objects / archive_pin
    extras = []
    if encrypted_pin is not None:
        if (not isinstance(verifier_key, Ed25519PublicKey) or verifier_key.public_bytes_raw() in
                {witness.public_bytes_raw(), signer.public_key().public_bytes_raw()}):
            raise ValueError("STORAGE_BACKUP_CATALOG_ISSUE_KEYS_INVALID")
        proof, size = _read_encrypted_evidence(
            objects, encrypted_pin, key=verifier_key, key_id=verifier_id, now=clock(),
            expected={**scope, "archive_sha256": archive_pin, "recipient": recipient, "boundary_pin": boundary_pin,
                      "witness_id": witness_id, "witness_sha256": hashlib.sha256(witness.public_bytes_raw()).hexdigest(),
                      "writers": sorted(writer_ids), "components": sorted(component_ids)},
        )
        extras.append({"sha256": encrypted_pin, "byte_length": size, "created_at": proof["created_at"],
                       "hold": False, "depends_on": [], "checkpoint_id": None, "restore": None})
    else:
        proof = verify_rotation_archive(
            archive=archive, archive_pin=archive_pin, scratch=scratch, boundary_pin=boundary_pin, witness=witness,
            witness_id=witness_id, writer_ids=writer_ids, component_ids=component_ids, instance_id=instance_id,
            profile=profile, max_archive_bytes=max_archive_bytes, scratch_budget=scratch_budget, clock=clock,
        )
    pins = {field: proof[field] for field in _RECEIPTS.values()}
    restore_at = proof["backup_restore"]["last_restore_test_at"]
    catalog_rows = [
        {"sha256": proof[field], "byte_length": proof["sizes"][name], "created_at": proof["created_at"],
         "hold": False, "depends_on": [], "checkpoint_id": None, "restore": None}
        for name, field in _RECEIPTS.items()
    ] + extras
    catalog_rows.append({
        "sha256": archive_pin, "byte_length": archive.stat().st_size, "created_at": proof["created_at"],
        "hold": False, "depends_on": sorted([*pins.values(), *(row["sha256"] for row in extras)]),
        "checkpoint_id": proof["checkpoint_id"],
        "restore": {**pins, "verified_at": restore_at},
    })
    now = clock()
    if now.utcoffset() is None:
        raise ValueError(_INVALID)
    revision = 1
    if previous_bytes is not None:
        previous = json.loads(previous_bytes)
        if not isinstance(previous, dict) or not isinstance(previous.get("objects"), list):
            raise ValueError(_INVALID)
        if any(not isinstance(row, dict) or not isinstance(row.get("sha256"), str) for row in previous["objects"]):
            raise ValueError(_INVALID)
        retained = {row["sha256"]: row for row in previous["objects"]}
        if archive_pin in retained:
            raise ValueError("STORAGE_BACKUP_CATALOG_ALREADY_INCLUDES_ARCHIVE")
        for row in catalog_rows:
            existing = retained.get(row["sha256"])
            if existing is not None and (existing.get("checkpoint_id") is not None
                                         or existing.get("byte_length") != row["byte_length"]):
                raise ValueError("STORAGE_BACKUP_CATALOG_RECEIPT_CONFLICT")
        additions = [row for row in catalog_rows if row["sha256"] not in retained]
        previous = verify_catalog_predecessor(
            previous_bytes, catalog_pin=previous_pin, now=now,
            staged_objects={row["sha256"]: row["byte_length"] for row in additions},
            key=signer.public_key(), key_id=signer_id, **scope, objects_path=objects,
        )
        if previous["retention_seconds"] != retention_seconds:
            raise ValueError("STORAGE_BACKUP_CATALOG_RETENTION_MISMATCH")
        catalog_rows = previous["objects"] + additions
        revision = previous["revision"] + 1
    payload = {
        "schema": "storage-backup-catalog-v1", **scope, "revision": revision, "synthetic_only": True,
        "retention_seconds": retention_seconds, "expires_at": expires_at, "objects": catalog_rows,
        "issued_at": now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    signed = canonical_json({**payload, "signature": {
        "algorithm": "Ed25519", "key_id": signer_id,
        "value": base64.b64encode(signer.sign(canonical_json(payload))).decode("ascii"),
    }})
    build_rotation_report(
        signed, catalog_pin=hashlib.sha256(signed).hexdigest(), key=signer.public_key(),
        key_id=signer_id, **scope, objects_path=objects, now=clock(),
    )
    return signed


issue_initial_catalog = issue_catalog


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("objects", "scratch", "witness-key", "signer-key"):
        parser.add_argument("--" + name, required=True, type=Path)
    for name in ("archive-sha256", "boundary-sha256", "witness-id", "signer-id", "instance", "profile",
                 "store", "expires-at"):
        parser.add_argument("--" + name, required=True)
    for name in ("writer", "component"):
        parser.add_argument("--" + name, required=True, action="append")
    parser.add_argument("--retention-seconds", required=True, type=int)
    parser.add_argument("--max-archive-bytes", type=int, default=FIXTURE_ARCHIVE_CAP)
    parser.add_argument("--scratch-budget", type=Path)
    parser.add_argument("--scratch-budget-sha256")
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--previous-sha256")
    parser.add_argument("--encrypted-proof-sha256")
    parser.add_argument("--verifier-key", type=Path)
    parser.add_argument("--verifier-id")
    parser.add_argument("--recipient")
    args = parser.parse_args(argv)
    try:
        if not sys.platform.startswith("linux"):
            raise ValueError("STORAGE_BACKUP_ROTATION_LINUX_REQUIRED")
        if bool(args.scratch_budget) != bool(args.scratch_budget_sha256):
            raise ValueError("STORAGE_ARCHIVE_DESTINATION_BUDGET_REQUIRED")
        for key in (args.witness_key, args.signer_key, args.verifier_key):
            if key is None:
                continue
            resolved = key.resolve(strict=True)
            if resolved.is_relative_to(args.objects) or resolved.is_relative_to(args.scratch):
                raise ValueError("STORAGE_BACKUP_CATALOG_ISSUE_KEYS_INVALID")
        budget = (load_destination_budget(args.scratch_budget, args.scratch_budget_sha256)
                  if args.scratch_budget else None)
        document = issue_catalog(
            objects=args.objects, scratch=args.scratch, archive_pin=args.archive_sha256,
            boundary_pin=args.boundary_sha256,
            witness=serialization.load_pem_public_key(_read_bytes(args.witness_key, 4096)),
            signer=serialization.load_pem_private_key(_read_bytes(args.signer_key, 4096, private=True), None),
            witness_id=args.witness_id, signer_id=args.signer_id, writer_ids=set(args.writer),
            component_ids=set(args.component), instance_id=args.instance, profile=args.profile, store_id=args.store,
            retention_seconds=args.retention_seconds, expires_at=args.expires_at,
            max_archive_bytes=args.max_archive_bytes, scratch_budget=budget,
            previous_bytes=_read_bytes(args.previous, _CATALOG_LIMIT) if args.previous else None,
            previous_pin=args.previous_sha256,
            encrypted_pin=args.encrypted_proof_sha256,
            verifier_key=serialization.load_pem_public_key(_read_bytes(args.verifier_key, 4096))
            if args.verifier_key else None,
            verifier_id=args.verifier_id, recipient=args.recipient,
        )
    except (OSError, ValueError, TypeError, RecursionError, tarfile.TarError) as exc:
        reason = str(exc)
        print(reason if re.fullmatch(r"STORAGE_[A-Z0-9_]+", reason) else "STORAGE_BACKUP_CATALOG_ISSUE_FAILED",
              file=sys.stderr)
        return 2
    sys.stdout.buffer.write(document)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
