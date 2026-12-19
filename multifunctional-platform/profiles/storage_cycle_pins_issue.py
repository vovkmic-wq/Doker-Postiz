"""Issue an offline v2 cycle pin bundle from an independently approved input set."""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from storage_admission import _input_directory, _read_only_json
from storage_cycle_pins import verify_cycle_pins
from storage_governance import _PROFILES, _SHA256
from storage_governance_runtime import _identity, _time, validate_signature_envelope
from storage_snapshot_producer import canonical_json


_DOCUMENTS = ("policy", "tables", "readiness", "plan", "backup", "restore", "boundary")
_APPROVAL_FIELDS = {
    "schema", "project", "instance_id", "profile", "image_digest", "sequence",
    "issued_at", "expires_at", "policy_key_id", "pin_authority_key_id",
    "pin_authority_public_sha256", "documents",
}
_PIN_FIELDS = {
    "schema", "project", "instance_id", "profile", "image_digest", "sequence",
    "issued_at", "expires_at", "policy_key_id", "pins", "signature",
}
_MAX_KEY_BYTES = 4096


def _approval_sha(value: object) -> bool:
    return isinstance(value, str) and _SHA256.fullmatch(value) is not None


def _disjoint(paths: tuple[Path, ...]) -> None:
    for index, left in enumerate(paths):
        for right in paths[index + 1:]:
            if left.is_relative_to(right) or right.is_relative_to(left):
                raise ValueError("STORAGE_CYCLE_ISSUER_PATH_SCOPE_INVALID")


