"""Synthetic MP4 byte QA adapted from pinned 0.15.28 tests and tools."""

import hashlib
import subprocess

import imageio_ffmpeg
import pytest

from media_candidate_gate import MediaCandidateError
from media_video_qa import verify_video_bytes, visually_similar_media


def make_video(path):
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=192x192:rate=8",
            "-frames:v",
            "9",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
        timeout=30,
    )
    return path.read_bytes()


def candidate(content, **changes):
    value = {
        "asset_id": "synthetic-video-1",
        "revision": 1,
        "sha256": hashlib.sha256(content).hexdigest(),
        "byte_length": len(content),
        "media_type": "video/mp4",
        "duration_seconds": None,
    }
    value.update(changes)
    return value


def test_short_synthetic_mp4_is_decoded_and_returns_three_frame_fingerprints(tmp_path):
    content = make_video(tmp_path / "synthetic.mp4")

    result = verify_video_bytes(candidate(content), content, min_width=160, min_height=160)

    assert result["state"] == "video_bytes_verified"
    assert result["publishable"] is False
    assert result["receipt"]["decoded"] is True
    assert result["receipt"]["width"] == 192
    assert result["receipt"]["height"] == 192
    assert len(result["receipt"]["frame_fingerprints"]) == 3
    assert result["receipt"]["sha256"] == hashlib.sha256(content).hexdigest()


def test_pinned_visual_fingerprints_detect_duplicates_and_validate_shape():
    fingerprint = "0123456789abcdef102030"
    similar = "0123456789abcdef112030"
    different = "ffffffffffffffffffffff"

    assert visually_similar_media([fingerprint] * 3, [similar] * 3)
    assert not visually_similar_media([fingerprint] * 3, [different] * 3)
    with pytest.raises(MediaCandidateError, match="MEDIA_FINGERPRINT_INVALID"):
        visually_similar_media(["invalid"], [fingerprint] * 3)


def test_hash_and_size_are_checked_before_ffmpeg(tmp_path):
    content = make_video(tmp_path / "synthetic.mp4")

    with pytest.raises(MediaCandidateError, match="MEDIA_HASH_MISMATCH"):
        verify_video_bytes(candidate(content, sha256="0" * 64), content)
    with pytest.raises(MediaCandidateError, match="MEDIA_SIZE_MISMATCH"):
        verify_video_bytes(candidate(content, byte_length=len(content) + 1), content)


def test_duration_resolution_and_audio_policy_fail_closed(tmp_path):
    content = make_video(tmp_path / "synthetic.mp4")

    with pytest.raises(MediaCandidateError, match="MEDIA_DURATION_REJECTED"):
        verify_video_bytes(candidate(content), content, max_duration_seconds=1)
    with pytest.raises(MediaCandidateError, match="MEDIA_DIMENSIONS_REJECTED"):
        verify_video_bytes(candidate(content), content, min_width=256)
    with pytest.raises(MediaCandidateError, match="MEDIA_AUDIO_REQUIRED"):
        verify_video_bytes(candidate(content), content, require_audio=True)
