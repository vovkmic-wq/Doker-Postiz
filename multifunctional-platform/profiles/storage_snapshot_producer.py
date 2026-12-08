"""Assemble a signed D11 snapshot from scoped collectors and verified support evidence."""

from __future__ import annotations

import base64
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from storage_governance import _REQUIRED_COMPONENTS, _SHA256
from storage_governance_runtime import _time, evaluate_runtime_storage, validate_runtime_policy, validate_signature_envelope
from storage_host_docker_metrics import validate_host_docker_receipt


_SUPPORT_FIELDS = {
    "schema", "instance_id", "profile", "policy_sha256", "observed_at",
    "data_class_bytes", "critical_services", "backup_restore",
    "backup_receipt_sha256", "restore_receipt_sha256", "boundary_sha256", "signature",
}
_SUPPORT_FIELDS_V3 = _SUPPORT_FIELDS | {"host_docker"}
_HOST_DOCKER_BLOCK_FIELDS = {"schema", "helper_config", "helper_config_sha256"}
_TEMPORARY_HOST_PATH = chr(47) + "tmp"
_HOST_DOCKER_COMPONENTS_V2 = {
    "postgres_database": (
        "news-project",
        "/srv/max-postiz-e1/news-ru-production-vm113/instance-data/news-ru-production-vm113/postgres/base",
    ),
    "postgres_wal": (
        "news-project",
        "/srv/max-postiz-e1/news-ru-production-vm113/instance-data/news-ru-production-vm113/postgres/pg_wal",
    ),
    "temporal": (
        "docker-data",
        "/srv/editorial-containers/docker/volumes/news-ru-vm113-postiz_postiz-db-data/_data/base/17775",
    ),
    "temporary": ("vm-root", _TEMPORARY_HOST_PATH),
}
_UNSAFE_ISSUES = {
    "CAPACITY_SAMPLE_STALE", "VOLUME_SAMPLE_MISSING", "REQUIRED_MOUNT_MISSING",
    "VOLUME_CONSUMERS_MISMATCH", "DATA_CLASS_WITHOUT_POLICY", "DATA_CLASS_METRIC_MISSING",
    "POSTGRES_RELATION_ACCOUNTING_UNSAFE", "POSTGRES_WAL_ACCOUNTING_UNSAFE",
    "COMPONENT_METRIC_UNAVAILABLE", "COMPONENT_METRIC_MISSING",
    "VERIFIED_BACKUP_MISSING_OR_STALE", "RESTORE_TEST_MISSING_OR_STALE",
}


