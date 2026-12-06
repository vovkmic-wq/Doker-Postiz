"""Read-only structural preflight for one trend-media storage candidate.

This module validates future runtime inputs before the existing signed snapshot
publisher is invoked. It does not collect metrics, sign/write admission files,
or authorize a model submission. Its successful result remains candidate-only.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import PurePosixPath
import re
from typing import Any
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from storage_governance import _REQUIRED_COMPONENTS
from storage_governance_runtime import validate_runtime_policy
from storage_snapshot_producer import _verify
from storage_snapshot_publish import _CONFIG_FIELDS, _PG_FIELDS


_MAX_JSON_BYTES = 2 * 1024 * 1024
_MAX_JSON_DEPTH = 48
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_DEVICE = re.compile(r"^(0|[1-9][0-9]{0,9}):(0|[1-9][0-9]{0,9})$")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
_COMPONENT_LAYOUT_FIELDS = {"schema", "volumes", "components"}
_VOLUME_FIELDS = {"volume_id", "mount_path", "mount_root", "device", "consumers"}
_COMPONENT_FIELDS = {"component_id", "volume_id", "path"}
_READINESS_FIELDS = {
    "schema", "instance_id", "profile", "cluster_id", "database", "journal_role",
    "journal_relations", "job_api", "artifact_store",
}
_LIVE_EVIDENCE_MISSING = [
    "fresh_signed_snapshot_and_snapshot.ready.json",
    "instance-scoped_backup_restore_and_support_receipts",
    "live_mount_UUID_free-byte_inode_and_database_WAL_measurements",
    "live_C05_media_raw_readback_and_hash_evidence",
    "readiness_observations_for_all_four_critical_services",
    "runtime_service_inventory_and_model_submission_gate_readback",
]


class TrendStoragePreflightError(ValueError):
    """Stable error code for a rejected offline storage candidate."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _fail(code: str) -> None:
    raise TrendStoragePreflightError(code)


def _strict_json(raw: bytes, code: str) -> Any:
    if not isinstance(raw, bytes) or not 1 <= len(raw) <= _MAX_JSON_BYTES:
        _fail(code)

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                _fail(code)
            result[key] = value
        return result

    def constant(_value):
        _fail(code)

    try:
        value = json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        _fail(code)
    pending = [(value, 1)]
    while pending:
        current, depth = pending.pop()
        if depth > _MAX_JSON_DEPTH:
            _fail(code)
        if isinstance(current, dict):
            pending.extend((child, depth + 1) for child in current.values())
        elif isinstance(current, list):
            pending.extend((child, depth + 1) for child in current)
    return value


def _absolute_path(value: Any) -> bool:
    return (isinstance(value, str) and len(value) <= 4096 and value.startswith("/")
            and (value == "/" or all(part not in {"", ".", ".."} for part in value[1:].split("/")))
            and all(ord(char) >= 32 for char in value))


def _health_url(value: Any, path: str) -> bool:
    if not isinstance(value, str) or any(ord(char) <= 32 for char in value):
        return False
    parsed = urlsplit(value)
    try:
        port = parsed.port
    except ValueError:
        return False
    return (parsed.scheme in {"http", "https"} and bool(parsed.hostname) and port is not None
            and parsed.path == path and parsed.username is None and parsed.password is None
            and not parsed.query and not parsed.fragment)


