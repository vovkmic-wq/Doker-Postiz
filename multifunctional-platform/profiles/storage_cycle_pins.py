"""Verify the independently signed input pins for one D11 observation cycle."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

from cryptography.hazmat.primitives import serialization

from storage_admission import _input_directory, _read_only_json
from storage_governance import _PROFILES, _SHA256
from storage_governance_runtime import _identity, _time
from storage_snapshot_producer import _verify
from storage_snapshot_publish import _read_bytes


_FIELDS = {"schema", "project", "instance_id", "profile", "image_digest", "sequence",
           "issued_at", "expires_at", "policy_key_id", "pins", "signature"}
_PINS = {"policy", "tables", "readiness", "plan", "backup", "restore", "boundary"}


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
