"""Attest a private OpenPGP read-back of a D10 checkpoint for catalog issuance."""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from checkpoint_destination_budget import FIXTURE_ARCHIVE_CAP, load_destination_budget
from issue_backup_rotation_catalog import _RECEIPTS, verify_rotation_archive
from portable_checkpoint_seal import _private_directory, transfer_archive
from storage_governance_runtime import _identity, _sha
from storage_snapshot_producer import canonical_json
from storage_snapshot_publish import _read_bytes


_INVALID = "STORAGE_BACKUP_ENCRYPTED_EVIDENCE_INVALID"


def attest_encrypted_backup(
    *, ciphertext: Path, archive_pin: str, plaintext_pin: str, recipient: str,
    keyring: Path, scratch: Path, boundary_pin: str, witness: Ed25519PublicKey, witness_id: str,
    writer_ids: set[str], component_ids: set[str], instance_id: str, profile: str, store_id: str,
    signer: Ed25519PrivateKey, signer_id: str, max_archive_bytes: int = FIXTURE_ARCHIVE_CAP,
    scratch_budget: dict | None = None, clock=lambda: datetime.now(timezone.utc),
) -> bytes:
    if not sys.platform.startswith("linux"):
        raise ValueError("STORAGE_BACKUP_ROTATION_LINUX_REQUIRED")
    for path in (ciphertext.parent, keyring, scratch):
        if not path.is_absolute() or path.resolve(strict=True) != path:
            raise ValueError(_INVALID)
    if any(left.is_relative_to(right) for left, right in (
        (scratch, ciphertext.parent), (ciphertext.parent, scratch), (keyring, scratch), (scratch, keyring),
        (keyring, ciphertext.parent), (ciphertext.parent, keyring),
    )):
        raise ValueError(_INVALID)
    _private_directory(scratch)
    for value in (archive_pin, plaintext_pin, boundary_pin):
        _sha(value, _INVALID)
    for value in (witness_id, signer_id, instance_id, store_id):
        _identity(value, _INVALID)
    if (not isinstance(witness, Ed25519PublicKey) or not isinstance(signer, Ed25519PrivateKey)
            or witness.public_bytes_raw() == signer.public_key().public_bytes_raw()):
        raise ValueError("STORAGE_BACKUP_CATALOG_ISSUE_KEYS_INVALID")
    with tempfile.TemporaryDirectory(dir=scratch, prefix=".d10-open-") as work:
        opened = Path(work) / "checkpoint.tar"
        transfer_archive(
            mode="open", source=ciphertext, destination=opened, keyring=keyring, recipient=recipient,
            input_pin=archive_pin, plaintext_pin=plaintext_pin, max_output_bytes=max_archive_bytes,
            destination_budget=scratch_budget,
        )
        proof = verify_rotation_archive(
            archive=opened, archive_pin=plaintext_pin, scratch=Path(work), boundary_pin=boundary_pin, witness=witness,
            witness_id=witness_id, writer_ids=writer_ids, component_ids=component_ids, instance_id=instance_id,
            profile=profile, max_archive_bytes=max_archive_bytes, scratch_budget=scratch_budget, clock=clock,
        )
    now = clock()
    if now.utcoffset() is None:
        raise ValueError(_INVALID)
    payload = {
        "schema": "storage-backup-encrypted-evidence-v1", "instance_id": instance_id, "profile": profile,
        "store_id": store_id, "archive_sha256": archive_pin, "plaintext_sha256": plaintext_pin, "recipient": recipient,
        "witness_id": witness_id, "witness_sha256": hashlib.sha256(witness.public_bytes_raw()).hexdigest(),
        "writers": sorted(writer_ids), "components": sorted(component_ids), "checkpoint_id": proof["checkpoint_id"],
        "created_at": proof["created_at"], "restore_verified_at": proof["backup_restore"]["last_restore_test_at"],
        "verified_at": now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "receipt_pins": {field: proof[field] for field in _RECEIPTS.values()}, "receipt_sizes": proof["sizes"],
    }
    return canonical_json({**payload, "signature": {
        "algorithm": "Ed25519", "key_id": signer_id,
        "value": base64.b64encode(signer.sign(canonical_json(payload))).decode("ascii"),
    }})


def main(argv: list[str] | None = None, *, ciphertext_root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("ciphertext", "scratch", "keyring", "witness-key", "signer-key"):
        parser.add_argument("--" + name, required=True, type=Path)
    for name in ("archive-sha256", "plaintext-sha256", "boundary-sha256", "witness-id", "signer-id", "instance",
                 "profile", "store", "recipient"):
        parser.add_argument("--" + name, required=True)
    for name in ("writer", "component"):
        parser.add_argument("--" + name, required=True, action="append")
    parser.add_argument("--max-archive-bytes", type=int, default=FIXTURE_ARCHIVE_CAP)
    parser.add_argument("--scratch-budget", type=Path)
    parser.add_argument("--scratch-budget-sha256")
    args = parser.parse_args(argv)
    try:
        if not sys.platform.startswith("linux"):
            raise ValueError("STORAGE_BACKUP_ROTATION_LINUX_REQUIRED")
        if ciphertext_root is not None and (
            args.ciphertext.parent != ciphertext_root or args.ciphertext.name != args.archive_sha256
        ):
            raise ValueError("STORAGE_BACKUP_OPENPGP_CIPHERTEXT_SCOPE_INVALID")
        if bool(args.scratch_budget) != bool(args.scratch_budget_sha256):
            raise ValueError("STORAGE_ARCHIVE_DESTINATION_BUDGET_REQUIRED")
        budget = (load_destination_budget(args.scratch_budget, args.scratch_budget_sha256)
                  if args.scratch_budget else None)
        document = attest_encrypted_backup(
            ciphertext=args.ciphertext, scratch=args.scratch, keyring=args.keyring, archive_pin=args.archive_sha256,
            plaintext_pin=args.plaintext_sha256, boundary_pin=args.boundary_sha256, recipient=args.recipient,
            witness=serialization.load_pem_public_key(_read_bytes(args.witness_key, 4096)),
            signer=serialization.load_pem_private_key(_read_bytes(args.signer_key, 4096, private=True), None),
            witness_id=args.witness_id, signer_id=args.signer_id, writer_ids=set(args.writer),
            component_ids=set(args.component), instance_id=args.instance, profile=args.profile, store_id=args.store,
            max_archive_bytes=args.max_archive_bytes, scratch_budget=budget,
        )
    except (OSError, ValueError, TypeError, RecursionError, tarfile.TarError, subprocess.SubprocessError) as exc:
        reason = str(exc)
        print(reason if re.fullmatch(r"STORAGE_[A-Z0-9_]+", reason) else "STORAGE_BACKUP_ENCRYPTED_EVIDENCE_FAILED",
              file=sys.stderr)
        return 2
    sys.stdout.buffer.write(document)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