def _validate_collector(collector: Any, policy: dict, readiness: dict,
                        *, policy_key_id: str, support_key_id: str,
                        observer_key_id: str, observer_image_digest: str) -> None:
    if (not isinstance(collector, dict) or set(collector) != _CONFIG_FIELDS
            or collector.get("schema") != "storage-collector-config-v1"):
        _fail("STORAGE_G2_COLLECTOR_CONFIG_INVALID")
    evidence = policy["measurement_evidence"]
    if (collector["observer_id"] != evidence["observer_id"]
            or collector["observer_version"] != evidence["observer_version"]
            or collector["policy_key_id"] != policy_key_id
            or collector["support_key_id"] != support_key_id
            or collector["observer_key_id"] != observer_key_id
            or observer_image_digest != evidence["observer_image_digest"]):
        _fail("STORAGE_G2_COLLECTOR_PIN_MISMATCH")
    if (type(collector["max_entries"]) is not int or not 1 <= collector["max_entries"] <= 1_000_000
            or type(collector["budget_seconds"]) is not int or not 1 <= collector["budget_seconds"] <= 300):
        _fail("STORAGE_G2_COLLECTOR_BOUNDS_INVALID")

    layout = collector["components"]
    if (not isinstance(layout, dict) or set(layout) != _COMPONENT_LAYOUT_FIELDS
            or layout["schema"] != "storage-component-layout-v1"
            or not isinstance(layout["volumes"], list) or not isinstance(layout["components"], list)):
        _fail("STORAGE_G2_COMPONENT_LAYOUT_INVALID")
    targets = {}
    devices = set()
    paths = set()
    for row in layout["volumes"]:
        if (not isinstance(row, dict) or set(row) != _VOLUME_FIELDS
                or not isinstance(row["volume_id"], str) or not _ID.fullmatch(row["volume_id"])
                or not _absolute_path(row["mount_path"]) or not _absolute_path(row["mount_root"])
                or not isinstance(row["device"], str) or not _DEVICE.fullmatch(row["device"])
                or not isinstance(row["consumers"], list) or not row["consumers"]
                or any(not isinstance(item, str) or not _ID.fullmatch(item) for item in row["consumers"])
                or len(row["consumers"]) != len(set(row["consumers"]))
                or row["volume_id"] in targets or row["device"] in devices
                or row["mount_path"] in paths):
            _fail("STORAGE_G2_VOLUME_LAYOUT_INVALID")
        targets[row["volume_id"]] = row
        devices.add(row["device"])
        paths.add(row["mount_path"])

    policy_volumes = {item["volume_id"]: item for item in policy["volumes"]}
    if set(targets) != set(policy_volumes):
        _fail("STORAGE_G2_VOLUME_COVERAGE_MISMATCH")
    for volume_id, row in targets.items():
        configured = policy_volumes[volume_id]
        if (row["mount_path"] != configured["mount_path"]
                or row["consumers"] != configured["consumers"]):
            _fail("STORAGE_G2_VOLUME_POLICY_MISMATCH")

    component_ids = set()
    component_paths: dict[PurePosixPath, str] = {}
    for component in layout["components"]:
        if (not isinstance(component, dict) or set(component) != _COMPONENT_FIELDS
                or component["component_id"] not in _REQUIRED_COMPONENTS
                or component["component_id"] in component_ids
                or component["volume_id"] not in targets or not _absolute_path(component["path"])):
            _fail("STORAGE_G2_COMPONENT_LAYOUT_INVALID")
        mount = PurePosixPath(targets[component["volume_id"]]["mount_path"])
        path = PurePosixPath(component["path"])
        if str(path) != component["path"]:
            _fail("STORAGE_G2_COMPONENT_PATH_ALIAS")
        if path == mount:
            _fail("STORAGE_G2_COMPONENT_PATH_ALIAS")
        if not path.is_relative_to(mount):
            _fail("STORAGE_G2_COMPONENT_OUTSIDE_VOLUME")
        if any(path == previous or path.is_relative_to(previous) or previous.is_relative_to(path)
               for previous in component_paths):
            _fail("STORAGE_G2_COMPONENT_PATH_ALIAS")
        component_paths[path] = component["component_id"]
        component_ids.add(component["component_id"])
    if component_ids != _REQUIRED_COMPONENTS:
        missing = sorted(_REQUIRED_COMPONENTS - component_ids)
        _fail("STORAGE_G2_COMPONENT_COVERAGE_INCOMPLETE" + (":" + ",".join(missing) if missing else ""))

    postgres = collector["postgres"]
    if not isinstance(postgres, list) or not postgres:
        _fail("STORAGE_G2_POSTGRES_TARGETS_INVALID")
    cluster_ids = set()
    matching_targets = []
    for target in postgres:
        if (not isinstance(target, dict) or set(target) != _PG_FIELDS
                or not isinstance(target["cluster_id"], str) or not _ID.fullmatch(target["cluster_id"])
                or not isinstance(target["system_identifier"], str) or not target["system_identifier"]
                or not isinstance(target["role"], str) or not _NAME.fullmatch(target["role"])
                or not isinstance(target["databases"], list) or not target["databases"]
                or any(not isinstance(name, str) or not _NAME.fullmatch(name) for name in target["databases"])
                or len(target["databases"]) != len(set(target["databases"]))
                or not isinstance(target["host"], str) or not target["host"]
                or type(target["port"]) is not int or not 1 <= target["port"] <= 65535
                or not isinstance(target["passfile"], str) or not _NAME.fullmatch(target["passfile"])
                or target["cluster_id"] in cluster_ids):
            _fail("STORAGE_G2_POSTGRES_TARGETS_INVALID")
        cluster_ids.add(target["cluster_id"])
        if (target["cluster_id"] == readiness["cluster_id"]
                and readiness["database"] in target["databases"]):
            matching_targets.append(target)
    if len(matching_targets) != 1:
        _fail("STORAGE_G2_READINESS_DATABASE_MISMATCH")
    if matching_targets[0]["role"] == readiness["journal_role"]:
        _fail("STORAGE_G2_OBSERVER_WRITER_ROLE_COLLISION")


