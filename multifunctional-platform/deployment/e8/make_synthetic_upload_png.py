"""Create a deterministic, private two-by-two PNG for isolated upload acceptance."""

from __future__ import annotations

import argparse
import binascii
import hashlib
import json
import os
import stat
import struct
import zlib
from pathlib import Path


def _chunk(kind: bytes, payload: bytes) -> bytes:
    checksum = binascii.crc32(kind + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", checksum)


def png_bytes() -> bytes:
    width = height = 2
    rows = (
        b"\x00\xff\x00\xff\xff\x00\x00\xff\xff",
        b"\x00\x00\x00\xff\xff\xff\xff\xff\xff",
    )
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(b"".join(rows), level=9))
        + _chunk(b"IEND", b"")
    )


def create(path: Path) -> dict:
    if not path.is_absolute() or path.exists() or path.is_symlink():
        raise ValueError("E8_PNG_DESTINATION_NOT_ABSENT")
    data = png_bytes()
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(path, 0o600)
    mode = stat.S_IMODE(path.stat().st_mode)
    if os.name == "posix" and mode != 0o600:
        raise ValueError("E8_PNG_MODE_MISMATCH")
    return {
        "schema": "e8-synthetic-png/v1",
        "width": 2,
        "height": 2,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "mode": format(mode, "04o"),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(create(args.destination), sort_keys=True, separators=(",", ":")))
    except Exception as exc:
        code = str(exc) if isinstance(exc, ValueError) else "E8_PNG_CREATE_FAILED"
        print(json.dumps({"schema": "e8-synthetic-png/v1", "state": "failed", "code": code}))
        raise SystemExit(1) from None
