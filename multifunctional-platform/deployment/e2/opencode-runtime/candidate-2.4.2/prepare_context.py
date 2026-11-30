"""Assemble a pinned, offline OpenCode 2.4.2 candidate context; never run it."""

import argparse
import base64
import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent
LOCK = json.loads((HERE / "runtime.lock.json").read_bytes())
SMOKE_ASSETS = {
    "candidate-opencode.json": "smoke_config_sha256",
    "probe_candidate.py": "smoke_probe_sha256",
    "run_candidate_smoke.sh": "smoke_runner_sha256",
    "verify_build_receipt.py": "smoke_receipt_verifier_sha256",
}


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _sha512(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha512").hexdigest()


def _verify_binary_member(package: Path) -> None:
    try:
        with tarfile.open(package, "r:gz") as archive:
            metadata = [item for item in archive.getmembers() if item.name == "package/package.json"]
            if len(metadata) != 1 or not metadata[0].isfile():
                raise ValueError("OPENCODE_CANDIDATE_PACKAGE_METADATA_INVALID")
            with archive.extractfile(metadata[0]) as stream:
                package_metadata = json.load(stream)
            if not isinstance(package_metadata, dict):
                raise ValueError("OPENCODE_CANDIDATE_PACKAGE_METADATA_INVALID")
            members = [item for item in archive.getmembers() if item.name == "package/bin/opencode"]
            if len(members) != 1 or not members[0].isfile():
                raise ValueError("OPENCODE_CANDIDATE_BINARY_MEMBER_INVALID")
            with archive.extractfile(members[0]) as stream:
                digest = hashlib.sha256()
                header = stream.read(20)
                digest.update(header)
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
    except (EOFError, KeyError, OSError, tarfile.TarError) as exc:
        raise ValueError("OPENCODE_CANDIDATE_BINARY_ARCHIVE_INVALID") from exc
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
        raise ValueError("OPENCODE_CANDIDATE_PACKAGE_METADATA_INVALID") from exc

    expected_integrity = "sha512-" + base64.b64encode(bytes.fromhex(LOCK["npm_sha512"])).decode("ascii")
    if LOCK.get("npm_integrity") != expected_integrity:
        raise ValueError("OPENCODE_CANDIDATE_NPM_INTEGRITY_PIN_MISMATCH")
    if (
        package_metadata.get("name") != LOCK.get("npm_package")
        or package_metadata.get("version") != LOCK.get("opencode_version")
        or package_metadata.get("os") != ["linux"]
        or package_metadata.get("cpu") != ["x64"]
    ):
        raise ValueError("OPENCODE_CANDIDATE_PACKAGE_METADATA_MISMATCH")

    if digest.hexdigest() != LOCK["binary_sha256"]:
        raise ValueError("OPENCODE_CANDIDATE_BINARY_MISMATCH")
    if (len(header) != 20 or header[:4] != b"\x7fELF" or header[4] != 2 or header[5] != 1
            or int.from_bytes(header[18:20], "little") != 62):
        raise ValueError("OPENCODE_CANDIDATE_BINARY_ARCHITECTURE_INVALID")


def _rename_directory_no_replace(source: Path, destination: Path) -> None:
    if os.name == "nt":
        # Windows rename fails when the destination exists.
        os.rename(source, destination)
        return
    if sys.platform.startswith("linux"):
        libc = ctypes.CDLL(None, use_errno=True)
        renameat2 = getattr(libc, "renameat2", None)
        if renameat2 is None:
            raise OSError("OPENCODE_CANDIDATE_NO_REPLACE_RENAME_UNAVAILABLE")
        renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        renameat2.restype = ctypes.c_int
        result = renameat2(-100, os.fsencode(source), -100, os.fsencode(destination), 1)
        if result == 0:
            return
        error = ctypes.get_errno()
        if error in (errno.EEXIST, errno.ENOTEMPTY):
            raise FileExistsError(error, os.strerror(error), str(destination))
        raise OSError(error, os.strerror(error), str(destination))
    raise OSError("OPENCODE_CANDIDATE_NO_REPLACE_RENAME_UNSUPPORTED")


def assemble(source: Path, package: Path, output: Path) -> None:
    if _sha256(source) != LOCK["source_snapshot_sha256"]:
        raise ValueError("OPENCODE_CANDIDATE_SOURCE_MISMATCH")
    if _sha512(package) != LOCK["npm_sha512"]:
        raise ValueError("OPENCODE_CANDIDATE_TARBALL_MISMATCH")
    _verify_binary_member(package)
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
    smoke_assets = {}
    for name, lock_key in SMOKE_ASSETS.items():
        asset = (HERE / name).read_bytes()
        if hashlib.sha256(asset).hexdigest() != LOCK[lock_key]:
            raise ValueError("OPENCODE_CANDIDATE_SMOKE_ASSET_MISMATCH")
        smoke_assets[name] = asset
    if os.path.lexists(output):
        raise FileExistsError("OPENCODE_CANDIDATE_OUTPUT_EXISTS")
    publish_lock = output.with_name(f".{output.name}.publish.lock")
    try:
        lock_fd = os.open(publish_lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise FileExistsError("OPENCODE_CANDIDATE_OUTPUT_LOCKED") from exc
    os.close(lock_fd)
    staging = None
    try:
        if os.path.lexists(output):
            raise FileExistsError("OPENCODE_CANDIDATE_OUTPUT_EXISTS")
        staging = Path(tempfile.mkdtemp(prefix=f".{output.name}.", dir=output.parent))
        shutil.copyfile(package, staging / "baseline.tgz")
        (staging / "serve_opencode.py").write_bytes(wrapper)
        (staging / "Dockerfile").write_bytes(dockerfile)
        (staging / ".dockerignore").write_bytes(dockerignore)
        shutil.copyfile(HERE / "runtime.lock.json", staging / "runtime.lock.json")
        for name, asset in smoke_assets.items():
            (staging / name).write_bytes(asset)
        if _sha512(staging / "baseline.tgz") != LOCK["npm_sha512"]:
            raise ValueError("OPENCODE_CANDIDATE_COPY_MISMATCH")
        _verify_binary_member(staging / "baseline.tgz")
        for name, lock_key in SMOKE_ASSETS.items():
            if _sha256(staging / name) != LOCK[lock_key]:
                raise ValueError("OPENCODE_CANDIDATE_SMOKE_COPY_MISMATCH")
        if os.path.lexists(output):
            raise FileExistsError("OPENCODE_CANDIDATE_OUTPUT_EXISTS")
        _rename_directory_no_replace(staging, output)
    except BaseException:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        try:
            os.unlink(publish_lock)
        except FileNotFoundError:
            pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    assemble(args.source, args.package, args.output)


if __name__ == "__main__":
    main()
