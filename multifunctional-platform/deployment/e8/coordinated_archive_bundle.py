"""Stream a D10 checkpoint without carrying its trust keys."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tarfile
import tempfile

from cryptography.hazmat.primitives import serialization

from checkpoint_destination_budget import FIXTURE_ARCHIVE_CAP, checkpoint_destination, load_destination_budget
from source_bundle import _json_without_duplicate_keys, _read_regular_bounded, _rename_noreplace
from storage_coordinated_recovery import verify_coordinated_recovery
from storage_snapshot_publish import _sync_directory


_FIXTURE_LIMIT = FIXTURE_ARCHIVE_CAP  # Existing private DPAPI fixture transport.
_RECEIPT_LIMIT = 1024 * 1024
_BLOCK = 1024 * 1024
_RECEIPT_PINS = {
    "backup.json": "backup_receipt_sha256",
    "restore.json": "restore_receipt_sha256",
    "boundary.json": "boundary_sha256",
}
_RECEIPTS = _RECEIPT_PINS.keys()
_LEAF = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}")
_SHA = re.compile(r"[a-f0-9]{64}")
_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])", re.IGNORECASE)
_PAX_RECORDS = re.compile(rb"(?:[1-9][0-9]* (?:path=[A-Za-z0-9_.-]+|size=[0-9]+)\n){1,2}")


def _portable_leaf(name: str) -> bool:
    return bool(_LEAF.fullmatch(name) and not name.endswith(".") and not _DEVICE.fullmatch(name.split(".", 1)[0]))


def _read(path: Path, limit: int) -> bytes:
    return _read_regular_bounded(path, limit, too_large_code="STORAGE_ARCHIVE_BUNDLE_TOO_LARGE")


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _artifacts(backup: bytes, limit: int) -> dict[str, dict]:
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
                or type(size) is not int or size < 1
                or not isinstance(digest, str) or not _SHA.fullmatch(digest)):
            raise ValueError("STORAGE_ARCHIVE_BACKUP_RECEIPT_INVALID")
        artifacts[name] = row
        seen.add(name.lower())
    if sum(row["byte_length"] for row in artifacts.values()) > limit:
        raise ValueError("STORAGE_ARCHIVE_BUNDLE_TOO_LARGE")
    return artifacts


def _open_regular(path: Path):
    observed = path.lstat()
    if not stat.S_ISREG(observed.st_mode):
        raise ValueError("STORAGE_ARCHIVE_INPUT_INVALID")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    stream = os.fdopen(os.open(path, flags), "rb")
    opened = os.fstat(stream.fileno())
    if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(observed, opened):
        stream.close()
        raise ValueError("STORAGE_ARCHIVE_INPUT_INVALID")
    return stream


class _BundleWriter:
    def __init__(self, stream, limit):
        self.stream, self.limit = stream, limit
        self.size = 0
        self.digest = hashlib.sha256()

    def write(self, data):
        self.size += len(data)
        if self.size > self.limit:
            raise ValueError("STORAGE_ARCHIVE_BUNDLE_TOO_LARGE")
        self.digest.update(data)
        return self.stream.write(data)


class _ArtifactReader:
    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()

    def read(self, length):
        data = self.stream.read(length)
        self.digest.update(data)
        return data


class _CheckpointTarInfo(tarfile.TarInfo):
    def _proc_member(self, tar):
        # Bound extension reads before tarfile interprets the header or a sparse map.
        if self.type in (tarfile.REGTYPE, tarfile.AREGTYPE):
            return super()._proc_member(tar)
        if self.type != tarfile.XHDTYPE or not 1 <= self.size <= 4096 or getattr(tar, "_d10_pax_active", False):
            raise ValueError("STORAGE_ARCHIVE_BUNDLE_MEMBER_INVALID")
        position = tar.fileobj.tell()
        header = tar.fileobj.read(self.size)
        tar.fileobj.seek(position)
        if not _PAX_RECORDS.fullmatch(header):
            raise ValueError("STORAGE_ARCHIVE_BUNDLE_MEMBER_INVALID")
        tar._d10_pax_active = True
        try:
            return super()._proc_member(tar)
        finally:
            tar._d10_pax_active = False


def _sync_if_supported(directory: Path) -> None:
    if os.name == "posix":
        _sync_directory(directory)


def _check_limit(max_archive_bytes: int) -> None:
    if type(max_archive_bytes) is not int or max_archive_bytes < tarfile.RECORDSIZE:
        raise ValueError("STORAGE_ARCHIVE_BUNDLE_LIMIT_INVALID")


def pack_checkpoint(source: Path, destination: Path, verify, *, max_archive_bytes: int = _FIXTURE_LIMIT,
                    destination_budget: dict | None = None) -> dict:
    """Write exact bytes of an independently verified checkpoint without replacement."""
    _check_limit(max_archive_bytes)
    receipts = {name: _read(source / name, _RECEIPT_LIMIT) for name in _RECEIPTS}
    artifacts = _artifacts(receipts["backup.json"], max_archive_bytes)
    proof = verify(source)
    for name, pin in _RECEIPT_PINS.items():
        if _digest(receipts[name]) != proof[pin]:
            raise ValueError("STORAGE_ARCHIVE_RECEIPT_CHANGED")
    members = []
    expected_size = 2 * tarfile.BLOCKSIZE
    for name in sorted(_RECEIPTS | artifacts.keys()):
        member = tarfile.TarInfo(name)
        member.mode = 0o600
        member.size = len(receipts[name]) if name in receipts else artifacts[name]["byte_length"]
        expected_size += len(member.tobuf(tarfile.PAX_FORMAT))
        member_blocks = (member.size + tarfile.BLOCKSIZE - 1) // tarfile.BLOCKSIZE
        expected_size += member_blocks * tarfile.BLOCKSIZE
        members.append(member)
    records = (expected_size + tarfile.RECORDSIZE - 1) // tarfile.RECORDSIZE
    expected_size = records * tarfile.RECORDSIZE
    if expected_size > max_archive_bytes:
        raise ValueError("STORAGE_ARCHIVE_BUNDLE_TOO_LARGE")
    with checkpoint_destination(destination, destination_budget) as (output, check):
        check((expected_size,))
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=output.parent, prefix=".d10-", delete=False) as stream:
                temporary = Path(stream.name)
                writer = _BundleWriter(stream, expected_size)
                with tarfile.open(fileobj=writer, mode="w|", bufsize=_BLOCK, format=tarfile.PAX_FORMAT) as tar:
                    for member in members:
                        name = member.name
                        if name in receipts:
                            tar.addfile(member, io.BytesIO(receipts[name]))
                            continue
                        with _open_regular(source / name) as payload:
                            if os.fstat(payload.fileno()).st_size != member.size:
                                raise ValueError("STORAGE_ARCHIVE_ARTIFACT_CHANGED")
                            reader = _ArtifactReader(payload)
                            tar.addfile(member, reader)
                            if payload.read(1) or reader.digest.hexdigest() != artifacts[name]["sha256"]:
                                raise ValueError("STORAGE_ARCHIVE_ARTIFACT_CHANGED")
                stream.flush()
                os.fsync(stream.fileno())
            check()
            _rename_noreplace(temporary, output)
            _sync_if_supported(output.parent)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return {"archive_sha256": writer.digest.hexdigest(), "archive_bytes": writer.size,
            "member_count": len(receipts) + len(artifacts)}


def restore_checkpoint(bundle: Path, expected_sha256: str, destination: Path, verify, *,
                       max_archive_bytes: int = _FIXTURE_LIMIT, destination_budget: dict | None = None) -> dict:
    """Authenticate and safely extract into a private, fresh checkpoint directory."""
    _check_limit(max_archive_bytes)
    with _open_regular(bundle) as incoming:
        original = os.fstat(incoming.fileno())
        if original.st_size > max_archive_bytes:
            raise ValueError("STORAGE_ARCHIVE_BUNDLE_TOO_LARGE")
        if hashlib.file_digest(incoming, "sha256").hexdigest() != expected_sha256:
            raise ValueError("STORAGE_ARCHIVE_BUNDLE_PIN_MISMATCH")
        incoming.seek(0)
        files = set()
        seen = set()
        members = []
        remaining = original.st_size
        with tarfile.open(fileobj=incoming, mode="r:", tarinfo=_CheckpointTarInfo) as tar:
            for member in tar:
                limit = min(remaining, _RECEIPT_LIMIT) if member.name in _RECEIPTS else remaining
                if (member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or member.sparse is not None
                        or not _portable_leaf(member.name) or member.name.lower() in seen or len(files) >= 67
                        or not 1 <= member.size <= limit):
                    raise ValueError("STORAGE_ARCHIVE_BUNDLE_MEMBER_INVALID")
                remaining -= member.size
                files.add(member.name)
                seen.add(member.name.lower())
                members.append(member)
            with checkpoint_destination(destination, destination_budget) as (output, check):
                check(tuple(member.size for member in members), 2)
                with tempfile.TemporaryDirectory(dir=output.parent, prefix=".d10-received-") as work:
                    staging = Path(work) / "checkpoint"
                    staging.mkdir(mode=0o700)
                    for member in members:
                        source = tar.extractfile(member)
                        if source is None:
                            raise ValueError("STORAGE_ARCHIVE_BUNDLE_MEMBER_INVALID")
                        descriptor = os.open(staging / member.name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                        with source, os.fdopen(descriptor, "wb") as stream:
                            shutil.copyfileobj(source, stream, _BLOCK)
                            if stream.tell() != member.size:
                                raise ValueError("STORAGE_ARCHIVE_BUNDLE_MEMBER_INVALID")
                            stream.flush()
                            os.fsync(stream.fileno())
                    final = os.fstat(incoming.fileno())
                    if (final.st_size, final.st_mtime_ns, final.st_ctime_ns) != (
                            original.st_size, original.st_mtime_ns, original.st_ctime_ns):
                        raise ValueError("STORAGE_ARCHIVE_INPUT_CHANGED")
                    if not _RECEIPTS <= files or files != _RECEIPTS | _artifacts(
                            _read(staging / "backup.json", _RECEIPT_LIMIT), max_archive_bytes).keys():
                        raise ValueError("STORAGE_ARCHIVE_BUNDLE_MEMBER_INVALID")
                    proof = verify(staging)
                    _sync_if_supported(staging)
                    check()
                    _rename_noreplace(staging, output)
                    _sync_if_supported(output.parent)
    return {**proof, "archive_sha256": expected_sha256, "member_count": len(files)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("pack", "restore"))
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--archive-sha256")
    parser.add_argument("--max-archive-bytes", type=int, default=_FIXTURE_LIMIT)
    parser.add_argument("--destination-budget", type=Path)
    parser.add_argument("--destination-budget-sha256")
    parser.add_argument("--boundary-sha256", required=True)
    parser.add_argument("--witness-key", required=True, type=Path)
    parser.add_argument("--witness-key-id", required=True)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--component", action="append", required=True)
    parser.add_argument("--writer", action="append", required=True)
    args = parser.parse_args(argv)
    try:
        if (bool(args.destination_budget) != bool(args.destination_budget_sha256)
                or (args.max_archive_bytes > _FIXTURE_LIMIT and not args.destination_budget)):
            raise ValueError("STORAGE_ARCHIVE_DESTINATION_BUDGET_REQUIRED")
        budget = (load_destination_budget(args.destination_budget, args.destination_budget_sha256)
                  if args.destination_budget else None)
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
            result = pack_checkpoint(args.source, args.destination, verify, max_archive_bytes=args.max_archive_bytes,
                                     destination_budget=budget)
        elif args.archive_sha256 and _SHA.fullmatch(args.archive_sha256):
            result = restore_checkpoint(args.source, args.archive_sha256, args.destination, verify,
                                        max_archive_bytes=args.max_archive_bytes, destination_budget=budget)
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
