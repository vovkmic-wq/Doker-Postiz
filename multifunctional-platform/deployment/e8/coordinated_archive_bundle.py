"""Transfer a bounded synthetic D10 checkpoint without carrying its trust keys."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import tempfile

from cryptography.hazmat.primitives import serialization

from source_bundle import _json_without_duplicate_keys, _read_regular_bounded, _rename_noreplace
from storage_coordinated_recovery import verify_coordinated_recovery


_LIMIT = 32 * 1024 * 1024  # Bound of the existing private DPAPI fixture transport.
_RECEIPT_PINS = {
    "backup.json": "backup_receipt_sha256",
    "restore.json": "restore_receipt_sha256",
    "boundary.json": "boundary_sha256",
}
_RECEIPTS = _RECEIPT_PINS.keys()
_LEAF = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}")
_SHA = re.compile(r"[a-f0-9]{64}")
_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])", re.IGNORECASE)


def _portable_leaf(name: str) -> bool:
    return bool(_LEAF.fullmatch(name) and not name.endswith(".") and not _DEVICE.fullmatch(name.split(".", 1)[0]))


def _read(path: Path, limit: int = _LIMIT) -> bytes:
    return _read_regular_bounded(path, limit, too_large_code="STORAGE_ARCHIVE_BUNDLE_TOO_LARGE")


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _artifacts(backup: bytes) -> dict[str, dict]:
    receipt = _json_without_duplicate_keys(backup)
    if not isinstance(receipt, dict) or not isinstance(receipt.get("components"), list):
        raise ValueError("STORAGE_ARCHIVE_BACKUP_RECEIPT_INVALID")
    if not 1 <= len(receipt["components"]) <= 64:
        raise ValueError("STORAGE_ARCHIVE_BUNDLE_MEMBER_INVALID")
    artifacts = {}
    seen = set(_RECEIPTS)
    for row in receipt["components"]:
        if not isinstance(row, dict):
            raise ValueError("STORAGE_ARCHIVE_BACKUP_RECEIPT_INVALID")
        name, size, digest = row.get("artifact"), row.get("byte_length"), row.get("sha256")
        if (not isinstance(name, str) or not _portable_leaf(name) or name.lower() in seen
                or type(size) is not int or not 1 <= size <= _LIMIT
                or not isinstance(digest, str) or not _SHA.fullmatch(digest)):
            raise ValueError("STORAGE_ARCHIVE_BACKUP_RECEIPT_INVALID")
        artifacts[name] = row
        seen.add(name.lower())
    if sum(row["byte_length"] for row in artifacts.values()) > _LIMIT:
        raise ValueError("STORAGE_ARCHIVE_BUNDLE_TOO_LARGE")
    return artifacts


def pack_checkpoint(source: Path, destination: Path, verify) -> dict:
    """Write exact bytes of an independently verified checkpoint without replacement."""
    proof = verify(source)
    receipts = {name: _read(source / name, 1024 * 1024) for name in _RECEIPTS}
    for name, pin in _RECEIPT_PINS.items():
        if _digest(receipts[name]) != proof[pin]:
            raise ValueError("STORAGE_ARCHIVE_RECEIPT_CHANGED")
    payloads = dict(receipts)
    for name, row in _artifacts(receipts["backup.json"]).items():
        payload = _read(source / name, row["byte_length"])
        if len(payload) != row["byte_length"] or _digest(payload) != row["sha256"]:
            raise ValueError("STORAGE_ARCHIVE_ARTIFACT_CHANGED")
        payloads[name] = payload
    if sum(map(len, payloads.values())) > _LIMIT:
        raise ValueError("STORAGE_ARCHIVE_BUNDLE_TOO_LARGE")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".d10-", delete=False) as stream:
            temporary = Path(stream.name)
            with tarfile.open(fileobj=stream, mode="w") as tar:
                for name, data in sorted(payloads.items()):
                    member = tarfile.TarInfo(name)
                    member.mode = 0o600
                    member.size = len(data)
                    tar.addfile(member, io.BytesIO(data))
            stream.flush()
            os.fsync(stream.fileno())
        payload = _read(temporary)
        _rename_noreplace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {"archive_sha256": _digest(payload), "archive_bytes": len(payload), "member_count": len(payloads)}


def restore_checkpoint(bundle: Path, expected_sha256: str, destination: Path, verify) -> dict:
    """Authenticate and safely extract into a private, fresh checkpoint directory."""
    raw = _read(bundle)
    if _digest(raw) != expected_sha256:
        raise ValueError("STORAGE_ARCHIVE_BUNDLE_PIN_MISMATCH")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
        files = {}
        seen = set()
        remaining = _LIMIT
        for member in tar:
            if (member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or member.sparse is not None
                    or not _portable_leaf(member.name) or member.name.lower() in seen or len(files) >= 67
                    or not 1 <= member.size <= remaining):
                raise ValueError("STORAGE_ARCHIVE_BUNDLE_MEMBER_INVALID")
            remaining -= member.size
            seen.add(member.name.lower())
            stream = tar.extractfile(member)
            if stream is None:
                raise ValueError("STORAGE_ARCHIVE_BUNDLE_MEMBER_INVALID")
            with stream:
                files[member.name] = stream.read(member.size + 1)
            if len(files[member.name]) != member.size:
                raise ValueError("STORAGE_ARCHIVE_BUNDLE_MEMBER_INVALID")
    if not _RECEIPTS <= files.keys() or files.keys() != _RECEIPTS | _artifacts(files["backup.json"]).keys():
        raise ValueError("STORAGE_ARCHIVE_BUNDLE_MEMBER_INVALID")

    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".d10-received-") as work:
        staging = Path(work) / "checkpoint"
        staging.mkdir(mode=0o700)
        for name, data in files.items():
            descriptor = os.open(staging / name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(data)
        proof = verify(staging)
        _rename_noreplace(staging, destination)
    return {**proof, "archive_sha256": expected_sha256, "member_count": len(files)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("pack", "restore"))
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--archive-sha256")
    parser.add_argument("--boundary-sha256", required=True)
    parser.add_argument("--witness-key", required=True, type=Path)
    parser.add_argument("--witness-key-id", required=True)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--component", action="append", required=True)
    parser.add_argument("--writer", action="append", required=True)
    args = parser.parse_args(argv)
    try:
        public = serialization.load_pem_public_key(_read(args.witness_key, 4096))

        def verify(root):
            root = root.resolve(strict=True)
            if args.witness_key.resolve(strict=True).is_relative_to(root):
                raise ValueError("STORAGE_ARCHIVE_TRUST_KEY_SCOPE_INVALID")
            boundary = _read(root / "boundary.json", 1024 * 1024)
            if _digest(boundary) != args.boundary_sha256:
                raise ValueError("STORAGE_ARCHIVE_BOUNDARY_PIN_MISMATCH")
            return verify_coordinated_recovery(
                boundary_bytes=boundary, boundary_key=public, boundary_key_id=args.witness_key_id,
                expected_writers=set(args.writer), required_components=set(args.component),
                backup_bytes=_read(root / "backup.json", 1024 * 1024),
                restore_bytes=_read(root / "restore.json", 1024 * 1024),
                instance_id=args.instance, profile=args.profile, archive=root,
            )

        if args.mode == "pack":
            result = pack_checkpoint(args.source, args.destination, verify)
        elif args.archive_sha256 and _SHA.fullmatch(args.archive_sha256):
            result = restore_checkpoint(args.source, args.archive_sha256, args.destination, verify)
        else:
            raise ValueError("STORAGE_ARCHIVE_BUNDLE_PIN_REQUIRED")
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError) as exc:
        message = str(exc)
        print(message if re.fullmatch(r"(?:STORAGE|BUNDLE)_[A-Z0-9_]+", message)
              else "STORAGE_ARCHIVE_BUNDLE_FAILED", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
