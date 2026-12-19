"""Assemble the small offline Docker context from the accepted wheel source and npm tarball."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import zipfile


SOURCE_SHA256 = "7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab"
PACKAGE = "node_modules/@opencode/cli-linux-x64-baseline"
ARCHIVE = "cli-linux-x64-baseline-2.0.17.tgz"


def assemble(source, package, output):
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SOURCE_SHA256:
            raise ValueError("OPENCODE_PACKAGE_SOURCE_MISMATCH")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            lock = json.loads(archive.read("package-lock.json"))["packages"][PACKAGE]
            wrapper = archive.read("scripts/serve_opencode.py")
    if lock["version"] != "2.0.17":
        raise ValueError("OPENCODE_VERSION_MISMATCH")
    with package.open("rb") as stream:
        integrity = "sha512-" + base64.b64encode(hashlib.file_digest(stream, "sha512").digest()).decode()
        if integrity != lock["integrity"]:
            raise ValueError("OPENCODE_TARBALL_MISMATCH")
        output.mkdir(parents=False, exist_ok=False)
        stream.seek(0)
        with (output / ARCHIVE).open("xb") as target:
            shutil.copyfileobj(stream, target)
    (output / "serve_opencode.py").write_bytes(wrapper)
    recipe = Path(__file__).resolve().parent
    (output / "Dockerfile").write_bytes((recipe / "Dockerfile").read_bytes().replace(b"\r\n", b"\n"))
    # Both legacy Docker and BuildKit must exclude private runtime/ and evidence.
    (output / ".dockerignore").write_bytes((recipe / "Dockerfile.dockerignore").read_bytes().replace(b"\r\n", b"\n"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "package", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    assemble(args.source, args.package, args.output)


if __name__ == "__main__":
    main()
