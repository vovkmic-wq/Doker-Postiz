"""Pure, candidate-only validator for the static A22-N prestart inventory.

This module consumes already rendered Compose JSON, role bindings and a
prestart-lock artifact. It never contacts Docker/Compose or starts a service.
Artifact hashes are provenance only; they are not signatures or authorization.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from strict_json import loads as strict_json_loads


SCHEMA_PATH = Path(__file__).with_name("a22n-prestart-lock.schema.json")
EXPECTED_ROLES = {"ui", "api", "support"}
ALLOWED_SERVICE_KEYS = {
    "image", "read_only", "user", "cap_drop", "cap_add", "devices", "pid", "ipc",
    "security_opt", "ports", "networks", "volumes", "deploy", "entrypoint", "command",
}
PINNED_REF = re.compile(r".+@sha256:([a-f0-9]{64})\Z")
SAFE_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}\Z")
NONROOT_UID_GID = re.compile(r"[1-9][0-9]*:[1-9][0-9]*\Z")


class PrestartContractError(ValueError):
    """Stable refusal for a malformed or unsafe static prestart contract."""


def _fail(code: str) -> None:
    raise PrestartContractError(code)


def _canonical_sha(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def _validate_lock_schema(lock: dict[str, Any]) -> None:
    try:
        schema = strict_json_loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise PrestartContractError("A22N_PRESTART_SCHEMA_INVALID") from exc
    errors = sorted(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(lock),
                    key=lambda error: list(error.absolute_path))
    if errors:
        _fail("A22N_PRESTART_LOCK_SCHEMA_INVALID")


def _safe_user(value: Any) -> bool:
    return isinstance(value, str) and NONROOT_UID_GID.fullmatch(value) is not None


def _normalize_networks(service: dict[str, Any], compose_networks: dict[str, Any]) -> list[str]:
    if "network_mode" in service:
        _fail("A22N_PRESTART_NETWORK_MODE_FORBIDDEN")
    raw = service.get("networks")
    if not isinstance(raw, (dict, list)) or not raw:
        _fail("A22N_PRESTART_NETWORK_INVALID")
    names = list(raw) if isinstance(raw, dict) else raw
    if any(not isinstance(name, str) or not SAFE_NAME.fullmatch(name) for name in names):
        _fail("A22N_PRESTART_NETWORK_INVALID")
    for name in names:
        definition = compose_networks.get(name)
        if not isinstance(definition, dict) or definition.get("internal") is not True or definition.get("external") is True:
            _fail("A22N_PRESTART_NETWORK_NOT_INTERNAL")
        if (set(definition) - {"internal", "external", "name", "driver"}
                or definition.get("driver") not in (None, "bridge")
                or ("name" in definition and (not isinstance(definition["name"], str)
                                               or not SAFE_NAME.fullmatch(definition["name"])) )):
            _fail("A22N_PRESTART_NETWORK_UNSUPPORTED")
    return sorted(names)


def _normalize_mounts(service: dict[str, Any], compose_volumes: dict[str, Any]) -> list[dict[str, Any]]:
    raw = service.get("volumes", [])
    if not isinstance(raw, list):
        _fail("A22N_PRESTART_MOUNT_INVALID")
    mounts = []
    noncanonical_target = False
    for mount in raw:
        if not isinstance(mount, dict) or mount.get("type") != "volume":
            _fail("A22N_PRESTART_MOUNT_UNSAFE")
        source, target, read_only = mount.get("source"), mount.get("target"), mount.get("read_only", False)
        if (not isinstance(source, str) or not SAFE_NAME.fullmatch(source)
                or source not in compose_volumes or not isinstance(compose_volumes[source], dict)
                or compose_volumes[source].get("external") is True
                or set(compose_volumes[source]) - {"external", "name"}
                or ("name" in compose_volumes[source] and
                    (not isinstance(compose_volumes[source]["name"], str)
                     or not SAFE_NAME.fullmatch(compose_volumes[source]["name"])))
                or not isinstance(target, str) or not target.startswith("/")
                or ".." in target.split("/") or "." in target.split("/")
                or "\\" in target or "\x00" in target or type(read_only) is not bool):
            _fail("A22N_PRESTART_MOUNT_UNSAFE")
        if any(key in mount for key in ("bind", "volume", "tmpfs")):
            _fail("A22N_PRESTART_MOUNT_UNSUPPORTED")
        components = [part for part in target.split("/") if part]
        normalized_target = "/" + "/".join(components)
        if normalized_target == "/":
            _fail("A22N_PRESTART_MOUNT_UNSAFE")
        noncanonical_target |= normalized_target != target
        mounts.append({"source": source, "target": normalized_target, "read_only": read_only})
    targets = [item["target"] for item in mounts]
    if len(set(targets)) != len(targets):
        _fail("A22N_PRESTART_MOUNT_DUPLICATE_TARGET")
    if noncanonical_target:
        _fail("A22N_PRESTART_MOUNT_TARGET_NONCANONICAL")
    for left in targets:
        if any(right.startswith(left.rstrip("/") + "/") for right in targets if right != left):
            _fail("A22N_PRESTART_MOUNT_TARGET_OVERLAP")
    return sorted(mounts, key=lambda item: (item["target"], item["source"]))


def _memory_bytes(value: Any) -> int:
    if type(value) is int and value > 0:
        return value
    if not isinstance(value, str):
        _fail("A22N_PRESTART_RESOURCE_INVALID")
    match = re.fullmatch(r"([1-9][0-9]*)(B|K|KB|M|MB|G|GB|T|TB)?", value.upper())
    if not match:
        _fail("A22N_PRESTART_RESOURCE_INVALID")
    factor = {None: 1, "B": 1, "K": 1024, "KB": 1024, "M": 1024**2,
              "MB": 1024**2, "G": 1024**3, "GB": 1024**3, "T": 1024**4, "TB": 1024**4}[match.group(2)]
    return int(match.group(1)) * factor


def _normalize_resources(service: dict[str, Any]) -> dict[str, Any]:
    try:
        deploy = service["deploy"]
        resources = deploy["resources"]
        if set(deploy) != {"resources"} or set(resources) != {"limits"}:
            _fail("A22N_PRESTART_RESOURCE_INVALID")
        limits = resources["limits"]
        if set(limits) != {"cpus", "memory"}:
            _fail("A22N_PRESTART_RESOURCE_INVALID")
        raw_cpus = limits["cpus"]
        if type(raw_cpus) not in (int, float, str):
            _fail("A22N_PRESTART_RESOURCE_INVALID")
        cpus = float(limits["cpus"])
        memory = _memory_bytes(limits["memory"])
    except (KeyError, TypeError, ValueError, OverflowError):
        _fail("A22N_PRESTART_RESOURCE_INVALID")
    if not 0 < cpus < float("inf"):
        _fail("A22N_PRESTART_RESOURCE_INVALID")
    return {"cpus": cpus, "memory_bytes": memory}


def _argv(value: Any, code: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) or "\x00" in item for item in value):
        _fail(code)
    if (value and Path(value[0]).name in {"sh", "bash", "dash", "ash"}) or "-c" in value:
        _fail("A22N_PRESTART_SHELL_COMMAND_FORBIDDEN")
    return value


def _service_security(service: dict[str, Any], networks: dict[str, Any], volumes: dict[str, Any]) -> dict[str, Any]:
    if set(service) - ALLOWED_SERVICE_KEYS:
        _fail("A22N_PRESTART_UNKNOWN_SERVICE_FIELD")
    if service.get("read_only") is not True or not _safe_user(service.get("user")):
        _fail("A22N_PRESTART_HARDENING_REQUIRED")
    if service.get("cap_drop") != ["ALL"] or service.get("cap_add", []) != []:
        _fail("A22N_PRESTART_CAPABILITIES_UNSAFE")
    if service.get("security_opt") != ["no-new-privileges:true"]:
        _fail("A22N_PRESTART_NO_NEW_PRIVILEGES_REQUIRED")
    if service.get("devices", []) != []:
        _fail("A22N_PRESTART_DEVICE_FORBIDDEN")
    if service.get("pid", "private") not in {"private", None} or service.get("ipc", "private") not in {"private", None}:
        _fail("A22N_PRESTART_HOST_NAMESPACE_FORBIDDEN")
    if service.get("ports", []) != []:
        _fail("A22N_PRESTART_PUBLISHED_PORT_FORBIDDEN")
    return {
        "read_only": True, "user": service["user"], "cap_drop": ["ALL"], "cap_add": [], "devices": [],
        "pid_mode": "private", "ipc_mode": "private",
        "security_opt": ["no-new-privileges:true"],
        "mounts": _normalize_mounts(service, volumes), "networks": _normalize_networks(service, networks),
        "ports": [], "resources": _normalize_resources(service),
        "entrypoint": _argv(service.get("entrypoint"), "A22N_PRESTART_ENTRYPOINT_INVALID"),
        "command": _argv(service.get("command"), "A22N_PRESTART_COMMAND_INVALID"),
    }


def build_candidate(compose: dict[str, Any], bindings: dict[str, Any], lock: dict[str, Any]) -> dict[str, Any]:
    """Build a candidate-only static plan from canonical merged Compose JSON."""
    _validate_lock_schema(lock)
    if not isinstance(compose, dict) or set(compose) - {"services", "networks", "volumes", "name"}:
        _fail("A22N_PRESTART_COMPOSE_INVALID")
    services = compose.get("services")
    networks = compose.get("networks")
    volumes = compose.get("volumes", {})
    locked = lock["services"]
    if not isinstance(services, dict) or set(services) != set(locked):
        _fail("A22N_PRESTART_SERVICE_INVENTORY_MISMATCH")
    if not isinstance(networks, dict) or not isinstance(volumes, dict):
        _fail("A22N_PRESTART_COMPOSE_INVALID")
    if (not isinstance(bindings, dict) or set(bindings) != {"schema_version", "instance_id", "services"}
            or bindings.get("schema_version") != 1 or bindings.get("instance_id") != lock["instance_id"]
            or not isinstance(bindings.get("services"), dict) or set(bindings["services"]) != set(services)):
        _fail("A22N_PRESTART_BINDINGS_INVALID")
    roles = bindings["services"]
    role_counts = {role: 0 for role in EXPECTED_ROLES}
    result_services = {}
    for name, cfg in services.items():
        pin = locked[name]
        if not isinstance(cfg, dict) or roles.get(name) != pin["role"]:
            _fail("A22N_PRESTART_BINDING_ROLE_MISMATCH")
        role_counts[pin["role"]] += 1
        image_ref = cfg.get("image")
        match = PINNED_REF.fullmatch(image_ref) if isinstance(image_ref, str) else None
        if (not match or image_ref != pin["image_ref"] or "sha256:" + match.group(1) != pin["image_id"]):
            _fail("A22N_PRESTART_IMAGE_PIN_MISMATCH")
        security = _service_security(cfg, networks, volumes)
        if security != pin["security"]:
            _fail("A22N_PRESTART_SECURITY_MISMATCH")
        result_services[name] = {
            "role": pin["role"], "image_ref": pin["image_ref"], "image_id": pin["image_id"],
            "source_receipt_sha256": pin["source_receipt_sha256"],
            "build_receipt_sha256": pin["build_receipt_sha256"], "security": security,
        }
    if any(role_counts[role] < 1 for role in EXPECTED_ROLES):
        _fail("A22N_PRESTART_REQUIRED_ROLE_MISSING")
    used_networks = {name for service in result_services.values() for name in service["security"]["networks"]}
    used_volumes = {mount["source"] for service in result_services.values() for mount in service["security"]["mounts"]}
    if set(networks) != used_networks or set(volumes) != used_volumes:
        _fail("A22N_PRESTART_UNBOUND_NETWORK_OR_VOLUME")
    return {
        "schema_version": 1, "plan_status": "candidate_only", "instance_id": lock["instance_id"],
        "agent_version": "0.15.28", "volume": lock["volume"], "services": result_services,
        "provenance": {
            "compose_sha256": _canonical_sha(compose), "bindings_sha256": _canonical_sha(bindings),
            "prestart_lock_sha256": _canonical_sha(lock),
            "note": "Artifact hashes provide provenance only; they are not signatures or approval.",
        },
    }


def validate_candidate(candidate: dict[str, Any]) -> None:
    """Validate candidate envelope only; this never grants execution authority."""
    if not isinstance(candidate, dict) or candidate.get("plan_status") != "candidate_only":
        _fail("A22N_PRESTART_CANDIDATE_INVALID")
    services = candidate.get("services")
    if (candidate.get("agent_version") != "0.15.28" or not isinstance(services, dict)
            or any(not isinstance(service, dict) for service in services.values())):
        _fail("A22N_PRESTART_CANDIDATE_INVALID")
    if not EXPECTED_ROLES <= {service.get("role") for service in services.values()}:
        _fail("A22N_PRESTART_REQUIRED_ROLE_MISSING")
