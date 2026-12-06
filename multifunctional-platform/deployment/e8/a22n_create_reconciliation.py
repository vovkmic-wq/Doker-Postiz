"""Artifact-only post-create reconciliation candidate for A22-N.

This module parses bounded JSON artifacts only. It never invokes Docker,
Compose, a shell, or a network client and its receipt is not authorization.
All runtime observations must be supplied by a separately controlled reader.

The expected-runtime artifact is a candidate interface, not an existing signed
project contract. Its per-service config hash must be pinned from reviewed
Compose CLI ``config --hash`` output before create. A volume has no Docker
``Id``; ``identity_sha256`` is reserved for a separately measured stable host
mount/device fingerprint. Observation arrays must contain the complete project
inventory and are checked against Compose owner labels, so foreign-project
collisions fail closed.

Each observation container must carry the complete normalized ``effective_config``
shape from the canonical lock schema, sourced from read-only inspect-derived
evidence. The reconciler does not infer unavailable fields: a missing config or
pre-start network endpoint detail fails closed. State must be exactly ``created``
with a JSON boolean ``running=false``.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from strict_json import loads as strict_json_loads


MAX_ARTIFACT_BYTES = 2 * 1024 * 1024
MAX_SOURCE_COUNT = 256
MAX_TOTAL_SOURCE_BYTES = 8 * 1024 * 1024
SHA256 = re.compile(r"[a-f0-9]{64}\Z")
OBJECT_ID = re.compile(r"[a-f0-9]{64}\Z")
LOCK_SCHEMA = Path(__file__).with_name("a22n-canonical-stack-lock.schema.json")


class ReconciliationError(ValueError):
    """Stable failure for incomplete or inconsistent observation artifacts."""


def _fail(code: str) -> None:
    raise ReconciliationError(code)


def _bounded_bytes(raw: bytes, code: str) -> bytes:
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_ARTIFACT_BYTES:
        _fail(code)
    return raw


def _parse(raw: bytes, code: str) -> dict[str, Any]:
    try:
        value = strict_json_loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError, json.JSONDecodeError, RecursionError) as exc:
        raise ReconciliationError(code) from exc
    if not isinstance(value, dict):
        _fail(code)
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise ReconciliationError(code) from exc
    return value


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _expect_keys(value: dict[str, Any], required: set[str], code: str) -> None:
    if set(value) != required:
        _fail(code)


def _is_sha(value: Any) -> bool:
    return isinstance(value, str) and SHA256.fullmatch(value) is not None


def _index_unique(items: Any, key: str, code: str) -> dict[str, dict[str, Any]]:
    if not isinstance(items, list):
        _fail(code)
    result: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get(key), str) or not item[key]:
            _fail(code)
        if item[key] in result:
            _fail(code)
        result[item[key]] = item
    return result


def _validate_lock(lock: dict[str, Any]) -> None:
    try:
        schema = strict_json_loads(LOCK_SCHEMA.read_text(encoding="utf-8"))
        errors = list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(lock))
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise ReconciliationError("A22N_RECON_LOCK_SCHEMA_UNAVAILABLE") from exc
    if errors:
        _fail("A22N_RECON_LOCK_INVALID")
    compose_inputs = lock["compose_inputs"]
    paths = [item["path"] for item in compose_inputs]
    if len(set(paths)) != len(paths):
        _fail("A22N_RECON_LOCK_DUPLICATE_COMPOSE_INPUT")
def _validate_observed_effective_config(value: Any, expected: dict[str, Any]) -> None:
    try:
        observed_bytes = json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
        expected_bytes = json.dumps(
            expected, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise ReconciliationError("A22N_RECON_EFFECTIVE_CONFIG_INVALID") from exc
    if observed_bytes != expected_bytes:
        _fail("A22N_RECON_EFFECTIVE_CONFIG_MISMATCH")


def _validate_vm113_security(observed: Any, effective: dict, containers: dict, network_names: dict) -> None:
    expected = effective["security"]
    if not isinstance(observed, dict) or set(observed) != set(expected) | {
        "device_requests", "network_mode", "has_port_bindings",
    }:
        _fail("A22N_RECON_VM113_SECURITY_MISMATCH")
    projection = {key: observed[key] for key in expected}
    for key in ("pid_mode", "uts_mode"):
        if projection[key] == "":
            projection[key] = "private"
    mode = effective["network_mode"]
    if mode is None:
        allowed = {network_names[network["name"]] for network in effective["networks"]}
    elif mode.startswith("service:"):
        peer = containers.get(mode.removeprefix("service:"), {}).get("id")
        allowed = {f"container:{peer}"} if isinstance(peer, str) else set()
    else:
        allowed = {mode}
    if (
        any(type(projection[key]) is not type(value) or projection[key] != value for key, value in expected.items())
        or observed["device_requests"] != []
        or observed["has_port_bindings"] is not False
        or not isinstance(observed["network_mode"], str)
        or observed["network_mode"] not in allowed
    ):
        _fail("A22N_RECON_VM113_SECURITY_MISMATCH")


def _validate_runtime_receipt(receipt: dict[str, Any], lock: dict[str, Any]) -> None:
    _expect_keys(receipt, {
        "schema_version", "project_name", "compose_sha256", "service_config_hashes",
        "service_labels", "network_labels", "volume_labels", "networks", "volumes",
        "source_inputs_sha256",
    }, "A22N_RECON_RUNTIME_RECEIPT_INVALID")
    if (receipt["schema_version"] != "a22n-postcreate-expected-v1"
            or receipt["project_name"] != lock["project_name"]
            or receipt["compose_sha256"] != lock["canonical_compose_sha256"]):
        _fail("A22N_RECON_RUNTIME_RECEIPT_MISMATCH")
    service_names = set(lock["services"])
    if not isinstance(receipt["service_config_hashes"], dict):
        _fail("A22N_RECON_RUNTIME_RECEIPT_INVALID")
    hashes = receipt["service_config_hashes"]
    if set(hashes) != service_names or any(not _is_sha(value) for value in hashes.values()):
        _fail("A22N_RECON_RUNTIME_RECEIPT_INVALID")
    service_labels = receipt["service_labels"]
    if not isinstance(service_labels, dict) or set(service_labels) != service_names:
        _fail("A22N_RECON_RUNTIME_RECEIPT_INVALID")
    for service, labels in service_labels.items():
        required = {
            "com.docker.compose.project": lock["project_name"],
            "com.docker.compose.service": service,
            "com.docker.compose.config-hash": hashes[service],
        }
        if (not isinstance(labels, dict) or any(not isinstance(key, str) or not isinstance(value, str)
                                                for key, value in labels.items())
                or any(labels.get(key) != value for key, value in required.items())):
            _fail("A22N_RECON_RUNTIME_RECEIPT_INVALID")
    for field in ("networks", "volumes"):
        mapping = receipt[field]
        expected = set(lock[field])
        if not isinstance(mapping, dict) or set(mapping) != expected:
            _fail("A22N_RECON_RUNTIME_RECEIPT_INVALID")
        for item in mapping.values():
            id_field = "id" if field == "networks" else "identity_sha256"
            if (not isinstance(item, dict) or set(item) != {"name", id_field}
                    or not isinstance(item["name"], str) or not item["name"]
                    or not isinstance(item[id_field], str) or OBJECT_ID.fullmatch(item[id_field]) is None):
                _fail("A22N_RECON_RUNTIME_RECEIPT_INVALID")
        if len({item[id_field] for item in mapping.values()}) != len(mapping):
            _fail("A22N_RECON_RUNTIME_RECEIPT_INVALID")
        if len({item["name"] for item in mapping.values()}) != len(mapping):
            _fail("A22N_RECON_RUNTIME_RECEIPT_INVALID")
    for field in ("network_labels", "volume_labels"):
        labels_by_key = receipt[field]
        lock_field = field.removesuffix("_labels") + "s"
        if not isinstance(labels_by_key, dict) or set(labels_by_key) != set(lock[lock_field]):
            _fail("A22N_RECON_RUNTIME_RECEIPT_INVALID")
        for key, labels in labels_by_key.items():
            if (not isinstance(labels, dict) or any(not isinstance(key, str) or not isinstance(value, str)
                                                    for key, value in labels.items())):
                _fail("A22N_RECON_RUNTIME_RECEIPT_INVALID")
            if field == "network_labels":
                owner_binding = lock.get("external_network_bindings", {}).get("control", {})
                external_owner = bool(owner_binding) and key == owner_binding.get("owner_network_key")
                project = owner_binding.get("owner_project") if external_owner else lock["project_name"]
                network_key = owner_binding.get("owner_network_key") if external_owner else key
                required = {"com.docker.compose.project": project,
                            "com.docker.compose.network": network_key}
            else:
                required = {"com.docker.compose.project": lock["project_name"],
                            "com.docker.compose.volume": key}
            if any(labels.get(label) != value for label, value in required.items()):
                _fail("A22N_RECON_RUNTIME_RECEIPT_INVALID")
    source_hashes = receipt["source_inputs_sha256"]
    if (not isinstance(source_hashes, dict) or len(source_hashes) > MAX_SOURCE_COUNT
            or set(source_hashes) != {item["path"] for item in lock["compose_inputs"]}
            or any(not _is_sha(value) for value in source_hashes.values())):
        _fail("A22N_RECON_RUNTIME_RECEIPT_INVALID")


def _mount_policy(mount: Any, volumes: dict[str, dict[str, str]]) -> dict[str, Any]:
    if not isinstance(mount, dict):
        _fail("A22N_RECON_MOUNT_POLICY_INVALID")
    kind = mount.get("type")
    if kind == "bind":
        return {
            "type": "bind", "source": mount["source"], "target": mount["target"],
            "read_only": mount["read_only"], "source_key": None,
            "volume_identity_sha256": None, "source_sha256": mount["source_sha256"],
        }
    if kind == "volume":
        source = mount["source"]
        if source not in volumes:
            _fail("A22N_RECON_MOUNT_POLICY_INVALID")
        return {
            "type": "volume", "source": volumes[source]["name"], "target": mount["target"],
            "read_only": mount["read_only"], "source_key": source,
            "volume_identity_sha256": volumes[source]["identity_sha256"], "source_sha256": None,
        }
    if kind == "tmpfs":
        return {"type": "tmpfs", "source": "", "target": mount["target"],
                "read_only": mount["read_only"], "source_key": None,
                "volume_identity_sha256": None, "source_sha256": None}
    _fail("A22N_RECON_MOUNT_POLICY_INVALID")


def reconcile_postcreate(
    observation_bytes: bytes,
    *,
    lock_bytes: bytes,
    expected_lock_sha256: str,
    compose_bytes: bytes,
    runtime_receipt_bytes: bytes,
    expected_runtime_receipt_sha256: str,
    source_inputs: dict[str, bytes],
    expected_vm113_identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Reconcile supplied artifacts and return a candidate-only evidence receipt.

    The digest arguments must come from an independent pinning channel. This
    function cannot authenticate who supplied them and never authorizes effects.
    Observation objects use normalized Docker-inspect fields documented in the
    function's strict key checks below.
    """
    observation_bytes = _bounded_bytes(observation_bytes, "A22N_RECON_OBSERVATION_BOUNDS")
    lock_bytes = _bounded_bytes(lock_bytes, "A22N_RECON_LOCK_BOUNDS")
    compose_bytes = _bounded_bytes(compose_bytes, "A22N_RECON_COMPOSE_BOUNDS")
    runtime_receipt_bytes = _bounded_bytes(runtime_receipt_bytes, "A22N_RECON_RUNTIME_RECEIPT_BOUNDS")
    if not _is_sha(expected_lock_sha256) or _sha(lock_bytes) != expected_lock_sha256:
        _fail("A22N_RECON_LOCK_PIN_MISMATCH")
    if (not _is_sha(expected_runtime_receipt_sha256)
            or _sha(runtime_receipt_bytes) != expected_runtime_receipt_sha256):
        _fail("A22N_RECON_RUNTIME_RECEIPT_PIN_MISMATCH")
    if not isinstance(source_inputs, dict) or len(source_inputs) > MAX_SOURCE_COUNT:
        _fail("A22N_RECON_SOURCE_INPUTS_INVALID")

    lock = _parse(lock_bytes, "A22N_RECON_LOCK_INVALID")
    _validate_lock(lock)
    try:
        compose = strict_json_loads(compose_bytes.decode("utf-8"))
    except (UnicodeError, ValueError, json.JSONDecodeError, RecursionError) as exc:
        raise ReconciliationError("A22N_RECON_COMPOSE_INVALID") from exc
    if (not isinstance(compose, dict) or compose.get("name") != lock["project_name"]
            or not isinstance(compose.get("services"), dict)
            or set(compose["services"]) != set(lock["services"])):
        _fail("A22N_RECON_COMPOSE_INVALID")
    try:
        canonical_compose = json.dumps(
            compose, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise ReconciliationError("A22N_RECON_COMPOSE_INVALID") from exc
    if compose_bytes != canonical_compose or _sha(canonical_compose) != lock["canonical_compose_sha256"]:
        _fail("A22N_RECON_COMPOSE_PIN_MISMATCH")

    expected_paths = {item["path"] for item in lock["compose_inputs"]}
    if set(source_inputs) != expected_paths:
        _fail("A22N_RECON_SOURCE_INPUTS_MISMATCH")
    source_hashes: dict[str, str] = {}
    total_source_bytes = 0
    for path, raw in source_inputs.items():
        if (not isinstance(path, str) or not isinstance(raw, bytes)
                or not raw or len(raw) > MAX_ARTIFACT_BYTES):
            _fail("A22N_RECON_SOURCE_INPUTS_INVALID")
        total_source_bytes += len(raw)
        if total_source_bytes > MAX_TOTAL_SOURCE_BYTES:
            _fail("A22N_RECON_SOURCE_INPUTS_INVALID")
        source_hashes[path] = _sha(raw)
    if source_hashes != {item["path"]: item["sha256"] for item in lock["compose_inputs"]}:
        _fail("A22N_RECON_SOURCE_INPUTS_MISMATCH")

    runtime_receipt = _parse(runtime_receipt_bytes, "A22N_RECON_RUNTIME_RECEIPT_INVALID")
    _validate_runtime_receipt(runtime_receipt, lock)
    if runtime_receipt["source_inputs_sha256"] != source_hashes:
        _fail("A22N_RECON_SOURCE_INPUTS_MISMATCH")

    observation = _parse(observation_bytes, "A22N_RECON_OBSERVATION_INVALID")
    observation_keys = {"schema_version", "project_name", "containers", "networks", "volumes"}
    schema = "a22n-postcreate-observation-v1"
    if expected_vm113_identity is not None:
        observation_keys.add("runtime")
        schema = "a22n-postcreate-observation-v2"
        runtime = observation.get("runtime")
        identity_keys = {
            "vmid", "boot_id", "daemon_id", "socket_device", "socket_inode",
            "socket_peer_pid", "socket_peer_uid", "socket_peer_gid",
        }
        if (
            not isinstance(expected_vm113_identity, dict)
            or expected_vm113_identity.keys() != identity_keys
            or type(expected_vm113_identity["vmid"]) is not int
            or expected_vm113_identity["vmid"] != 113
            or not isinstance(runtime, dict)
            or runtime.keys() != identity_keys
            or any(type(runtime[key]) is not type(value) or runtime[key] != value
                   for key, value in expected_vm113_identity.items())
        ):
            _fail("A22N_RECON_VM113_RUNTIME_MISMATCH")
    _expect_keys(observation, observation_keys, "A22N_RECON_OBSERVATION_INVALID")
    if (observation["schema_version"] != schema
            or observation["project_name"] != lock["project_name"]):
        _fail("A22N_RECON_PROJECT_MISMATCH")

    containers = _index_unique(observation["containers"], "service", "A22N_RECON_CONTAINER_INVENTORY_INVALID")
    if set(containers) != set(lock["services"]):
        _fail("A22N_RECON_SERVICE_INVENTORY_MISMATCH")
    container_ids: set[str] = set()
    network_names = {key: value["name"] for key, value in runtime_receipt["networks"].items()}
    observed_container_ids: dict[str, str] = {}
    for service, container in containers.items():
        container_keys = {
            "id", "service", "project_name", "state", "running", "image_id", "labels",
            "effective_config", "networks", "mounts",
        }
        if expected_vm113_identity is not None:
            container_keys.add("security")
        _expect_keys(container, container_keys, "A22N_RECON_CONTAINER_INVALID")
        cid = container["id"]
        if not isinstance(cid, str) or OBJECT_ID.fullmatch(cid) is None or cid in container_ids:
            _fail("A22N_RECON_CONTAINER_ID_INVALID")
        container_ids.add(cid)
        observed_container_ids[service] = cid
        if (container["project_name"] != lock["project_name"] or container["state"] != "created"
                or container["running"] is not False):
            _fail("A22N_RECON_CONTAINER_NOT_CREATED_STOPPED")
        pin = lock["services"][service]
        if container["image_id"] != pin["image_id"]:
            _fail("A22N_RECON_IMAGE_ID_MISMATCH")
        _validate_observed_effective_config(container["effective_config"], pin["effective_config"])
        if expected_vm113_identity is not None:
            _validate_vm113_security(container["security"], pin["effective_config"], containers, network_names)
        labels = container["labels"]
        if not isinstance(labels, dict) or labels != runtime_receipt["service_labels"][service]:
            _fail("A22N_RECON_COMPOSE_LABEL_MISMATCH")

        expected_networks = pin["effective_config"]["networks"]
        if not isinstance(expected_networks, list):
            _fail("A22N_RECON_NETWORK_POLICY_INVALID")
        actual_networks = _index_unique(container["networks"], "key", "A22N_RECON_NETWORK_ATTACHMENTS_INVALID")
        expected_keys = {item["name"] for item in expected_networks}
        if set(actual_networks) != expected_keys:
            _fail("A22N_RECON_NETWORK_ATTACHMENTS_MISMATCH")
        for network_policy in expected_networks:
            key = network_policy["name"]
            attachment = actual_networks[key]
            _expect_keys(attachment, {
                "key", "name", "network_id", "aliases", "ipv4_address", "ipv6_address",
            }, "A22N_RECON_NETWORK_ATTACHMENT_INVALID")
            if (attachment["name"] != network_names[key]
                    or attachment["network_id"] != runtime_receipt["networks"][key]["id"]
                    or attachment["aliases"] != network_policy["aliases"]
                    or attachment["ipv4_address"] != network_policy["ipv4_address"]
                    or attachment["ipv6_address"] != network_policy["ipv6_address"]):
                _fail("A22N_RECON_NETWORK_ATTACHMENTS_MISMATCH")

        expected_mounts = [_mount_policy(item, runtime_receipt["volumes"])
                           for item in pin["effective_config"]["mounts"]]
        actual_mounts = container["mounts"]
        if not isinstance(actual_mounts, list) or len(actual_mounts) != len(expected_mounts):
            _fail("A22N_RECON_MOUNT_POLICY_MISMATCH")
        normalized_mounts = []
        for mount in actual_mounts:
            _expect_keys(mount, {
                "type", "source", "target", "read_only", "source_key",
                "volume_identity_sha256", "source_sha256",
            },
                         "A22N_RECON_MOUNT_INVALID")
            if type(mount["read_only"]) is not bool:
                _fail("A22N_RECON_MOUNT_INVALID")
            if mount["type"] == "volume":
                source_key = mount["source_key"]
                if (not isinstance(source_key, str) or source_key not in runtime_receipt["volumes"]
                        or mount["source"] != runtime_receipt["volumes"][source_key]["name"]
                        or mount["volume_identity_sha256"]
                        != runtime_receipt["volumes"][source_key]["identity_sha256"]
                        or mount["source_sha256"] is not None):
                    _fail("A22N_RECON_VOLUME_IDENTITY_MISMATCH")
            elif mount["source_key"] is not None or mount["volume_identity_sha256"] is not None:
                _fail("A22N_RECON_MOUNT_INVALID")
            normalized_mounts.append({key: mount[key] for key in (
                "type", "source", "target", "read_only", "source_key",
                "volume_identity_sha256", "source_sha256",
            )})
        if sorted(normalized_mounts, key=lambda item: (item["target"], item["type"])) != sorted(
            expected_mounts, key=lambda item: (item["target"], item["type"]),
        ):
            _fail("A22N_RECON_MOUNT_POLICY_MISMATCH")

    observed_networks = _index_unique(observation["networks"], "key", "A22N_RECON_NETWORK_INVENTORY_INVALID")
    if set(observed_networks) != set(lock["networks"]):
        _fail("A22N_RECON_NETWORK_INVENTORY_MISMATCH")
    network_ids: dict[str, str] = {}
    seen_network_ids: set[str] = set()
    for key, network in observed_networks.items():
        _expect_keys(network, {"key", "id", "name", "driver", "internal", "ipam_subnets", "labels"},
                     "A22N_RECON_NETWORK_INVALID")
        if type(network["internal"]) is not bool:
            _fail("A22N_RECON_NETWORK_INVALID")
        pin = lock["networks"][key]
        expected = runtime_receipt["networks"][key]
        if (network["id"] != expected["id"] or network["name"] != expected["name"]
                or network["driver"] != (pin["driver"] or "bridge") or network["internal"] != pin["internal"]
                or network["ipam_subnets"] != pin["ipam_subnets"]
                or not isinstance(network["labels"], dict)
                or network["labels"] != runtime_receipt["network_labels"][key]):
            _fail("A22N_RECON_NETWORK_MISMATCH")
        if network["id"] in seen_network_ids:
            _fail("A22N_RECON_NETWORK_INVENTORY_INVALID")
        seen_network_ids.add(network["id"])
        network_ids[key] = network["id"]

    observed_volumes = _index_unique(observation["volumes"], "key", "A22N_RECON_VOLUME_INVENTORY_INVALID")
    if set(observed_volumes) != set(lock["volumes"]):
        _fail("A22N_RECON_VOLUME_INVENTORY_MISMATCH")
    volume_fingerprints: dict[str, str] = {}
    volume_names_observed: dict[str, str] = {}
    seen_volume_ids: set[str] = set()
    for key, volume in observed_volumes.items():
        _expect_keys(volume, {
            "key", "identity_sha256", "name", "driver", "options", "labels",
        }, "A22N_RECON_VOLUME_INVALID")
        pin = lock["volumes"][key]
        expected = runtime_receipt["volumes"][key]
        if (volume["identity_sha256"] != expected["identity_sha256"] or volume["name"] != expected["name"]
                or volume["driver"] != (pin["driver"] or "local")
                or volume["options"] != pin["options"] or not isinstance(volume["labels"], dict)
                or volume["labels"] != runtime_receipt["volume_labels"][key]):
            _fail("A22N_RECON_VOLUME_MISMATCH")
        if volume["identity_sha256"] in seen_volume_ids:
            _fail("A22N_RECON_VOLUME_INVENTORY_INVALID")
        seen_volume_ids.add(volume["identity_sha256"])
        volume_fingerprints[key] = volume["identity_sha256"]
        volume_names_observed[key] = volume["name"]

    return {
        "schema_version": "a22n-create-reconciliation-candidate-v1",
        "status": "reconciled_candidate_only",
        "authorization": False,
        "source_input_sha256": source_hashes,
        "input_sha256": {
            "observation": _sha(observation_bytes), "lock": _sha(lock_bytes),
            "compose": _sha(compose_bytes), "runtime_receipt": _sha(runtime_receipt_bytes),
        },
        "project_name": lock["project_name"],
        "compose_sha256": lock["canonical_compose_sha256"],
        "container_ids": observed_container_ids,
        "network_ids": network_ids,
        "volume_names": volume_names_observed,
        "volume_identity_sha256": volume_fingerprints,
        **({"runtime": dict(expected_vm113_identity)} if expected_vm113_identity is not None else {}),
    }
