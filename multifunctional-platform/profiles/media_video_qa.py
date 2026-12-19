"""Bounded MP4 byte QA adapted from the exact pinned 0.15.28 video tools."""

from __future__ import annotations

import hashlib
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import imageio_ffmpeg

from media_candidate_gate import MediaCandidateError


_DURATION = re.compile(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)")
_VIDEO_SIZE = re.compile(r"(?<!\d)(\d{2,5})x(\d{2,5})(?!\d)")


def verify_video_bytes(
    candidate: dict[str, Any],
    content: bytes,
    *,
    max_bytes: int = 104_857_600,
    max_duration_seconds: int = 60,
    min_width: int = 1,
    min_height: int = 1,
    require_audio: bool = False,
    timeout_seconds: int = 120,
) -> dict[str, Any]:
    """Decode the complete MP4 and produce evidence, never publication approval.

    Uses the pinned 0.15.28 ffmpeg invocation and QA filters: full decode,
    black/freeze review flags, and three visual frame fingerprints. Input is
    written to an automatically removed temporary file and never sent anywhere.
    """
    if not isinstance(candidate, dict) or not isinstance(content, bytes):
        raise MediaCandidateError("MEDIA_FILE_INVALID")
    bounds = (max_bytes, max_duration_seconds, min_width, min_height, timeout_seconds)
    if any(type(value) is not int for value in bounds):
        raise MediaCandidateError("MEDIA_POLICY_INVALID")
    if not (1 <= max_bytes <= 1_073_741_824 and 1 <= max_duration_seconds <= 86_400):
        raise MediaCandidateError("MEDIA_POLICY_INVALID")
    if not (1 <= min_width <= 100_000 and 1 <= min_height <= 100_000):
        raise MediaCandidateError("MEDIA_POLICY_INVALID")
    if not 1 <= timeout_seconds <= 600 or type(require_audio) is not bool:
        raise MediaCandidateError("MEDIA_POLICY_INVALID")
    if not 1 <= len(content) <= max_bytes:
        raise MediaCandidateError("MEDIA_SIZE_REJECTED")
    digest = hashlib.sha256(content).hexdigest()
    if candidate.get("sha256") != digest:
        raise MediaCandidateError("MEDIA_HASH_MISMATCH")
    if candidate.get("byte_length") != len(content):
        raise MediaCandidateError("MEDIA_SIZE_MISMATCH")
    if candidate.get("media_type") != "video/mp4":
        raise MediaCandidateError("MEDIA_TYPE_REJECTED")

    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="editorial-media-qa-") as directory:
            path = Path(directory) / "candidate.mp4"
            path.write_bytes(content)
            metadata = _run_ffmpeg(
                ["-i", str(path)], timeout=min(timeout_seconds, 30), allow_nonzero=True
            )
            info = metadata.stderr.decode("utf-8", errors="replace")
            duration_match = _DURATION.search(info)
            size_match = _VIDEO_SIZE.search(info)
            if (
                not duration_match
                or "Input #0, mov,mp4" not in info
                or "Video:" not in info
                or not size_match
            ):
                raise MediaCandidateError("MEDIA_VIDEO_STREAM_INVALID")
            hours, minutes, seconds = map(float, duration_match.groups())
            duration = hours * 3600 + minutes * 60 + seconds
            width, height = map(int, size_match.groups())
            if not 0 < duration <= max_duration_seconds:
                raise MediaCandidateError("MEDIA_DURATION_REJECTED")
            if width < min_width or height < min_height or width * height > 100_000_000:
                raise MediaCandidateError("MEDIA_DIMENSIONS_REJECTED")
            if candidate.get("duration_seconds") is not None:
                declared = candidate["duration_seconds"]
                if (
                    type(declared) not in {int, float}
                    or isinstance(declared, bool)
                    or abs(float(declared) - duration) > 0.15
                ):
                    raise MediaCandidateError("MEDIA_DURATION_MISMATCH")

            decoded = _run_ffmpeg(
                [
                    "-i",
                    str(path),
                    "-map",
                    "0:v:0",
                    "-vf",
                    "blackdetect=d=0.5:pix_th=0.1:pic_th=0.98,freezedetect=n=-50dB:d=2",
                    "-an",
                    "-f",
                    "null",
                    "-",
                ],
                timeout=timeout_seconds,
            )
            decoded_log = decoded.stderr.decode("utf-8", errors="replace")
            streams = _run_ffmpeg(
                ["-i", str(path), "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-"],
                timeout=min(timeout_seconds, 30),
            )
            stream_log = streams.stderr.decode("utf-8", errors="replace")
            has_audio = "Audio:" in info or "Audio:" in stream_log
            if require_audio and not has_audio:
                raise MediaCandidateError("MEDIA_AUDIO_REQUIRED")
            frames = _frame_fingerprints(path, duration, timeout_seconds)
    except MediaCandidateError:
        raise
    except (OSError, subprocess.TimeoutExpired, ValueError):
        raise MediaCandidateError("MEDIA_VIDEO_QA_FAILED") from None

    flags = []
    if "black_start:" in decoded_log:
        flags.append("BLACK_FRAMES_REVIEW")
    if "freeze_start" in decoded_log:
        flags.append("FROZEN_SCENE_REVIEW")
    receipt = {
        "asset_id": candidate.get("asset_id"),
        "revision": candidate.get("revision"),
        "sha256": digest,
        "byte_length": len(content),
        "media_type": "video/mp4",
        "duration_seconds": round(duration, 3),
        "width": width,
        "height": height,
        "has_audio": has_audio,
        "decoded": True,
        "frame_fingerprints": frames,
        "flags": flags,
        "qa_version": "pinned-video-tools-adapter-v1",
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }
    return {
        "state": "review_required" if flags else "video_bytes_verified",
        "publishable": False,
        "receipt": receipt,
        "receipt_sha256": hashlib.sha256(_canonical(receipt).encode("utf-8")).hexdigest(),
    }


