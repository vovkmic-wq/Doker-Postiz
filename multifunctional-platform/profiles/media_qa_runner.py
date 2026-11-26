"""Offline one-shot wrapper around the existing image and video byte QA."""

from __future__ import annotations

import json
import os
import stat
import tempfile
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
    """Validate fixed media inputs; returned evidence is non-publishable QA only."""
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
    """Atomically create a local QA receipt without replacing an existing file."""
    temporary: Path | None = None
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        path = output_dir / "qa-receipt.json"
        payload = (
            json.dumps(receipt, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            + "\n"
        ).encode("utf-8")
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".qa-receipt-", suffix=".tmp", dir=output_dir
        )
        temporary = Path(temporary_name)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        # A hard link on the same filesystem is atomic and fails if path exists.
        os.link(temporary, path)
    except FileExistsError:
        raise MediaCandidateError("MEDIA_RECEIPT_ALREADY_EXISTS") from None
    except OSError:
        raise MediaCandidateError("MEDIA_RECEIPT_WRITE_FAILED") from None
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                # The final name is either absent or a complete receipt; cleanup
                # failure may leave only the hidden temporary hard-link name.
                pass
    return path


def run(input_dir: Path, output_dir: Path) -> dict[str, Any]:
    """Save review-only byte-QA evidence; do not generate or publish media."""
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
