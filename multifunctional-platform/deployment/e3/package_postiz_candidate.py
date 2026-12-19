"""Create a tracked-source-only, hash-receipted Postiz 2.26.0 VM113 bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any


PROJECT_ROOT = Path(__file__).absolute().parents[3]
SAFE_OUTPUT_ROOT = PROJECT_ROOT / "data" / "check-runs"
UPSTREAM_COMMIT = "132859f32d854830ce44b509da87409c3ec10a77"
SUPPORT_FILES = (
    "build-production-image.cjs",
    "patch-production-backend.cjs",
    "patch-production-frontend.cjs",
    "production-origin.cjs",
    "fixtures/production-backend-main.upstream.ts",
    "fixtures/production-next.config.upstream.cjs",
    "migrations/2.26.0/001_add_timezone_name.sql",
    "migrations/2.26.0/verify_timezone_and_indexes.sql",
    "migrations/2.26.0/run_disposable_migration.py",
    "migrations/2.26.0/disposable-migration-receipt.schema.json",
    "migrations/2.26.0/disposable-target-identity.schema.json",
)


def _run(args: list[str], *, cwd: Path | None = None) -> str:
    result = subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)
    return result.stdout.strip()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_reparse_point(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _check_output_path(path: Path) -> None:
    try:
        parts = path.relative_to(PROJECT_ROOT).parts
    except ValueError as exc:
        raise ValueError("E3_BUNDLE_OUTPUT_OUTSIDE_IGNORED_DATA") from exc
    current = PROJECT_ROOT
    if _is_reparse_point(current):
        raise ValueError("E3_BUNDLE_OUTPUT_PATH_INVALID")
    for part in parts:
        current /= part
        if _is_reparse_point(current):
            raise ValueError("E3_BUNDLE_OUTPUT_PATH_INVALID")


def _git_show(commit: str, relative_path: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(PROJECT_ROOT), "show", f"{commit}:{relative_path}"],
        check=True,
        capture_output=True,
    ).stdout


def _source_files(dockerfile: str) -> list[str]:
    names = set(SUPPORT_FILES)
    for line in dockerfile.splitlines():
        parts = line.split()
        if not parts or parts[0] != "COPY":
            continue
        if len(parts) < 3:
            raise ValueError("E3_BUNDLE_DOCKER_COPY_INVALID")
        for name in parts[1:-1]:
            candidate = PurePosixPath(name)
            if candidate.is_absolute() or ".." in candidate.parts or "\\" in name:
                raise ValueError("E3_BUNDLE_DOCKER_COPY_PATH_INVALID")
            names.add(candidate.as_posix())
    names.add("Dockerfile.production")
    return sorted(names)


def _committed_source_files(project_commit: str) -> list[str]:
    dockerfile = _git_show(project_commit, "deployment/postiz-max/Dockerfile.production").decode("utf-8")
    return _source_files(dockerfile)


def _checked_source_root(source_root: Path) -> str:
    root = source_root.resolve(strict=True)
    commit = _run(["git", "-C", str(root), "rev-parse", "HEAD"])
    if commit != UPSTREAM_COMMIT:
        raise ValueError("E3_BUNDLE_UPSTREAM_REVISION_MISMATCH")
    dirty = _run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=normal"])
    if dirty:
        raise ValueError("E3_BUNDLE_UPSTREAM_SOURCE_DIRTY")
    return commit


def _populate_bundle(
    source_root: Path, source_commit: str, destination: Path, project_commit: str,
) -> dict[str, Any]:
    adapter_names = _committed_source_files(project_commit)
    package_name = "postiz-e3-2.26.0-" + UPSTREAM_COMMIT[:12]
    with tempfile.TemporaryDirectory(prefix="postiz-e3-package-", dir=destination.parent) as temporary:
        stage = Path(temporary)
        package_root = stage / package_name
        adapter_root = package_root / "adapter"
        adapter_root.mkdir(parents=True)
        for name in adapter_names:
            output_path = adapter_root / Path(*PurePosixPath(name).parts)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(_git_show(project_commit, f"deployment/postiz-max/{name}"))

        source_output = package_root / "source"
        _run([
            "git", "clone", "--depth", "1", "--branch", "v2.26.0", "--no-local",
            str(source_root.resolve(strict=True)), str(source_output),
        ])
        _run(["git", "-C", str(source_output), "remote", "set-url", "origin", "https://github.com/gitroomhq/postiz-app.git"])
        if _run(["git", "-C", str(source_output), "rev-parse", "HEAD"]) != source_commit:
            raise ValueError("E3_BUNDLE_SOURCE_COPY_MISMATCH")
        for path in source_output.rglob("*"):
            if path.is_symlink():
                try:
                    path.resolve(strict=True).relative_to(source_output.resolve())
                except (OSError, ValueError) as exc:
                    raise ValueError("E3_BUNDLE_SOURCE_SYMLINK_INVALID") from exc
            lowered = path.name.lower()
            if (lowered == ".env" or lowered.startswith(".env.") and lowered not in {
                ".env.example", ".env.template", ".env.sample", ".env.dist",
            } or lowered in {
                "credentials.json", "secrets.json", "id_rsa", "id_ed25519",
            }):
                raise ValueError("E3_BUNDLE_PRIVATE_FILE_REJECTED")
            if lowered == ".npmrc":
                for line in path.read_text(encoding="utf-8").splitlines():
                    setting = line.split("=", 1)[0].strip().lower()
                    if any(secret_key in setting for secret_key in ("auth", "password", "username", "email", "token")):
                        raise ValueError("E3_BUNDLE_PRIVATE_FILE_REJECTED")

        hashes = {f"adapter/{name}": _sha256(adapter_root / Path(*PurePosixPath(name).parts)) for name in adapter_names}
        manifest = {
            "schema": "postiz-e3-vm113-build-bundle/v1",
            "project_head": project_commit,
            "postiz_version": "2.26.0",
            "postiz_source_commit": source_commit,
            "postiz_amd64_image": "ghcr.io/gitroomhq/postiz-app@sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395",
            "adapter_files": hashes,
            "runtime_eligible": False,
            "private_runtime_files_included": False,
        }
        (package_root / "bundle-manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        archive_path = stage / f"{package_name}.tar.xz"
        with tarfile.open(archive_path, mode="w:xz", format=tarfile.PAX_FORMAT) as archive:
            archive.add(package_root, arcname=package_name, recursive=True)
        receipt = {
            **manifest,
            "archive_file": archive_path.name,
            "archive_bytes": archive_path.stat().st_size,
            "archive_sha256": _sha256(archive_path),
        }
        receipt_bytes = (json.dumps(receipt, indent=2) + "\n").encode("utf-8")
        receipt_path = stage / "bundle-receipt.json"
        receipt_path.write_bytes(receipt_bytes)
        ready_digest = hashlib.sha256(receipt_bytes).hexdigest()
        ready_path = stage / "READY"
        ready_path.write_text(ready_digest + "\n", encoding="ascii", newline="\n")
        archive_path.rename(destination / archive_path.name)
        receipt_path.rename(destination / receipt_path.name)
        ready_path.rename(destination / ready_path.name)

    return {**receipt, "bundle_directory": str(destination), "ready_receipt_sha256": ready_digest}


def create_bundle(source_root: Path, output: Path) -> dict[str, Any]:
    source_commit = _checked_source_root(source_root)
    destination = output if output.is_absolute() else PROJECT_ROOT / output
    destination = destination.absolute()
    try:
        destination.relative_to(SAFE_OUTPUT_ROOT)
    except ValueError as exc:
        raise ValueError("E3_BUNDLE_OUTPUT_OUTSIDE_IGNORED_DATA") from exc
    _check_output_path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    _check_output_path(destination)
    try:
        destination.mkdir(exist_ok=False)
    except FileExistsError as exc:
        raise ValueError("E3_BUNDLE_OUTPUT_ALREADY_EXISTS") from exc
    _check_output_path(destination)
    try:
        project_commit = _run(["git", "-C", str(PROJECT_ROOT), "rev-parse", "--verify", "HEAD^{commit}"])
        return _populate_bundle(source_root, source_commit, destination, project_commit)
    except Exception:
        # A directory without READY is incomplete. Keep nonempty evidence for
        # inspection; remove only the empty reservation created by this run.
        if destination.exists() and not any(destination.iterdir()):
            destination.rmdir()
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(create_bundle(args.source_root, args.output), separators=(",", ":")))
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        code = str(exc) if str(exc).startswith("E3_BUNDLE_") else "E3_BUNDLE_FAILED"
        print(json.dumps({"state": "blocked", "reason": code}, separators=(",", ":")))
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
