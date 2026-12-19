"""Prepare a self-contained, network-isolated native generation check for VM113."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile

from prepare_context import SOURCE_SHA256


def prepare(source, output, opencode_image):
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", opencode_image):
        raise ValueError("OPENCODE_IMAGE_ID_REQUIRED")
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SOURCE_SHA256:
            raise ValueError("OPENCODE_PACKAGE_SOURCE_MISMATCH")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            template = archive.read("config/opencode.example.json")
    output.mkdir(mode=0o700, exist_ok=False)
    for alias in ("qwen35-9b", "qwen25-coder-7b"):
        config = json.loads(template)
        config["model"] = "proxmox/" + alias
        provider = config["providers"]["proxmox"]
        provider["settings"] = {"baseURL": "http://127.0.0.1:8083/v1"}
        provider["models"] = {alias: provider["models"][alias]}
        provider["models"][alias]["body"] = {"max_tokens": 64, "temperature": 0,
                                              "chat_template_kwargs": {"enable_thinking": False}}
        (output / f"model-config-{alias}.json").write_bytes(json.dumps(config).encode())
    (output / "image-id").write_bytes((opencode_image + "\n").encode("ascii"))
    for name in ("check_generation.py", "probe_opencode.py", "run_generation.sh"):
        (output / name).write_bytes((Path(__file__).parent / name).read_bytes().replace(b"\r\n", b"\n"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--opencode-image", required=True)
    args = parser.parse_args()
    prepare(args.source, args.output, args.opencode_image)
