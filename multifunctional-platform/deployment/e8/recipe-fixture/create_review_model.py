"""Create the dedicated one-slot review model for a VM113 recipe fixture."""

import argparse
import json
from pathlib import Path
import re
import subprocess

IMAGE = "sha256:22db9ee2c672f50447a19b1792f7bd0ac64f4d9ef86c7197664efd2a9cdb4f46"
SERVER_SHA256 = "818dca8bacc7ca4958b54e03bd9e1969360b3567159e3e015318503e2b2cc616"
MODEL_SHA256 = "be5068ea6a5f25a1ec62020d24eafff994b9e75cf893406c375dd1f151a49c3e"


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def create(root, weights):
    root = root.resolve(strict=True)
    manifest = json.loads((root / "manifest.json").read_bytes())
    if manifest["agent"] != "0.15.28" or not re.fullmatch(r"[0-9a-f]{40}", manifest["commit"]):
        raise ValueError("RECIPE_BUILD_RECEIPT_REQUIRED")
    if weights.is_symlink() or not weights.is_file() or weights.stat().st_size != 5198387680:
        raise ValueError("RECIPE_REVIEW_WEIGHTS_INVALID")
    prefix = "e8_recipe_" + manifest["commit"][:7]
    network = prefix + "_ministral"
    (net,) = json.loads(docker("network", "inspect", network))
    if not net["Internal"] or net["Labels"].get("recipe.fixture") != root.name or net["Containers"]:
        raise ValueError("RECIPE_REVIEW_DEDICATED_NETWORK_REQUIRED")
    container = docker(
        "create",
        "--pull",
        "never",
        "--name",
        prefix + "_ministral_8192",
        "--label",
        "recipe.fixture=" + root.name,
        "--network",
        network,
        "--network-alias",
        "ministral",
        "--memory",
        "7g",
        "--memory-swap",
        "7g",
        "--cpus",
        "2",
        "--init",
        "--read-only",
        "--user",
        "10001:10001",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "128",
        "--tmpfs",
        "/tmp:rw,mode=1777,size=64m",
        "--mount",
        f"type=bind,src={weights.resolve(strict=True)},dst=/artifacts/model.gguf,readonly",
        "-e",
        "LLAMA_ALIAS=qwen25-coder-7b",
        "-e",
        "LLAMA_THREADS=2",
        "-e",
        "LLAMA_PORT=8083",
        "-e",
        "LLAMA_CONTEXT_SIZE=8192",
        "-e",
        "LLAMA_BINARY_SHA256=" + SERVER_SHA256,
        "-e",
        "LLAMA_WEIGHTS_SHA256=" + MODEL_SHA256,
        IMAGE,
    )
    (item,) = json.loads(docker("inspect", container))
    if (
        item["State"]["Status"] != "created"
        or item["Image"] != IMAGE
        or item["Config"]["Entrypoint"] != ["/opt/venv/bin/python", "/opt/e2/llama_entry.py"]
        or set(item["NetworkSettings"]["Networks"]) != {network}
        or item["Mounts"][0]["RW"]
        or item["HostConfig"]["PortBindings"]
    ):
        raise ValueError("RECIPE_REVIEW_CONTAINER_UNVERIFIED")
    print(json.dumps({"container": container, "network": network, "state": "created", "context": 8192}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("weights", type=Path)
    args = parser.parse_args()
    create(args.root, args.weights)
