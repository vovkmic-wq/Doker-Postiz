"""Check every file entering the scratch runtime against the independently staged guest manifest."""

import hashlib
import json
from pathlib import Path


MANIFEST = "2e21e6cd7a685bd045c37435f8c1ebb4d60865afd5c8b796fec61054593e9fb7"


def verify(root, manifest, *, expected=MANIFEST):
    raw = manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("LANGUAGE_TOOL_MANIFEST_MISMATCH")
    doc = json.loads(raw)
    if doc["release"] != "6.6" or doc["ubuntu_jre"] != "21.0.12.1+1-1~24.04.4":
        raise ValueError("LANGUAGE_TOOL_RELEASE_MISMATCH")
    seen = set()
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("LANGUAGE_TOOL_ROOTFS_LINK")
        if path.is_dir():
            continue
        name = path.relative_to(root).as_posix()
        approved = doc["files"].get(name)
        if not path.is_file() or not approved:
            raise ValueError("LANGUAGE_TOOL_EXTRA_FILE")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != approved:
                raise ValueError("LANGUAGE_TOOL_FILE_CHANGED")
        seen.add(name)
    if seen != set(doc["files"]):
        raise ValueError("LANGUAGE_TOOL_MISSING_FILE")


if __name__ == "__main__":
    verify(Path("/verify/rootfs"), Path("/verify/language-tool.manifest.json"))
