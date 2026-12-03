"""Assemble an artifact-only, one-profile A22-N plan from pinned snapshots.

This candidate-only command never calls Docker, Compose, Proxmox, SSH, or a model. Its inputs
are exported JSON artifacts: rendered Compose configuration, a normalized
read-only container inspection snapshot, explicit role bindings, and the
checked-in image lock. Runtime network evidence retains raw Docker
``HostConfig.NetworkMode`` beside its normalized Compose target. The NEWS
OpenCode sidecar must carry direct locked ``opencode_rpc`` and model-network
attachments; inherited service network namespaces are rejected. Stage artifacts in a directory not writable by other
users. POSIX reads use O_NOFOLLOW and descriptor/path identity checks; Windows
uses descriptor/path identity checks and still relies on the staging directory's
ACL because Python exposes no portable openat/O_NOFOLLOW equivalent there.
This tool is not a trust root for a hostile OS account. Recorded source hashes
are provenance only; they are not signatures or artifact attestations. The plan's
0.15.28 value is declarative. The live soak controller must still verify the
installed wheel in every container before scheduling work, and this artifact
does not authorize starting A22-N.

Production build/validation remains blocked until the runtime image lock contains
the hash-backed full merged service inventory and security contract.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
from pathlib import PurePosixPath
import re
import stat
import sys
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from a22n_runtime_image_pin import EXPECTED


SCHEMA_VERSION = 1
PLAN_SCHEMA_VERSION = 2
PROFILE = "news"
VOLUME_PATH = "/srv/max-postiz-e1"
RUN_ROOT = "/srv/max-postiz-e1/a22n-news-ru"
SECRET_ROOT = "/run/" + "secrets"
SCRIPT_ROOT = "/run/e8"
ROLE_NAMES = ("ingestion", "prepare", "verify_prepare", "dispatch", "backlog", "api")
WORKLOAD_ROLES = ("postiz_ui", "profile_api")
MAX_ARTIFACT_BYTES = 16 * 1024 * 1024
ID_PATTERN = re.compile(r"[a-f0-9]{64}\Z")
IMAGE_PATTERN = re.compile(r"sha256:[a-f0-9]{64}\Z")
FORBIDDEN_KEY = re.compile(
    r"(?:password|passwd|secret|token|credential|cookie|authorization|api[_-]?key|private[_-]?key)",
    re.IGNORECASE,
)
INLINE_SECRET = re.compile(
    r"(?i)(?:\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}|"
    r"\b[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@|"
    r"\b(?:password|passwd|secret|token|api[_-]?key)\s*=\s*[^\s,;]+|"
    r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----)"
)
SENSITIVE_ARG = re.compile(
    r"(?i)^(?:--?(?:token|password|passwd|secret|credential|authorization|auth|cookie|set-cookie|api-key|apikey)|-h)$"
)
SENSITIVE_HEADER = re.compile(
    r"(?i)(?:^|\s)(?:authorization|proxy-authorization|cookie|set-cookie|x-api-key)\s*:"
)
VERIFY_FLAGS = {
    "--start",
    "--instance",
    "--profile-revision",
    "--observation-id",
    "--draft-id",
    "--control-dsn-file",
    "--events-dsn-file",
    "--hub-dsn-file",
    "--settings-root",
    "--hour",
}
COMMAND_SCRIPTS = {"ingestion": "soak_ingestion.py", "prepare": "soak_news_prepare.py"}
LOCKED_IMAGE_ALIAS_PREFIXES = {
    "opencode_editorial_base": "max-postiz-e8-editorial-base",
    "news_prepare": "max-postiz-news-prepare-e8",
    "model_gateway": "max-postiz-news-model-gateway-e8",
}
SECURITY_COMPOSE_FIELDS = {
    "privileged",
    "mounts",
    "cap_add",
    "cap_drop",
    "devices",
    "pid_mode",
    "ipc_mode",
    "entrypoint",
    "command",
    "user",
    "read_only",
    "security_opt",
}
SECURITY_RUNTIME_FIELDS = {
    "mounts",
    "capabilities",
    "devices",
    "pid_mode",
    "ipc_mode",
    "entrypoint",
    "command",
    "user",
    "read_only",
    "security_opt",
}
PLAN_SCHEMA_VERSION = 2
FULL_STACK_SECURITY_LOCK_SCHEMA = "a22n-full-stack-security-lock.schema.json"
RUNTIME_SECURITY_SCHEMA = "a22n-runtime-security-evidence.schema.json"
ALLOWED_BRIDGE_OPTIONS = {
    "com.docker.network.bridge.enable_icc",
    "com.docker.network.bridge.enable_ip_masquerade",
    "com.docker.network.bridge.host_binding_ipv4",
    "com.docker.network.driver.mtu",
}


class PlanError(ValueError):
    """A safe, stable-code plan validation failure."""


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise PlanError("A22N_JSON_DUPLICATE_KEY")
        result[key] = value
    return result


def _read_json(path: Path) -> tuple[Any, bytes]:
    fd = None
    try:
        _check_path_components(path)
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags)
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_ARTIFACT_BYTES:
            raise PlanError("A22N_ARTIFACT_INVALID")
        if os.name != "nt" and before.st_uid != os.getuid():
            raise PlanError("A22N_ARTIFACT_INVALID")
        if os.name != "nt" and before.st_mode & 0o022:
            raise PlanError("A22N_ARTIFACT_INVALID")
        chunks = []
        remaining = MAX_ARTIFACT_BYTES + 1
        while remaining:
            block = os.read(fd, min(1024 * 1024, remaining))
            if not block:
                break
            chunks.append(block)
            remaining -= len(block)
        raw = b"".join(chunks)
        after = os.fstat(fd)
        _check_path_components(path)
        current = os.stat(path, follow_symlinks=False)

        def identity(item):
            return (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)

        if (
            not raw
            or len(raw) > MAX_ARTIFACT_BYTES
            or stat.S_ISLNK(current.st_mode)
            or identity(before) != identity(after)
            or identity(after) != identity(current)
        ):
            raise PlanError("A22N_ARTIFACT_CHANGED_DURING_READ")
        value = json.loads(raw, object_pairs_hook=_reject_duplicate_pairs)
    except PlanError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise PlanError("A22N_ARTIFACT_INVALID") from None
    finally:
        if fd is not None:
            os.close(fd)
    if not isinstance(value, dict):
        raise PlanError("A22N_ARTIFACT_INVALID")
    return value, raw


def _check_no_inline_secrets(value: Any) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = str(key).lower()
            if FORBIDDEN_KEY.search(normalized):
                if normalized.endswith(("_file", "_path")) and isinstance(child, str):
                    _safe_path(child, (RUN_ROOT, SECRET_ROOT), "A22N_INLINE_SECRET_FIELD")
                elif normalized == "secrets" and _secret_file_references(child):
                    continue
                else:
                    raise PlanError("A22N_INLINE_SECRET_FIELD")
            _check_no_inline_secrets(child)
    elif isinstance(value, list):
        for child in value:
            _check_no_inline_secrets(child)
    elif isinstance(value, str) and (INLINE_SECRET.search(value) or SENSITIVE_HEADER.search(value)):
        raise PlanError("A22N_INLINE_SECRET_VALUE")


def _require_exact_keys(value: Any, keys: set[str], code: str) -> dict:
    if not isinstance(value, dict) or set(value) != keys:
        raise PlanError(code)
    return value


def _string(value: Any, code: str, *, max_length: int = 1024) -> str:
    if not isinstance(value, str) or not value or len(value) > max_length or "\x00" in value:
        raise PlanError(code)
    return value


def _positive_int(value: Any, code: str, *, allow_zero: bool = False) -> int:
    if type(value) is not int or value < (0 if allow_zero else 1):
        raise PlanError(code)
    return value


def _network_options(value: Any) -> dict[str, str]:
    if not isinstance(value, dict) or set(value) - ALLOWED_BRIDGE_OPTIONS:
        raise PlanError("A22N_NETWORK_OPTIONS_INVALID")
    result = {}
    for key, option in value.items():
        if not isinstance(option, str) or not option or "\x00" in option:
            raise PlanError("A22N_NETWORK_OPTIONS_INVALID")
        if key in {
            "com.docker.network.bridge.enable_icc",
            "com.docker.network.bridge.enable_ip_masquerade",
        } and option not in {"true", "false"}:
            raise PlanError("A22N_NETWORK_OPTIONS_INVALID")
        if key == "com.docker.network.driver.mtu":
            if not option.isdigit() or not 576 <= int(option) <= 9000:
                raise PlanError("A22N_NETWORK_OPTIONS_INVALID")
        if key == "com.docker.network.bridge.host_binding_ipv4":
            try:
                ipaddress.ip_address(option)
            except ValueError:
                raise PlanError("A22N_NETWORK_OPTIONS_INVALID") from None
        result[key] = option
    return result


def _normalize_ipam(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"driver", "config"}:
        raise PlanError("A22N_NETWORK_IPAM_INVALID")
    if value["driver"] != "default" or not isinstance(value["config"], list) or not value["config"]:
        raise PlanError("A22N_NETWORK_IPAM_INVALID")
    config = []
    seen = set()
    for row in value["config"]:
        if not isinstance(row, dict) or not {"subnet"} <= set(row) or set(row) - {
            "subnet", "ip_range", "gateway"
        }:
            raise PlanError("A22N_NETWORK_IPAM_INVALID")
        if (
            not isinstance(row["subnet"], str)
            or any(key in row and row[key] is not None and not isinstance(row[key], str)
                   for key in ("ip_range", "gateway"))
        ):
            raise PlanError("A22N_NETWORK_IPAM_INVALID")
        try:
            subnet = ipaddress.ip_network(row["subnet"], strict=True)
            ip_range = ipaddress.ip_network(row["ip_range"], strict=True) if row.get("ip_range") else None
            gateway = ipaddress.ip_address(row["gateway"]) if row.get("gateway") else None
        except (TypeError, ValueError):
            raise PlanError("A22N_NETWORK_IPAM_INVALID") from None
        if (
            str(subnet) in seen
            or ip_range is not None and (ip_range.version != subnet.version or not ip_range.subnet_of(subnet))
            or gateway is not None and (gateway.version != subnet.version or gateway not in subnet)
        ):
            raise PlanError("A22N_NETWORK_IPAM_INVALID")
        seen.add(str(subnet))
        normalized = {"subnet": str(subnet)}
        if ip_range is not None:
            normalized["ip_range"] = str(ip_range)
        if gateway is not None:
            normalized["gateway"] = str(gateway)
        config.append(normalized)
    return {"driver": "default", "config": config}


def _normalize_network_definition(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {
        "driver", "internal", "external", "name", "driver_opts", "ipam"
    }:
        raise PlanError("A22N_NETWORK_DEFINITION_INVALID")
    name = value["name"]
    if (
        value["driver"] != "bridge"
        or value["internal"] is not True
        or value["external"] is not False
        or not isinstance(name, str)
        or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", name)
    ):
        raise PlanError("A22N_NETWORK_DEFINITION_INVALID")
    return {
        "driver": "bridge",
        "internal": True,
        "external": False,
        "name": name,
        "options": _network_options(value["driver_opts"]),
        "ipam": _normalize_ipam(value["ipam"]),
    }


def _locked_network(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"definition", "services"}:
        raise PlanError("A22N_NETWORK_LOCK_INVALID")
    definition = value["definition"]
    if not isinstance(definition, dict) or set(definition) != {
        "driver", "internal", "external", "name", "options", "ipam"
    }:
        raise PlanError("A22N_NETWORK_LOCK_INVALID")
    raw_definition = {
        "driver": definition["driver"],
        "internal": definition["internal"],
        "external": definition["external"],
        "name": definition["name"],
        "driver_opts": definition["options"],
        "ipam": definition["ipam"],
    }
    normalized_definition = _normalize_network_definition(raw_definition)
    if not isinstance(value["services"], dict) or not value["services"]:
        raise PlanError("A22N_NETWORK_LOCK_INVALID")
    services = {}
    for service, attachment in value["services"].items():
        normalized = _service_network_attachments({"networks": {"net": attachment}})
        services[service] = normalized["net"]
    return {"definition": normalized_definition, "services": services}


def _service_network_attachments(service: dict) -> dict[str, dict[str, str | None]]:
    value = service.get("networks")
    if isinstance(value, list):
        items = {name: None for name in value if isinstance(name, str)}
        if len(items) != len(value):
            raise PlanError("A22N_SERVICE_NETWORKS_INVALID")
    elif isinstance(value, dict):
        items = value
    else:
        raise PlanError("A22N_SERVICE_NETWORKS_INVALID")
    if not items:
        raise PlanError("A22N_SERVICE_NETWORKS_INVALID")
    result = {}
    for name, options in items.items():
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", name):
            raise PlanError("A22N_SERVICE_NETWORKS_INVALID")
        if options is None:
            options = {}
        if not isinstance(options, dict) or set(options) - {"ipv4_address", "ipv6_address"}:
            raise PlanError("A22N_SERVICE_NETWORKS_INVALID")
        normalized = {"ipv4_address": None, "ipv6_address": None}
        for key in normalized:
            address = options.get(key)
            if address is not None:
                try:
                    parsed = ipaddress.ip_address(address)
                except (TypeError, ValueError):
                    raise PlanError("A22N_SERVICE_NETWORKS_INVALID") from None
                if parsed.version != (4 if key == "ipv4_address" else 6):
                    raise PlanError("A22N_SERVICE_NETWORKS_INVALID")
                normalized[key] = str(parsed)
        result[name] = normalized
    return result


def _runtime_network_attachments(value: Any, *, allow_empty: bool = False) -> dict[str, dict[str, Any]]:
    if not isinstance(value, dict) or (not value and not allow_empty):
        raise PlanError("A22N_RUNTIME_NETWORK_INVALID")
    result = {}
    for name, row in value.items():
        if not isinstance(name, str) or not isinstance(row, dict) or set(row) != {
            "network_id", "ipv4_address", "ipv6_address"
        }:
            raise PlanError("A22N_RUNTIME_NETWORK_INVALID")
        network_id = row["network_id"]
        if not isinstance(network_id, str) or not ID_PATTERN.fullmatch(network_id):
            raise PlanError("A22N_RUNTIME_NETWORK_INVALID")
        normalized = {"network_id": network_id}
        for key, version in (("ipv4_address", 4), ("ipv6_address", 6)):
            address = row[key]
            if address in (None, ""):
                normalized[key] = None
            else:
                try:
                    parsed = ipaddress.ip_address(address)
                except (TypeError, ValueError):
                    raise PlanError("A22N_RUNTIME_NETWORK_INVALID") from None
                if parsed.version != version:
                    raise PlanError("A22N_RUNTIME_NETWORK_INVALID")
                normalized[key] = str(parsed)
        result[name] = normalized
    return result


def _runtime_network_definition(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {
        "network_id", "name", "driver", "internal", "options", "ipam", "attachments"
    }:
        raise PlanError("A22N_RUNTIME_NETWORK_INVALID")
    network_id = value["network_id"]
    if not isinstance(network_id, str) or not ID_PATTERN.fullmatch(network_id):
        raise PlanError("A22N_RUNTIME_NETWORK_INVALID")
    definition = _normalize_network_definition({
        "driver": value["driver"],
        "internal": value["internal"],
        "external": False,
        "name": value["name"],
        "driver_opts": value["options"],
        "ipam": value["ipam"],
    })
    attachments = value["attachments"]
    if not isinstance(attachments, dict):
        raise PlanError("A22N_RUNTIME_NETWORK_INVALID")
    normalized_attachments = {}
    for service, row in attachments.items():
        if not isinstance(service, str) or not isinstance(row, dict) or set(row) != {
            "container_id", "endpoint_id", "mac_address", "ipv4_address", "ipv6_address"
        }:
            raise PlanError("A22N_RUNTIME_NETWORK_INVALID")
        if (
            not isinstance(row["container_id"], str)
            or not ID_PATTERN.fullmatch(row["container_id"])
            or not isinstance(row["endpoint_id"], str)
            or not ID_PATTERN.fullmatch(row["endpoint_id"])
            or not isinstance(row["mac_address"], str)
            or not re.fullmatch(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}", row["mac_address"])
        ):
            raise PlanError("A22N_RUNTIME_NETWORK_INVALID")
        attachment = _runtime_network_attachments({
            service: {"network_id": network_id, "ipv4_address": row["ipv4_address"],
                      "ipv6_address": row["ipv6_address"]}
        })[service]
        normalized_attachments[service] = {
            "container_id": row["container_id"],
            "endpoint_id": row["endpoint_id"],
            "mac_address": row["mac_address"],
            "ipv4_address": attachment["ipv4_address"],
            "ipv6_address": attachment["ipv6_address"],
        }
    for attachment in normalized_attachments.values():
        _validate_attachment_ipam(attachment, definition["ipam"])
    return {"network_id": network_id, "definition": definition, "attachments": normalized_attachments}


def _validate_attachment_ipam(attachment: dict, ipam: dict) -> None:
    subnets = [ipaddress.ip_network(row["subnet"], strict=True) for row in ipam["config"]]
    for key, version in (("ipv4_address", 4), ("ipv6_address", 6)):
        address = attachment.get(key)
        if address is None:
            continue
        parsed = ipaddress.ip_address(address)
        if not any(network.version == version and parsed in network for network in subnets):
            raise PlanError("A22N_NETWORK_ATTACHMENT_OUTSIDE_IPAM")


def _check_path_components(path: Path) -> None:
    absolute = path.absolute()
    cursor = Path(absolute.anchor)
    for component in absolute.parts[1:-1]:
        cursor = cursor / component
        if cursor.is_symlink():
            raise PlanError("A22N_ARTIFACT_INVALID")
    if os.name != "nt":
        parent_info = path.parent.stat()
        if parent_info.st_mode & 0o022:
            raise PlanError("A22N_ARTIFACT_STAGING_NOT_PRIVATE")


def _safe_path(value: str, roots: tuple[str, ...], code: str) -> str:
    if not isinstance(value, str) or "\\" in value or "\x00" in value:
        raise PlanError(code)
    path = PurePosixPath(value)
    if not path.is_absolute() or ".." in path.parts or "." in path.parts:
        raise PlanError(code)
    normalized = str(path)
    if not any(normalized == root or normalized.startswith(root + "/") for root in roots):
        raise PlanError(code)
    return normalized


def _safe_command(value: Any) -> list[str]:
    if (
        not isinstance(value, list)
        or not value
        or any(not isinstance(item, str) or not item or "\x00" in item for item in value)
    ):
        raise PlanError("A22N_COMMAND_EVIDENCE_INVALID")
    if value[0] in {"sh", "bash", "dash", "ash", "cmd", "powershell", "pwsh"} or any(
        token in {"-c", "-lc", "/c", "-Command"} for token in value
    ):
        raise PlanError("A22N_SHELL_OR_CODE_EXECUTION_FORBIDDEN")
    _check_sensitive_argv(value)
    return value


def _security_evidence(compose: dict, runtime: dict) -> dict:
    if not SECURITY_COMPOSE_FIELDS <= set(compose) or not SECURITY_RUNTIME_FIELDS <= set(runtime):
        raise PlanError("A22N_SECURITY_EVIDENCE_MISSING")
    if compose["privileged"] is not False or runtime["privileged"] is not False:
        raise PlanError("A22N_PRIVILEGED_CONTAINER_FORBIDDEN")
    mounts = compose["mounts"]
    runtime_mounts = runtime["mounts"]
    for candidate in (mounts, runtime_mounts):
        if not isinstance(candidate, list):
            raise PlanError("A22N_MOUNT_EVIDENCE_INVALID")
        for mount in candidate:
            if not isinstance(mount, dict):
                raise PlanError("A22N_MOUNT_EVIDENCE_INVALID")
            if any(
                isinstance(mount.get(key), str)
                and mount[key].replace("\\", "/").lower().rstrip("/")
                in {"/var/run/docker.sock", "/run/docker.sock"}
                for key in ("source", "target")
            ):
                raise PlanError("A22N_DOCKER_SOCKET_MOUNT_FORBIDDEN")
    # No finalized per-service mount-root/target/RO contract exists yet. Reject every
    # mount until that policy is reviewed against the final merged Compose stack.
    if mounts or runtime_mounts:
        raise PlanError("A22N_MOUNT_POLICY_UNDEFINED")
    if mounts != runtime_mounts:
        raise PlanError("A22N_RUNTIME_SECURITY_MISMATCH")
    if compose["cap_add"] != [] or compose["cap_drop"] != ["ALL"]:
        raise PlanError("A22N_CAPABILITY_POLICY_VIOLATION")
    if runtime["capabilities"] != []:
        raise PlanError("A22N_CAPABILITY_POLICY_VIOLATION")
    if compose["devices"] != [] or runtime["devices"] != []:
        raise PlanError("A22N_DEVICE_ACCESS_FORBIDDEN")
    if compose["pid_mode"] != "private" or runtime["pid_mode"] != "private":
        raise PlanError("A22N_HOST_NAMESPACE_FORBIDDEN")
    if compose["ipc_mode"] != "private" or runtime["ipc_mode"] != "private":
        raise PlanError("A22N_HOST_NAMESPACE_FORBIDDEN")
    user = compose["user"]
    if (
        not isinstance(user, str)
        or not re.fullmatch(r"[1-9][0-9]*:[1-9][0-9]*", user)
        or runtime["user"] != user
    ):
        raise PlanError("A22N_NONROOT_USER_REQUIRED")
    if compose["read_only"] is not True or runtime["read_only"] is not True:
        raise PlanError("A22N_READ_ONLY_ROOT_REQUIRED")
    expected_security_opts = ["no-new-privileges:true"]
    if compose["security_opt"] != expected_security_opts:
        raise PlanError("A22N_NO_NEW_PRIVILEGES_REQUIRED")
    if runtime["security_opt"] != expected_security_opts:
        raise PlanError("A22N_RUNTIME_NO_NEW_PRIVILEGES_MISMATCH")
    entrypoint = _safe_command(compose["entrypoint"])
    command = _safe_command(compose["command"])
    if runtime["entrypoint"] != entrypoint or runtime["command"] != command:
        raise PlanError("A22N_RUNTIME_SECURITY_MISMATCH")
    return {
        "privileged": False,
        "mounts": [],
        "cap_add": [],
        "cap_drop": ["ALL"],
        "capabilities": [],
        "devices": [],
        "pid_mode": "private",
        "ipc_mode": "private",
        "entrypoint": entrypoint,
        "command": command,
        "user": user,
        "read_only": True,
        "security_opt": expected_security_opts,
    }


def _validate_external_schema(data: Any, schema_name: str, error_code: str) -> None:
    schema_path = Path(__file__).with_name(schema_name)
    try:
        schema = json.loads(schema_path.read_bytes(), object_pairs_hook=_reject_duplicate_pairs)
        if schema_name == FULL_STACK_SECURITY_LOCK_SCHEMA:
            service_pin = schema["$defs"]["servicePin"]
            aliases = dict(LOCKED_IMAGE_ALIAS_PREFIXES)
            aliases["llama_router"] = "sha256"
            service_pin["properties"]["image_key"] = {"enum": sorted(aliases)}
            conditions = []
            for image_key, prefix in aliases.items():
                pattern = (
                    r"^sha256:[a-f0-9]{64}$"
                    if prefix == "sha256"
                    else "^" + prefix + r":[a-f0-9]{64}$"
                )
                conditions.append({
                    "if": {"properties": {"image_key": {"const": image_key}}, "required": ["image_key"]},
                    "then": {"properties": {"image_ref": {"pattern": pattern}}},
                })
            service_pin["allOf"] = conditions
        Draft202012Validator.check_schema(schema)
        errors = list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(data))
    except Exception:
        raise PlanError(error_code) from None
    if errors:
        raise PlanError(error_code)


def _validate_runtime_evidence(runtime: dict) -> None:
    _validate_external_schema(runtime, RUNTIME_SECURITY_SCHEMA, "A22N_RUNTIME_EVIDENCE_SCHEMA_INVALID")


def _validate_full_stack_lock(full_stack: dict) -> None:
    _validate_external_schema(
        full_stack,
        FULL_STACK_SECURITY_LOCK_SCHEMA,
        "A22N_FULL_STACK_SECURITY_LOCK_INVALID",
    )


def _secret_file_references(value: Any) -> bool:
    if not isinstance(value, dict) or not value:
        return False
    for spec in value.values():
        if not isinstance(spec, dict) or set(spec) != {"file"}:
            return False
        try:
            _safe_path(spec["file"], (RUN_ROOT, SECRET_ROOT), "A22N_INLINE_SECRET_FIELD")
        except PlanError:
            return False
    return True


def _check_sensitive_argv(value: list[str]) -> None:
    for token in value:
        option = token.split("=", 1)[0]
        if SENSITIVE_ARG.fullmatch(option) or SENSITIVE_HEADER.search(token):
            raise PlanError("A22N_SENSITIVE_ARGUMENT_FORBIDDEN")


def _option_values(
    args: list[str], pair_flags: set[str], boolean_flags: set[str]
) -> tuple[dict, set[str]]:
    values = {}
    enabled = set()
    index = 0
    while index < len(args):
        flag = args[index]
        if flag in boolean_flags:
            if flag in enabled or flag in values:
                raise PlanError("A22N_ROLE_ARGUMENTS_INVALID")
            enabled.add(flag)
            index += 1
            continue
        if flag not in pair_flags or flag in values or index + 1 >= len(args):
            raise PlanError("A22N_ROLE_ARGUMENTS_INVALID")
        values[flag] = args[index + 1]
        index += 2
    return values, enabled


def _argv(value: Any, role: str, instance_id: str) -> list[str]:
    if (
        not isinstance(value, list)
        or len(value) < 2
        or any(not isinstance(item, str) or not item or "\x00" in item for item in value)
    ):
        raise PlanError("A22N_ROLE_TEMPLATE_INVALID")
    _check_sensitive_argv(value)
    if value[0] != "/opt/venv/bin/python":
        raise PlanError("A22N_EXECUTABLE_FORBIDDEN")
    script = value[1]
    script_path = PurePosixPath(script)
    if (
        not script_path.is_absolute()
        or script_path.parent != PurePosixPath(SCRIPT_ROOT)
        or script_path.name != COMMAND_SCRIPTS.get(role)
    ):
        raise PlanError("A22N_SCRIPT_PATH_INVALID")
    for token in value[2:]:
        if token in {"-c", "-m", "--", "sh", "bash", "cmd", "powershell", "pwsh"}:
            raise PlanError("A22N_SHELL_OR_CODE_EXECUTION_FORBIDDEN")
        if token.startswith("/"):
            _safe_path(token, (RUN_ROOT, SECRET_ROOT, SCRIPT_ROOT), "A22N_ROLE_PATH_INVALID")
    args = value[2:]
    if role == "ingestion":
        pair_flags = {
            "--dsn-file",
            "--instance",
            "--profile",
            "--start",
            "--hour",
            "--poll-seconds",
        }
        boolean_flags = {"--report-only", "--news-russian", "--russian-worker-fixture"}
        values, enabled = _option_values(args, pair_flags, boolean_flags)
        if (
            set(values) != pair_flags
            or enabled != boolean_flags
            or values["--instance"] != instance_id
            or values["--profile"] not in {"news", "{profile}"}
            or values["--start"] != "{start}"
            or values["--hour"] != "{hour}"
        ):
            raise PlanError("A22N_NEWS_RU_ARGUMENTS_INVALID")
        try:
            poll = int(values["--poll-seconds"])
        except ValueError:
            raise PlanError("A22N_NEWS_RU_ARGUMENTS_INVALID") from None
        if not 1 <= poll <= 3600:
            raise PlanError("A22N_NEWS_RU_ARGUMENTS_INVALID")
        _safe_path(values["--dsn-file"], (RUN_ROOT, SECRET_ROOT), "A22N_ROLE_PATH_INVALID")
    else:
        pair_flags = {
            "--root",
            "--dsn-file",
            "--inbox-dir",
            "--control-dsn-file",
            "--events-dsn-file",
            "--permit-file",
            "--journal",
            "--hour",
            "--start",
            "--worker-wait-seconds",
        }
        boolean_flags = {"--pinned-models", "--russian-worker", "--worker-readback"}
        values, enabled = _option_values(args, pair_flags, boolean_flags)
        required_pairs = pair_flags - {"--worker-wait-seconds"}
        if (
            not required_pairs <= set(values)
            or set(values) - pair_flags
            or not {"--russian-worker", "--worker-readback", "--pinned-models"} <= enabled
        ):
            raise PlanError("A22N_NEWS_RU_ARGUMENTS_INVALID")
        if values.get("--start") != "{start}" or values.get("--hour") != "{hour}":
            raise PlanError("A22N_NEWS_RU_ARGUMENTS_INVALID")
        for flag in ("--root", "--inbox-dir", "--permit-file", "--journal"):
            _safe_path(values[flag], (RUN_ROOT,), "A22N_ROLE_PATH_INVALID")
        for flag in ("--dsn-file", "--control-dsn-file", "--events-dsn-file"):
            _safe_path(values[flag], (RUN_ROOT, SECRET_ROOT), "A22N_ROLE_PATH_INVALID")
        if "--worker-wait-seconds" in values:
            try:
                wait = int(values["--worker-wait-seconds"])
            except ValueError:
                raise PlanError("A22N_NEWS_RU_ARGUMENTS_INVALID") from None
            if not 0 <= wait <= 3600 or (wait and "--worker-readback" not in enabled):
                raise PlanError("A22N_NEWS_RU_ARGUMENTS_INVALID")
    return value


def _verify_arguments(value: Any, instance_id: str) -> list[str]:
    if not isinstance(value, list) or len(value) != len(VERIFY_FLAGS) * 2:
        raise PlanError("A22N_VERIFIER_ARGUMENTS_INVALID")
    _check_sensitive_argv(value)
    pairs = list(zip(value[::2], value[1::2], strict=True))
    if {flag for flag, _ in pairs} != VERIFY_FLAGS or len({flag for flag, _ in pairs}) != len(
        VERIFY_FLAGS
    ):
        raise PlanError("A22N_VERIFIER_ARGUMENTS_INVALID")
    expected = {
        "--start": "{start}",
        "--instance": instance_id,
        "--profile-revision": "{profile_revision}",
        "--observation-id": "{observation_id}",
        "--draft-id": "{draft_id}",
        "--hour": "{hour}",
    }
    for flag, item in pairs:
        if flag in expected:
            if item != expected[flag]:
                raise PlanError("A22N_VERIFIER_ARGUMENTS_INVALID")
        elif flag == "--settings-root":
            _safe_path(item, (RUN_ROOT,), "A22N_ROLE_PATH_INVALID")
        else:
            _safe_path(item, (SECRET_ROOT,), "A22N_ROLE_PATH_INVALID")
    return value


def locked_image_alias(lock: dict, image_key: str) -> str:
    """Return the only accepted local Compose tag for a checked-in image ID."""
    image_id = lock.get("images", {}).get(image_key)
    if not isinstance(image_id, str) or not IMAGE_PATTERN.fullmatch(image_id):
        raise PlanError("A22N_LOCKED_IMAGE_KEY_REQUIRED")
    if image_key == "llama_router":
        return image_id
    prefix = LOCKED_IMAGE_ALIAS_PREFIXES.get(image_key)
    if prefix is None:
        raise PlanError("A22N_LOCKED_IMAGE_ALIAS_UNAVAILABLE")
    return f"{prefix}:{image_id.removeprefix('sha256:')}"


def _check_controller_template(template: Any, instance_id: str) -> dict:
    template = _require_exact_keys(
        template,
        {
            "instance_id",
            "volume_path",
            "volume_uuid",
            "min_free_volume_bytes",
            "min_free_volume_inodes",
            "preparation_offset_seconds",
            "prepare_timeout",
            "roles",
        },
        "A22N_CONTROLLER_TEMPLATE_INVALID",
    )
    if template["instance_id"] != instance_id:
        raise PlanError("A22N_INSTANCE_MISMATCH")
    if template["volume_path"] != VOLUME_PATH:
        raise PlanError("A22N_VOLUME_PATH_MISMATCH")
    if template["volume_uuid"] != EXPECTED["test_volume_uuid"]:
        raise PlanError("A22N_VOLUME_UUID_MISMATCH")
    _positive_int(template["min_free_volume_bytes"], "A22N_VOLUME_BUDGET_INVALID")
    _positive_int(template["min_free_volume_inodes"], "A22N_VOLUME_BUDGET_INVALID")
    offset = _positive_int(template["preparation_offset_seconds"], "A22N_SCHEDULE_INVALID")
    timeout = _positive_int(template["prepare_timeout"], "A22N_SCHEDULE_INVALID")
    if not 120 <= offset < 3600 or timeout >= 3600 - offset - 180:
        raise PlanError("A22N_SCHEDULE_INVALID")
    roles = _require_exact_keys(template["roles"], set(ROLE_NAMES), "A22N_ROLE_TEMPLATE_MISSING")
    for name in ROLE_NAMES:
        role = roles[name]
        if not isinstance(role, dict):
            raise PlanError("A22N_ROLE_TEMPLATE_INVALID")
        if name == "verify_prepare":
            expected = {"arguments"}
        elif name == "dispatch":
            expected = {"settings_root", "inbox_dir", "dsn_file"}
        elif name == "backlog":
            expected = {"dsn_file", "max_jobs", "max_routes"}
        else:
            expected = set()
        if set(role) != expected | ({"argv"} if name in {"ingestion", "prepare"} else set()):
            raise PlanError("A22N_ROLE_TEMPLATE_INVALID")
        if name in {"ingestion", "prepare"}:
            argv = _argv(role["argv"], name, instance_id)
            if name == "prepare" and not {
                "--russian-worker",
                "--worker-readback",
                "--pinned-models",
            } <= set(argv):
                raise PlanError("A22N_NEWS_RU_ARGUMENTS_INVALID")
        elif name == "verify_prepare":
            _verify_arguments(role["arguments"], instance_id)
        elif name == "dispatch":
            for key in ("settings_root", "inbox_dir"):
                path = _string(role[key], "A22N_ROLE_TEMPLATE_INVALID")
                _safe_path(path, (RUN_ROOT,), "A22N_ROLE_TEMPLATE_INVALID")
            _safe_path(role["dsn_file"], (RUN_ROOT, SECRET_ROOT), "A22N_ROLE_TEMPLATE_INVALID")
        elif name == "backlog":
            _safe_path(role["dsn_file"], (RUN_ROOT, SECRET_ROOT), "A22N_ROLE_TEMPLATE_INVALID")
            _positive_int(role["max_jobs"], "A22N_ROLE_TEMPLATE_INVALID", allow_zero=True)
            _positive_int(role["max_routes"], "A22N_ROLE_TEMPLATE_INVALID", allow_zero=True)
    return template


def _check_artifacts(compose: dict, runtime: dict, bindings: dict, lock: dict) -> dict:
    full_stack = lock.get("full_stack_security")
    if not isinstance(full_stack, dict) or set(full_stack) != {
        "schema_version",
        "compose_sha256",
        "services",
        "networks",
    }:
        raise PlanError("A22N_FULL_STACK_SECURITY_LOCK_REQUIRED")
    _validate_full_stack_lock(full_stack)
    _validate_runtime_evidence(runtime)
    compose_digest = hashlib.sha256(
        json.dumps(compose, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
            "utf-8"
        )
    ).hexdigest()
    if lock != EXPECTED:
        raise PlanError("A22N_RUNTIME_IMAGE_LOCK_INVALID")
    _check_no_inline_secrets(compose)
    _check_no_inline_secrets(runtime)
    _check_no_inline_secrets(bindings)
    if (
        bindings.get("schema_version") != SCHEMA_VERSION
        or runtime.get("schema_version") != SCHEMA_VERSION
    ):
        raise PlanError("A22N_ARTIFACT_VERSION_MISMATCH")
    instance_id = _string(bindings.get("instance_id"), "A22N_INSTANCE_INVALID", max_length=96)
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", instance_id):
        raise PlanError("A22N_INSTANCE_INVALID")
    if compose.get("name") != instance_id or runtime.get("instance_id") != instance_id:
        raise PlanError("A22N_INSTANCE_MISMATCH")
    template = _check_controller_template(bindings.get("controller"), instance_id)

    role_services = _require_exact_keys(
        bindings.get("role_services"), set(ROLE_NAMES), "A22N_ROLE_MISSING"
    )
    workload_services = _require_exact_keys(
        bindings.get("workload_services"), set(WORKLOAD_ROLES), "A22N_WORKLOAD_CONTAINERS_REQUIRED"
    )
    support_services = bindings.get("support_services")
    if (
        not isinstance(support_services, list)
        or any(not isinstance(service, str) for service in support_services)
        or len(support_services) != len(set(support_services))
    ):
        raise PlanError("A22N_SUPPORT_SERVICE_ALLOWLIST_INVALID")
    role_services = {
        role: _string(service, "A22N_ROLE_SERVICE_INVALID", max_length=128)
        for role, service in role_services.items()
    }
    workload_services = {
        role: _string(service, "A22N_WORKLOAD_CONTAINERS_REQUIRED", max_length=128)
        for role, service in workload_services.items()
    }
    if len(set(role_services.values())) != len(ROLE_NAMES):
        raise PlanError("A22N_ROLE_SERVICE_COLLISION")
    if workload_services["profile_api"] != role_services["api"]:
        raise PlanError("A22N_WORKLOAD_API_MISMATCH")
    if workload_services["postiz_ui"] in set(role_services.values()):
        raise PlanError("A22N_WORKLOAD_UI_MISMATCH")

    bound_service_names = (
        set(role_services.values()) | set(workload_services.values()) | set(support_services)
    )
    compose_services = compose.get("services")
    runtime_services = runtime.get("services")
    if not isinstance(compose_services, dict) or not isinstance(runtime_services, dict):
        raise PlanError("A22N_SERVICE_INVENTORY_INVALID")
    if not bound_service_names <= set(compose_services):
        raise PlanError("A22N_ROLE_SERVICE_INVALID")
    if bound_service_names != set(compose_services):
        raise PlanError("A22N_SERVICE_ALLOWLIST_MISMATCH")
    if set(full_stack["services"]) != set(compose_services):
        raise PlanError("A22N_SERVICE_ALLOWLIST_MISMATCH")
    image_keys = _require_exact_keys(
        bindings.get("image_keys"), set(compose_services), "A22N_IMAGE_BINDING_INVALID"
    )
    for _service_name, image_key in image_keys.items():
        if not isinstance(image_key, str) or image_key not in lock["images"]:
            raise PlanError("A22N_LOCKED_IMAGE_KEY_REQUIRED")

    if set(runtime_services) != set(compose_services):
        raise PlanError("A22N_SERVICE_INVENTORY_MISMATCH")
    networks = compose.get("networks")
    runtime_networks = runtime.get("networks")
    locked_networks = full_stack["networks"]
    if (
        not isinstance(networks, dict)
        or not networks
        or not isinstance(runtime_networks, dict)
        or set(networks) != set(locked_networks)
        or set(networks) != set(runtime_networks)
    ):
        raise PlanError("A22N_PRIVATE_NETWORK_REQUIRED")
    compose_service_networks = {}
    effective_network_modes = {}
    for service_name, service_cfg in compose_services.items():
        if not isinstance(service_cfg, dict):
            raise PlanError("A22N_SERVICE_INVENTORY_INVALID")
        compose_mode = service_cfg.get("network_mode")
        if compose_mode is None:
            attachments = _service_network_attachments(service_cfg)
            compose_service_networks[service_name] = attachments
            effective_network_modes[service_name] = next(iter(attachments))
            continue
        # Service namespace sharing let OpenCode inherit the worker's DB/control
        # routes. NEWS now requires a direct, explicitly locked opencode_rpc graph.
        raise PlanError("A22N_SERVICE_NAMESPACE_SHARING_FORBIDDEN")
    network_evidence = {}
    normalized_network_pins = {}
    runtime_network_ids = set()
    runtime_network_names = set()
    for network_name, config in networks.items():
        compose_definition = _normalize_network_definition(config)
        network_pin = _locked_network(locked_networks[network_name])
        runtime_definition = _runtime_network_definition(runtime_networks[network_name])
        runtime_network_id = runtime_definition["network_id"]
        runtime_network_name = runtime_definition["definition"]["name"]
        if runtime_network_id in runtime_network_ids or runtime_network_name in runtime_network_names:
            raise PlanError("A22N_RUNTIME_NETWORK_ID_COLLISION")
        runtime_network_ids.add(runtime_network_id)
        runtime_network_names.add(runtime_network_name)
        if compose_definition != network_pin["definition"]:
            raise PlanError("A22N_NETWORK_LOCK_MISMATCH")
        for attachment in network_pin["services"].values():
            _validate_attachment_ipam(attachment, network_pin["definition"]["ipam"])
        if runtime_definition["definition"] != network_pin["definition"]:
            raise PlanError("A22N_RUNTIME_NETWORK_DEFINITION_MISMATCH")
        if set(network_pin["services"]) - set(compose_services):
            raise PlanError("A22N_NETWORK_ATTACHMENT_MISMATCH")
        if set(network_pin["services"]) != set(runtime_definition["attachments"]):
            raise PlanError("A22N_RUNTIME_NETWORK_ATTACHMENT_MISMATCH")
        network_evidence[network_name] = {
            "network_id": runtime_definition["network_id"],
            "definition": runtime_definition["definition"],
            "attachments": runtime_definition["attachments"],
        }
        normalized_network_pins[network_name] = network_pin

    services_evidence = {}
    for service_name in sorted(compose_services):
        service_cfg = compose_services[service_name]
        runtime_info = runtime_services[service_name]
        if not isinstance(service_cfg, dict) or not isinstance(runtime_info, dict):
            raise PlanError("A22N_SERVICE_INVENTORY_INVALID")
        if service_cfg.get("build") not in (None, {}):
            raise PlanError("A22N_BUILD_DIRECTIVE_FORBIDDEN")
        compose_mode = service_cfg.get("network_mode")
        if compose_mode is not None and (
            not isinstance(compose_mode, str)
            or compose_mode in {"host", "bridge", "default", "none"}
        ):
            raise PlanError("A22N_HOST_OR_PUBLIC_NETWORK_FORBIDDEN")
        compose_ports = service_cfg.get("ports", [])
        if not isinstance(compose_ports, list):
            raise PlanError("A22N_PUBLISHED_PORT_FORBIDDEN")
        if compose_ports:
            raise PlanError("A22N_PUBLISHED_PORT_FORBIDDEN")
        service_network_attachments = compose_service_networks[service_name]
        service_networks = set(service_network_attachments)
        compose_network_mode = effective_network_modes[service_name]
        if not service_networks <= set(network_evidence):
            raise PlanError("A22N_PUBLIC_NETWORK_FORBIDDEN")
        expected_service_networks = {}
        for network_name, compose_attachment in service_network_attachments.items():
            lock_attachment = normalized_network_pins[network_name]["services"].get(service_name)
            if lock_attachment != compose_attachment:
                raise PlanError("A22N_NETWORK_ATTACHMENT_MISMATCH")
            expected_service_networks[network_name] = {
                "network_id": network_evidence[network_name]["network_id"],
                **compose_attachment,
            }
        image_ref = _string(service_cfg.get("image"), "A22N_COMPOSE_IMAGE_REQUIRED", max_length=256)
        image_key = image_keys[service_name]
        if image_ref != locked_image_alias(lock, image_key):
            raise PlanError("A22N_COMPOSE_IMAGE_ALIAS_MISMATCH")
        service_pin = full_stack["services"].get(service_name)
        if (
            not isinstance(service_pin, dict)
            or set(service_pin) != {"image_key", "image_id", "image_ref", "security", "network_mode", "network_attachments"}
            or service_pin["image_key"] != image_key
            or service_pin["image_id"] != lock["images"][image_key]
            or service_pin["image_ref"] != image_ref
            or not isinstance(service_pin["security"], dict)
            or service_pin["network_mode"] != compose_network_mode
        ):
            raise PlanError("A22N_FULL_STACK_SECURITY_LOCK_REQUIRED")
        if service_cfg.get("pull_policy") != "never":
            raise PlanError("A22N_PULL_POLICY_INVALID")
        if not service_networks:
            raise PlanError("A22N_PRIVATE_NETWORK_REQUIRED")
        required_runtime = {
            "container_id",
            "image_id",
            "project",
            "service",
            "running",
            "privileged",
            "network_mode",
            "network_mode_raw",
            "network_namespace_container_id",
            "networks",
            "inherited_networks",
            "published_ports",
            *SECURITY_RUNTIME_FIELDS,
        }
        if set(runtime_info) != required_runtime:
            raise PlanError("A22N_RUNTIME_SERVICE_INVALID")
        cid = runtime_info["container_id"]
        image_id = runtime_info["image_id"]
        if (
            not isinstance(cid, str)
            or not ID_PATTERN.fullmatch(cid)
            or not isinstance(image_id, str)
            or not IMAGE_PATTERN.fullmatch(image_id)
        ):
            raise PlanError("A22N_RUNTIME_ID_INVALID")
        if runtime_info["project"] != instance_id or runtime_info["service"] != service_name:
            raise PlanError("A22N_INSTANCE_MISMATCH")
        if runtime_info["running"] is not True or runtime_info["privileged"] is not False:
            raise PlanError("A22N_RUNTIME_STATE_INVALID")
        if not isinstance(runtime_info["published_ports"], list):
            raise PlanError("A22N_PUBLISHED_PORT_FORBIDDEN")
        if runtime_info["published_ports"]:
            raise PlanError("A22N_PUBLISHED_PORT_FORBIDDEN")
        runtime_service_networks = _runtime_network_attachments(
            runtime_info["networks"]
        )
        runtime_inherited_networks = _runtime_network_attachments(
            runtime_info["inherited_networks"], allow_empty=True
        )
        mode = runtime_info["network_mode"]
        mode_raw = runtime_info["network_mode_raw"]
        namespace_container_id = runtime_info["network_namespace_container_id"]
        if (
            set(runtime_service_networks) != service_networks
            or runtime_inherited_networks
            or namespace_container_id is not None
            or mode != compose_network_mode
            or mode not in runtime_service_networks
            or mode_raw != network_evidence[mode]["definition"]["name"]
        ):
            raise PlanError("A22N_RUNTIME_NETWORK_MISMATCH")
        for network_name, expected_attachment in expected_service_networks.items():
            actual_attachment = runtime_service_networks[network_name]
            network_attachment = network_evidence[network_name]["attachments"].get(service_name)
            if (
                actual_attachment["network_id"] != expected_attachment["network_id"]
                or expected_attachment["ipv4_address"] is not None
                and actual_attachment["ipv4_address"] != expected_attachment["ipv4_address"]
                or expected_attachment["ipv6_address"] is not None
                and actual_attachment["ipv6_address"] != expected_attachment["ipv6_address"]
                or not isinstance(network_attachment, dict)
                or network_attachment["container_id"] != cid
                or network_attachment["ipv4_address"] != actual_attachment["ipv4_address"]
                or network_attachment["ipv6_address"] != actual_attachment["ipv6_address"]
            ):
                raise PlanError("A22N_RUNTIME_NETWORK_ATTACHMENT_MISMATCH")
        service_networks_for_plan = set(runtime_service_networks)
        if image_id != lock["images"][image_key]:
            raise PlanError("A22N_LOCKED_IMAGE_MISMATCH")
        security = _security_evidence(service_cfg, runtime_info)
        if service_pin["security"] != security:
            raise PlanError("A22N_FULL_STACK_SECURITY_LOCK_MISMATCH")
        if service_pin["network_attachments"] != service_network_attachments:
            raise PlanError("A22N_NETWORK_LOCK_MISMATCH")
        if service_pin["network_mode"] != compose_network_mode:
            raise PlanError("A22N_NETWORK_LOCK_MISMATCH")
        services_evidence[service_name] = {
            "container_id": cid,
            "image_id": image_id,
            "image_key": image_key,
            "image_ref": image_ref,
            "networks": sorted(service_networks_for_plan),
            "network_mode": mode,
            "network_mode_raw": mode_raw,
            "network_namespace_container_id": namespace_container_id,
            "network_attachments": service_network_attachments,
            "runtime_network_attachments": runtime_service_networks,
            "inherited_networks": runtime_inherited_networks,
            **security,
        }

    role_ids = [runtime_services[service]["container_id"] for service in role_services.values()]
    ui_id = runtime_services[workload_services["postiz_ui"]]["container_id"]
    api_id = runtime_services[workload_services["profile_api"]]["container_id"]
    all_ids = [runtime_services[service]["container_id"] for service in compose_services]
    if (
        len(set(all_ids)) != len(compose_services)
        or len(set(role_ids)) != len(ROLE_NAMES)
        or ui_id in role_ids
        or api_id != runtime_services[role_services["api"]]["container_id"]
    ):
        raise PlanError("A22N_RUNTIME_ROLE_COLLISION")
    if full_stack["compose_sha256"] != compose_digest:
        raise PlanError("A22N_LOCKED_COMPOSE_MISMATCH")

    return {
        "instance_id": instance_id,
        "template": template,
        "role_services": role_services,
        "workload_services": workload_services,
        "support_services": support_services,
        "service_inventory": {
            "roles": role_services,
            "workloads": workload_services,
            "support": sorted(support_services),
        },
        "image_keys": image_keys,
        "compose_services": compose_services,
        "runtime_services": runtime_services,
        "services_evidence": services_evidence,
        "network_evidence": network_evidence,
        "normalized_network_pins": normalized_network_pins,
        "canonical_compose_sha256": compose_digest,
    }


def _role_record(
    service_name: str, image_key: str, runtime: dict, image_ref: str, template: dict
) -> dict:
    result = dict(template)
    result.update(
        service=service_name,
        container_id=runtime["container_id"],
        image_id=runtime["image_id"],
        image_key=image_key,
        image_ref=image_ref,
        networks=sorted(runtime["networks"]),
    )
    return result


def assemble_plan(
    compose: dict, runtime: dict, bindings: dict, lock: dict, source_sha256: dict[str, str]
) -> dict:
    """Build and validate a soak_controller-compatible NEWS-only plan."""
    checked = _check_artifacts(compose, runtime, bindings, lock)
    template = checked["template"]
    role_cfg = {}
    for role in ROLE_NAMES:
        service = checked["role_services"][role]
        role_cfg[role] = _role_record(
            service,
            checked["image_keys"][service],
            checked["services_evidence"][service],
            checked["services_evidence"][service]["image_ref"],
            template["roles"][role],
        )
    ui_service = checked["workload_services"]["postiz_ui"]
    ui_cfg = _role_record(
        ui_service,
        checked["image_keys"][ui_service],
        checked["services_evidence"][ui_service],
        checked["services_evidence"][ui_service]["image_ref"],
        {},
    )
    role_cfg["postiz_ui"] = ui_cfg
    role_cfg["prepare_timeout"] = template["prepare_timeout"]

    workload = []
    for role in WORKLOAD_ROLES:
        service = checked["workload_services"][role]
        evidence = checked["services_evidence"][service]
        workload.append({"role": role, "service": service, **evidence})
    plan = {
        "schema_version": PLAN_SCHEMA_VERSION,
        "plan_status": "candidate_only",
        "profile": PROFILE,
        "instance_id": checked["instance_id"],
        "agent_version": "0.15.28",
        "volume": {"path": template["volume_path"], "uuid": template["volume_uuid"]},
        "min_free_volume_bytes": template["min_free_volume_bytes"],
        "min_free_volume_inodes": template["min_free_volume_inodes"],
        "preparation_offset_seconds": template["preparation_offset_seconds"],
        "prepare_timeout": template["prepare_timeout"],
        "profiles": {PROFILE: role_cfg},
        "workload_containers": workload,
        "provenance": {
            "instance_id": checked["instance_id"],
            "source_sha256": source_sha256,
            "services": checked["services_evidence"],
            "compose_service_names": sorted(checked["compose_services"]),
            "canonical_compose_sha256": checked["canonical_compose_sha256"],
            "service_inventory": checked["service_inventory"],
            "networks": checked["network_evidence"],
        },
    }
    validate_plan(plan, lock)
    return plan


def validate_plan(plan: dict, lock: dict) -> None:
    """Validate schema plus lock, role uniqueness, instance, and private-network evidence."""
    if lock != EXPECTED:
        raise PlanError("A22N_RUNTIME_IMAGE_LOCK_INVALID")
    full_stack = lock.get("full_stack_security")
    if not isinstance(full_stack, dict) or set(full_stack) != {
        "schema_version",
        "compose_sha256",
        "services",
        "networks",
    }:
        raise PlanError("A22N_FULL_STACK_SECURITY_LOCK_REQUIRED")
    _validate_full_stack_lock(full_stack)
    _check_no_inline_secrets(plan)
    schema_path = Path(__file__).with_name("a22n-plan.schema.json")
    schema, _ = _read_json(schema_path)
    try:
        Draft202012Validator.check_schema(schema)
        errors = sorted(
            Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(plan),
            key=lambda error: list(map(str, error.absolute_path)),
        )
    except Exception:
        raise PlanError("A22N_PLAN_SCHEMA_INVALID") from None
    if errors:
        raise PlanError("A22N_PLAN_SCHEMA_REJECTED")
    if plan["provenance"]["canonical_compose_sha256"] != full_stack["compose_sha256"]:
        raise PlanError("A22N_LOCKED_COMPOSE_MISMATCH")
    if set(plan["provenance"]["networks"]) != set(full_stack["networks"]):
        raise PlanError("A22N_NETWORK_LOCK_MISMATCH")
    runtime_network_ids = set()
    runtime_network_names = set()
    for network_name, network in plan["provenance"]["networks"].items():
        network_pin = _locked_network(full_stack["networks"][network_name])
        runtime_network_name = network["definition"]["name"]
        if network["network_id"] in runtime_network_ids or runtime_network_name in runtime_network_names:
            raise PlanError("A22N_RUNTIME_NETWORK_ID_COLLISION")
        runtime_network_ids.add(network["network_id"])
        runtime_network_names.add(runtime_network_name)
        if network["definition"] != network_pin["definition"]:
            raise PlanError("A22N_NETWORK_LOCK_MISMATCH")
        if set(network["attachments"]) != set(network_pin["services"]):
            raise PlanError("A22N_RUNTIME_NETWORK_ATTACHMENT_MISMATCH")
        for service_name, expected in network_pin["services"].items():
            actual = network["attachments"][service_name]
            evidence = plan["provenance"]["services"].get(service_name)
            if (
                not isinstance(evidence, dict)
                or actual["container_id"] != evidence["container_id"]
                or expected["ipv4_address"] is not None
                and actual["ipv4_address"] != expected["ipv4_address"]
                or expected["ipv6_address"] is not None
                and actual["ipv6_address"] != expected["ipv6_address"]
            ):
                raise PlanError("A22N_RUNTIME_NETWORK_ATTACHMENT_MISMATCH")
    if plan["plan_status"] != "candidate_only":
        raise PlanError("A22N_CANDIDATE_STATUS_REQUIRED")
    if plan["volume"]["uuid"] != lock["test_volume_uuid"]:
        raise PlanError("A22N_VOLUME_UUID_MISMATCH")
    if plan["provenance"]["instance_id"] != plan["instance_id"]:
        raise PlanError("A22N_INSTANCE_MISMATCH")
    offset = plan["preparation_offset_seconds"]
    timeout = plan["prepare_timeout"]
    if (
        not 120 <= offset < 3600
        or not 1 <= timeout < 3600 - offset - 180
        or plan["profiles"][PROFILE]["prepare_timeout"] != timeout
    ):
        raise PlanError("A22N_SCHEDULE_INVALID")
    cfg = plan["profiles"][PROFILE]
    _argv(cfg["ingestion"]["argv"], "ingestion", plan["instance_id"])
    prepare_argv = _argv(cfg["prepare"]["argv"], "prepare", plan["instance_id"])
    if not {"--russian-worker", "--worker-readback", "--pinned-models"} <= set(prepare_argv):
        raise PlanError("A22N_NEWS_RU_ARGUMENTS_INVALID")
    _verify_arguments(cfg["verify_prepare"]["arguments"], plan["instance_id"])
    for key in ("settings_root", "inbox_dir"):
        _safe_path(cfg["dispatch"][key], (RUN_ROOT,), "A22N_ROLE_PATH_INVALID")
    _safe_path(cfg["dispatch"]["dsn_file"], (RUN_ROOT, SECRET_ROOT), "A22N_ROLE_PATH_INVALID")
    _safe_path(cfg["backlog"]["dsn_file"], (RUN_ROOT, SECRET_ROOT), "A22N_ROLE_PATH_INVALID")
    ids = [cfg[name]["container_id"] for name in ROLE_NAMES]
    if len(ids) != len(set(ids)):
        raise PlanError("A22N_RUNTIME_ROLE_COLLISION")
    services = {role: cfg[role]["service"] for role in ROLE_NAMES}
    if len(set(services.values())) != len(ROLE_NAMES):
        raise PlanError("A22N_ROLE_SERVICE_COLLISION")
    if cfg["postiz_ui"]["container_id"] in ids:
        raise PlanError("A22N_WORKLOAD_UI_MISMATCH")
    if cfg["postiz_ui"]["service"] in set(services.values()):
        raise PlanError("A22N_WORKLOAD_UI_MISMATCH")
    workload = {item["role"]: item for item in plan["workload_containers"]}
    if set(workload) != set(WORKLOAD_ROLES):
        raise PlanError("A22N_WORKLOAD_CONTAINERS_REQUIRED")
    if (
        workload["profile_api"]["service"] != cfg["api"]["service"]
        or workload["profile_api"]["container_id"] != cfg["api"]["container_id"]
    ):
        raise PlanError("A22N_WORKLOAD_API_MISMATCH")
    service_rows = plan["provenance"]["services"]
    inventory = plan["provenance"]["service_inventory"]
    if (
        inventory["roles"] != services
        or inventory["workloads"]
        != {"postiz_ui": cfg["postiz_ui"]["service"], "profile_api": cfg["api"]["service"]}
        or not isinstance(inventory["support"], list)
    ):
        raise PlanError("A22N_SERVICE_ALLOWLIST_MISMATCH")
    expected_services = (
        set(services.values()) | {cfg["postiz_ui"]["service"]} | set(inventory["support"])
    )
    if expected_services != set(full_stack["services"]):
        raise PlanError("A22N_SERVICE_ALLOWLIST_MISMATCH")
    if set(plan["provenance"]["compose_service_names"]) != set(
        service_rows
    ) or expected_services != set(service_rows):
        raise PlanError("A22N_SERVICE_INVENTORY_MISMATCH")
    container_ids = [evidence["container_id"] for evidence in service_rows.values()]
    if len(set(container_ids)) != len(container_ids):
        raise PlanError("A22N_RUNTIME_ROLE_COLLISION")
    for _service, evidence in service_rows.items():
        image_key = evidence["image_key"]
        if image_key not in lock["images"] or evidence["image_id"] != lock["images"][image_key]:
            raise PlanError("A22N_LOCKED_IMAGE_MISMATCH")
        if evidence["image_ref"] != locked_image_alias(lock, image_key):
            raise PlanError("A22N_COMPOSE_IMAGE_ALIAS_MISMATCH")
        service_pin = full_stack["services"].get(_service)
        if (
            not isinstance(service_pin, dict)
            or set(service_pin) != {
                "image_key", "image_id", "image_ref", "security", "network_mode", "network_attachments"
            }
            or not isinstance(service_pin.get("security"), dict)
            or service_pin.get("image_key") != image_key
            or service_pin.get("image_id") != evidence["image_id"]
            or service_pin.get("image_ref") != evidence["image_ref"]
            or service_pin.get("security")
            != {
                key: evidence[key]
                for key in (
                    "mounts",
                    "cap_add",
                    "cap_drop",
                    "capabilities",
                    "devices",
                    "pid_mode",
                    "ipc_mode",
                    "entrypoint",
                    "command",
                    "user",
                    "read_only",
                    "privileged",
                    "security_opt",
                )
            }
        ):
            raise PlanError("A22N_FULL_STACK_SECURITY_LOCK_MISMATCH")
        if service_pin["network_mode"] != evidence["network_mode"]:
            raise PlanError("A22N_NETWORK_LOCK_MISMATCH")
        if service_pin["network_attachments"] != evidence["network_attachments"]:
            raise PlanError("A22N_NETWORK_LOCK_MISMATCH")
        if evidence["network_mode"].startswith("service:"):
            raise PlanError("A22N_SERVICE_NAMESPACE_SHARING_FORBIDDEN")
        expected_network_names = {
            name for name, network_pin in full_stack["networks"].items()
            if _service in network_pin["services"]
        }
        if (
            set(evidence["networks"]) != expected_network_names
            or set(evidence["network_attachments"]) != expected_network_names
            or set(evidence["runtime_network_attachments"]) != expected_network_names
            or evidence["network_namespace_container_id"] is not None
            or evidence["inherited_networks"]
            or evidence["network_mode"] not in expected_network_names
            or evidence["network_mode_raw"]
            != plan["provenance"]["networks"][evidence["network_mode"]]["definition"]["name"]
        ):
            raise PlanError("A22N_NETWORK_ATTACHMENT_MISMATCH")
        for network_name in expected_network_names:
            network = plan["provenance"]["networks"][network_name]
            attachment = network["attachments"].get(_service)
            runtime_attachment = evidence["runtime_network_attachments"][network_name]
            if (
                not isinstance(attachment, dict)
                or runtime_attachment["network_id"] != network["network_id"]
                or runtime_attachment["ipv4_address"] != attachment["ipv4_address"]
                or runtime_attachment["ipv6_address"] != attachment["ipv6_address"]
            ):
                raise PlanError("A22N_RUNTIME_NETWORK_ATTACHMENT_MISMATCH")
        _security_evidence(
            {key: evidence[key] for key in SECURITY_COMPOSE_FIELDS},
            {
                "mounts": evidence["mounts"],
                "capabilities": evidence["capabilities"],
                "devices": evidence["devices"],
                "pid_mode": evidence["pid_mode"],
                "ipc_mode": evidence["ipc_mode"],
                "entrypoint": evidence["entrypoint"],
                "command": evidence["command"],
                "user": evidence["user"],
                "read_only": evidence["read_only"],
                "privileged": evidence["privileged"],
                "security_opt": evidence["security_opt"],
            },
        )
        if not evidence["networks"] or any(
            name not in plan["provenance"]["networks"] for name in evidence["networks"]
        ):
            raise PlanError("A22N_PUBLIC_NETWORK_FORBIDDEN")
    for role in (*ROLE_NAMES, "postiz_ui"):
        role_row = cfg[role]
        evidence = service_rows[role_row["service"]]
        if role_row["image_key"] not in lock["images"] or role_row["image_id"] != lock[
            "images"
        ].get(role_row["image_key"]):
            raise PlanError("A22N_LOCKED_IMAGE_MISMATCH")
        if any(
            role_row[key] != evidence[key]
            for key in ("container_id", "image_id", "image_key", "image_ref", "networks")
        ):
            raise PlanError("A22N_RUNTIME_EVIDENCE_MISMATCH")
    for workload_role, service_role in (("postiz_ui", "postiz_ui"), ("profile_api", "api")):
        workload_row = workload[workload_role]
        role_row = cfg[service_role]
        evidence = service_rows[role_row["service"]]
        if workload_row["service"] != role_row["service"] or any(
            workload_row[key] != evidence[key]
            for key in ("container_id", "image_id", "image_key", "image_ref", "networks")
        ):
            raise PlanError("A22N_WORKLOAD_EVIDENCE_MISMATCH")


def build_from_files(
    compose_path: Path, runtime_path: Path, bindings_path: Path, lock_path: Path
) -> dict:
    compose, compose_raw = _read_json(compose_path)
    runtime, runtime_raw = _read_json(runtime_path)
    bindings, bindings_raw = _read_json(bindings_path)
    lock, lock_raw = _read_json(lock_path)
    if lock != EXPECTED:
        raise PlanError("A22N_RUNTIME_IMAGE_LOCK_INVALID")
    hashes = {
        "compose": hashlib.sha256(compose_raw).hexdigest(),
        "runtime": hashlib.sha256(runtime_raw).hexdigest(),
        "bindings": hashlib.sha256(bindings_raw).hexdigest(),
        "lock": hashlib.sha256(lock_raw).hexdigest(),
    }
    return assemble_plan(compose, runtime, bindings, lock, hashes)


def write_plan(path: Path, plan: dict) -> None:
    """Create a new plan artifact without overwriting an existing file."""
    try:
        _check_path_components(path)
    except (OSError, PlanError):
        raise PlanError("A22N_OUTPUT_PATH_INVALID") from None
    if path.exists() or path.is_symlink() or not path.parent.is_dir():
        raise PlanError("A22N_OUTPUT_PATH_INVALID")
    payload = (json.dumps(plan, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    parent_fd = None
    fd = None
    try:
        flags = (
            os.O_WRONLY
            | os.O_CREAT
            | os.O_EXCL
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_BINARY", 0)
        )
        if os.name != "nt" and os.open in os.supports_dir_fd and hasattr(os, "O_DIRECTORY"):
            parent_fd = os.open(
                path.parent, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0)
            )
            fd = os.open(path.name, flags, 0o600, dir_fd=parent_fd)
        else:
            fd = os.open(path, flags, 0o600)
        offset = 0
        while offset < len(payload):
            written = os.write(fd, payload[offset:])
            if written <= 0:
                raise OSError("short output write")
            offset += written
        os.fsync(fd)
        created = os.fstat(fd)
        current = os.stat(path, follow_symlinks=False)
        if stat.S_ISLNK(current.st_mode) or (created.st_dev, created.st_ino, created.st_size) != (
            current.st_dev,
            current.st_ino,
            current.st_size,
        ):
            raise PlanError("A22N_OUTPUT_CHANGED_DURING_WRITE")
    except OSError:
        raise PlanError("A22N_OUTPUT_WRITE_FAILED") from None
    finally:
        if fd is not None:
            os.close(fd)
        if parent_fd is not None:
            os.close(parent_fd)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument(
        "--build", action="store_true", help="Assemble a plan from exported JSON artifacts"
    )
    modes.add_argument(
        "--validate", type=Path, help="Validate an existing plan artifact without runtime access"
    )
    parser.add_argument("--compose", type=Path)
    parser.add_argument("--runtime", type=Path)
    parser.add_argument("--bindings", type=Path)
    parser.add_argument(
        "--lock", type=Path, default=Path(__file__).with_name("a22n-runtime-image.lock.json")
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        lock, _ = _read_json(args.lock)
        if lock != EXPECTED:
            raise PlanError("A22N_RUNTIME_IMAGE_LOCK_INVALID")
        if args.validate:
            if any((args.compose, args.runtime, args.bindings, args.output)):
                parser.error("--validate cannot be combined with build inputs")
            plan, plan_raw = _read_json(args.validate)
            validate_plan(plan, lock)
            digest = hashlib.sha256(plan_raw).hexdigest()
            print(f"A22N_PLAN_CANDIDATE_STRUCTURALLY_VALID sha256={digest}")
            return 0
        if not all((args.compose, args.runtime, args.bindings, args.output)):
            parser.error("--build requires --compose, --runtime, --bindings, and --output")
        plan = build_from_files(args.compose, args.runtime, args.bindings, args.lock)
        write_plan(args.output, plan)
        digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
        print(f"A22N_PLAN_CANDIDATE_CREATED sha256={digest}")
        return 0
    except PlanError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except ValueError:
        print("A22N_RUNTIME_IMAGE_LOCK_INVALID", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
