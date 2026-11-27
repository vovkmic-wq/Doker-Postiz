"""Package only tracked build inputs for the separate VM113 recipe staging directory."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import shlex
import subprocess
import tarfile


BASE = "sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971"
OPENCODE = "sha256:dcf3154b865cebabada2be65f02307f6b71cc6eec79593cca22d1c338ef78cc1"
PREFIX = "multifunctional-platform/profiles/"
DOCKERFILES = ("recipe-roles", "state-store", "job-api", "normalizer", "artifact-store")


def build(repo, commit, directory):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args])

    if (
        not re.fullmatch(r"[a-f0-9]{40}", commit)
        or git("rev-parse", commit + "^{commit}").decode().strip() != commit
    ):
        raise ValueError("RECIPE_FULL_COMMIT_REQUIRED")

    def contents(path):
        return git("show", commit + ":" + path)

    paths = {
        PREFIX + n
        for n in (
            "compose.recipe-roles.yaml",
            "Dockerfile.recipe-roles.dockerignore",
            "recipe_opencode_native.py",
            "compose.normalizer.yaml",
            "compose.job-api.yaml",
            "compose.artifact-store.yaml",
            "compose.state-store.yaml",
        )
    }
    paths.add("multifunctional-platform/deployment/e8/RECIPE_PREPARATION_ROLES.md")
    paths.add("multifunctional-platform/prompts/RECIPE_TRANSLATION_REVIEW.txt")
    for name in DOCKERFILES:
        path = PREFIX + "Dockerfile." + name
        paths.add(path)
        for line in contents(path).decode().splitlines():
            parts = shlex.split(line)
            if parts and parts[0] == "COPY":
                for src in parts[1:-1]:
                    if not re.fullmatch(
                        r"multifunctional-platform/(profiles|contracts|deployment)/[a-zA-Z0-9_.\-/]+", src
                    ) or ".." in src.split("/"):
                        raise ValueError("RECIPE_BUILD_SOURCE_UNEXPECTED")
                    paths.add(src)
    directory.mkdir(parents=True, exist_ok=False)
    archive = directory / "recipe-build.tar.gz"
    blobs = {p: contents(p) for p in sorted(paths)}
    manifest = {
        "commit": commit,
        "agent": "0.15.28",
        "editorial_base": BASE,
        "opencode_image": OPENCODE,
        "files": {p: sha256(v).hexdigest() for p, v in blobs.items()},
    }
    # Canonical tar headers and gzip timestamps make the archive independently reproducible.
    import gzip

    with (
        archive.open("xb") as output,
        gzip.GzipFile(fileobj=output, mode="wb", filename="", mtime=0) as compressed,
        tarfile.open(fileobj=compressed, mode="w|") as tar,
    ):
        for path, data in blobs.items():
            entry = tarfile.TarInfo(path)
            entry.mode = 0o444
            entry.size = len(data)
            tar.addfile(entry, BytesIO(data))
    manifest["archive_sha256"] = sha256(archive.read_bytes()).hexdigest()
    (directory / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf8"
    )
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = build(args.repo, args.commit, args.output)
    print(manifest["commit"], manifest["archive_sha256"], len(manifest["files"]))
