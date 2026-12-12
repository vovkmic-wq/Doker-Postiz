"""Read-only loader for a bounded, signed VM113 prestart evidence bundle.

The bundle proves signatures and bytes only. Docker/guest/network/volume fields
inside signed documents remain claims until a separate held observer measures
them; this CLI never opens Docker, Compose, the consume journal, or a marker.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
from typing import Any

import a22n_canonical_prestart as secure_paths
import a22n_create_authorization as authorization
import a22n_capacity_receipt as capacity_policy
import a22n_capacity_challenge as capacity_challenge
import a22n_capacity_receipt_v3 as capacity_receipt_v3


MAX_MANIFEST_BYTES = 64 * 1024
MAX_BUNDLE_FILE_BYTES = 16 * 1024 * 1024
MAX_BUNDLE_TOTAL_BYTES = 64 * 1024 * 1024
MAX_BUNDLE_FILES = 256
ARTIFACT_KEYS = frozenset(
    {
        "candidate",
        "lock",
        "manifest",
        "merged_compose",
        "policy",
        "owner_lock",
        "docker_cli",
        "compose_plugin",
    }
)
TARGET_ARTIFACT_KEYS = frozenset(
    {"owner_compose", "oci_index", "network_inventory", "mount_inventory"}
)
MANIFEST_KEYS = frozenset(
    {
        "schema_version",
        "authorization",
        "runtime_binding",
        "artifacts",
        "source_inputs",
        "image_receipts",
        "target_artifacts",
        "capacity_policy",
        "capacity_challenge",
        "capacity_receipt",
    }
)


class PrestartBundleError(ValueError):
    """Stable fail-closed error for malformed or untrusted bundle input."""


def _fail(code: str) -> None:
    raise PrestartBundleError(code)


def _relative_path(raw: Any) -> str:
    if not isinstance(raw, str) or not raw or len(raw) > 240 or "\\" in raw or "\x00" in raw:
        _fail("A22N_PRESTART_BUNDLE_PATH_INVALID")
    path = PurePosixPath(raw)
    if (
        path.is_absolute()
        or str(path) != raw
        or any(part in {"", ".", ".."} for part in raw.split("/"))
    ):
        _fail("A22N_PRESTART_BUNDLE_PATH_INVALID")
    return raw


def _validate_manifest(value: Any) -> dict[str, Any]:
    try:
        schema_path = Path(__file__).with_name("a22n-vm113-prestart-bundle.schema.json")
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        authorization.Draft202012Validator.check_schema(schema)
        errors = list(authorization.Draft202012Validator(schema).iter_errors(value))
    except (OSError, json.JSONDecodeError, ValueError):
        _fail("A22N_PRESTART_BUNDLE_SCHEMA_UNAVAILABLE")
    if errors:
        _fail("A22N_PRESTART_BUNDLE_MANIFEST_INVALID")
    if (
        not isinstance(value, dict)
        or set(value) != MANIFEST_KEYS
        or value.get("schema_version") != 2
    ):
        _fail("A22N_PRESTART_BUNDLE_MANIFEST_INVALID")
    artifacts = value.get("artifacts")
    targets = value.get("target_artifacts")
    sources = value.get("source_inputs")
    receipts = value.get("image_receipts")
    if not isinstance(artifacts, dict) or artifacts.keys() != ARTIFACT_KEYS:
        _fail("A22N_PRESTART_BUNDLE_MANIFEST_INVALID")
    if not isinstance(targets, dict) or targets.keys() != TARGET_ARTIFACT_KEYS:
        _fail("A22N_PRESTART_BUNDLE_MANIFEST_INVALID")
    if not isinstance(sources, dict) or not sources or len(sources) > 128:
        _fail("A22N_PRESTART_BUNDLE_MANIFEST_INVALID")
    if not isinstance(receipts, dict) or not receipts or len(receipts) > 128:
        _fail("A22N_PRESTART_BUNDLE_MANIFEST_INVALID")
    for path in [
        value.get("authorization"),
        value.get("runtime_binding"),
        value.get("capacity_policy"),
        value.get("capacity_challenge"),
        value.get("capacity_receipt"),
        *artifacts.values(),
        *targets.values(),
        *sources.values(),
        *receipts.values(),
    ]:
        _relative_path(path)
    for signed_path in sources:
        if (
            not isinstance(signed_path, str)
            or not PurePosixPath(signed_path).is_absolute()
            or str(PurePosixPath(signed_path)) != signed_path
            or any(part in {".", ".."} for part in signed_path.split("/"))
        ):
            _fail("A22N_PRESTART_BUNDLE_MANIFEST_INVALID")
    all_paths = [
        value["authorization"],
        value["runtime_binding"],
        value["capacity_policy"],
        value["capacity_challenge"],
        value["capacity_receipt"],
        *artifacts.values(),
        *targets.values(),
        *sources.values(),
        *receipts.values(),
    ]
    # The bundle manifest is read separately, but it is still one of the files
    # in the bundle and must count against the same total-file limit.
    if len(all_paths) != len(set(all_paths)) or len(all_paths) + 1 > MAX_BUNDLE_FILES:
        _fail("A22N_PRESTART_BUNDLE_MANIFEST_INVALID")
    return value


def _secure_bundle_root(root: Path, *, test_filesystem: bool) -> int | None:
    if not isinstance(root, Path) or not root.is_absolute():
        _fail("A22N_PRESTART_BUNDLE_ROOT_INVALID")
    try:
        if test_filesystem:
            if root.is_symlink() or root.resolve(strict=True) != root or not root.is_dir():
                _fail("A22N_PRESTART_BUNDLE_ROOT_INVALID")
            return None
        if os.name != "posix" or not secure_paths._supports_dirfd_nofollow():
            _fail("A22N_PRESTART_BUNDLE_SECURE_OPEN_UNAVAILABLE")
        if root.resolve(strict=True) != root:
            _fail("A22N_PRESTART_BUNDLE_ROOT_INVALID")
        fd, info, _mapped = secure_paths._open_host_path(
            root.as_posix(), Path("/"), "A22N_PRESTART_BUNDLE_ROOT_INVALID"
        )
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            os.close(fd)
            _fail("A22N_PRESTART_BUNDLE_ROOT_PERMISSIONS_INVALID")
        return fd
    except PrestartBundleError:
        raise
    except (OSError, RuntimeError, ValueError):
        _fail("A22N_PRESTART_BUNDLE_ROOT_INVALID")


def _open_relative(root_fd: int, relative: str, code: str) -> int:
    parts = relative.split("/")
    parent_fd = os.dup(root_fd)
    try:
        for component in parts[:-1]:
            next_fd = os.open(
                component,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
                dir_fd=parent_fd,
            )
            os.close(parent_fd)
            parent_fd = next_fd
        return os.open(
            parts[-1],
            os.O_RDONLY
            | os.O_NOFOLLOW
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NONBLOCK", 0),
            dir_fd=parent_fd,
        )
    except (OSError, TypeError, NotImplementedError):
        _fail(code)
    finally:
        os.close(parent_fd)


def _read_file(
    root: Path, relative: str, *, limit: int, code: str, test_filesystem: bool, root_fd: int | None
) -> bytes:
    relative = _relative_path(relative)
    host_path = root.joinpath(*relative.split("/"))
    canonical = "/" + relative if test_filesystem else host_path.as_posix()
    fsroot = root if test_filesystem else Path("/")
    fd = None
    try:
        if test_filesystem:
            fd, before, _mapped = secure_paths._open_host_path(
                canonical,
                fsroot,
                code,
                test_filesystem=True,
            )
        else:
            if root_fd is None:
                _fail("A22N_PRESTART_BUNDLE_SECURE_OPEN_UNAVAILABLE")
            fd = _open_relative(root_fd, relative, code)
            before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_size < 0 or before.st_size > limit:
            _fail(code)
        chunks: list[bytes] = []
        size = 0
        while True:
            chunk = os.read(fd, min(1024 * 1024, limit + 1 - size))
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                _fail(code)
            chunks.append(chunk)
        after = os.fstat(fd)
        if (
            before.st_dev,
            before.st_ino,
            before.st_mode,
            before.st_size,
            before.st_mtime_ns,
            before.st_ctime_ns,
        ) != (
            after.st_dev,
            after.st_ino,
            after.st_mode,
            after.st_size,
            after.st_mtime_ns,
            after.st_ctime_ns,
        ) or size != after.st_size:
            _fail(code)
        if test_filesystem:
            path_fd, path_info, _mapped = secure_paths._open_host_path(
                canonical,
                fsroot,
                code,
                test_filesystem=True,
            )
        else:
            path_fd = _open_relative(root_fd, relative, code)
            path_info = os.fstat(path_fd)
        try:
            if (
                after.st_dev,
                after.st_ino,
                after.st_mode,
                after.st_size,
                after.st_mtime_ns,
                after.st_ctime_ns,
            ) != (
                path_info.st_dev,
                path_info.st_ino,
                path_info.st_mode,
                path_info.st_size,
                path_info.st_mtime_ns,
                path_info.st_ctime_ns,
            ):
                _fail(code)
        finally:
            os.close(path_fd)
        return b"".join(chunks)
    except PrestartBundleError:
        raise
    except (OSError, ValueError, TypeError):
        _fail(code)
    finally:
        if fd is not None:
            os.close(fd)


def verify_bundle(
    root: Path, manifest_relative: str, *, test_filesystem: bool = False
) -> dict[str, Any]:
    """Load signed bytes under one anchored root and verify only static evidence."""
    root_fd = _secure_bundle_root(root, test_filesystem=test_filesystem)
    try:
        manifest_raw = _read_file(
            root,
            manifest_relative,
            limit=MAX_MANIFEST_BYTES,
            code="A22N_PRESTART_BUNDLE_MANIFEST_UNSAFE",
            test_filesystem=test_filesystem,
            root_fd=root_fd,
        )
        try:
            manifest = _validate_manifest(
                authorization.parse_authorization_json(manifest_raw, max_bytes=MAX_MANIFEST_BYTES)
            )
        except authorization.CreateAuthorizationError as exc:
            raise PrestartBundleError("A22N_PRESTART_BUNDLE_MANIFEST_INVALID") from exc
        paths = [
            manifest["authorization"],
            manifest["runtime_binding"],
            manifest["capacity_policy"],
            manifest["capacity_challenge"],
            manifest["capacity_receipt"],
            *manifest["artifacts"].values(),
            *manifest["source_inputs"].values(),
            *manifest["image_receipts"].values(),
            *manifest["target_artifacts"].values(),
        ]
        if manifest_relative in paths:
            _fail("A22N_PRESTART_BUNDLE_MANIFEST_INVALID")
        total = len(manifest_raw)
        loaded: dict[str, bytes] = {}
        for relative in paths:
            raw = _read_file(
                root,
                relative,
                limit=MAX_BUNDLE_FILE_BYTES,
                code="A22N_PRESTART_BUNDLE_FILE_UNSAFE",
                test_filesystem=test_filesystem,
                root_fd=root_fd,
            )
            total += len(raw)
            if total > MAX_BUNDLE_TOTAL_BYTES:
                _fail("A22N_PRESTART_BUNDLE_TOO_LARGE")
            loaded[relative] = raw
        artifact_bytes = {name: loaded[path] for name, path in manifest["artifacts"].items()}
        source_bytes = {
            signed_path: loaded[path] for signed_path, path in manifest["source_inputs"].items()
        }
        image_receipts = {name: loaded[path] for name, path in manifest["image_receipts"].items()}
        target_bytes = {name: loaded[path] for name, path in manifest["target_artifacts"].items()}
        raw_auth = loaded[manifest["authorization"]]
        raw_binding = loaded[manifest["runtime_binding"]]
        auth_envelope = authorization.parse_authorization_json(raw_auth)
        if auth_envelope.get("schema_version") != 4 or not isinstance(
            auth_envelope.get("payload"), dict
        ):
            _fail("A22N_PRESTART_BUNDLE_AUTH_VERSION_UNSUPPORTED")
        signed_payload = auth_envelope["payload"]
        signed_source_paths = signed_payload.get("bindings", {}).get("source_inputs")
        signed_receipt_paths = signed_payload.get("bindings", {}).get("image_receipts")
        if set(source_bytes) != set(signed_source_paths or {}) or set(image_receipts) != set(
            signed_receipt_paths or {}
        ):
            _fail("A22N_PRESTART_BUNDLE_INVENTORY_MISMATCH")
        merged_path = signed_payload.get("create_command", {}).get("merged_compose_path")
        if not isinstance(merged_path, str):
            _fail("A22N_PRESTART_BUNDLE_AUTH_INVALID")
        compose_files = {**source_bytes, merged_path: artifact_bytes["merged_compose"]}
        artifact_evidence = {
            "artifacts": artifact_bytes,
            "source_inputs": source_bytes,
            "image_receipts": image_receipts,
            "compose_files": compose_files,
        }
        # Offline bundle validation authenticates signed claims and byte links,
        # but does not measure VM113 or consume the receipt's replay state.
        networks = signed_payload.get("bindings", {}).get("networks")
        verified_auth = authorization.verify_vm113_authorization_v4(
            raw_auth,
            reported_networks=networks,
        )
        binding_sha256 = hashlib.sha256(raw_binding).hexdigest()
        if signed_payload.get("vm113_runtime_binding_sha256") != binding_sha256:
            _fail("A22N_VM113_AUTH_RUNTIME_BINDING_HASH_MISMATCH")
        binding_envelope = authorization.parse_authorization_json(raw_binding)
        if (
            not isinstance(binding_envelope.get("payload"), dict)
            or binding_envelope["payload"].get("schema") != "a22n-vm113-runtime-binding-v3"
        ):
            _fail("A22N_PRESTART_BUNDLE_BINDING_VERSION_UNSUPPORTED")
        authorization._match_artifact_evidence(signed_payload, artifact_evidence)
        verified_binding = authorization.verify_vm113_runtime_binding_signature(
            raw_binding,
            merged_compose=artifact_bytes["merged_compose"],
            compose_cli=artifact_bytes["compose_plugin"],
            target_artifacts=target_bytes,
        )
        raw_policy = loaded[manifest["capacity_policy"]]
        raw_challenge = loaded[manifest["capacity_challenge"]]
        raw_receipt = loaded[manifest["capacity_receipt"]]
        policy_sha256 = hashlib.sha256(raw_policy).hexdigest()
        bindings = signed_payload["bindings"]
        trust = verified_binding.get("capacity_trust")
        runtime = verified_binding.get("runtime_identity_claim")
        if (
            policy_sha256 != verified_auth["capacity_policy_sha256"]
            or not isinstance(trust, dict)
            or not isinstance(runtime, dict)
        ):
            _fail("A22N_PRESTART_BUNDLE_CAPACITY_TRUST_INVALID")
        trusted_observers = {trust["key_id"]: trust["public_key"]}
        policy = capacity_policy._parse_signed(raw_policy, trusted_observers, kind="policy")
        capacity_policy._validate_policy(policy, now=authorization._utc_now())
        if (
            policy.get("observer", {}).get("observer_id") != trust.get("observer_id")
            or policy.get("plan_sha256") != bindings.get("candidate_sha256")
            or policy.get("guest")
            != {"vmid": runtime.get("vmid"), "boot_id": runtime.get("boot_id")}
            or policy.get("docker")
            != {"daemon_id": runtime.get("daemon_id"), "data_root": runtime.get("docker_data_root")}
        ):
            _fail("A22N_PRESTART_BUNDLE_CAPACITY_BINDING_MISMATCH")
        inventory = authorization.parse_authorization_json(
            target_bytes["mount_inventory"], max_bytes=256 * 1024
        )
        policy_inventory = [
            {key: row[key] for key in ("paths", "mountpoint", "mount_uuid", "device")}
            for row in policy["filesystems"]
        ]
        if (
            not isinstance(inventory, dict)
            or set(inventory) != {"schema", "plan_sha256", "filesystems"}
            or inventory.get("schema") != "a22n-vm113-filesystem-inventory-v1"
            or inventory.get("plan_sha256") != bindings.get("candidate_sha256")
            or inventory.get("filesystems") != policy_inventory
        ):
            _fail("A22N_PRESTART_BUNDLE_CAPACITY_INVENTORY_MISMATCH")
        receipt_result = capacity_receipt_v3.verify_capacity_challenge_receipt_v3(
            raw_challenge,
            raw_receipt,
            pinned_observer_public_key=trust["public_key"],
            expected_observer_id=trust["observer_id"],
            expected_observer_key_id=trust["key_id"],
            expected_policy_sha256=policy_sha256,
            expected_plan_sha256=policy["plan_sha256"],
            expected_runtime_binding_sha256=binding_sha256,
            expected_guest_boot_id=runtime["boot_id"],
            expected_docker_daemon_id=runtime["daemon_id"],
            expected_docker_data_root=runtime["docker_data_root"],
            expected_docker_network_ids=networks,
            expected_filesystems=policy["filesystems"],
            max_receipt_age_seconds=min(
                policy["max_receipt_age_seconds"],
                capacity_challenge.MAX_RECEIPT_AGE_SECONDS,
            ),
            last_sequence=0,
            used_nonces=frozenset(),
            used_receipt_sha256=frozenset(),
            now=authorization._utc_now(),
        )
        verified = {
            "status": "signed_bundle_v2_verified_not_runtime_matched_not_replay_consumed",
            "authorization_id": verified_auth["authorization_id"],
            "authorization": verified_auth,
            "runtime_binding": verified_binding,
            "capacity_receipt": receipt_result,
            "replay_state": "not_checked_or_consumed_by_offline_loader",
        }
        return {
            "status": "prestart_bundle_loaded_not_runtime_matched",
            "executable": False,
            "runtime_observation": "not_performed",
            "missing_runtime_evidence": [
                "held_docker_socket_identity",
                "current_vm113_boot_and_qga",
                "current_network_and_mount_inventory",
            ],
            "bundle_manifest_sha256": hashlib.sha256(manifest_raw).hexdigest(),
            "artifact_sha256": {
                name: hashlib.sha256(raw).hexdigest()
                for name, raw in sorted(artifact_bytes.items())
            },
            "source_input_sha256": {
                name: hashlib.sha256(raw).hexdigest() for name, raw in sorted(source_bytes.items())
            },
            "image_receipt_sha256": {
                name: hashlib.sha256(raw).hexdigest()
                for name, raw in sorted(image_receipts.items())
            },
            "target_artifact_sha256": {
                name: hashlib.sha256(raw).hexdigest() for name, raw in sorted(target_bytes.items())
            },
            "capacity_policy_sha256": policy_sha256,
            "capacity_challenge_sha256": hashlib.sha256(raw_challenge).hexdigest(),
            "capacity_receipt_sha256": receipt_result["receipt_sha256"],
            "signed_bundle": verified,
        }
    except authorization.CreateAuthorizationError as exc:
        raise PrestartBundleError(str(exc)) from exc
    except (capacity_policy.CapacityReceiptError, capacity_challenge.CapacityChallengeError) as exc:
        raise PrestartBundleError(str(exc)) from exc
    except (KeyError, TypeError, AttributeError) as exc:
        raise PrestartBundleError("A22N_PRESTART_BUNDLE_AUTH_INVALID") from exc
    finally:
        if root_fd is not None:
            os.close(root_fd)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-root", type=Path, required=True)
    parser.add_argument(
        "--manifest", required=True, help="Relative manifest path under --bundle-root"
    )
    args = parser.parse_args(argv)
    try:
        result = verify_bundle(args.bundle_root, args.manifest)
    except (PrestartBundleError, authorization.CreateAuthorizationError) as exc:
        print(json.dumps({"status": "rejected", "reason": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
