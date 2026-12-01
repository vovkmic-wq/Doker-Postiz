"""Start the pinned CPU llama.cpp router with two local models and one resident slot."""
import json
import os
from pathlib import Path
import sys

from llama_entry import verify


MODELS = {"qwen35-9b": "qwen35-9b", "qwen25-coder-7b": "ministral3-8b-abliterated-k2200"}
BINARY_SHA = "818dca8bacc7ca4958b54e03bd9e1969360b3567159e3e015318503e2b2cc616"


def model_directory(directory, artifacts):
    """Only the two verified GGUFs may be discovered by the router."""
    if {p.name for p in directory.iterdir()} != {alias + ".gguf" for alias in MODELS}:
        raise ValueError("LLAMA_ROUTER_UNEXPECTED_ASSET")
    for alias, key in MODELS.items():
        path = directory / (alias + ".gguf")
        pin = artifacts[key]
        if path.is_symlink() or not path.is_file() or path.stat().st_size != pin["size_bytes"]:
            raise ValueError("LLAMA_ROUTER_INVALID_ASSET")
        verify(path, pin["sha256"])


def main():
    threads = os.environ.get("LLAMA_ROUTER_CPUS", "2")
    if threads not in {"2", "4", "6"}:
        raise ValueError("LLAMA_ROUTER_CPU_BUDGET_INVALID")
    context_tokens = os.environ.get("LLAMA_ROUTER_CONTEXT_TOKENS", "4096")
    if context_tokens not in {"4096", "6144"}:
        raise ValueError("LLAMA_ROUTER_CONTEXT_BUDGET_INVALID")
    binary = Path("/runtime/llama-server")
    directory = Path("/models")
    verify(binary, BINARY_SHA)
    model_directory(directory, json.loads(Path("/opt/e2/models.lock.json").read_bytes())["artifacts"])
    # The binary is pinned and port 8083 is reachable only on the internal network.
    os.execv(binary, [str(binary), "--host", "0.0.0.0", "--port", "8083", "--models-dir", str(directory),  # noqa: S104, S606
                      "--models-max", "1", "--n-gpu-layers", "0", "--ctx-size", context_tokens,
                      "--batch-size", "128", "--ubatch-size", "32", "--threads", threads, "--parallel", "1",
                      "--sleep-idle-seconds", "10"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError):
        print("LLAMA_ROUTER_STARTUP_REJECTED", file=sys.stderr)
        sys.exit(78)
