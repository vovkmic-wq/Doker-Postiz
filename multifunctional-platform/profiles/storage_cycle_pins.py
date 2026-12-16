"""Verify the independently signed input pins for one D11 observation cycle."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from storage_admission import _input_directory, _parse_read_only_json_bytes, _read_only_json
from storage_governance import _PROFILES, _SHA256
from storage_governance_runtime import _identity, _time
from storage_snapshot_producer import _verify
from storage_snapshot_publish import _read_bytes


_FIELDS = {"schema", "project", "instance_id", "profile", "image_digest", "sequence",
           "issued_at", "expires_at", "policy_key_id", "pins", "signature"}
_PINS = {"policy", "tables", "readiness", "plan", "backup", "restore", "boundary"}
_DELEGATION_CONTEXT_FIELDS = {
    "schema", "fixed_pins", "previous_pins_sequence", "previous_manifest_sha256",
    "previous_renewal_sequence", "previous_renewal_sha256",
}


def _read_root_trust(trust: Path, name: str, limit: int) -> bytes:
    directory = trust.stat()
    if directory.st_uid != 0 or directory.st_mode & 0o022:
        raise ValueError("STORAGE_DELEGATION_TRUST_INVALID")
    descriptor = os.open(trust / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(descriptor, "rb") as stream:
        metadata = os.fstat(stream.fileno())
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != 0
                or metadata.st_mode & 0o022 or not 1 <= metadata.st_size <= limit):
            raise ValueError("STORAGE_DELEGATION_TRUST_INVALID")
        payload = stream.read(limit + 1)
    if len(payload) != metadata.st_size:
        raise ValueError("STORAGE_DELEGATION_TRUST_INVALID")
    return payload


def _delegated_archive(paths: tuple[Path, ...]) -> Path:
    from storage_mount_identity import _mount_id, _open_directory

    path = _input_directory({"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": "/run/archive"})
    if any(path.is_relative_to(other) or other.is_relative_to(path) for other in paths):
        raise ValueError("STORAGE_DELEGATION_ARCHIVE_SCOPE_INVALID")
    with _open_directory(str(path)) as descriptor, _open_directory(str(path.parent)) as parent:
        if (_mount_id(descriptor) == _mount_id(parent)
                or not os.fstatvfs(descriptor).f_flag & os.ST_RDONLY):
            raise ValueError("STORAGE_DELEGATION_ARCHIVE_READ_ONLY_REQUIRED")
    return path


def _read_delegated_cycle(document, digest, *, args, paths):
    from storage_governance_runtime import validate_runtime_policy
    from storage_news_delegation import DelegationContext, verify_delegated_cycle_pins
    from storage_news_renewal import INSTANCE

    if (args.key_id != "news-storage-verifier" or args.instance != INSTANCE or args.profile != "news"
            or not isinstance(document.get("pins"), dict)
            or (document.get("project"), document.get("instance_id"), document.get("profile"),
                document.get("image_digest")) != (args.project, args.instance, args.profile, args.image)):
        raise ValueError("STORAGE_DELEGATION_SCOPE_INVALID")
    inputs, trust, policy_root = paths
    trust_context, _ = _parse_read_only_json_bytes(_read_root_trust(trust, "context.json", 65536))
    if (not isinstance(trust_context, dict) or set(trust_context) != _DELEGATION_CONTEXT_FIELDS
            or trust_context.get("schema") != "news-storage-delegation-context-v1"
            or not isinstance(trust_context["fixed_pins"], dict)):
        raise ValueError("STORAGE_DELEGATION_CONTEXT_INVALID")
    policy, policy_pin = _read_only_json(policy_root, "policy.json")
    if (not isinstance(policy, dict) or policy.get("schema") != "storage-policy-v4"
            or policy_pin != trust_context["fixed_pins"].get("policy")
            or policy_pin != document["pins"].get("policy")):
        raise ValueError("STORAGE_CYCLE_MANIFEST_POLICY_MISMATCH")
    owner = serialization.load_pem_public_key(_read_root_trust(trust, "policy.pub.pem", 4096))
    verifier = serialization.load_pem_public_key(_read_root_trust(trust, "verifier.pub.pem", 4096))
    if (not isinstance(owner, Ed25519PublicKey) or not isinstance(verifier, Ed25519PublicKey)
            or owner.public_bytes_raw().hex() != policy.get("owner_public_key_hex")):
        raise ValueError("STORAGE_DELEGATION_TRUST_INVALID")
    policy_key_id = "vm113-news-ru-storage-policy"
    _verify(policy, owner, policy_key_id, "STORAGE_DELEGATION_POLICY_SIGNATURE_INVALID")
    now = datetime.now(timezone.utc)
    validate_runtime_policy(policy, now=now)
    mandate = policy["mandate"]
    context = DelegationContext(
        project=args.project, policy_key_id=policy_key_id, policy_expires_at=None,
        pinned_rules=mandate["rules"],
        **{key: value for key, value in trust_context.items() if key != "schema"},
    )
    renewal, _ = _read_only_json(inputs, "renewal.json")
    result = verify_delegated_cycle_pins(
        document, mandate=mandate, renewal=renewal, context=context, owner_key=owner,
        verifier_key=verifier, archive=_delegated_archive(paths),
        backup=_read_bytes(inputs / "backup.json", 1_048_576),
        restore=_read_bytes(inputs / "restore.json", 1_048_576), now=now,
    )
    if digest != result["manifest_sha256"]:
        raise ValueError("STORAGE_DELEGATION_MANIFEST_NONCANONICAL")
    return result


def verify_cycle_pins(
    document: dict, *, key, key_id: str, project: str, instance_id: str, profile: str, image: str,
    now: datetime | None = None,
) -> None:
    """Reject unauthorized, expired or out-of-scope pin bundles."""
    _verify(document, key, key_id, "STORAGE_CYCLE_MANIFEST_SIGNATURE_INVALID")
    if (set(document) != _FIELDS or document["schema"] != "storage-cycle-pins-v2"
            or profile not in _PROFILES or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id)
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", image)
            or (document["project"], document["instance_id"], document["profile"], document["image_digest"])
            != (project, instance_id, profile, image)):
        raise ValueError("STORAGE_CYCLE_MANIFEST_SCOPE_MISMATCH")
    if (type(document["sequence"]) is not int or document["sequence"] < 1
            or not isinstance(document["pins"], dict) or set(document["pins"]) != _PINS
            or any(not isinstance(value, str) or not _SHA256.fullmatch(value) for value in document["pins"].values())):
        raise ValueError("STORAGE_CYCLE_MANIFEST_INVALID")
    _identity(document["policy_key_id"], "STORAGE_CYCLE_MANIFEST_INVALID")
    issued = _time(document["issued_at"], "STORAGE_CYCLE_MANIFEST_TIME_INVALID")
    expires = _time(document["expires_at"], "STORAGE_CYCLE_MANIFEST_TIME_INVALID")
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None or not issued <= now < expires:
        raise ValueError("STORAGE_CYCLE_MANIFEST_TIME_INVALID")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "trust", "policy", "key-id", "project", "instance", "profile", "image"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args(argv)
    if not sys.platform.startswith("linux"):
        print("STORAGE_CYCLE_MANIFEST_LINUX_REQUIRED", file=sys.stderr)
        return 2
    try:
        paths = tuple(_input_directory({"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": path})
                      for path in (args.inputs, args.trust, args.policy))
        if any(left.is_relative_to(right) for i, left in enumerate(paths)
               for j, right in enumerate(paths) if i != j):
            raise ValueError("STORAGE_CYCLE_MANIFEST_INPUT_SCOPE_INVALID")
        inputs, trust, policy_root = paths
        document, digest = _read_only_json(inputs, "cycle-pins.json")
        if isinstance(document, dict) and document.get("schema") == "storage-cycle-pins-v3":
            result = _read_delegated_cycle(document, digest, args=args, paths=paths)
            print(json.dumps(result, sort_keys=True))
            return 0
        public = serialization.load_pem_public_key(_read_bytes(Path(trust) / "pins.pub.pem", 4096))
        verify_cycle_pins(document, key=public, key_id=args.key_id, project=args.project,
                          instance_id=args.instance, profile=args.profile, image=args.image)
        policy, policy_pin = _read_only_json(policy_root, "policy.json")
        if (policy_pin != document["pins"]["policy"] or not isinstance(policy, dict)
                or (policy.get("instance_id"), policy.get("profile")) != (args.instance, args.profile)):
            raise ValueError("STORAGE_CYCLE_MANIFEST_POLICY_MISMATCH")
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        message = str(exc)
        print(message if re.fullmatch(r"STORAGE_[A-Z0-9_]+", message) else "STORAGE_CYCLE_MANIFEST_FAILED", file=sys.stderr)
        return 2
    print(json.dumps({"sequence": document["sequence"], "manifest_sha256": digest, "pins": document["pins"],
                      "policy_key_id": document["policy_key_id"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
