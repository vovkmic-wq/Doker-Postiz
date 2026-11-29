"""Assemble a pinned, offline OpenCode 2.4.2 candidate context; never run it."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile


HERE = Path(__file__).resolve().parent
LOCK = json.loads((HERE / "runtime.lock.json").read_bytes())


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _sha512(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha512").hexdigest()


def assemble(source: Path, package: Path, output: Path) -> None:
    if _sha256(source) != LOCK["source_snapshot_sha256"]:
        raise ValueError("OPENCODE_CANDIDATE_SOURCE_MISMATCH")
    if _sha512(package) != LOCK["npm_sha512"]:
        raise ValueError("OPENCODE_CANDIDATE_TARBALL_MISMATCH")
    with zipfile.ZipFile(source) as archive:
        wrapper = archive.read("scripts/serve_opencode.py")
    if hashlib.sha256(wrapper).hexdigest() != LOCK["wrapper_sha256"]:
        raise ValueError("OPENCODE_CANDIDATE_WRAPPER_MISMATCH")
    dockerfile = (HERE / "Dockerfile").read_bytes()
    if hashlib.sha256(dockerfile).hexdigest() != LOCK["dockerfile_sha256"]:
        raise ValueError("OPENCODE_CANDIDATE_DOCKERFILE_MISMATCH")
    dockerignore = (HERE / "Dockerfile.dockerignore").read_bytes()
    if hashlib.sha256(dockerignore).hexdigest() != LOCK["dockerignore_sha256"]:
        raise ValueError("OPENCODE_CANDIDATE_DOCKERIGNORE_MISMATCH")
    output.mkdir(parents=False, exist_ok=False)
    try:
        shutil.copyfile(package, output / "baseline.tgz")
        (output / "serve_opencode.py").write_bytes(wrapper)
        (output / "Dockerfile").write_bytes(dockerfile)
        (output / ".dockerignore").write_bytes(dockerignore)
        shutil.copyfile(HERE / "runtime.lock.json", output / "runtime.lock.json")
        if _sha512(output / "baseline.tgz") != LOCK["npm_sha512"]:
            raise ValueError("OPENCODE_CANDIDATE_COPY_MISMATCH")
    except Exception:
        shutil.rmtree(output)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    assemble(args.source, args.package, args.output)


if __name__ == "__main__":
    main()