def _validate_private_directory(path: Path) -> Path:
    directory = _input_directory({"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(path)})
    if directory != path:
        raise ValueError("STORAGE_CYCLE_ISSUER_PATH_INVALID")
    metadata = directory.stat()
    if (metadata.st_uid not in {0, os.geteuid()} or stat.S_IMODE(metadata.st_mode) & 0o022):
        raise ValueError("STORAGE_CYCLE_ISSUER_PATH_INVALID")
    return directory


def _read_bounded_file(path: Path, maximum: int, *, private: bool = False) -> bytes:
    if not path.is_absolute() or ".." in path.parts or path.name in {"", ".", ".."}:
        raise ValueError("STORAGE_CYCLE_ISSUER_FILE_INVALID")
    try:
        parent = _validate_private_directory(path.parent)
        before = path.lstat()
        if (parent != path.parent or not stat.S_ISREG(before.st_mode)
                or before.st_size > maximum or before.st_nlink != 1
                or (stat.S_IMODE(before.st_mode) & 0o077 if private
                    else stat.S_IMODE(before.st_mode) & 0o022)
                or (hasattr(os, "geteuid") and before.st_uid not in {0, os.geteuid()})):
            raise ValueError("STORAGE_CYCLE_ISSUER_FILE_INVALID")
        flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
        descriptor = os.open(path, flags)
        try:
            opened = os.fstat(descriptor)
            if (not stat.S_ISREG(opened.st_mode) or opened.st_size > maximum
                    or opened.st_nlink != 1
                    or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino)
                    or (stat.S_IMODE(opened.st_mode) & 0o077 if private
                        else stat.S_IMODE(opened.st_mode) & 0o022)
                    or (hasattr(os, "geteuid") and opened.st_uid not in {0, os.geteuid()})):
                raise ValueError("STORAGE_CYCLE_ISSUER_FILE_INVALID")
            raw = bytearray()
            while len(raw) <= maximum:
                part = os.read(descriptor, min(65536, maximum + 1 - len(raw)))
                if not part:
                    break
                raw.extend(part)
            if len(raw) > maximum:
                raise ValueError("STORAGE_CYCLE_ISSUER_FILE_INVALID")
        finally:
            os.close(descriptor)
        after = path.lstat()
        if (after.st_dev, after.st_ino) != (opened.st_dev, opened.st_ino):
            raise ValueError("STORAGE_CYCLE_ISSUER_FILE_INVALID")
    except (OSError, TypeError, ValueError):
        raise ValueError("STORAGE_CYCLE_ISSUER_FILE_INVALID") from None
    return bytes(raw)


def _read_private_key(path: Path) -> Ed25519PrivateKey:
    try:
        key = serialization.load_pem_private_key(
            _read_bounded_file(path, _MAX_KEY_BYTES, private=True), password=None,
        )
    except (TypeError, ValueError):
        raise ValueError("STORAGE_CYCLE_ISSUER_KEY_INVALID") from None
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("STORAGE_CYCLE_ISSUER_KEY_INVALID")
    return key


def _public_fingerprint(key: Ed25519PublicKey) -> str:
    public = key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return hashlib.sha256(public).hexdigest()


def _document_hashes(directory: Path) -> dict[str, str]:
    expected_names = {f"{name}.json" for name in _DOCUMENTS}
    try:
        actual_names = {entry.name for entry in os.scandir(directory)}
    except OSError:
        raise ValueError("STORAGE_CYCLE_ISSUER_DOCUMENTS_INVALID") from None
    if actual_names != expected_names:
        raise ValueError("STORAGE_CYCLE_ISSUER_DOCUMENTS_INVALID")
    result = {}
    for name in _DOCUMENTS:
        document, digest = _read_only_json(directory, f"{name}.json")
        if not isinstance(document, dict):
            raise ValueError("STORAGE_CYCLE_ISSUER_DOCUMENTS_INVALID")
        result[name] = digest
    return result


def _policy_signature_key_id(directory: Path) -> str:
    policy, _ = _read_only_json(directory, "policy.json")
    if not isinstance(policy, dict):
        raise ValueError("STORAGE_CYCLE_ISSUER_DOCUMENTS_INVALID")
    try:
        return validate_signature_envelope(policy.get("signature"))["key_id"]
    except ValueError:
        raise ValueError("STORAGE_CYCLE_ISSUER_POLICY_KEY_INVALID") from None


def build_cycle_pins(
    *, approval: dict, approval_sha256: str, document_hashes: dict[str, str],
    signer: Ed25519PrivateKey, trusted_public_key: Ed25519PublicKey,
    key_id: str, public_fingerprint_sha256: str,
    project: str, instance_id: str, profile: str, image_digest: str, sequence: int,
    issued_at: str, expires_at: str, policy_key_id: str,
    now: datetime | None = None,
) -> dict:
    """Build and verify a pin document against separately approved exact inputs."""
    expected = {
        "project": project, "instance_id": instance_id, "profile": profile,
        "image_digest": image_digest, "sequence": sequence,
        "issued_at": issued_at, "expires_at": expires_at, "policy_key_id": policy_key_id,
    }
    if (not isinstance(approval, dict) or set(approval) != _APPROVAL_FIELDS
            or approval.get("schema") != "storage-cycle-pins-approval-v1"
            or any(approval.get(name) != value for name, value in expected.items())
            or approval.get("pin_authority_key_id") != key_id
            or approval.get("policy_key_id") == key_id
            or approval.get("pin_authority_public_sha256") != public_fingerprint_sha256
            or approval.get("documents") != document_hashes
            or set(document_hashes) != set(_DOCUMENTS)
            or any(not _approval_sha(value) for value in document_hashes.values())
            or not _approval_sha(approval_sha256)
            or not isinstance(signer, Ed25519PrivateKey)
            or not isinstance(trusted_public_key, Ed25519PublicKey)
            or not isinstance(key_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", key_id)
            or not _approval_sha(public_fingerprint_sha256)
            or signer.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            != trusted_public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)):
        raise ValueError("STORAGE_CYCLE_ISSUER_APPROVAL_MISMATCH")
    _identity(project, "STORAGE_CYCLE_ISSUER_SCOPE_INVALID")
    if profile not in _PROFILES or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise ValueError("STORAGE_CYCLE_ISSUER_SCOPE_INVALID")
    if (type(sequence) is not int or sequence < 1
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", image_digest)
            or _public_fingerprint(trusted_public_key) != public_fingerprint_sha256):
        raise ValueError("STORAGE_CYCLE_ISSUER_BINDING_INVALID")
    _identity(policy_key_id, "STORAGE_CYCLE_ISSUER_BINDING_INVALID")
    issued = _time(issued_at, "STORAGE_CYCLE_ISSUER_TIME_INVALID")
    expires = _time(expires_at, "STORAGE_CYCLE_ISSUER_TIME_INVALID")
    current = now or datetime.now(timezone.utc)
    if current.utcoffset() is None or not issued <= current < expires:
        raise ValueError("STORAGE_CYCLE_ISSUER_TIME_INVALID")
    unsigned = {
        "schema": "storage-cycle-pins-v2", **{name: approval[name] for name in expected},
        "pins": dict(document_hashes),
    }
    document = {
        **unsigned,
        "signature": {
            "algorithm": "Ed25519", "key_id": key_id,
            "value": base64.b64encode(signer.sign(canonical_json(unsigned))).decode("ascii"),
        },
    }
    verify_cycle_pins(
        document, key=trusted_public_key, key_id=key_id, project=project,
        instance_id=instance_id, profile=profile, image=image_digest, now=current,
    )
    if set(document) != _PIN_FIELDS:
        raise ValueError("STORAGE_CYCLE_ISSUER_BINDING_INVALID")
    return document


def _atomic_create(output_directory: Path, payload: bytes) -> None:
    if not sys.platform.startswith("linux"):
        raise ValueError("STORAGE_CYCLE_ISSUER_LINUX_REQUIRED")
    output_directory = _validate_private_directory(output_directory)
    metadata = output_directory.stat()
    if (metadata.st_uid not in {0, os.geteuid()} or stat.S_IMODE(metadata.st_mode) & 0o022
            or not metadata.st_mode & stat.S_IWUSR):
        raise ValueError("STORAGE_CYCLE_ISSUER_OUTPUT_INVALID")
    dir_fd = os.open(output_directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
    temporary = ".cycle-pins-" + secrets.token_hex(16)
    linked = False
    try:
        opened_dir = os.fstat(dir_fd)
        if (opened_dir.st_dev, opened_dir.st_ino) != (metadata.st_dev, metadata.st_ino):
            raise ValueError("STORAGE_CYCLE_ISSUER_OUTPUT_INVALID")
        file_fd = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW,
            0o600, dir_fd=dir_fd,
        )
        try:
            file_info = os.fstat(file_fd)
            if not stat.S_ISREG(file_info.st_mode) or file_info.st_nlink != 1:
                raise ValueError("STORAGE_CYCLE_ISSUER_OUTPUT_INVALID")
            view = memoryview(payload)
            while view:
                written = os.write(file_fd, view)
                if written <= 0:
                    raise OSError("short output write")
                view = view[written:]
            os.fsync(file_fd)
        finally:
            os.close(file_fd)
        os.link(temporary, "cycle-pins.json", src_dir_fd=dir_fd, dst_dir_fd=dir_fd,
                follow_symlinks=False)
        linked = True
        os.unlink(temporary, dir_fd=dir_fd)
        os.fsync(dir_fd)
        final_directory = _input_directory({
            "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(output_directory),
        })
        final_info = final_directory.stat()
        if (final_directory != output_directory
                or (final_info.st_dev, final_info.st_ino) != (opened_dir.st_dev, opened_dir.st_ino)):
            raise ValueError("STORAGE_CYCLE_ISSUER_OUTPUT_UNKNOWN")
    except FileExistsError:
        raise ValueError("STORAGE_CYCLE_ISSUER_OUTPUT_EXISTS") from None
    except (OSError, ValueError):
        if linked:
            raise ValueError("STORAGE_CYCLE_ISSUER_OUTPUT_UNKNOWN") from None
        raise
    finally:
        if not linked:
            try:
                os.unlink(temporary, dir_fd=dir_fd)
            except OSError:
                pass
        os.close(dir_fd)


def _load_approval(path: str, expected_digest: str) -> tuple[Path, dict]:
    approval_path = Path(path)
    if not approval_path.is_absolute() or ".." in approval_path.parts:
        raise ValueError("STORAGE_CYCLE_ISSUER_APPROVAL_INVALID")
    directory = _validate_private_directory(approval_path.parent)
    if directory != approval_path.parent:
        raise ValueError("STORAGE_CYCLE_ISSUER_APPROVAL_INVALID")
    approval, digest = _read_only_json(directory, approval_path.name)
    if not isinstance(approval, dict) or digest != expected_digest:
        raise ValueError("STORAGE_CYCLE_ISSUER_APPROVAL_INVALID")
    return directory, approval


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents-dir", required=True)
    parser.add_argument("--approval-file", required=True)
    parser.add_argument("--approval-sha256", required=True)
    parser.add_argument("--private-key", required=True)
    parser.add_argument("--trust-dir", required=True)
    parser.add_argument("--key-id", required=True)
    parser.add_argument("--public-fingerprint-sha256", required=True)
    parser.add_argument("--output-dir", required=True)
    for argument in ("project", "instance", "profile", "image", "sequence", "issued-at", "expires-at", "policy-key-id"):
        parser.add_argument("--" + argument, required=True)
    args = parser.parse_args(argv)
    if not sys.platform.startswith("linux"):
        print("STORAGE_CYCLE_ISSUER_LINUX_REQUIRED", file=sys.stderr)
        return 2
    try:
        docs_dir = _validate_private_directory(Path(args.documents_dir))
        trust_dir = _validate_private_directory(Path(args.trust_dir))
        output_dir = _validate_private_directory(Path(args.output_dir))
        approval_dir, approval = _load_approval(args.approval_file, args.approval_sha256)
        private_path = Path(args.private_key)
        if not private_path.is_absolute() or ".." in private_path.parts:
            raise ValueError("STORAGE_CYCLE_ISSUER_KEY_INVALID")
        private_parent = _input_directory({"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(private_path.parent)})
        _disjoint((docs_dir, trust_dir, output_dir, approval_dir, private_parent))
        hashes = _document_hashes(docs_dir)
        if hashes != approval.get("documents"):
            raise ValueError("STORAGE_CYCLE_ISSUER_DOCUMENTS_MISMATCH")
        if _policy_signature_key_id(docs_dir) != args.policy_key_id:
            raise ValueError("STORAGE_CYCLE_ISSUER_POLICY_KEY_MISMATCH")
        if (not _approval_sha(args.approval_sha256)
                or not _approval_sha(args.public_fingerprint_sha256)):
            raise ValueError("STORAGE_CYCLE_ISSUER_APPROVAL_INVALID")
        public_pem = _read_bounded_file(trust_dir / "pins.pub.pem", _MAX_KEY_BYTES)
        trusted = serialization.load_pem_public_key(public_pem)
        if not isinstance(trusted, Ed25519PublicKey):
            raise ValueError("STORAGE_CYCLE_ISSUER_TRUST_KEY_INVALID")
        actual_fingerprint = _public_fingerprint(trusted)
        if actual_fingerprint != args.public_fingerprint_sha256:
            raise ValueError("STORAGE_CYCLE_ISSUER_TRUST_KEY_INVALID")
        signer = _read_private_key(private_path)
        if signer.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw) != (
                trusted.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)):
            raise ValueError("STORAGE_CYCLE_ISSUER_KEY_MISMATCH")
        if (approval.get("pin_authority_key_id") != args.key_id
                or approval.get("pin_authority_public_sha256") != actual_fingerprint):
            raise ValueError("STORAGE_CYCLE_ISSUER_TRUST_BINDING_MISMATCH")
        document = build_cycle_pins(
            approval=approval, approval_sha256=args.approval_sha256, document_hashes=hashes,
            signer=signer, trusted_public_key=trusted, key_id=args.key_id,
            public_fingerprint_sha256=args.public_fingerprint_sha256,
            project=args.project, instance_id=args.instance, profile=args.profile,
            image_digest=args.image, sequence=int(args.sequence), issued_at=args.issued_at,
            expires_at=args.expires_at, policy_key_id=args.policy_key_id,
        )
        payload = canonical_json(document) + b"\n"
        _atomic_create(output_dir, payload)
        print(json.dumps({
            "state": "issued", "schema": document["schema"],
            "sequence": document["sequence"], "key_id": args.key_id,
            "public_fingerprint_sha256": actual_fingerprint,
            "manifest_sha256": hashlib.sha256(payload).hexdigest(),
        }, sort_keys=True, separators=(",", ":")))
        return 0
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        message = str(exc)
        print(message if re.fullmatch(r"STORAGE_[A-Z0-9_]+", message) else "STORAGE_CYCLE_ISSUER_FAILED", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
