"""Verify and extract only the pinned llama.cpp CPU runtime members."""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
import tempfile


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_approved_lock(lock_path):
    lock = json.loads(Path(lock_path).read_text(encoding="utf-8"))
    if not isinstance(lock, dict) or lock.get("approved_for_execution") is not True:
        raise ValueError("runtime artifact is not approved for execution")
    if (lock.get("attestation_verified") is not True
            or lock.get("release_tag_matches_attestation_source") is not True
            or not isinstance(lock.get("release_tag_commit"), str)
            or lock.get("release_tag_commit") != lock.get("attestation_source_commit")):
        raise ValueError("runtime provenance is not approved for execution")
    return lock


def safe_members(archive):
    with tarfile.open(archive, "r:gz") as package:
        members = package.getmembers()
        for member in members:
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] != "llama-b12711":
                raise ValueError("archive path is outside the pinned top-level directory")
            if not (member.isfile() or member.isdir() or member.issym()):
                raise ValueError("archive contains an unsupported file type")
            if member.issym():
                target = PurePosixPath(member.linkname)
                resolved = path.parent.joinpath(target)
                if target.is_absolute() or ".." in resolved.parts:
                    raise ValueError("archive symlink escapes the pinned directory")
        return members


def install(archive, libgomp_deb, lock_path, destination):
    lock = load_approved_lock(lock_path)
    if sha256(archive) != lock["artifact_sha256"]:
        raise ValueError("runtime archive SHA-256 mismatch")
    if sha256(libgomp_deb) != lock["libgomp_deb_sha256"]:
        raise ValueError("libgomp Debian package SHA-256 mismatch")
    members = safe_members(archive)
    expected = lock["runtime_files_sha256"]
    destination.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="llama-runtime-") as temporary:
        temporary = Path(temporary)
        with tarfile.open(archive, "r:gz") as package:
            package.extractall(temporary, members=members, filter="data")
        source = Path(temporary) / "llama-b12711"
        for name, digest in expected.items():
            path = source / name
            if not path.is_file() or path.is_symlink() or sha256(path) != digest:
                raise ValueError(f"runtime member hash mismatch: {name}")
            shutil.copy2(path, destination / name)
        for path in source.iterdir():
            if path.is_symlink() and (path.name.startswith("lib") and ".so" in path.name):
                target = (path.parent / os.readlink(path)).resolve()
                if not target.is_relative_to(source.resolve()) or not target.is_file():
                    raise ValueError("runtime library link is broken or escapes archive")
                (destination / path.name).symlink_to(os.readlink(path))
        license_file = source / "LICENSE"
        if not license_file.is_file():
            raise ValueError("runtime license file is missing")
        shutil.copy2(license_file, destination / "LICENSE")
        extracted = temporary / "libgomp-package"
        subprocess.run(["dpkg-deb", "-x", str(libgomp_deb), str(extracted)],
                       check=True, capture_output=True, timeout=30)
        libgomp = extracted / "usr/lib/x86_64-linux-gnu/libgomp.so.1.0.0"
        if not libgomp.is_file() or sha256(libgomp) != lock["libgomp_sha256"]:
            raise ValueError("libgomp runtime member SHA-256 mismatch")
        shutil.copy2(libgomp, destination / libgomp.name)
        (destination / "libgomp.so.1").symlink_to(libgomp.name)
    env = {**os.environ, "LD_LIBRARY_PATH": str(destination)}
    result = subprocess.run(["ldd", str(destination / "llama-server")],
                            text=True, capture_output=True, env=env, check=True, timeout=30)
    missing = [line.strip() for line in result.stdout.splitlines() if "not found" in line]
    if missing:
        raise ValueError("runtime has unresolved shared libraries: " + ", ".join(missing))
    return len(expected)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-lock", action="store_true")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--libgomp-deb", type=Path)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    if args.check_lock:
        lock = load_approved_lock(args.lock)
        print(json.dumps({"approved_for_execution": True,
                          "release_tag": lock["release_tag"]}, sort_keys=True))
        return
    if args.archive is None or args.libgomp_deb is None or args.destination is None:
        parser.error("--archive, --libgomp-deb and --destination are required")
    count = install(args.archive, args.libgomp_deb, args.lock, args.destination)
    print(json.dumps({"runtime": "llama.cpp-cpu-b12711", "pinned_files": count,
                      "dynamic_dependencies": "resolved", "inference_performed": False}))


if __name__ == "__main__":
    main()
