"""Read the immutable image allowlist for the isolated A22-N fixture."""

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tarfile
from typing import BinaryIO


EXPECTED = {
    "schema_version": 2,
    "scope": "a22n-news-ru-inspur-test-only",
    "agent_version": "0.15.28",
    "test_volume_uuid": "7d98e85c-89b0-427d-a602-e6918991106c",
    "image_archive_sha256": "8ce5b25151c033d56c4661e2cb43ec7cb795e1b1d012f2c09755f8aacbd913b5",
    # OCI target descriptor digests. On the observed Docker 29 containerd
    # image store these are also the local Image IDs returned by inspect.
    "target_descriptor_ids": {
        "postgres": "sha256:0d93fbeca59c892a4bcaf698da2b43e6ce350752c28af5c051125213a742ed35",
        "opencode_editorial_base": "sha256:b420bfe49127cee444626a67119f4b36a182da0a1f0882211afc4375539871fe",
        "llama_router": "sha256:fa7f1062c06e46dba2c0346cb22cdecb08757072d54eb7722f7e51874d4a6256",
        "news_prepare": "sha256:f6bb90dcfa495e8b034030603fd777db16031bbf2e0e5f3d23450f65dc4ca430",
        "model_gateway": "sha256:8a1fc26d8da5745b8a5f052b6fcac821df3d79453491d541d8b9d75dffa18cfe",
    },
    "config_ids": {
        "postgres": "sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f",
        "opencode_editorial_base": "sha256:1703a380167f45b4788e0bb9408c9848e98c11c1273a072273ebac2a700a9eeb",
        "llama_router": "sha256:4c844adc1f64132c2b259e151266d2ffed23f25d3c4c1463e64cb3f44dc738d9",
        "news_prepare": "sha256:83b97e573d7a58b3cbf62c44f809d3a9b728cee37a62f4c57422c4b10cbe66f9",
        "model_gateway": "sha256:97ce89b947747d9175b1fc1e50bd1ef47f8c1e44611108a15cbc4067e00bd623",
    },
    "llama_cpp": {
        "release_tag": "b12649",
        "source_commit": "1f8baae28d096624bd47d33d2d179ec479d47720",
        "binary_path": "/runtime/llama-server",
        "binary_size_bytes": 30840,
        "binary_sha256": "818dca8bacc7ca4958b54e03bd9e1969360b3567159e3e015318503e2b2cc616",
    },
}
MAX_ARCHIVE_BYTES = 4 * 1024 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 4096
MAX_ARCHIVE_DECLARED_BYTES = 16 * 1024 * 1024 * 1024
MAX_ARCHIVE_METADATA_BYTES = 1024 * 1024
_BLOB_PATH = re.compile(r"^blobs/sha256/([0-9a-f]{64})$")


def _reject_duplicate_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("A22N_RUNTIME_IMAGE_LOCK_INVALID")
        result[key] = value
    return result


def _reject_duplicate_archive_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
        result[key] = value
    return result


def _read_member(archive: tarfile.TarFile, members: dict, path: str,
                 *, max_size: int = MAX_ARCHIVE_METADATA_BYTES, digest: str | None = None,
                 expected_size: int | None = None) -> bytes:
    member = members.get(path)
    if (member is None or not member.isfile() or member.size > max_size
            or (expected_size is not None and member.size != expected_size)):
        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
    stream = archive.extractfile(member)
    if stream is None:
        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
    raw = stream.read(max_size + 1)
    if len(raw) != member.size:
        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
    if digest is not None and hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("A22N_IMAGE_ARCHIVE_CONFIG_DIGEST_MISMATCH")
    return raw


def _decode_json(raw: bytes) -> dict | list:
    try:
        return json.loads(raw, object_pairs_hook=_reject_duplicate_archive_pairs)
    except (UnicodeError, json.JSONDecodeError, ValueError, RecursionError):
        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID") from None


def _verify_layer_blob(archive: tarfile.TarFile, members: dict, path: str,
                       digest: str, expected_size: int) -> None:
    """Stream-check a compressed layer blob against its OCI descriptor."""
    member = members.get(path)
    if member is None or not member.isfile() or member.size != expected_size:
        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
    stream = archive.extractfile(member)
    if stream is None:
        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
    actual = hashlib.sha256()
    size = 0
    while block := stream.read(1024 * 1024):
        actual.update(block)
        size += len(block)
    if size != expected_size:
        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
    if actual.hexdigest() != digest:
        raise ValueError("A22N_IMAGE_ARCHIVE_LAYER_DIGEST_MISMATCH")