def _run_ffmpeg(arguments: list[str], *, timeout: int, allow_nonzero: bool = False):
    try:
        result = subprocess.run(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-hide_banner", *arguments],
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise MediaCandidateError("MEDIA_VIDEO_QA_FAILED") from error
    if result.returncode and not allow_nonzero:
        raise MediaCandidateError("MEDIA_VIDEO_QA_FAILED")
    return result


def _frame_fingerprints(path: Path, duration: float, timeout: int) -> list[str]:
    fingerprints = []
    for fraction in (0.1, 0.5, 0.9):
        result = _run_ffmpeg(
            [
                "-ss",
                str(duration * fraction),
                "-i",
                str(path),
                "-frames:v",
                "1",
                "-vf",
                "scale=9:8,format=rgb24",
                "-f",
                "rawvideo",
                "pipe:1",
            ],
            timeout=min(timeout, 30),
        )
        frame = result.stdout
        if not frame:
            frame = _run_ffmpeg(
                [
                    "-i",
                    str(path),
                    "-vf",
                    "scale=9:8,format=rgb24,reverse",
                    "-frames:v",
                    "1",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ],
                timeout=min(timeout, 30),
            ).stdout
        if len(frame) != 216:
            raise MediaCandidateError("MEDIA_VIDEO_FRAME_INVALID")
        gray = [sum(frame[index : index + 3]) // 3 for index in range(0, 216, 3)]
        bits = 0
        for y in range(8):
            for x in range(8):
                bits = (bits << 1) | int(gray[y * 9 + x] > gray[y * 9 + x + 1])
        rgb = [sum(frame[channel::3]) // 72 for channel in range(3)]
        fingerprints.append(f"{bits:016x}" + "".join(f"{value:02x}" for value in rgb))
    return fingerprints


def visually_similar_media(left: list[str], right: list[str], *, max_distance: int = 6) -> bool:
    """Compare three bounded visual fingerprints using the pinned 0.15.28 rule."""
    if (
        type(max_distance) is not int
        or not 0 <= max_distance <= 64
        or len(left) != 3
        or len(right) != 3
    ):
        raise MediaCandidateError("MEDIA_FINGERPRINT_INVALID")
    if any(
        not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{22}", value)
        for value in (*left, *right)
    ):
        raise MediaCandidateError("MEDIA_FINGERPRINT_INVALID")
    return all(
        (int(a[:16], 16) ^ int(b[:16], 16)).bit_count() <= max_distance
        and all(
            abs(int(a[index : index + 2], 16) - int(b[index : index + 2], 16)) <= 25
            for index in (16, 18, 20)
        )
        for a, b in zip(left, right, strict=True)
    )


def _canonical(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
