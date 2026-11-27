"""Verify historical reuse proofs against the final clean source checkout.

Component ``source`` maps are immutable historical evidence.  This verifier
checks the final source state without rewriting those records.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any


def _sha256(data: bytes) -> str:
    # Git and release archives use LF; Windows checkouts may materialize CRLF.
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _git_head(root: Path) -> str:
    return subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
    ).strip()


def _is_clean(root: Path) -> bool:
    return not subprocess.check_output(
        ["git", "-C", str(root), "status", "--porcelain"], text=True
    ).strip()


def _source_location(
    logical_path: str, root: Path, source_zip: zipfile.ZipFile, aliases: dict[str, str]
) -> tuple[str, bytes] | None:
    for prefix, replacement in aliases.items():
        if logical_path.startswith(prefix):
            logical_path = replacement + logical_path[len(prefix) :]
            break
    if logical_path.startswith("src/max_postiz_agent/"):
        try:
            return "package_bundle", source_zip.read(logical_path)
        except KeyError:
            return None
    target = root.joinpath(*PurePosixPath(logical_path).parts)
    if target.is_file():
        return "release_checkout", target.read_bytes()
    return None


def verify_matrix(
    manifest_path: Path,
    release_root: Path,
    source_bundle_path: Path,
    *,
    require_clean: bool = True,
) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    matrix = manifest["current_source_matrix"]
    root = release_root.resolve()
    if _git_head(root) != matrix["release_git_head"]:
        raise ValueError("release checkout commit differs from pinned matrix")
    if require_clean and not _is_clean(root):
        raise ValueError("release checkout is not clean")

    archive_bytes = source_bundle_path.read_bytes()
    archive_hash = hashlib.sha256(archive_bytes).hexdigest()
    if archive_hash != matrix["source_bundle_sha256"]:
        raise ValueError("source bundle SHA-256 differs from pinned matrix")
    with zipfile.ZipFile(source_bundle_path) as source_zip:
        package_version = re.search(
            r'(?m)^version\s*=\s*["\']([^"\']+)',
            source_zip.read("pyproject.toml").decode("utf-8"),
        )
        if package_version is None or package_version.group(1) != matrix["package_version"]:
            raise ValueError("source bundle package version differs from pinned matrix")

        historical: dict[str, set[str]] = {}
        for component in manifest["components"]:
            for logical_path, digest in component.get("source", {}).items():
                historical.setdefault(logical_path, set()).add(digest)

        overrides = matrix["final_overrides"]
        evidence = set(matrix["historical_evidence_paths"])
        metadata = set(matrix["metadata_keys"])
        aliases = matrix["path_aliases"]
        checked = {"release_checkout": 0, "package_bundle": 0}
        for logical_path, old_hashes in historical.items():
            if logical_path in evidence or logical_path in metadata:
                continue
            located = _source_location(logical_path, root, source_zip, aliases)
            if located is None:
                raise ValueError(f"source path is neither current source nor classified: {logical_path}")
            origin, data = located
            current_hash = _sha256(data)
            entry = overrides.get(logical_path)
            if entry is not None:
                if entry["origin"] != origin:
                    raise ValueError(f"override origin mismatch: {logical_path}")
                expected = entry["sha256"]
            else:
                if len(old_hashes) != 1:
                    raise ValueError(f"conflicting historical source requires final override: {logical_path}")
                expected = next(iter(old_hashes))
            if current_hash != expected:
                raise ValueError(f"final source hash mismatch: {logical_path}")
            checked[origin] += 1

        unreferenced = set(overrides) - set(historical)
        if unreferenced:
            raise ValueError(f"final overrides without historical source paths: {sorted(unreferenced)}")
        unclassified = set(historical) - evidence - metadata - set(overrides) - {
            path for path, hashes in historical.items() if len(hashes) == 1
        }
        if unclassified:
            raise ValueError(f"unclassified source-map keys: {sorted(unclassified)}")

    return {
        "release_git_head": matrix["release_git_head"],
        "package_version": matrix["package_version"],
        "source_bundle_sha256": archive_hash,
        "checked": checked,
        "overrides": len(matrix["final_overrides"]),
        "historical_evidence_references": len(matrix["historical_evidence_paths"]),
        "metadata_keys": len(matrix["metadata_keys"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--release-root", type=Path, required=True)
    parser.add_argument("--source-bundle", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = verify_matrix(args.manifest, args.release_root, args.source_bundle)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