def _archive_config_ids(stream: BinaryIO) -> dict[str, str]:
    """Resolve pinned OCI image refs to Docker config IDs and verify save metadata."""
    try:
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as archive:
            members = {}
            total_size = 0
            for member in archive:
                name = member.name
                if (not name or name.startswith("/") or "\\" in name
                or any(part in {"", ".", ".."} for part in name.split("/"))
                        or name in members):
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                if member.isdir():
                    if name not in {"blobs", "blobs/sha256"}:
                        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                elif not member.isfile():
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                elif (name not in {"index.json", "manifest.json", "oci-layout"}
                      and not _BLOB_PATH.fullmatch(name)):
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                total_size += member.size
                if len(members) >= MAX_ARCHIVE_MEMBERS or total_size > MAX_ARCHIVE_DECLARED_BYTES:
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                members[name] = member

            if _decode_json(_read_member(archive, members, "oci-layout")) != {
                "imageLayoutVersion": "1.0.0",
            }:
                raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
            index = _decode_json(_read_member(archive, members, "index.json"))
            if (not isinstance(index, dict) or index.get("schemaVersion") != 2
                    or index.get("mediaType") != "application/vnd.oci.image.index.v1+json"
                    or not isinstance(index.get("manifests"), list)):
                raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
            descriptors = {}
            for descriptor in index["manifests"]:
                if not isinstance(descriptor, dict):
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                digest = descriptor.get("digest")
                if (not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
                        or digest in descriptors or type(descriptor.get("size")) is not int
                        or descriptor["size"] <= 0):
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                descriptors[digest] = descriptor
            if set(descriptors) != set(EXPECTED["target_descriptor_ids"].values()):
                raise ValueError("A22N_IMAGE_ARCHIVE_SERVICE_MAP_MISMATCH")

            resolved = {}
            resolved_layers = {}
            verified_layer_blobs = {}
            for role, image_ref in EXPECTED["target_descriptor_ids"].items():
                descriptor = descriptors[image_ref]
                manifest_path = "blobs/sha256/" + image_ref[7:]
                manifest_raw = _read_member(
                    archive, members, manifest_path, digest=image_ref[7:],
                    expected_size=descriptor["size"],
                )
                manifest = _decode_json(manifest_raw)
                media_type = descriptor.get("mediaType")
                if media_type == "application/vnd.oci.image.index.v1+json":
                    if (not isinstance(manifest, dict) or manifest.get("schemaVersion") != 2
                            or manifest.get("mediaType") != media_type
                            or not isinstance(manifest.get("manifests"), list)):
                        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                    candidates = []
                    selected_child_digest = None
                    for child in manifest["manifests"]:
                        if not isinstance(child, dict):
                            raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                        platform = child.get("platform")
                        if (isinstance(platform, dict) and platform.get("os") == "linux"
                                and platform.get("architecture") == "amd64"):
                            candidates.append(child)
                        else:
                            annotations = child.get("annotations", {})
                            if (not isinstance(platform, dict) or platform.get("os") != "unknown"
                                    or platform.get("architecture") != "unknown"
                                    or not isinstance(annotations, dict)
                                    or annotations.get("vnd.docker.reference.type") != "attestation-manifest"):
                                raise ValueError("A22N_IMAGE_ARCHIVE_PLATFORM_MISMATCH")
                    if len(candidates) != 1:
                        raise ValueError("A22N_IMAGE_ARCHIVE_PLATFORM_MISMATCH")
                    child = candidates[0]
                    child_digest = child.get("digest")
                    if (not isinstance(child_digest, str)
                            or not re.fullmatch(r"sha256:[0-9a-f]{64}", child_digest)
                            or type(child.get("size")) is not int or child["size"] <= 0):
                        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                    manifest_raw = _read_member(
                        archive, members, "blobs/sha256/" + child_digest[7:],
                        digest=child_digest[7:], expected_size=child["size"],
                    )
                    selected_child_digest = child_digest
                    for attestation in manifest["manifests"]:
                        platform = attestation.get("platform")
                        if isinstance(platform, dict) and platform.get("os") == "linux":
                            continue
                        annotations = attestation.get("annotations")
                        attestation_digest = attestation.get("digest")
                        if (not isinstance(annotations, dict)
                                or annotations.get("vnd.docker.reference.digest") != selected_child_digest
                                or not isinstance(attestation_digest, str)
                                or not re.fullmatch(r"sha256:[0-9a-f]{64}", attestation_digest)
                                or type(attestation.get("size")) is not int):
                            raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                        _read_member(
                            archive, members, "blobs/sha256/" + attestation_digest[7:],
                            digest=attestation_digest[7:], expected_size=attestation["size"],
                        )
                    manifest = _decode_json(manifest_raw)
                    media_type = child.get("mediaType")
                if (media_type not in {
                        "application/vnd.oci.image.manifest.v1+json",
                        "application/vnd.docker.distribution.manifest.v2+json",
                } or not isinstance(manifest, dict) or manifest.get("schemaVersion") != 2
                        or manifest.get("mediaType") != media_type):
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                config_descriptor = manifest.get("config")
                if not isinstance(config_descriptor, dict):
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                config_ref = config_descriptor.get("digest")
                if (not isinstance(config_ref, str)
                        or not re.fullmatch(r"sha256:[0-9a-f]{64}", config_ref)
                        or type(config_descriptor.get("size")) is not int
                        or config_descriptor["size"] <= 0):
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                config_raw = _read_member(
                    archive, members, "blobs/sha256/" + config_ref[7:],
                    digest=config_ref[7:], expected_size=config_descriptor["size"],
                )
                config = _decode_json(config_raw)
                if (not isinstance(config, dict) or config.get("os") != "linux"
                        or config.get("architecture") != "amd64"):
                    raise ValueError("A22N_IMAGE_ARCHIVE_PLATFORM_MISMATCH")
                if role in {"news_prepare", "model_gateway"}:
                    config_section = config.get("config")
                    labels = config_section.get("Labels") if isinstance(config_section, dict) else None
                    expected_service = "news-prepare" if role == "news_prepare" else "model-gateway"
                    if not isinstance(labels, dict) or labels.get("com.docker.compose.service") != expected_service:
                        raise ValueError("A22N_IMAGE_ARCHIVE_SERVICE_MAP_MISMATCH")
                resolved[role] = config_ref
                layer_descriptors = manifest.get("layers")
                if not isinstance(layer_descriptors, list):
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                layer_digests = []
                for layer in layer_descriptors:
                    if not isinstance(layer, dict):
                        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                    layer_digest = layer.get("digest")
                    if (not isinstance(layer_digest, str)
                            or not re.fullmatch(r"sha256:[0-9a-f]{64}", layer_digest)
                            or type(layer.get("size")) is not int or layer["size"] <= 0):
                        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                    layer_path = "blobs/sha256/" + layer_digest[7:]
                    layer_member = members.get(layer_path)
                    if (layer_member is None or not layer_member.isfile()
                            or layer_member.size != layer["size"]):
                        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                    if layer_digest not in verified_layer_blobs:
                        _verify_layer_blob(
                            archive, members, layer_path, layer_digest[7:], layer["size"],
                        )
                        verified_layer_blobs[layer_digest] = layer["size"]
                    elif verified_layer_blobs[layer_digest] != layer["size"]:
                        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                    layer_digests.append(layer_digest)
                resolved_layers[role] = layer_digests

            docker_manifest = _decode_json(_read_member(archive, members, "manifest.json"))
            if not isinstance(docker_manifest, list) or len(docker_manifest) != len(resolved):
                raise ValueError("A22N_IMAGE_ARCHIVE_SERVICE_MAP_MISMATCH")
            docker_config_ids = []
            docker_layers_by_config = {}
            for item in docker_manifest:
                if not isinstance(item, dict) or set(item) != {"Config", "RepoTags", "Layers"}:
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                if item["RepoTags"] is not None:
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                config_path = item["Config"]
                match = _BLOB_PATH.fullmatch(config_path) if isinstance(config_path, str) else None
                if not match:
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                config_digest = "sha256:" + match.group(1)
                if config_digest not in EXPECTED["config_ids"].values():
                    raise ValueError("A22N_IMAGE_ARCHIVE_SERVICE_MAP_MISMATCH")
                docker_config_ids.append(config_digest)
                layers = item["Layers"]
                if not isinstance(layers, list):
                    raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                layer_digests = []
                for layer in layers:
                    layer_match = _BLOB_PATH.fullmatch(layer) if isinstance(layer, str) else None
                    if not layer_match or layer not in members or not members[layer].isfile():
                        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID")
                    layer_digests.append("sha256:" + layer_match.group(1))
                docker_layers_by_config[config_digest] = layer_digests
            if (len(set(docker_config_ids)) != len(docker_config_ids)
                    or set(docker_config_ids) != set(EXPECTED["config_ids"].values())
                    or resolved != EXPECTED["config_ids"]
                    or any(docker_layers_by_config[resolved[role]] != resolved_layers[role]
                           for role in resolved)):
                raise ValueError("A22N_IMAGE_ARCHIVE_SERVICE_MAP_MISMATCH")
            return resolved
    except ValueError:
        raise
    except (OSError, EOFError, tarfile.TarError, UnicodeError, json.JSONDecodeError,
            KeyError, TypeError, AttributeError):
        raise ValueError("A22N_IMAGE_ARCHIVE_MANIFEST_INVALID") from None


