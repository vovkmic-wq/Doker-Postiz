"""Bind A22 policy v1 to captured owner/NEWS Compose and lock artifacts only.

This module does not invoke Compose or Docker. Hash matches are provenance, not
signatures, runtime observations, or permission to create/attach a network.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import PurePosixPath
from pathlib import Path
import re
from typing import Any, Mapping

from jsonschema import Draft202012Validator, FormatChecker

import a22n_canonical_prestart as canonical
import a22n_external_network_receipt as receipt
from a22n_execution_gate import ExecutionGateError, require_news_russian_executable_plan
from strict_json import loads as strict_json_loads


_OWNER_SCHEMA = Path(__file__).with_name("a22n-control-owner-lock.schema.json")
_BINDING_SCHEMA = Path(__file__).with_name("a22n-control-network-binding.schema.json")
_MAX_JSON = 2 * 1024 * 1024
_MAX_LOCK = 2 * 1024 * 1024
_MAX_SOURCE_FILE = 4 * 1024 * 1024
_MAX_SOURCE_TOTAL = 32 * 1024 * 1024
_MAX_SOURCES = 128
_OWNER_RENDERER_PATH = "multifunctional-platform/profiles/instance_plan.py"
_OWNER_TEMPLATE_PATH = "multifunctional-platform/profiles/compose.control-plane.yaml"
_EXPECTED_OWNER_SERVICES = {
    "platform-image-check": "owner_image_preflight",
    "profile-control-init": "owner_control_initializer",
    "profile-control-postgres": "owner_control_database",
}
_EXPECTED_OWNER_CONTROL_SERVICES = ["profile-control-init", "profile-control-postgres"]
_IMAGE_REF = re.compile(r"^.+@sha256:[a-f0-9]{64}$")


class ControlNetworkBindingError(ValueError):
    """Stable safe error code for incomplete or inconsistent binding inputs."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _fail(code: str) -> None:
    raise ControlNetworkBindingError(code)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical_sha(value: Any) -> str:
    return _sha(json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8"))


def _parse(raw: bytes, *, limit: int, code: str) -> dict[str, Any]:
    if not isinstance(raw, bytes):
        _fail(code)
    try:
        return receipt._parse_document(raw, limit=limit, code=code)
    except receipt.ExternalNetworkReceiptError as exc:
        raise ControlNetworkBindingError(exc.code) from exc


def _validate_schema(value: dict[str, Any], schema_path, code: str) -> None:
    try:
        schema = strict_json_loads(schema_path.read_bytes())
        errors = list(Draft202012Validator(
            schema, format_checker=FormatChecker(),
        ).iter_errors(value))
    except RecursionError:
        _fail("A22N_BINDING_JSON_DEPTH_EXCEEDED")
    except (OSError, ValueError, UnicodeError):
        _fail("A22N_BINDING_SCHEMA_UNAVAILABLE")
    if errors:
        _fail(code)


def _source_map(lock_sources: Any, source_bytes: Mapping[str, bytes], *, code_prefix: str) -> str:
    if (not isinstance(lock_sources, list) or not lock_sources or len(lock_sources) > _MAX_SOURCES
            or not isinstance(source_bytes, Mapping) or len(source_bytes) > _MAX_SOURCES):
        _fail(f"{code_prefix}_SOURCE_INVENTORY_INVALID")
    expected: dict[str, str] = {}
    for row in lock_sources:
        if not isinstance(row, dict) or set(row) != {"path", "sha256"}:
            _fail(f"{code_prefix}_SOURCE_INVENTORY_INVALID")
        path, digest = row["path"], row["sha256"]
        pure = PurePosixPath(path) if isinstance(path, str) else None
        if (pure is None or pure.is_absolute() or "\\" in path
                or pure.as_posix() != path
                or any(part in {"", ".", ".."} for part in pure.parts)
                or path in expected):
            _fail(f"{code_prefix}_SOURCE_INVENTORY_INVALID")
        expected[path] = digest
    if set(expected) != set(source_bytes):
        _fail(f"{code_prefix}_SOURCE_INVENTORY_MISMATCH")
    total = 0
    for path, raw in source_bytes.items():
        if not isinstance(raw, bytes) or len(raw) > _MAX_SOURCE_FILE:
            _fail(f"{code_prefix}_SOURCE_TOO_LARGE")
        total += len(raw)
        if total > _MAX_SOURCE_TOTAL:
            _fail(f"{code_prefix}_SOURCE_TOO_LARGE")
        if _sha(raw) != expected[path]:
            _fail(f"{code_prefix}_SOURCE_HASH_MISMATCH")
    return _canonical_sha([{"path": path, "sha256": expected[path]} for path in sorted(expected)])


def _services(compose: dict[str, Any], code: str) -> dict[str, Any]:
    value = compose.get("services")
    if not isinstance(value, dict) or not value:
        _fail(code)
    return value


def _network_names(service: dict[str, Any], code: str) -> list[str]:
    raw = service.get("networks", {})
    if isinstance(raw, dict):
        names = list(raw)
    elif isinstance(raw, list):
        names = raw
    else:
        _fail(code)
    if any(not isinstance(name, str) or not name for name in names) or len(set(names)) != len(names):
        _fail(code)
    return sorted(names)


def _effective_network_names(pin: dict[str, Any], code: str) -> list[str]:
    effective = pin.get("effective_config")
    attachments = effective.get("networks") if isinstance(effective, dict) else None
    if not isinstance(attachments, list):
        _fail(code)
    names = [item.get("name") for item in attachments if isinstance(item, dict)]
    if len(names) != len(attachments) or any(not isinstance(name, str) for name in names):
        _fail(code)
    if len(set(names)) != len(names):
        _fail(code)
    return sorted(names)


def _compose_network_attachments(service: dict[str, Any], code: str) -> list[dict[str, Any]]:
    raw = service.get("networks", {})
    if isinstance(raw, list):
        raw = {name: {} for name in raw}
    if not isinstance(raw, dict):
        _fail(code)
    result = []
    for name, config in raw.items():
        if not isinstance(name, str) or not name or config is None:
            if config is not None:
                _fail(code)
            config = {}
        if not isinstance(config, dict) or set(config) - {"aliases", "ipv4_address", "ipv6_address"}:
            _fail(code)
        aliases = config.get("aliases", [])
        ipv4 = config.get("ipv4_address")
        ipv6 = config.get("ipv6_address")
        if (not isinstance(aliases, list) or any(not isinstance(item, str) or not item for item in aliases)
                or len(set(aliases)) != len(aliases)
                or (ipv4 is not None and not isinstance(ipv4, str))
                or (ipv6 is not None and not isinstance(ipv6, str))):
            _fail(code)
        result.append({"name": name, "aliases": sorted(aliases),
                       "ipv4_address": ipv4, "ipv6_address": ipv6})
    if len({item["name"] for item in result}) != len(result):
        _fail(code)
    return sorted(result, key=lambda item: item["name"])


def _locked_network_attachments(pin: dict[str, Any], code: str) -> list[dict[str, Any]]:
    effective = pin.get("effective_config")
    attachments = effective.get("networks") if isinstance(effective, dict) else None
    if not isinstance(attachments, list):
        _fail(code)
    required = {"name", "aliases", "ipv4_address", "ipv6_address"}
    if any(not isinstance(item, dict) or set(item) != required for item in attachments):
        _fail(code)
    normalized = []
    for item in attachments:
        aliases = item["aliases"]
        if (not isinstance(item["name"], str) or not item["name"]
                or not isinstance(aliases, list)
                or any(not isinstance(alias, str) or not alias for alias in aliases)
                or len(set(aliases)) != len(aliases)
                or (item["ipv4_address"] is not None and not isinstance(item["ipv4_address"], str))
                or (item["ipv6_address"] is not None and not isinstance(item["ipv6_address"], str))):
            _fail(code)
        normalized.append({"name": item["name"], "aliases": sorted(aliases),
                           "ipv4_address": item["ipv4_address"], "ipv6_address": item["ipv6_address"]})
    if len({item["name"] for item in normalized}) != len(normalized):
        _fail(code)
    return sorted(normalized, key=lambda item: item["name"])


def _owner_network(networks: Any, owner_lock: dict[str, Any], policy_network: dict[str, Any]) -> None:
    if not isinstance(networks, dict) or set(networks) != {"control"}:
        _fail("A22N_BIND_OWNER_NETWORK_INVENTORY_MISMATCH")
    actual = networks["control"]
    pinned = owner_lock["control_network"]
    if not isinstance(actual, dict):
        _fail("A22N_BIND_OWNER_NETWORK_MISMATCH")
    if set(actual) - {"external", "name", "driver", "internal", "driver_opts", "ipam"}:
        _fail("A22N_BIND_OWNER_NETWORK_MISMATCH")
    external = actual.get("external", False)
    if isinstance(external, dict):
        ext_name = external.get("name")
        external = True
    else:
        ext_name = actual.get("name")
    driver = actual.get("driver") or "bridge"
    options = actual.get("driver_opts", {})
    if (external is not False or actual.get("internal") is not True
            or driver != pinned["driver"] or actual.get("name") != pinned["name"]
            or ext_name != pinned["name"] or options != pinned["options"]
            or pinned["name"] != policy_network["name"]
            or pinned["driver"] != policy_network["driver"]
            or pinned["internal"] is not policy_network["docker_internal"]
            or pinned["external"] is not policy_network["compose_owner_external"]
            or pinned["options"] != policy_network["options"]
            or pinned["ipam"] != policy_network["ipam"]):
        _fail("A22N_BIND_OWNER_NETWORK_MISMATCH")
    raw_ipam = actual.get("ipam")
    if raw_ipam is not None:
        if (
            owner_lock["project_name"] != "a22n-vm113-control-audit"
            or not isinstance(raw_ipam, dict) or set(raw_ipam) - {"driver", "config"}
            or ("driver" in raw_ipam and raw_ipam["driver"] != pinned["ipam"]["driver"])
            or not isinstance(raw_ipam.get("config"), list)
            or len(raw_ipam["config"]) != len(pinned["ipam"]["config"])
        ):
            _fail("A22N_BIND_OWNER_IPAM_SOURCE_UNSUPPORTED")
        for configured, observed in zip(raw_ipam["config"], pinned["ipam"]["config"], strict=True):
            if (
                not isinstance(configured, dict) or "subnet" not in configured
                or set(configured) - {"subnet", "gateway", "ip_range", "aux_addresses"}
                or any(observed[key] != value for key, value in configured.items())
            ):
                _fail("A22N_BIND_OWNER_NETWORK_MISMATCH")


def _news_networks(networks: Any, news_lock: dict[str, Any], owner_lock: dict[str, Any],
                   owner_lock_sha256: str, policy_network: dict[str, Any]) -> None:
    external_bindings = news_lock.get("external_network_bindings")
    if not isinstance(external_bindings, dict) or set(external_bindings) != {"control"}:
        _fail("A22N_BIND_NEWS_EXTERNAL_NETWORK_LOCK_REQUIRED")
    binding = external_bindings["control"]
    owner_network = owner_lock["control_network"]
    if (binding["owner_project"] != owner_lock["project_name"]
            or binding["owner_lock_sha256"] != owner_lock_sha256
            or binding["owner_network_key"] != "control"
            or binding["network_name"] != owner_network["name"]
            or binding["network_name"] != policy_network["name"]
            or binding["driver"] != owner_network["driver"]
            or binding["expected_internal"] is not owner_network["internal"]
            or binding["owner_external"] is not False
            or binding["news_external"] is not True
            or binding["services"] != sorted(canonical.expected_news_control_roles(news_lock["project_name"]))):
        _fail("A22N_BIND_NEWS_EXTERNAL_NETWORK_LOCK_MISMATCH")
    if not isinstance(networks, dict) or "control" not in networks:
        _fail("A22N_BIND_NEWS_EXTERNAL_NETWORK_MISSING")
    if set(networks) != set(news_lock["networks"]) | {"control"}:
        _fail("A22N_BIND_NEWS_NETWORK_INVENTORY_MISMATCH")
    control = networks["control"]
    if not isinstance(control, dict) or set(control) - {"external", "name"}:
        _fail("A22N_BIND_NEWS_EXTERNAL_NETWORK_MISMATCH")
    external = control.get("external", False)
    if isinstance(external, dict):
        ext_name = external.get("name")
        if set(external) - {"name"}:
            _fail("A22N_BIND_NEWS_EXTERNAL_NETWORK_MISMATCH")
        external = True
    else:
        ext_name = control.get("name")
    if (external is not True or ext_name != binding["network_name"]
            or any(key in control for key in ("driver", "internal", "ipam", "driver_opts", "options"))):
        _fail("A22N_BIND_NEWS_EXTERNAL_NETWORK_MISMATCH")
    for name, actual in networks.items():
        if name == "control":
            continue
        pin = news_lock["networks"].get(name)
        if not isinstance(actual, dict) or not isinstance(pin, dict):
            _fail("A22N_BIND_NEWS_NETWORK_MISMATCH")
        external_flag = actual.get("external", False)
        if isinstance(external_flag, dict):
            external_flag = True
        subnets = []
        for row in actual.get("ipam", {}).get("config", []) if isinstance(actual.get("ipam", {}), dict) else []:
            if isinstance(row, dict) and row.get("subnet") is not None:
                subnets.append(row["subnet"])
        if (external_flag is not False
                or actual.get("driver") != pin["driver"]
                or actual.get("internal", False) is not pin["internal"]
                or actual.get("name") != pin["name"]
                or sorted(subnets) != sorted(pin["ipam_subnets"])
                or actual.get("driver_opts", {})):
            _fail("A22N_BIND_NEWS_NETWORK_MISMATCH")


def _check_service_inventory(compose: dict[str, Any], lock: dict[str, Any], *, owner: bool) -> None:
    code = "A22N_BIND_OWNER_SERVICE" if owner else "A22N_BIND_NEWS_SERVICE"
    services = _services(compose, f"{code}_INVENTORY_INVALID")
    pins = lock["services"]
    if set(services) != set(pins):
        _fail(f"{code}_INVENTORY_MISMATCH")
    if not owner and set(lock["roles"]) != set(pins):
        _fail("A22N_BIND_NEWS_ROLE_INVENTORY_MISMATCH")
    for name, service in services.items():
        pin = pins[name]
        if not isinstance(service, dict) or not isinstance(pin, dict):
            _fail(f"{code}_LOCK_INVALID")
        if service.get("image") != pin["image_ref"]:
            _fail(f"{code}_IMAGE_REF_MISMATCH")
        vm113_project = "a22n-vm113-control-audit" if owner else "a22n-vm113-news-audit"
        direct_vm113_image = lock["project_name"] == vm113_project and pin["image_ref"] == pin["image_id"]
        if ((not direct_vm113_image and not _IMAGE_REF.fullmatch(pin["image_ref"]))
                or not isinstance(pin.get("image_id"), str)
                or not re.fullmatch(r"sha256:[a-f0-9]{64}", pin["image_id"])
                or any(not re.fullmatch(r"[a-f0-9]{64}", pin.get(field, ""))
                       for field in ("image_config_sha256", "source_receipt_sha256", "build_receipt_sha256"))):
            _fail(f"{code}_IMAGE_RECEIPT_REFERENCE_INVALID")
        if not owner and lock["roles"].get(name) != pin["role"]:
            _fail("A22N_BIND_NEWS_ROLE_MISMATCH")
        if not owner and _locked_network_attachments(pin, f"{code}_NETWORK_LOCK_INVALID") != _compose_network_attachments(
            service, f"{code}_NETWORK_INVALID",
        ):
            _fail("A22N_BIND_NEWS_NETWORK_ATTACHMENT_MISMATCH")
        if owner and (pin["networks"] != _network_names(service, f"{code}_NETWORK_INVALID")
                      or pin["network_attachments"] != _compose_network_attachments(
                          service, f"{code}_NETWORK_INVALID")):
            _fail("A22N_BIND_OWNER_NETWORK_ATTACHMENT_MISMATCH")


def _service_pin_digest(services: dict[str, Any]) -> str:
    pins = {}
    for name, pin in sorted(services.items()):
        networks = pin.get("networks")
        if networks is None:
            networks = _effective_network_names(pin, "A22N_BIND_NEWS_NETWORK_LOCK_INVALID")
        pins[name] = {
            "role": pin["role"], "image_ref": pin["image_ref"],
            "image_id": pin["image_id"],
            "image_config_sha256": pin["image_config_sha256"],
            "source_receipt_sha256": pin["source_receipt_sha256"],
            "build_receipt_sha256": pin["build_receipt_sha256"],
            "networks": networks,
        }
    return _canonical_sha(pins)


def _validate_binding_result(result: dict[str, Any]) -> None:
    _validate_schema(result, _BINDING_SCHEMA, "A22N_BINDING_RESULT_SCHEMA_INVALID")


def bind_control_network_candidate(
    *, policy_bytes: bytes,
    owner_lock_bytes: bytes,
    trusted_owner_lock_sha256: str | None,
    owner_source_bytes: Mapping[str, bytes],
    owner_compose_bytes: bytes,
    news_source_bytes: Mapping[str, bytes],
    news_compose_bytes: bytes,
    news_lock_bytes: bytes,
    policy_sha256: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Bind exact captured source/render/lock bytes; never return executable status.

    `trusted_owner_lock_sha256` must be supplied out-of-band by the caller. A
    matching digest is still only artifact provenance, not signature or approval.
    """
    now = now or datetime.now(timezone.utc)
    policy = _parse(policy_bytes, limit=receipt._MAX_POLICY_BYTES, code="A22N_BIND_POLICY_INVALID")
    if (not isinstance(policy_sha256, str) or receipt._SHA256.fullmatch(policy_sha256) is None
            or _sha(policy_bytes) != policy_sha256):
        _fail("A22N_BIND_POLICY_PIN_MISMATCH")
    try:
        receipt._validate_policy(policy, now)
    except receipt.ExternalNetworkReceiptError as exc:
        raise ControlNetworkBindingError(exc.code) from exc

    owner_lock = _parse(owner_lock_bytes, limit=512 * 1024, code="A22N_BIND_OWNER_LOCK_INVALID")
    _validate_schema(owner_lock, _OWNER_SCHEMA, "A22N_BIND_OWNER_LOCK_SCHEMA_INVALID")
    if trusted_owner_lock_sha256 is not None and (
        not isinstance(trusted_owner_lock_sha256, str)
        or receipt._SHA256.fullmatch(trusted_owner_lock_sha256) is None
    ):
        _fail("A22N_BIND_OWNER_LOCK_PIN_INVALID")
    if trusted_owner_lock_sha256 is not None and _sha(owner_lock_bytes) != trusted_owner_lock_sha256:
        _fail("A22N_BIND_OWNER_LOCK_PIN_MISMATCH")
    owner_source_hash = _source_map(
        owner_lock["source_files"], owner_source_bytes, code_prefix="A22N_BIND_OWNER",
    )
    if owner_lock["renderer"]["path"] != _OWNER_RENDERER_PATH:
        _fail("A22N_BIND_OWNER_RENDERER_UNPINNED")
    source_rows = {row["path"]: row["sha256"] for row in owner_lock["source_files"]}
    if (owner_lock["renderer"]["path"] not in source_rows
            or source_rows[owner_lock["renderer"]["path"]] != owner_lock["renderer"]["sha256"]
            or _OWNER_TEMPLATE_PATH not in source_rows):
        _fail("A22N_BIND_OWNER_RENDERER_CLOSURE_INCOMPLETE")
    if (not isinstance(owner_compose_bytes, bytes) or len(owner_compose_bytes) > _MAX_JSON
            or _sha(owner_compose_bytes) != owner_lock["rendered_compose_sha256"]):
        _fail("A22N_BIND_OWNER_COMPOSE_HASH_MISMATCH")
    owner_compose = _parse(owner_compose_bytes, limit=_MAX_JSON, code="A22N_BIND_OWNER_COMPOSE_INVALID")

    news_lock = _parse(news_lock_bytes, limit=_MAX_LOCK, code="A22N_BIND_NEWS_LOCK_INVALID")
    try:
        canonical._validate_lock(news_lock)
    except canonical.CanonicalPrestartError as exc:
        raise ControlNetworkBindingError("A22N_BIND_NEWS_LOCK_SCHEMA_INVALID") from exc
    news_source_hash = _source_map(
        news_lock["compose_inputs"], news_source_bytes, code_prefix="A22N_BIND_NEWS",
    )
    if (not isinstance(news_compose_bytes, bytes) or len(news_compose_bytes) > _MAX_JSON
            or _sha(news_compose_bytes) != policy["news"]["compose_sha256"]
            or _sha(news_lock_bytes) != policy["news"]["lock_sha256"]):
        _fail("A22N_BIND_NEWS_COMPOSE_OR_LOCK_HASH_MISMATCH")
    news_compose = _parse(news_compose_bytes, limit=_MAX_JSON, code="A22N_BIND_NEWS_COMPOSE_INVALID")
    if _canonical_sha(news_compose) != news_lock["canonical_compose_sha256"]:
        _fail("A22N_BIND_NEWS_CANONICAL_COMPOSE_MISMATCH")

    owner_project = owner_lock["project_name"]
    news_project = news_lock["project_name"]
    if (owner_project != policy["owner"]["compose_project"]
            or news_project != policy["news"]["compose_project"]
            or news_lock["instance_id"] != policy["news"]["instance_id"]
            or owner_project == news_project
            or owner_compose.get("name") != owner_project
            or news_compose.get("name") != news_project):
        _fail("A22N_BIND_PROJECT_IDENTITY_MISMATCH")
    owner_compose_sha = _sha(owner_compose_bytes)
    news_compose_sha = _sha(news_compose_bytes)
    news_lock_sha = _sha(news_lock_bytes)
    if owner_compose_sha != policy["owner"]["compose_sha256"]:
        _fail("A22N_BIND_OWNER_POLICY_COMPOSE_MISMATCH")

    _check_service_inventory(owner_compose, owner_lock, owner=True)
    _check_service_inventory(news_compose, news_lock, owner=False)
    if ({name: pin["role"] for name, pin in owner_lock["services"].items()}
            != _EXPECTED_OWNER_SERVICES):
        _fail("A22N_BIND_OWNER_ROLE_INVENTORY_MISMATCH")
    _owner_network(owner_compose.get("networks"), owner_lock, policy["network"])
    _news_networks(news_compose.get("networks"), news_lock, owner_lock, _sha(owner_lock_bytes),
                   policy["network"])

    owner_services = owner_lock["services"]
    owner_edge_services = sorted(
        name for name, pin in owner_services.items() if pin["networks"] == ["control"]
    )
    if owner_edge_services != _EXPECTED_OWNER_CONTROL_SERVICES:
        _fail("A22N_BIND_OWNER_CONTROL_ATTACHMENT_SET_MISMATCH")
    owner_edge_images = {name: owner_services[name]["image_id"] for name in owner_edge_services}
    expected_owner_endpoints = (
        ["profile-control-postgres"] if owner_lock["project_name"] == "a22n-vm113-control-audit"
        else owner_edge_services
    )
    owner_edge_images = {name: owner_edge_images[name] for name in expected_owner_endpoints}
    if (policy["owner"]["service_allowlist"] != expected_owner_endpoints
            or policy["owner"]["service_image_ids"] != owner_edge_images):
        _fail("A22N_BIND_POLICY_OWNER_SERVICE_MAP_MISMATCH")

    news_services = news_lock["services"]
    news_edge_services = sorted(
        name for name, pin in news_services.items()
        if "control" in _effective_network_names(pin, "A22N_BIND_NEWS_NETWORK_LOCK_INVALID")
    )
    expected_news_roles = canonical.expected_news_control_roles(news_lock["project_name"])
    if news_edge_services != sorted(expected_news_roles):
        _fail("A22N_BIND_NEWS_CONTROL_ATTACHMENT_SET_MISMATCH")
    if any(news_services[name]["role"] != role for name, role in expected_news_roles.items()):
        _fail("A22N_BIND_NEWS_CONTROL_ROLE_MISMATCH")
    news_edge_images = {name: news_services[name]["image_id"] for name in news_edge_services}
    if policy["news"]["service_image_ids"] != news_edge_images:
        _fail("A22N_BIND_POLICY_NEWS_SERVICE_MAP_MISMATCH")

    pin_matched = trusted_owner_lock_sha256 == _sha(owner_lock_bytes)
    status = "bound_candidate_only" if pin_matched else "incomplete"
    result = {
        "schema_version": "a22n-control-network-binding-v1",
        "plan_status": "candidate_only",
        "binding_status": status,
        "executable": False,
        "acceptance_status": "not_established",
        "trust_scope": "artifact_hash_binding_only_not_signature_or_runtime_truth",
        "owner_lock_sha256": _sha(owner_lock_bytes),
        "owner_lock_pin_matched": pin_matched,
        "owner_compose_sha256": owner_compose_sha,
        "news_compose_sha256": news_compose_sha,
        "news_lock_sha256": news_lock_sha,
        "policy_sha256": policy_sha256,
        "owner_project": owner_project,
        "news_project": news_project,
        "network_name": owner_lock["control_network"]["name"],
        "owner_network_services": owner_edge_services,
        "news_network_services": news_edge_services,
        "source_to_render_verification": "source_and_render_hashes_bound; rendering_not_replayed",
        "ipam_binding_scope": "expected_ipam_from_external_owner_lock_not_static_compose",
        "owner_source_manifest_sha256": owner_source_hash,
        "news_source_manifest_sha256": news_source_hash,
        "owner_service_pins_sha256": _service_pin_digest(owner_services),
        "news_service_pins_sha256": _service_pin_digest(news_services),
    }
    _validate_binding_result(result)
    try:
        require_news_russian_executable_plan(result)
    except ExecutionGateError:
        pass
    else:
        _fail("A22N_BINDING_UNEXPECTEDLY_EXECUTABLE")
    return result
