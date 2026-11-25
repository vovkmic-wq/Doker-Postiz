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


def server_argv(binary, weights, alias, port):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", alias):
        raise ValueError("invalid model alias")
    if not re.fullmatch(r"[0-9]{1,5}", str(port)) or not 1024 <= int(port) <= 65535:
        raise ValueError("invalid model port")
    return [str(binary), "--model", str(weights), "--alias", alias,
            "--host", "0.0.0.0", "--port", str(port)]


def main():
    binary = Path("/artifacts/llama-server")
    weights = Path("/artifacts/model.gguf")
    try:
        verify(binary, os.environ.get("LLAMA_BINARY_SHA256", ""))
        verify(weights, os.environ.get("LLAMA_WEIGHTS_SHA256", ""))
    except (OSError, ValueError):
        print("LLAMA_ARTIFACTS_UNVERIFIED", file=sys.stderr)
        return 78
    try:
        argv = server_argv(binary, weights, os.environ["LLAMA_ALIAS"], os.environ["LLAMA_PORT"])
    except (KeyError, ValueError):
        print("LLAMA_LISTENER_CONFIG_INVALID", file=sys.stderr)
        return 78
    os.execv(binary, argv)


if __name__ == "__main__":
    raise SystemExit(main())
