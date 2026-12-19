"""Validate the external digest and locked identity of an OpenCode build receipt."""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re


MAX_RECEIPT_BYTES = 64 * 1024
SHA256 = re.compile(r"[a-f0-9]{64}\Z")
IMAGE_ID = re.compile(r"sha256:[a-f0-9]{64}\Z")
EXPECTED_FIELDS = {
    "contract", "created_at_utc", "runtime_lock_sha256", "dockerfile_sha256",
    "dockerignore_sha256", "npm_sha512", "binary_sha256", "base_image_id",
    "base_tag", "candidate_image_id", "candidate_tag", "base_layers_verified",
    "candidate_layers", "layer_prefix_verified", "agent_version", "opencode_version",
    "candidate_only", "runtime_accepted", "production_eligible",
}


def validate(receipt_path, expected_sha256, lock_path, image_id, image_tag, base_image_id):
    """Fail closed unless a bounded receipt matches the locked build and supplied image."""
    path = Path(receipt_path)
    lock_file = Path(lock_path)
    if path.is_symlink() or not path.is_file() or lock_file.is_symlink() or not lock_file.is_file():
        raise ValueError("CANDIDATE_BUILD_RECEIPT_FILE_INVALID")
    if not SHA256.fullmatch(expected_sha256) or not IMAGE_ID.fullmatch(image_id):
        raise ValueError("CANDIDATE_BUILD_RECEIPT_ARGUMENT_INVALID")
    size = path.stat().st_size
    if size <= 0 or size > MAX_RECEIPT_BYTES:
        raise ValueError("CANDIDATE_BUILD_RECEIPT_SIZE_INVALID")
    with path.open("rb") as stream:
        raw = stream.read(MAX_RECEIPT_BYTES + 1)
    if len(raw) != size or hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("CANDIDATE_BUILD_RECEIPT_HASH_INVALID")
    try:
        receipt = json.loads(raw)
        lock_raw = lock_file.read_bytes()
        lock = json.loads(lock_raw)
    except (UnicodeDecodeError, json.JSONDecodeError, OSError) as exc:
        raise ValueError("CANDIDATE_BUILD_RECEIPT_JSON_INVALID") from exc
    if not isinstance(receipt, dict) or set(receipt) != EXPECTED_FIELDS or not isinstance(lock, dict):
        raise ValueError("CANDIDATE_BUILD_RECEIPT_SCHEMA_INVALID")
    if (
        receipt.get("contract") != "opencode-candidate-build-v1"
        or receipt.get("runtime_lock_sha256") != hashlib.sha256(lock_raw).hexdigest()
        or receipt.get("candidate_image_id") != image_id
        or receipt.get("candidate_tag") != image_tag
        or receipt.get("candidate_tag") != lock.get("image_tag")
        or receipt.get("base_image_id") != base_image_id
        or receipt.get("base_image_id") != lock.get("base_image_id")
        or receipt.get("base_tag") != lock.get("base_image_tag")
        or receipt.get("dockerfile_sha256") != lock.get("dockerfile_sha256")
        or receipt.get("dockerignore_sha256") != lock.get("dockerignore_sha256")
        or receipt.get("npm_sha512") != lock.get("npm_sha512")
        or receipt.get("binary_sha256") != lock.get("binary_sha256")
        or receipt.get("agent_version") != "0.15.28"
        or receipt.get("agent_version") != lock.get("agent_version")
        or receipt.get("opencode_version") != "2.4.2"
        or receipt.get("opencode_version") != lock.get("opencode_version")
        or receipt.get("candidate_only") is not True
        or receipt.get("runtime_accepted") is not False
        or receipt.get("production_eligible") is not False
        or receipt.get("layer_prefix_verified") is not True
        or type(receipt.get("base_layers_verified")) is not int
        or receipt["base_layers_verified"] <= 0
        or type(receipt.get("candidate_layers")) is not int
        or receipt["candidate_layers"] < receipt["base_layers_verified"]
    ):
        raise ValueError("CANDIDATE_BUILD_RECEIPT_BINDING_INVALID")
    try:
        timestamp = datetime.fromisoformat(receipt["created_at_utc"].replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("CANDIDATE_BUILD_RECEIPT_TIMESTAMP_INVALID") from exc
    if timestamp.utcoffset() is None or timestamp.utcoffset().total_seconds() != 0:
        raise ValueError("CANDIDATE_BUILD_RECEIPT_TIMESTAMP_INVALID")
    for key in ("runtime_lock_sha256", "dockerfile_sha256", "dockerignore_sha256", "binary_sha256"):
        if not isinstance(receipt.get(key), str) or not SHA256.fullmatch(receipt[key]):
            raise ValueError("CANDIDATE_BUILD_RECEIPT_DIGEST_INVALID")
    if not isinstance(receipt.get("npm_sha512"), str) or not re.fullmatch(r"[a-f0-9]{128}", receipt["npm_sha512"]):
        raise ValueError("CANDIDATE_BUILD_RECEIPT_DIGEST_INVALID")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt")
    parser.add_argument("expected_sha256")
    parser.add_argument("lock")
    parser.add_argument("image_id")
    parser.add_argument("image_tag")
    parser.add_argument("base_image_id")
    args = parser.parse_args()
    try:
        validate(args.receipt, args.expected_sha256, args.lock, args.image_id, args.image_tag, args.base_image_id)
    except (OSError, ValueError):
        raise SystemExit("CANDIDATE_BUILD_RECEIPT_INVALID") from None


if __name__ == "__main__":
    main()
