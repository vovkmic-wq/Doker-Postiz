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


def _bounded_integer(value, name, minimum, maximum):
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]+", str(value)):
        raise ValueError(f"invalid {name}")
    number = int(value)
    if not minimum <= number <= maximum:
        raise ValueError(f"invalid {name}")
    return number


def server_argv(binary, weights, alias, port, *, threads=2, context=512,
                batch=128, ubatch=32):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", alias):
        raise ValueError("invalid model alias")
    if not re.fullmatch(r"[0-9]{1,5}", str(port)) or not 1024 <= int(port) <= 65535:
        raise ValueError("invalid model port")
    threads = _bounded_integer(threads, "thread count", 1, 32)
    context = _bounded_integer(context, "context size", 128, 32768)
    batch = _bounded_integer(batch, "batch size", 1, 4096)
    ubatch = _bounded_integer(ubatch, "micro-batch size", 1, batch)
    return [str(binary), "--model", str(weights), "--alias", alias,
            "--host", "0.0.0.0", "--port", str(port),  # noqa: S104 - private AI Docker network only
            "--threads", str(threads), "--ctx-size", str(context),
            "--batch-size", str(batch), "--ubatch-size", str(ubatch),
            "--n-gpu-layers", "0", "--parallel", "1"]


def main():
    binary = Path("/runtime/llama-server")
    weights = Path("/artifacts/model.gguf")
    try:
        verify(binary, os.environ.get("LLAMA_BINARY_SHA256", ""))
        verify(weights, os.environ.get("LLAMA_WEIGHTS_SHA256", ""))
    except (OSError, ValueError):
        print("LLAMA_ARTIFACTS_UNVERIFIED", file=sys.stderr)
        return 78
    try:
        argv = server_argv(
            binary, weights, os.environ["LLAMA_ALIAS"], os.environ["LLAMA_PORT"],
            threads=os.environ.get("LLAMA_THREADS", "2"),
            context=os.environ.get("LLAMA_CONTEXT_SIZE", "512"),
            batch=os.environ.get("LLAMA_BATCH_SIZE", "128"),
            ubatch=os.environ.get("LLAMA_UBATCH_SIZE", "32"),
        )
    except (KeyError, ValueError):
        print("LLAMA_LISTENER_CONFIG_INVALID", file=sys.stderr)
        return 78
    os.execv(binary, argv)  # noqa: S606 - direct process replacement, no shell


if __name__ == "__main__":
    raise SystemExit(main())
