"""Verify A22-N image identity on VM113's classic Docker store without Docker writes."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile

from a22n_runtime_image_pin import EXPECTED, MAX_ARCHIVE_METADATA_BYTES, _decode_json, verify_archive


ALIASES = {
    "postgres": "max-postiz-a22n-postgres-e8",
    "opencode_editorial_base": "max-postiz-e8-editorial-base",
    "llama_router": "max-postiz-a22n-llama-router-e8",
    "news_prepare": "max-postiz-news-prepare-e8",
    "model_gateway": "max-postiz-news-model-gateway-e8",
}
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")


def _config_layers(path: Path) -> dict:
    """Extract ordered diff IDs only from blobs matching their pinned config hashes."""
    names = {f"blobs/sha256/{digest[7:]}": role for role, digest in EXPECTED["config_ids"].items()}
    layers = {}
    with tarfile.open(path, mode="r|gz") as archive:
        for member in archive:
            role = names.get(member.name)
            if role is None:
                continue
            if role in layers or not member.isfile() or not 1 <= member.size <= MAX_ARCHIVE_METADATA_BYTES:
                raise ValueError("A22N_VM113_CONFIG_BLOB_INVALID")
            stream = archive.extractfile(member)
            if stream is None:
                raise ValueError("A22N_VM113_CONFIG_BLOB_INVALID")
            raw = stream.read()
            if hashlib.sha256(raw).hexdigest() != EXPECTED["config_ids"][role][7:]:
                raise ValueError("A22N_VM113_CONFIG_BLOB_INVALID")
            config = _decode_json(raw)
            rootfs = config.get("rootfs") if isinstance(config, dict) else None
            diff_ids = rootfs.get("diff_ids") if isinstance(rootfs, dict) else None
            if (
                not isinstance(diff_ids, list)
                or not diff_ids
                or rootfs.get("type") != "layers"
                or any(not isinstance(digest, str) or not DIGEST.fullmatch(digest) for digest in diff_ids)
            ):
                raise ValueError("A22N_VM113_CONFIG_BLOB_INVALID")
            layers[role] = diff_ids
    if layers.keys() != EXPECTED["config_ids"].keys():
        raise ValueError("A22N_VM113_CONFIG_BLOB_MISSING")
    return layers


def _docker_json(*args):
    result = subprocess.run(
        ["docker", "--host", "unix:///run/docker.sock", *args],
        capture_output=True,
        timeout=15,
        check=False,
    )
    if result.returncode:
        raise ValueError("A22N_VM113_DOCKER_READBACK_FAILED")
    return _decode_json(result.stdout)


def _classic_daemon(info):
    if (
        not isinstance(info, dict)
        or info.get("Driver") != "overlay2"
        or info.get("OSType") != "linux"
        or info.get("Architecture") not in {"amd64", "x86_64"}
        or not isinstance(info.get("ID"), str)
        or not info["ID"]
        or info.get("DockerRootDir") != "/srv/editorial-containers/docker"
    ):
        raise ValueError("A22N_VM113_CLASSIC_STORE_MISMATCH")
    return info["ID"]


def verify_readback(lock_path: Path, archive_path: Path) -> dict:
    size, archive_sha = verify_archive(lock_path, archive_path)
    layers = _config_layers(archive_path)
    daemon = _classic_daemon(_docker_json("info", "--format", "{{json .}}"))
    roles = {}
    for role, prefix in ALIASES.items():
        config_id = EXPECTED["config_ids"][role]
        alias = f"{prefix}:{config_id[7:]}"
        rows = _docker_json("image", "inspect", alias)
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise ValueError("A22N_VM113_IMAGE_READBACK_MISMATCH")
        row = rows[0]
        if (
            row.get("Id") != config_id
            or row.get("Os") != "linux"
            or row.get("Architecture") != "amd64"
            or row.get("RootFS") != {"Type": "layers", "Layers": layers[role]}
            or not isinstance(row.get("RepoTags"), list)
            or alias not in row["RepoTags"]
        ):
            raise ValueError("A22N_VM113_IMAGE_READBACK_MISMATCH")
        roles[role] = {
            "image_ref": alias,
            "image_id": config_id,
            "archived_target_descriptor_id": EXPECTED["target_descriptor_ids"][role],
        }
    if _classic_daemon(_docker_json("info", "--format", "{{json .}}")) != daemon:
        raise ValueError("A22N_VM113_DAEMON_CHANGED")
    return {
        "status": "local_images_verified_not_authorized",
        "engine_store": "overlay2",
        "daemon_id": daemon,
        "archive_sha256": archive_sha,
        "archive_bytes": size,
        "roles": roles,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", required=True, type=Path)
    parser.add_argument("--archive", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = verify_readback(args.lock, args.archive)
    except (OSError, EOFError, tarfile.TarError, subprocess.TimeoutExpired, ValueError) as exc:
        code = str(exc) if str(exc).startswith("A22N_") else "A22N_VM113_IMAGE_READBACK_UNAVAILABLE"
        print(json.dumps({"status": "rejected", "reason": code}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