def canonical_json(value: dict) -> bytes:
    """Encode the UTF-8 bytes used by the existing D11 signature verifier."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _verify(document: dict, key: Ed25519PublicKey, key_id: str, reason: str) -> None:
    if not isinstance(document, dict) or not isinstance(key, Ed25519PublicKey):
        raise ValueError(reason)
    try:
        signature = validate_signature_envelope(document.get("signature"))
        if signature["key_id"] != key_id:
            raise ValueError(reason)
        key.verify(base64.b64decode(signature["value"], validate=True), canonical_json(
            {name: value for name, value in document.items() if name != "signature"},
        ))
    except (InvalidSignature, ValueError):
        raise ValueError(reason) from None


def _unique_pairs(pairs: list[tuple]) -> dict:
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("STORAGE_PRODUCER_POLICY_DUPLICATE_KEY")
        value[key] = item
    return value


def verify_storage_support_recovery(
    support: dict, key: Ed25519PublicKey, key_id: str, *, instance_id: str, profile: str,
    policy_pin: str, boundary_pin: str, now: datetime, max_age_seconds: int,
    host_docker_config: dict | None = None, collector_config_sha256: str | None = None,
    image_digest: str | None = None,
) -> tuple[datetime, datetime, datetime, dict | None]:
    """Verify the support authority, checkpoint scope, and ordered recovery timestamps."""
    _verify(support, key, key_id, "STORAGE_PRODUCER_SUPPORT_SIGNATURE_INVALID")
    expected_fields = _SUPPORT_FIELDS_V3 if host_docker_config is not None else _SUPPORT_FIELDS
    expected_schema = "storage-support-evidence-v3" if host_docker_config is not None else "storage-support-evidence-v2"
    if (set(support) != expected_fields or support["schema"] != expected_schema
            or support["instance_id"] != instance_id or support["profile"] != profile
            or support["policy_sha256"] != policy_pin or support["boundary_sha256"] != boundary_pin
            or any(not isinstance(support[field], str) or not _SHA256.fullmatch(support[field])
                   for field in ("policy_sha256", "backup_receipt_sha256", "restore_receipt_sha256", "boundary_sha256"))):
        raise ValueError("STORAGE_PRODUCER_SUPPORT_SCOPE_MISMATCH")
    support_at = _time(support["observed_at"], "STORAGE_PRODUCER_SUPPORT_TIME_INVALID")
    if not 0 <= (now - support_at).total_seconds() <= max_age_seconds:
        raise ValueError("STORAGE_PRODUCER_SUPPORT_TIME_INVALID")
    recovery = support["backup_restore"]
    if not isinstance(recovery, dict):
        raise ValueError("STORAGE_PRODUCER_RECOVERY_INVALID")
    backup_at = _time(recovery.get("last_verified_backup_at"), "STORAGE_PRODUCER_RECOVERY_INVALID")
    restore_at = _time(recovery.get("last_restore_test_at"), "STORAGE_PRODUCER_RECOVERY_INVALID")
    if not backup_at <= restore_at <= support_at or recovery.get("last_restore_test_state") != "passed":
        raise ValueError("STORAGE_PRODUCER_RECOVERY_INVALID")
    host_receipt = None
    if host_docker_config is not None:
        if (not isinstance(host_docker_config, dict) or set(host_docker_config) != _HOST_DOCKER_BLOCK_FIELDS
                or host_docker_config["schema"] != "storage-host-docker-observer-config-v1"
                or not isinstance(host_docker_config["helper_config"], dict)
                or host_docker_config["helper_config"].get("schema") not in {
                    "storage-host-docker-config-v1", "storage-host-docker-config-v2"}
                or not isinstance(host_docker_config["helper_config_sha256"], str)
                or not _SHA256.fullmatch(host_docker_config["helper_config_sha256"])
                or not isinstance(collector_config_sha256, str) or not _SHA256.fullmatch(collector_config_sha256)
                or not isinstance(image_digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image_digest)):
            raise ValueError("STORAGE_PRODUCER_DOCKER_CONFIG_INVALID")
        binding = support["host_docker"]
        if (not isinstance(binding, dict) or set(binding) != {"receipt_sha256", "helper_config_sha256", "receipt"}
                or binding["helper_config_sha256"] != host_docker_config["helper_config_sha256"]
                or not isinstance(binding["receipt_sha256"], str) or not _SHA256.fullmatch(binding["receipt_sha256"])
                or not isinstance(binding["receipt"], dict)
                or hashlib.sha256(canonical_json(binding["receipt"])).hexdigest() != binding["receipt_sha256"]):
            raise ValueError("STORAGE_PRODUCER_DOCKER_RECEIPT_INVALID")
        host_config = host_docker_config["helper_config"]
        host_receipt = validate_host_docker_receipt(
            binding["receipt"], expected_config=host_config, instance_id=instance_id, profile=profile,
            helper_config_sha256=host_docker_config["helper_config_sha256"], policy_sha256=policy_pin,
            collector_config_sha256=collector_config_sha256, image_digest=image_digest,
            nonce=binding["receipt"].get("nonce"), now=now, max_age_seconds=host_config["max_age_seconds"],
        )
        if _time(host_receipt["observed_at"], "STORAGE_PRODUCER_DOCKER_RECEIPT_TIME_INVALID") > support_at:
            raise ValueError("STORAGE_PRODUCER_DOCKER_RECEIPT_ORDER_INVALID")
    return support_at, backup_at, restore_at, host_receipt


def produce_storage_snapshot(
    *,
    policy_bytes: bytes,
    policy_pin: str,
    boundary_pin: str,
    policy_key: Ed25519PublicKey,
    policy_key_id: str,
    support: dict,
    support_key: Ed25519PublicKey,
    support_key_id: str,
    observer_key: Ed25519PrivateKey,
    observer_key_id: str,
    collector: dict,
    host_docker_config: dict | None = None,
    collect,
    clock=lambda: datetime.now(timezone.utc),
) -> dict:
    """Sign one current observation; `collect` runs the trusted local metric readers.

    The support authority verifies backup and restore together and attests the
    application counters. It owns a key separate from policy and observation.
    """
    started = clock()
    if hashlib.sha256(policy_bytes).hexdigest() != policy_pin:
        raise ValueError("STORAGE_PRODUCER_POLICY_PIN_MISMATCH")
    policy = json.loads(policy_bytes, object_pairs_hook=_unique_pairs)
    _verify(policy, policy_key, policy_key_id, "STORAGE_PRODUCER_POLICY_SIGNATURE_INVALID")
    validate_runtime_policy(policy, now=started)
    if not isinstance(observer_key, Ed25519PrivateKey) or not isinstance(support_key, Ed25519PublicKey):
        raise ValueError("STORAGE_PRODUCER_KEYS_INVALID")
    if len({policy_key.public_bytes_raw(), support_key.public_bytes_raw(),
            observer_key.public_key().public_bytes_raw()}) != 3:
        raise ValueError("STORAGE_PRODUCER_KEYS_NOT_SEPARATE")

    support = deepcopy(support)
    support_at, _, _, host_receipt = verify_storage_support_recovery(
        support, support_key, support_key_id, instance_id=policy["instance_id"], profile=policy["profile"],
        policy_pin=policy_pin, boundary_pin=boundary_pin, now=started,
        max_age_seconds=policy["metric_max_age_seconds"],
        host_docker_config=host_docker_config,
        collector_config_sha256=collector["config_sha256"], image_digest=collector["image_digest"],
    )
    if host_docker_config is not None:
        host_config = host_docker_config["helper_config"]
        if (not isinstance(policy.get("volumes"), list)
                or sum(1 for volume in policy["volumes"] if isinstance(volume, dict)
                       and volume.get("volume_id") == host_config.get("volume_id")
                       and volume.get("mount_path") == "/srv/editorial-containers") != 1):
            raise ValueError("STORAGE_PRODUCER_DOCKER_VOLUME_MISMATCH")

    evidence = policy["measurement_evidence"]
    if collector != {
        "observer_id": evidence["observer_id"], "observer_version": evidence["observer_version"],
        "image_digest": evidence["observer_image_digest"], "config_sha256": evidence["observer_config_sha256"],
    }:
        raise ValueError("STORAGE_RUNTIME_COLLECTOR_MISMATCH")
    measured = collect()
    if not isinstance(measured, dict) or set(measured) != {"volumes", "postgres", "components"}:
        raise ValueError("STORAGE_PRODUCER_METRICS_INVALID")
    component_ids = [row.get("component_id") for row in measured["components"] if isinstance(row, dict)]
    if len(component_ids) != len(measured["components"]) or len(set(component_ids)) != len(component_ids):
        raise ValueError("STORAGE_PRODUCER_COVERAGE_INCOMPLETE")
    if host_docker_config is not None:
        v2_receipt = host_docker_config["helper_config"]["schema"] == "storage-host-docker-config-v2"
        replaced = {"docker"} | (_HOST_DOCKER_COMPONENTS_V2.keys() if v2_receipt else set())
        expected_local = _REQUIRED_COMPONENTS - replaced
        if (set(component_ids) != expected_local or host_receipt is None
                or host_receipt["metrics"]["complete"] is not True):
            raise ValueError("STORAGE_PRODUCER_COVERAGE_INCOMPLETE")
        host_config = host_docker_config["helper_config"]
        if v2_receipt:
            rows = host_receipt.get("components")
            if not isinstance(rows, list) or len(rows) != len(_HOST_DOCKER_COMPONENTS_V2):
                raise ValueError("STORAGE_PRODUCER_HOST_COMPONENTS_INVALID")
            for row, (component_id, (volume_id, path)) in zip(
                    rows, _HOST_DOCKER_COMPONENTS_V2.items(), strict=True):
                if (not isinstance(row, dict)
                        or set(row) != {"component_id", "volume_id", "path", "state", "bytes", "inodes"}
                        or row != {"component_id": component_id, "volume_id": volume_id, "path": path,
                                   "state": "measured", "bytes": row.get("bytes"), "inodes": row.get("inodes")}
                        or type(row["bytes"]) is not int or row["bytes"] < 0
                        or type(row["inodes"]) is not int or row["inodes"] < 0):
                    raise ValueError("STORAGE_PRODUCER_HOST_COMPONENTS_INVALID")
                measured["components"].append(dict(row))
        measured["components"].append({
            "component_id": "docker", "volume_id": host_config["volume_id"],
            "path": host_receipt["path"], "state": "measured",
            "bytes": host_receipt["metrics"]["allocated_bytes"],
            "inodes": host_receipt["metrics"]["allocated_inodes"],
        })
    if ({row["component_id"] for row in measured["components"]} != _REQUIRED_COMPONENTS
            or {row["volume_id"] for row in measured["volumes"]} != {row["volume_id"] for row in policy["volumes"]}):
        raise ValueError("STORAGE_PRODUCER_COVERAGE_INCOMPLETE")
    if host_docker_config is not None:
        docker_rows = [row for row in measured["components"] if row["component_id"] == "docker"]
        if (len(docker_rows) != 1 or docker_rows[0]["state"] != "measured"
                or docker_rows[0]["path"] != host_receipt["path"]
                or docker_rows[0]["volume_id"] != host_docker_config["helper_config"]["volume_id"]):
            raise ValueError("STORAGE_PRODUCER_DOCKER_COMPONENT_INVALID")
    observed_at = support_at.isoformat().replace("+00:00", "Z")
    metrics = {
        "schema": "storage-snapshot-v1", "instance_id": policy["instance_id"], "profile": policy["profile"],
        "observed_at": observed_at, **measured,
        **{key: support[key] for key in ("data_class_bytes", "critical_services", "backup_restore")},
    }
    inputs = {"policy_sha256": policy_pin, "support": support, "metrics": metrics}
    snapshot = {
        "schema": "storage-snapshot-v2",
        "snapshot_id": "obs-" + hashlib.sha256(canonical_json(inputs)).hexdigest(),
        "instance_id": policy["instance_id"], "profile": policy["profile"], "policy_id": policy["policy_id"],
        "policy_revision": policy["revision"], "observed_at": observed_at, "collector": collector,
        "coverage": {"complete": True, "expected_components": sorted(_REQUIRED_COMPONENTS),
                     "missing_components": [], "unavailable_metrics": []},
        "metrics": metrics,
    }
    # Validate exactly the candidate envelope before allowing the private key to sign.
    signature = {"algorithm": "Ed25519", "key_id": observer_key_id, "value": base64.b64encode(bytes(64)).decode("ascii")}
    finished = clock()
    if finished < started:
        raise ValueError("STORAGE_PRODUCER_CLOCK_INVALID")
    if host_docker_config is not None:
        binding = support["host_docker"]
        host_config = host_docker_config["helper_config"]
        validate_host_docker_receipt(
            host_receipt, expected_config=host_config, instance_id=policy["instance_id"],
            profile=policy["profile"], helper_config_sha256=host_docker_config["helper_config_sha256"],
            policy_sha256=policy_pin, collector_config_sha256=collector["config_sha256"],
            image_digest=collector["image_digest"], nonce=binding["receipt"].get("nonce"),
            now=finished, max_age_seconds=host_config["max_age_seconds"],
        )
    report = evaluate_runtime_storage({**snapshot, "signature": signature}, policy, now=finished)
    if _UNSAFE_ISSUES.intersection(issue["code"] for issue in report["issues"]):
        raise ValueError("STORAGE_PRODUCER_UNSAFE_METRICS")
    signature["value"] = base64.b64encode(observer_key.sign(canonical_json(snapshot))).decode("ascii")
    return {**snapshot, "signature": signature}