def load_pins(path: Path) -> tuple[str, str, str, str, str, str]:
    """Require the exact checked-in A22-N image and test-volume allowlist."""
    try:
        metadata = path.lstat()
        if (stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode)
                or metadata.st_size > 16_384):
            raise ValueError("A22N_RUNTIME_IMAGE_LOCK_INVALID")
        lock = json.loads(path.read_bytes(), object_pairs_hook=_reject_duplicate_pairs)
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError("A22N_RUNTIME_IMAGE_LOCK_INVALID") from None
    if lock != EXPECTED:
        raise ValueError("A22N_RUNTIME_IMAGE_LOCK_INVALID")
    target_ids = lock["target_descriptor_ids"]
    config_ids = lock["config_ids"]
    for key in ("postgres", "opencode_editorial_base", "llama_router", "news_prepare", "model_gateway"):
        if (not re.fullmatch(r"sha256:[0-9a-f]{64}", target_ids[key])
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", config_ids[key])):
            raise ValueError("A22N_RUNTIME_IMAGE_LOCK_INVALID")
    return (target_ids["postgres"], target_ids["opencode_editorial_base"], target_ids["llama_router"],
            target_ids["news_prepare"], target_ids["model_gateway"], lock["test_volume_uuid"])


def verify_archive(lock_path: Path, archive_path: Path) -> tuple[int, str]:
    """Stream-check the staged archive against the exact lock before startup."""
    load_pins(lock_path)
    try:
        named_metadata = archive_path.lstat()
        if (stat.S_ISLNK(named_metadata.st_mode) or not stat.S_ISREG(named_metadata.st_mode)
                or not 1 <= named_metadata.st_size <= MAX_ARCHIVE_BYTES):
            raise ValueError("A22N_IMAGE_ARCHIVE_INVALID")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(archive_path, flags)
        with os.fdopen(fd, "rb") as stream:
            opened_metadata = os.fstat(stream.fileno())
            if (not stat.S_ISREG(opened_metadata.st_mode)
                    or (opened_metadata.st_dev, opened_metadata.st_ino)
                    != (named_metadata.st_dev, named_metadata.st_ino)
                    or opened_metadata.st_size != named_metadata.st_size):
                raise ValueError("A22N_IMAGE_ARCHIVE_CHANGED")
            identity_before = (opened_metadata.st_dev, opened_metadata.st_ino,
                               opened_metadata.st_size, opened_metadata.st_mtime_ns,
                               opened_metadata.st_ctime_ns)
            digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
            result = digest.hexdigest()
            if result != EXPECTED["image_archive_sha256"]:
                raise ValueError("A22N_IMAGE_ARCHIVE_DIGEST_MISMATCH")
            _archive_config_ids(stream)
            after_metadata = os.fstat(stream.fileno())
            named_after = archive_path.lstat()
            identity_after = (after_metadata.st_dev, after_metadata.st_ino,
                              after_metadata.st_size, after_metadata.st_mtime_ns,
                              after_metadata.st_ctime_ns)
            if (identity_after != identity_before
                    or (named_after.st_dev, named_after.st_ino) != identity_before[:2]
                    or not stat.S_ISREG(named_after.st_mode)):
                raise ValueError("A22N_IMAGE_ARCHIVE_CHANGED")
            stream.seek(0)
            final_digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                final_digest.update(block)
            if final_digest.hexdigest() != result:
                raise ValueError("A22N_IMAGE_ARCHIVE_CHANGED")
    except OSError:
        raise ValueError("A22N_IMAGE_ARCHIVE_INVALID") from None
    return named_metadata.st_size, result


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) == 3 and args[0] == "--verify-archive":
        try:
            size, digest = verify_archive(Path(args[1]), Path(args[2]))
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(f"A22N_IMAGE_ARCHIVE_VERIFIED size={size} sha256={digest}")
        return 0
    if len(args) != 1:
        print("A22N_RUNTIME_IMAGE_LOCK_INVALID", file=sys.stderr)
        return 2
    try:
        for value in load_pins(Path(args[0])):
            print(value)
    except ValueError:
        print("A22N_RUNTIME_IMAGE_LOCK_INVALID", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
