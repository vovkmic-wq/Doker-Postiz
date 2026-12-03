"""Read the immutable image allowlist for the isolated A22-N fixture."""

import hashlib
import json
from pathlib import Path
import re
import stat
import sys


EXPECTED = {
    "schema_version": 1,
    "scope": "a22n-news-ru-inspur-test-only",
    "agent_version": "0.15.28",
    "test_volume_uuid": "7d98e85c-89b0-427d-a602-e6918991106c",
    "image_archive_sha256": "8ce5b25151c033d56c4661e2cb43ec7cb795e1b1d012f2c09755f8aacbd913b5",
    "images": {
        "postgres": "sha256:0d93fbeca59c892a4bcaf698da2b43e6ce350752c28af5c051125213a742ed35",
        "opencode_editorial_base": "sha256:b420bfe49127cee444626a67119f4b36a182da0a1f0882211afc4375539871fe",
        "llama_router": "sha256:fa7f1062c06e46dba2c0346cb22cdecb08757072d54eb7722f7e51874d4a6256",
        "news_prepare": "sha256:f6bb90dcfa495e8b034030603fd777db16031bbf2e0e5f3d23450f65dc4ca430",
        "model_gateway": "sha256:8a1fc26d8da5745b8a5f052b6fcac821df3d79453491d541d8b9d75dffa18cfe",
    },
    "llama_cpp": {
        "release_tag": "b12649",
        "source_commit": "1f8baae28d096624bd47d33d2d179ec479d47720",
        "binary_path": "/runtime/llama-server",
        "binary_size_bytes": 30840,
        "binary_sha256": "818dca8bacc7ca4958b54e03bd9e1969360b3567159e3e015318503e2b2cc616",
    },
}
MAX_ARCHIVE_BYTES = 4 * 1024 * 1024 * 1024


def _reject_duplicate_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("A22N_RUNTIME_IMAGE_LOCK_INVALID")
        result[key] = value
    return result


def load_pins(path: Path) -> tuple[str, str, str, str, str, str]:
    """Require the exact checked-in A22-N image and test-volume allowlist."""
    try:
        metadata = path.lstat()
        if (stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode)
                or metadata.st_size > 16_384):
            raise ValueError("A22N_RUNTIME_IMAGE_LOCK_INVALID")
        lock = json.loads(path.read_bytes(), object_pairs_hook=_reject_duplicate_pairs)
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError("A22N_RUNTIME_IMAGE_LOCK_INVALID") from None
    if lock != EXPECTED:
        raise ValueError("A22N_RUNTIME_IMAGE_LOCK_INVALID")
    images = lock["images"]
    for key in ("postgres", "opencode_editorial_base", "llama_router", "news_prepare", "model_gateway"):
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", images[key]):
            raise ValueError("A22N_RUNTIME_IMAGE_LOCK_INVALID")
    return (images["postgres"], images["opencode_editorial_base"], images["llama_router"],
            images["news_prepare"], images["model_gateway"], lock["test_volume_uuid"])


def verify_archive(lock_path: Path, archive_path: Path) -> tuple[int, str]:
    """Stream-check the staged archive against the exact lock before startup."""
    load_pins(lock_path)
    try:
        metadata = archive_path.lstat()
        if (stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode)
                or not 1 <= metadata.st_size <= MAX_ARCHIVE_BYTES):
            raise ValueError("A22N_IMAGE_ARCHIVE_INVALID")
        digest = hashlib.sha256()
        with archive_path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
    except OSError:
        raise ValueError("A22N_IMAGE_ARCHIVE_INVALID") from None
    result = digest.hexdigest()
    if result != EXPECTED["image_archive_sha256"]:
        raise ValueError("A22N_IMAGE_ARCHIVE_DIGEST_MISMATCH")
    return metadata.st_size, result


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) == 3 and args[0] == "--verify-archive":
        try:
            size, digest = verify_archive(Path(args[1]), Path(args[2]))
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(f"A22N_IMAGE_ARCHIVE_VERIFIED size={size} sha256={digest}")
        return 0
    if len(args) != 1:
        print("A22N_RUNTIME_IMAGE_LOCK_INVALID", file=sys.stderr)
        return 2
    try:
        for value in load_pins(Path(args[0])):
            print(value)
    except ValueError:
        print("A22N_RUNTIME_IMAGE_LOCK_INVALID", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
