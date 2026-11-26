"""Offline one-shot wrapper around the existing image and video byte QA."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path
from typing import Any

from media_candidate_gate import MediaCandidateError, verify_image_bytes


MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_VIDEO_BYTES = 100 * 1024 * 1024
_ENVELOPE_FIELDS = {"kind", "candidate"}


def _read_bounded(path: Path, maximum: int) -> bytes:
    try:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY
        descriptor = os.open(path, flags)
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            os.close(descriptor)
            raise MediaCandidateError("MEDIA_INPUT_READ_FAILED")
        with os.fdopen(descriptor, "rb") as stream:
            content = stream.read(maximum + 1)
    except MediaCandidateError:
        raise
    except OSError:
        raise MediaCandidateError("MEDIA_INPUT_READ_FAILED") from None
    if not content or len(content) > maximum:
        raise MediaCandidateError("MEDIA_SIZE_REJECTED")
    return content


def inspect(input_dir: Path) -> dict[str, Any]:
    """Read only fixed filenames from a mounted directory and return review-only QA."""
    envelope_bytes = _read_bounded(input_dir / "candidate.json", 256 * 1024)
    try:
        envelope = json.loads(envelope_bytes.decode("utf-8"))
    except (UnicodeError, ValueError):
        raise MediaCandidateError("MEDIA_ENVELOPE_INVALID") from None
    if not isinstance(envelope, dict) or set(envelope) != _ENVELOPE_FIELDS:
        raise MediaCandidateError("MEDIA_ENVELOPE_INVALID")
    kind = envelope["kind"]
    candidate = envelope["candidate"]
    if not isinstance(candidate, dict):
        raise MediaCandidateError("MEDIA_ENVELOPE_INVALID")
    if kind == "image":
        content = _read_bounded(input_dir / "asset.bin", MAX_IMAGE_BYTES)
        result = verify_image_bytes(candidate, content, max_bytes=MAX_IMAGE_BYTES)
    elif kind == "video":
        content = _read_bounded(input_dir / "asset.bin", MAX_VIDEO_BYTES)
        from media_video_qa import verify_video_bytes

        result = verify_video_bytes(
            candidate,
            content,
            max_bytes=MAX_VIDEO_BYTES,
            max_duration_seconds=60,
            timeout_seconds=120,
        )
    else:
        raise MediaCandidateError("MEDIA_KIND_UNSUPPORTED")
    return {
        "version": "media-byte-qa-v1",
        "kind": kind,
        "state": result["state"],
        "publishable": False,
        "receipt": result["receipt"],
        "receipt_sha256": result["receipt_sha256"],
    }


def write_receipt(output_dir: Path, receipt: dict[str, Any]) -> Path:
    """Create one immutable output file; never overwrite a prior QA result."""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "qa-receipt.json"
    payload = (json.dumps(receipt, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "utf-8"
    )
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    try:
        descriptor = os.open(path, flags, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        raise MediaCandidateError("MEDIA_RECEIPT_ALREADY_EXISTS") from None
    except OSError:
        raise MediaCandidateError("MEDIA_RECEIPT_WRITE_FAILED") from None
    return path


def run(input_dir: Path, output_dir: Path) -> dict[str, Any]:
    result = inspect(input_dir)
    write_receipt(output_dir, result)
    return {"state": result["state"], "receipt_sha256": result["receipt_sha256"]}


def main() -> int:
    try:
        result = run(Path("/run/media"), Path("/run/output"))
    except MediaCandidateError as exc:
        print(json.dumps({"state": "rejected", "code": exc.code}, separators=(",", ":")))
        return 2
    except Exception:
        print('{"state":"failed","code":"MEDIA_QA_FAILED"}')
        return 1
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
