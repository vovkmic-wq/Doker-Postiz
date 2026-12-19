"""Offline verifier for narrowly scoped reduced-topology applicability evidence.

This verifies a signed declaration and a signed, complete project inventory. It
does not feed component rows to the storage publisher or change runtime gates.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import re
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from storage_governance import _REQUIRED_COMPONENTS
from storage_governance_runtime import validate_runtime_policy
from storage_snapshot_producer import _verify
from storage_snapshot_publish import _CONFIG_FIELDS

from trend_storage_preflight import TrendStoragePreflightError, _strict_json


_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_IDENTITY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_SERVICE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
_DECLARATION_FIELDS = {
    "schema", "instance_id", "profile", "project_name", "policy_sha256",
    "collector_sha256", "source_manifest_sha256", "compose_sha256",
    "expected_services", "absent_components", "host_id", "daemon_id",
    "issued_at", "signature",
}
_INVENTORY_FIELDS = {
    "schema", "instance_id", "project_name", "policy_sha256", "collector_sha256",
    "source_manifest_sha256", "compose_sha256", "declaration_sha256", "host_id",
    "daemon_id", "observed_at", "complete", "containers", "signature",
}
_CONTAINER_FIELDS = {"container_id", "project_name", "service_name", "image_id", "state"}
_ABSENT_SERVICE_MAP = {
    "postiz": frozenset({"postiz"}),
    "temporal": frozenset({"temporal"}),
    "search": frozenset({"elasticsearch"}),
}


def _fail(code: str) -> None:
    raise TrendStoragePreflightError(code)


def _sha(value: Any, code: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        _fail(code)
    return value


def _public_key(raw: bytes, trusted_sha256: str, code: str) -> Ed25519PublicKey:
    if not isinstance(raw, bytes) or len(raw) > 4096:
        _fail(code)
    _sha(trusted_sha256, code)
    if hashlib.sha256(raw).hexdigest() != trusted_sha256:
        _fail(code)
    try:
        key = serialization.load_pem_public_key(raw)
    except (ValueError, TypeError):
        _fail(code)
    if not isinstance(key, Ed25519PublicKey):
        _fail(code)
    return key


def _time(value: Any, code: str) -> datetime:
    if not isinstance(value, str) or len(value) > 64:
        _fail(code)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _fail(code)
    if parsed.tzinfo is None:
        _fail(code)
    return parsed.astimezone(timezone.utc)


def _signature_key(document: dict, key: Ed25519PublicKey, key_id: str, code: str) -> None:
    try:
        _verify(document, key, key_id, code)
    except (TypeError, ValueError):
        _fail(code)


def verify_reduced_topology_applicability(
    *,
    policy_bytes: bytes,
    collector_bytes: bytes,
    compose_bytes: bytes,
    declaration_bytes: bytes,
    inventory_bytes: bytes,
    policy_public_key_pem: bytes,
    declaration_public_key_pem: bytes,
    inventory_public_key_pem: bytes,
    trusted_policy_public_key_sha256: str,
    trusted_declaration_public_key_sha256: str,
    trusted_inventory_public_key_sha256: str,
    trusted_source_manifest_sha256: str,
    trusted_compose_sha256: str,
    policy_key_id: str,
    declaration_key_id: str,
    inventory_key_id: str,
    instance_id: str,
    expected_host_id: str,
    expected_daemon_id: str,
    now: datetime | None = None,
    max_age_seconds: int = 300,
) -> dict[str, Any]:
    """Verify offline absence evidence for only Postiz, Temporal and search.

    The declaration key, inventory key, source/config hashes, host identity and
    daemon identity are external trust inputs. The result is candidate-only and
    explicitly unusable by the current snapshot publisher.
    """
    for raw in (policy_bytes, collector_bytes, compose_bytes, declaration_bytes, inventory_bytes):
        if not isinstance(raw, bytes) or not 1 <= len(raw) <= 2 * 1024 * 1024:
            _fail("STORAGE_G2_APPLICABILITY_INPUT_BOUNDS")
    if (not isinstance(instance_id, str) or not _IDENTITY.fullmatch(instance_id)
            or not isinstance(expected_host_id, str) or not _IDENTITY.fullmatch(expected_host_id)
            or not isinstance(expected_daemon_id, str) or not _IDENTITY.fullmatch(expected_daemon_id)
            or type(max_age_seconds) is not int or not 1 <= max_age_seconds <= 3600):
        _fail("STORAGE_G2_APPLICABILITY_TRUST_REQUIRED")
    source_sha = _sha(trusted_source_manifest_sha256, "STORAGE_G2_APPLICABILITY_SOURCE_PIN_INVALID")
    compose_sha = _sha(trusted_compose_sha256, "STORAGE_G2_APPLICABILITY_COMPOSE_PIN_INVALID")
    if hashlib.sha256(compose_bytes).hexdigest() != compose_sha:
        _fail("STORAGE_G2_APPLICABILITY_COMPOSE_PIN_MISMATCH")

    policy_key = _public_key(policy_public_key_pem, trusted_policy_public_key_sha256,
                             "STORAGE_G2_APPLICABILITY_POLICY_KEY_INVALID")
    declaration_key = _public_key(declaration_public_key_pem, trusted_declaration_public_key_sha256,
                                  "STORAGE_G2_APPLICABILITY_DECLARATION_KEY_INVALID")
    inventory_key = _public_key(inventory_public_key_pem, trusted_inventory_public_key_sha256,
                                "STORAGE_G2_APPLICABILITY_INVENTORY_KEY_INVALID")
    public_key_hashes = {hashlib.sha256(raw).hexdigest() for raw in (
        policy_public_key_pem, declaration_public_key_pem, inventory_public_key_pem,
    )}
    if len(public_key_hashes) != 3:
        _fail("STORAGE_G2_APPLICABILITY_KEYS_NOT_SEPARATE")

    policy = _strict_json(policy_bytes, "STORAGE_G2_APPLICABILITY_POLICY_JSON_INVALID")
    collector = _strict_json(collector_bytes, "STORAGE_G2_APPLICABILITY_COLLECTOR_JSON_INVALID")
    compose = _strict_json(compose_bytes, "STORAGE_G2_APPLICABILITY_COMPOSE_JSON_INVALID")
    declaration = _strict_json(declaration_bytes, "STORAGE_G2_APPLICABILITY_DECLARATION_INVALID")
    inventory = _strict_json(inventory_bytes, "STORAGE_G2_APPLICABILITY_INVENTORY_INVALID")
    if not isinstance(policy, dict) or not isinstance(collector, dict):
        _fail("STORAGE_G2_APPLICABILITY_POLICY_INVALID")
    _signature_key(policy, policy_key, policy_key_id, "STORAGE_G2_APPLICABILITY_POLICY_SIGNATURE_INVALID")
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        _fail("STORAGE_G2_APPLICABILITY_TIME_INVALID")
    current = current.astimezone(timezone.utc)
    if (policy.get("profile") != "trend_media" or policy.get("instance_id") != instance_id
            or policy.get("synthetic_only") is not False):
        _fail("STORAGE_G2_APPLICABILITY_POLICY_SCOPE_MISMATCH")
    try:
        validate_runtime_policy(policy, now=current)
    except (TypeError, ValueError, OverflowError):
        _fail("STORAGE_G2_APPLICABILITY_POLICY_INVALID")
    collector_sha = hashlib.sha256(collector_bytes).hexdigest()
    if (set(collector) != _CONFIG_FIELDS or collector.get("schema") != "storage-collector-config-v1"
            or policy.get("measurement_evidence", {}).get("observer_config_sha256") != collector_sha):
        _fail("STORAGE_G2_APPLICABILITY_COLLECTOR_PIN_MISMATCH")

    if (not isinstance(compose, dict) or not isinstance(compose.get("name"), str)
            or not _SERVICE.fullmatch(compose["name"])
            or not isinstance(compose.get("services"), dict)
            or not compose["services"]
            or any(not isinstance(name, str) or not _SERVICE.fullmatch(name)
                   or not isinstance(service, dict) for name, service in compose["services"].items())):
        _fail("STORAGE_G2_APPLICABILITY_COMPOSE_INVALID")
    compose_service_names = sorted(compose["services"])

    if (not isinstance(declaration, dict) or set(declaration) != _DECLARATION_FIELDS
            or declaration.get("schema") != "storage-applicability-declaration-v1"):
        _fail("STORAGE_G2_APPLICABILITY_DECLARATION_INVALID")
    _signature_key(declaration, declaration_key, declaration_key_id,
                   "STORAGE_G2_APPLICABILITY_DECLARATION_SIGNATURE_INVALID")
    declaration_sha = hashlib.sha256(declaration_bytes).hexdigest()
    if (declaration["instance_id"] != instance_id or declaration["profile"] != "trend_media"
            or declaration["project_name"] != compose["name"]
            or declaration["policy_sha256"] != hashlib.sha256(policy_bytes).hexdigest()
            or declaration["collector_sha256"] != collector_sha
            or declaration["source_manifest_sha256"] != source_sha
            or declaration["compose_sha256"] != compose_sha
            or declaration["expected_services"] != compose_service_names
            or declaration["host_id"] != expected_host_id
            or declaration["daemon_id"] != expected_daemon_id):
        _fail("STORAGE_G2_APPLICABILITY_DECLARATION_BINDING_MISMATCH")
    declared_at = _time(declaration["issued_at"], "STORAGE_G2_APPLICABILITY_DECLARATION_STALE")
    if declared_at > current or (current - declared_at).total_seconds() > max_age_seconds:
        _fail("STORAGE_G2_APPLICABILITY_DECLARATION_STALE")
    absent = declaration["absent_components"]
    if (not isinstance(absent, list) or not absent
            or any(not isinstance(component, str) or component not in _ABSENT_SERVICE_MAP
                   for component in absent)
            or len(absent) != len(set(absent))):
        _fail("STORAGE_G2_APPLICABILITY_COMPONENT_SCOPE_INVALID")
    if any(_ABSENT_SERVICE_MAP[component].intersection(compose_service_names) for component in absent):
        _fail("STORAGE_G2_APPLICABILITY_SERVICE_PRESENT_IN_COMPOSE")

    if (not isinstance(inventory, dict) or set(inventory) != _INVENTORY_FIELDS
            or inventory.get("schema") != "storage-project-inventory-v1"):
        _fail("STORAGE_G2_APPLICABILITY_INVENTORY_INVALID")
    _signature_key(inventory, inventory_key, inventory_key_id,
                   "STORAGE_G2_APPLICABILITY_INVENTORY_SIGNATURE_INVALID")
    if (inventory["instance_id"] != instance_id or inventory["project_name"] != compose["name"]
            or inventory["policy_sha256"] != hashlib.sha256(policy_bytes).hexdigest()
            or inventory["collector_sha256"] != collector_sha
            or inventory["source_manifest_sha256"] != source_sha
            or inventory["compose_sha256"] != compose_sha
            or inventory["declaration_sha256"] != declaration_sha
            or inventory["host_id"] != expected_host_id or inventory["daemon_id"] != expected_daemon_id):
        _fail("STORAGE_G2_APPLICABILITY_INVENTORY_BINDING_MISMATCH")
    observed_at = _time(inventory["observed_at"], "STORAGE_G2_APPLICABILITY_INVENTORY_STALE")
    if observed_at > current or (current - observed_at).total_seconds() > max_age_seconds:
        _fail("STORAGE_G2_APPLICABILITY_INVENTORY_STALE")
    if inventory["complete"] is not True or not isinstance(inventory["containers"], list):
        _fail("STORAGE_G2_APPLICABILITY_INVENTORY_INCOMPLETE")
    seen_containers = set()
    for container in inventory["containers"]:
        if (not isinstance(container, dict) or set(container) != _CONTAINER_FIELDS
                or not isinstance(container["container_id"], str) or not _IDENTITY.fullmatch(container["container_id"])
                or container["container_id"] in seen_containers
                or container["project_name"] != compose["name"]
                or not isinstance(container["service_name"], str)
                or not isinstance(container["image_id"], str)
                or not re.fullmatch(r"sha256:[a-f0-9]{64}", container["image_id"])
                or not isinstance(container["state"], str)
                or container["state"] not in {"created", "running", "paused", "restarting", "exited", "dead"}):
            _fail("STORAGE_G2_APPLICABILITY_INVENTORY_INVALID")
        seen_containers.add(container["container_id"])
        if any(container["service_name"] in _ABSENT_SERVICE_MAP[item] for item in absent):
            _fail("STORAGE_G2_APPLICABILITY_SERVICE_PRESENT_AT_RUNTIME")
        if container["service_name"] not in compose["services"]:
            _fail("STORAGE_G2_APPLICABILITY_INVENTORY_INVALID")

    candidate_rows = [{
        "component_id": component,
        "state": "not_applicable",
        "bytes": None,
        "inodes": None,
        "compose_sha256": compose_sha,
        "inventory_sha256": hashlib.sha256(inventory_bytes).hexdigest(),
    } for component in sorted(absent)]
    return {
        "schema": "trend-media-applicability-verification-v1",
        "instance_id": instance_id,
        "project_name": compose["name"],
        "status": "candidate_only",
        "applicability": candidate_rows,
        "full_component_coverage_required": sorted(_REQUIRED_COMPONENTS),
        "snapshot_rows_emitted": False,
        "usable_by_snapshot_publisher": False,
        "critical_service_readiness": "not_assessed",
        "missing_evidence": [
            "G2_job_api_and_durable_attempt_journal_functional_readiness",
            "all_four_critical_services_ready_under_signed_storage_support_policy",
            "policy_approval_backup_restore_C05_and_full_D11_evidence",
        ],
        "model_authorized": False,
    }


__all__ = ["verify_reduced_topology_applicability"]
