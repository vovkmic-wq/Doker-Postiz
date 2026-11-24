"""Validate exact offline llama.cpp assets before starting the existing server."""

import hashlib
import os
from pathlib import Path
import re
import sys


def verify(path, expected):
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise ValueError("missing approved SHA-256")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("artifact SHA-256 mismatch")


def main():
    binary = Path("/artifacts/llama-server")
    weights = Path("/artifacts/model.gguf")
    try:
        verify(binary, os.environ.get("LLAMA_BINARY_SHA256", ""))
        verify(weights, os.environ.get("LLAMA_WEIGHTS_SHA256", ""))
    except (OSError, ValueError):
        print("LLAMA_ARTIFACTS_UNVERIFIED", file=sys.stderr)
        return 78
    os.execv(binary, [str(binary), "--model", str(weights), "--alias", os.environ["LLAMA_ALIAS"],
                      "--host", "127.0.0.1", "--port", "8083"])


if __name__ == "__main__":
    raise SystemExit(main())