def preflight_runtime_inputs(
    *, policy_bytes: bytes,
    collector_bytes: bytes,
    readiness_plan_bytes: bytes,
    policy_public_key_pem: bytes,
    policy_sha256: str,
    readiness_plan_sha256: str,
    trusted_policy_public_key_sha256: str,
    policy_key_id: str,
    support_key_id: str,
    observer_key_id: str,
    observer_image_digest: str,
    instance_id: str,
    now: datetime | None = None,
    declared_absent_components: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Check static runtime-input structure and always return non-authorizing status.

    The caller supplies already-read bytes and out-of-band public-key/config pins.
    No paths are opened and no files/services are changed by this function.
    """
    for value, code in ((policy_sha256, "STORAGE_G2_POLICY_PIN_INVALID"),
                        (readiness_plan_sha256, "STORAGE_G2_READINESS_PIN_INVALID"),
                        (trusted_policy_public_key_sha256, "STORAGE_G2_KEY_PIN_INVALID")):
        if not isinstance(value, str) or not _SHA256.fullmatch(value):
            _fail(code)
    if any(not isinstance(value, bytes) for value in (
            policy_bytes, collector_bytes, readiness_plan_bytes, policy_public_key_pem)):
        _fail("STORAGE_G2_INPUT_TYPE_INVALID")
    if len(policy_public_key_pem) > 4096:
        _fail("STORAGE_G2_POLICY_KEY_INVALID")
    for key_id in (policy_key_id, support_key_id, observer_key_id):
        if not isinstance(key_id, str) or not _ID.fullmatch(key_id):
            _fail("STORAGE_G2_KEY_ID_INVALID")
    if not isinstance(observer_image_digest, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", observer_image_digest):
        _fail("STORAGE_G2_OBSERVER_IMAGE_INVALID")
    if hashlib.sha256(policy_bytes).hexdigest() != policy_sha256:
        _fail("STORAGE_G2_POLICY_PIN_MISMATCH")
    if hashlib.sha256(readiness_plan_bytes).hexdigest() != readiness_plan_sha256:
        _fail("STORAGE_G2_READINESS_PIN_MISMATCH")
    if hashlib.sha256(policy_public_key_pem).hexdigest() != trusted_policy_public_key_sha256:
        _fail("STORAGE_G2_POLICY_KEY_PIN_MISMATCH")
    if not isinstance(instance_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        _fail("STORAGE_G2_INSTANCE_INVALID")
    if not isinstance(declared_absent_components, tuple):
        _fail("STORAGE_G2_ABSENCE_DECLARATION_INVALID")
    if declared_absent_components:
        if (any(not isinstance(item, str) or item not in _REQUIRED_COMPONENTS
                for item in declared_absent_components)
                or len(set(declared_absent_components)) != len(declared_absent_components)):
            _fail("STORAGE_G2_ABSENCE_DECLARATION_INVALID")
        _fail("STORAGE_G2_COMPONENT_ABSENCE_UNSUPPORTED")

    policy = _strict_json(policy_bytes, "STORAGE_G2_POLICY_JSON_INVALID")
    collector = _strict_json(collector_bytes, "STORAGE_G2_COLLECTOR_JSON_INVALID")
    readiness = _strict_json(readiness_plan_bytes, "STORAGE_G2_READINESS_JSON_INVALID")
    try:
        public_key = serialization.load_pem_public_key(policy_public_key_pem)
    except (ValueError, TypeError):
        _fail("STORAGE_G2_POLICY_KEY_INVALID")
    if not isinstance(public_key, Ed25519PublicKey):
        _fail("STORAGE_G2_POLICY_KEY_INVALID")
    _verify(policy, public_key, policy_key_id, "STORAGE_G2_POLICY_SIGNATURE_INVALID")
    if (not isinstance(policy, dict) or policy.get("profile") != "trend_media"
            or policy.get("instance_id") != instance_id or policy.get("synthetic_only") is not False):
        _fail("STORAGE_G2_POLICY_SCOPE_MISMATCH")
    try:
        validate_runtime_policy(policy, now=now)
    except (TypeError, ValueError, OverflowError) as exc:
        code = str(exc)
        _fail(code if re.fullmatch(r"STORAGE_(?:RUNTIME|POLICY)_[A-Z0-9_]+", code)
              else "STORAGE_G2_POLICY_INVALID")
    if (policy["profile"] != "trend_media" or policy["instance_id"] != instance_id
            or policy["synthetic_only"] is not False):
        _fail("STORAGE_G2_POLICY_SCOPE_MISMATCH")
    if hashlib.sha256(collector_bytes).hexdigest() != policy["measurement_evidence"]["observer_config_sha256"]:
        _fail("STORAGE_G2_COLLECTOR_CONFIG_PIN_MISMATCH")
    if (not isinstance(readiness, dict) or set(readiness) != _READINESS_FIELDS
            or readiness["schema"] != "storage-readiness-plan-v1"
            or readiness["instance_id"] != instance_id or readiness["profile"] != "trend_media"
            or not isinstance(readiness["cluster_id"], str) or not _ID.fullmatch(readiness["cluster_id"])
            or not isinstance(readiness["database"], str) or not _NAME.fullmatch(readiness["database"])
            or not isinstance(readiness["journal_role"], str) or not _NAME.fullmatch(readiness["journal_role"])
            or not isinstance(readiness["journal_relations"], list)
            or not 1 <= len(readiness["journal_relations"]) <= 16
            or any(not isinstance(value, str) or len(value.split(".")) != 2
                   or any(not _NAME.fullmatch(part) for part in value.split("."))
                   for value in readiness["journal_relations"])
            or len(readiness["journal_relations"]) != len(set(readiness["journal_relations"]))
            or not _health_url(readiness["job_api"], "/health")
            or not _health_url(readiness["artifact_store"], "/health/ready")):
        _fail("STORAGE_G2_READINESS_PLAN_INVALID")
    _validate_collector(collector, policy, readiness, policy_key_id=policy_key_id,
                        support_key_id=support_key_id, observer_key_id=observer_key_id,
                        observer_image_digest=observer_image_digest)
    return {
        "schema": "trend-media-storage-preflight-v1",
        "instance_id": instance_id,
        "profile": "trend_media",
        "status": "candidate_only",
        "policy_sha256": policy_sha256,
        "collector_sha256": hashlib.sha256(collector_bytes).hexdigest(),
        "readiness_plan_sha256": hashlib.sha256(readiness_plan_bytes).hexdigest(),
        "static_inputs": "validated",
        "runtime_admission": "not_assessed",
        "missing_live_evidence": list(_LIVE_EVIDENCE_MISSING),
        "model_authorized": False,
    }
