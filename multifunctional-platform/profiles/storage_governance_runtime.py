"""Versioned production-policy validation for D11 admission.

Runtime policies are intentionally separate from the immutable synthetic-only v1
contract. The caller must also pin the exact policy bytes in deployment config.
This module performs no collection, retention apply, or purge.
"""

from __future__ import annotations

from datetime import datetime, timezone
import base64
import json
import math
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
import re
from typing import Any

from storage_governance import _INODE_RESERVE_FIELDS, _PROFILES, _REQUIRED_COMPONENTS, _RESERVE_FIELDS, _SHA256
from storage_governance import evaluate_storage, validate_storage_policy


_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_IMAGE_DIGEST = re.compile(r"^sha256:[a-f0-9]{64}$")
_MIN_D12_WINDOW_SECONDS = 72 * 60 * 60
_MAX_D12_EVIDENCE_AGE_SECONDS = 7 * 24 * 60 * 60
_MAX_POLICY_VALIDITY_SECONDS = 7 * 24 * 60 * 60
_MIN_BOOTSTRAP_BASELINE_SECONDS = 30
_MAX_BOOTSTRAP_BASELINE_APPROVAL_DELAY_SECONDS = 15 * 60
_POLICY_FIELDS = {
    "schema", "policy_id", "revision", "profile", "instance_id", "mode", "synthetic_only",
    "valid_from", "valid_until", "metric_max_age_seconds", "backup_max_age_seconds",
    "restore_max_age_seconds", "volumes", "data_classes", "measurement_evidence", "approval",
    "signature",
}
_POLICY_V3_BASE_FIELDS = (_POLICY_FIELDS - {"valid_from", "valid_until"}) | {
    "continuity_mode", "allowed_operations",
}
_POLICY_V3_BOUNDED_FIELDS = _POLICY_V3_BASE_FIELDS | {"valid_from", "valid_until"}
_RUNTIME_OPERATIONS = {"new_collection", "new_preparation", "new_generation", "new_send"}
_CONTINUITY_MODE = "collection_only_until_revoked"
_EVIDENCE_FIELDS = {
    "window_id", "report_sha256", "report_schema_sha256", "observer_id", "observer_version",
    "observer_image_digest", "observer_config_sha256", "window_started_at", "window_ended_at",
    "sample_count", "sample_interval_seconds", "volume_ids", "volume_peaks", "registry_sha256",
    "registry_coverage", "backup_receipt_sha256", "restore_receipt_sha256", "throughput_per_hour",
    "minimum_guest_elapsed_fraction",
}
_APPROVAL_FIELDS = {"decision_id", "approval_ref", "approval_record_sha256", "approved_by", "approved_at"}
_VM113_WINDOW_EXCEPTION = "vm113-news-ru-resource-window-shortfall-v1"
_VM113_APPROVED_WINDOW_ID = "d12-vm113-omv-20261201T043009Z"
_VM113_APPROVED_WINDOW_SECONDS = 259199.137138
_VM113_APPROVED_JOURNAL_SHA256 = "62def0cd9f05d7771e862a4b113822e9abb50eab7a4a57119bb80e7c6cbdccb1"
_VM113_COLLECTION_BOOTSTRAP = "vm113-news-ru-measure-on-start-v1"
_VM113_SHORT_CONTROL_EXCEPTION = "vm113-news-ru-short-control-window-v1"
_VM113_SHORT_CONTROL_WINDOW_PREFIX = "vm113-news-ru-control-"
_VM113_SHORT_CONTROL_MIN_SECONDS = 120
_VM113_SHORT_CONTROL_MAX_VALIDITY_SECONDS = 24 * 60 * 60
_VM113_SHORT_CONTROL_OPERATIONS = {"new_collection", "new_preparation", "new_send"}
_SNAPSHOT_FIELDS = {
    "schema", "snapshot_id", "instance_id", "profile", "policy_id", "policy_revision",
    "observed_at", "collector", "coverage", "metrics", "signature",
}
_SIGNATURE_FIELDS = {"algorithm", "key_id", "value"}
_COLLECTOR_FIELDS = {"observer_id", "observer_version", "image_digest", "config_sha256"}
_COVERAGE_FIELDS = {"complete", "expected_components", "missing_components", "unavailable_metrics"}


def _identity(value: Any, code: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError(code)
    return value


def _sha(value: Any, code: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ValueError(code)
    return value


def _time(value: Any, code: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError(code)
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        raise ValueError(code) from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(code)
    return parsed.astimezone(timezone.utc)


def validate_signature_envelope(value: Any) -> dict[str, str]:
    """Validate the shape of an Ed25519 detached-signature envelope."""
    import base64
    import binascii

    if not isinstance(value, dict) or set(value) != _SIGNATURE_FIELDS:
        raise ValueError("STORAGE_RUNTIME_SIGNATURE_INVALID")
    if value["algorithm"] != "Ed25519":
        raise ValueError("STORAGE_RUNTIME_SIGNATURE_INVALID")
    _identity(value["key_id"], "STORAGE_RUNTIME_SIGNATURE_INVALID")
    if not isinstance(value["value"], str):
        raise ValueError("STORAGE_RUNTIME_SIGNATURE_INVALID")
    try:
        raw = base64.b64decode(value["value"], validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("STORAGE_RUNTIME_SIGNATURE_INVALID") from None
    if len(raw) != 64:
        raise ValueError("STORAGE_RUNTIME_SIGNATURE_INVALID")
    return value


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


def valid_news_schedule(mandate, rules):
    """Preserve the legacy limit unless the owner signed an explicit lifetime."""
    interval = mandate.get("interval_seconds")
    ttl = mandate.get("delegation_ttl_seconds", interval)
    ages = [rules.get(k) for k in ("backup_max_age_seconds", "restore_max_age_seconds")]
    return (type(interval) is int and type(ttl) is int and 0 < interval <= ttl
            and all(type(age) is int and interval < age and ttl <= age for age in ages))


def _validate_news_mandate(policy):
    """The consumer must additionally verify the outer key and deployment pin."""
    from hashlib import sha256

    error = "STORAGE_RUNTIME_MANDATE_INVALID"
    if set(policy) != _POLICY_V3_BASE_FIELDS | {"mandate", "owner_public_key_hex"}:
        raise ValueError(error)
    try:
        owner = Ed25519PublicKey.from_public_bytes(bytes.fromhex(policy["owner_public_key_hex"]))
        _verify(policy, owner, "vm113-news-ru-storage-policy", error)
        mandate = policy["mandate"]
        _verify(mandate, owner, "news-storage-owner", error)
        rules = mandate["rules"]
        evidence = policy["measurement_evidence"]
        if (policy["continuity_mode"] != "verified_news_renewals"
                or mandate["schema"] != "news-storage-mandate-v1"
                or mandate["instance_id"] != "news-ru-production-vm113"
                or policy["instance_id"] != mandate["instance_id"] or policy["profile"] != "news"
                or policy["allowed_operations"] != ["new_collection", "new_preparation", "new_send"]
                or rules["publication_authority"] is not False
                or "bootstrap" in policy["approval"]
                or not _SHA256.fullmatch(rules["baseline_manifest_sha256"])
                or not isinstance(mandate["components"], list)
                or len(mandate["components"]) != len(set(mandate["components"])) or not mandate["components"]
                or not isinstance(rules["expected_writers"], list) or not rules["expected_writers"]
                or len(set(rules["expected_writers"])) != len(rules["expected_writers"])
                or policy["approval"]["approval_record_sha256"] != sha256(canonical_json(mandate)).hexdigest()
                or policy["approval"].get("window_exception") != _VM113_SHORT_CONTROL_EXCEPTION
                or not _SHA256.fullmatch(mandate["verifier_sha256"])
                or mandate["verifier_sha256"] == sha256(owner.public_bytes_raw()).hexdigest()
                or not valid_news_schedule(mandate, rules)
                or any(canonical_json(rules[k]) != canonical_json(policy[k]) for k in (
                    "instance_id", "profile", "allowed_operations", "volumes", "data_classes",
                    "metric_max_age_seconds", "backup_max_age_seconds", "restore_max_age_seconds"))
                or any(rules[k] != evidence[k] for k in ("observer_image_digest", "observer_config_sha256"))):
            raise ValueError(error)
    except (TypeError, KeyError, AttributeError, ValueError) as exc:
        raise ValueError(error) from exc


def validate_runtime_policy(policy: Any, *, now: datetime | None = None) -> dict[str, Any]:
    """Validate a production policy bound to complete, approved D12 evidence."""
    if not isinstance(policy, dict):
        raise ValueError("STORAGE_RUNTIME_POLICY_SHAPE_INVALID")

    schema = policy.get("schema")
    delegated = schema == "storage-policy-v4"
    continuous_collection = False
    if delegated:
        _validate_news_mandate(policy)
    elif schema == "storage-policy-v2":
        if set(policy) != _POLICY_FIELDS:
            raise ValueError("STORAGE_RUNTIME_POLICY_SHAPE_INVALID")
    elif schema == "storage-policy-v3":
        continuity_mode = policy.get("continuity_mode")
        if continuity_mode == _CONTINUITY_MODE:
            if set(policy) != _POLICY_V3_BASE_FIELDS:
                raise ValueError("STORAGE_RUNTIME_POLICY_SHAPE_INVALID")
            if (policy.get("instance_id") != "news-ru-production-vm113"
                    or policy.get("profile") != "news"
                    or policy.get("allowed_operations") != ["new_collection"]):
                raise ValueError("STORAGE_RUNTIME_POLICY_CONTINUITY_SCOPE_INVALID")
            continuous_collection = True
        elif continuity_mode == "bounded":
            if set(policy) != _POLICY_V3_BOUNDED_FIELDS:
                raise ValueError("STORAGE_RUNTIME_POLICY_SHAPE_INVALID")
        else:
            raise ValueError("STORAGE_RUNTIME_POLICY_CONTINUITY_INVALID")
        operations = policy.get("allowed_operations")
        if (not isinstance(operations, list) or not operations
                or any(not isinstance(item, str) or item not in _RUNTIME_OPERATIONS for item in operations)
                or len(set(operations)) != len(operations)):
            raise ValueError("STORAGE_RUNTIME_POLICY_OPERATIONS_INVALID")
    else:
        raise ValueError("STORAGE_RUNTIME_POLICY_IDENTITY_INVALID")

    if (policy["mode"] != "runtime"
            or policy["synthetic_only"] is not False or policy["profile"] not in _PROFILES):
        raise ValueError("STORAGE_RUNTIME_POLICY_IDENTITY_INVALID")
    validate_signature_envelope(policy["signature"])
    _identity(policy["policy_id"], "STORAGE_RUNTIME_POLICY_ID_INVALID")
    instance_id = _identity(policy["instance_id"], "STORAGE_RUNTIME_POLICY_INSTANCE_INVALID")
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise ValueError("STORAGE_RUNTIME_POLICY_INSTANCE_INVALID")
    if type(policy["revision"]) is not int or policy["revision"] < 1:
        raise ValueError("STORAGE_RUNTIME_POLICY_REVISION_INVALID")

    approval = policy["approval"]
    exception_fields = {"window_exception", "window_journal_sha256"}
    if not isinstance(approval, dict) or set(approval) - exception_fields - {"bootstrap"} != _APPROVAL_FIELDS:
        raise ValueError("STORAGE_RUNTIME_POLICY_APPROVAL_SHAPE_INVALID")
    bootstrap = "bootstrap" in approval
    short_control = approval.get("window_exception") == _VM113_SHORT_CONTROL_EXCEPTION
    evidence = policy["measurement_evidence"]
    if not isinstance(evidence, dict) or set(evidence) != _EVIDENCE_FIELDS:
        raise ValueError("STORAGE_RUNTIME_POLICY_EVIDENCE_SHAPE_INVALID")
    deferred_peaks = bootstrap and evidence["volume_peaks"] is None
    core = {key: policy[key] for key in (
        "policy_id", "revision", "profile", "metric_max_age_seconds", "backup_max_age_seconds",
        "restore_max_age_seconds", "volumes", "data_classes",
    )}
    core.update({"schema": "storage-policy-v1", "mode": "dry_run", "synthetic_only": True})
    validate_storage_policy(core)
    if not policy["data_classes"]:
        raise ValueError("STORAGE_RUNTIME_POLICY_CLASSES_INCOMPLETE")
    for volume in policy["volumes"]:
        for field in ("hard_free_bytes", "soft_free_bytes", "hard_free_inodes", "soft_free_inodes",
                      "wal_peak_bytes", "temporary_peak_bytes", "restore_reserve_bytes",
                      "log_reserve_bytes", "backup_build_reserve_bytes",
                      "temporary_peak_inodes", "restore_reserve_inodes", "log_reserve_inodes",
                      "backup_build_reserve_inodes"):
            if type(volume[field]) is not int or volume[field] <= 0:
                raise ValueError("STORAGE_RUNTIME_POLICY_RESERVE_UNMEASURED")
        for floor, reserve in (("hard_free_bytes", _RESERVE_FIELDS), ("hard_free_inodes", _INODE_RESERVE_FIELDS)):
            measured_peak = volume[reserve[-1]]
            if deferred_peaks or (short_control and measured_peak == 0):
                critical = sum(volume[field] for field in reserve[:-1])
                if measured_peak != 0 or volume[floor] < critical + (critical + 3) // 4:
                    raise ValueError("STORAGE_RUNTIME_POLICY_SHORT_CONTROL_RESERVE_INVALID" if short_control
                                     else "STORAGE_RUNTIME_POLICY_BOOTSTRAP_RESERVE_INVALID")
            elif measured_peak <= 0:
                raise ValueError("STORAGE_RUNTIME_POLICY_RESERVE_UNMEASURED")
    for data_class in policy["data_classes"]:
        if data_class["max_hot_bytes"] <= 0:
            raise ValueError("STORAGE_RUNTIME_POLICY_CLASS_BUDGET_UNMEASURED")

    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("STORAGE_RUNTIME_POLICY_TIME_INVALID")
    now = now.astimezone(timezone.utc)
    if not continuous_collection and not delegated:
        valid_from = _time(policy["valid_from"], "STORAGE_RUNTIME_POLICY_VALIDITY_INVALID")
        valid_until = _time(policy["valid_until"], "STORAGE_RUNTIME_POLICY_VALIDITY_INVALID")
        if not valid_from < valid_until or not valid_from <= now < valid_until:
            raise ValueError("STORAGE_RUNTIME_POLICY_EXPIRED")
        if ((valid_until - valid_from).total_seconds() > _MAX_POLICY_VALIDITY_SECONDS
                or (valid_until - now).total_seconds() > _MAX_POLICY_VALIDITY_SECONDS):
            raise ValueError("STORAGE_RUNTIME_POLICY_VALIDITY_TOO_LONG")

    _identity(evidence["window_id"], "STORAGE_RUNTIME_POLICY_EVIDENCE_ID_INVALID")
    for field in ("report_sha256", "report_schema_sha256", "observer_config_sha256", "registry_sha256",
                  "backup_receipt_sha256", "restore_receipt_sha256"):
        _sha(evidence[field], "STORAGE_RUNTIME_POLICY_EVIDENCE_DIGEST_INVALID")
    _identity(evidence["observer_id"], "STORAGE_RUNTIME_POLICY_OBSERVER_INVALID")
    if (not isinstance(evidence["observer_version"], str) or not evidence["observer_version"]
            or len(evidence["observer_version"]) > 64
            or not isinstance(evidence["observer_image_digest"], str)
            or not _IMAGE_DIGEST.fullmatch(evidence["observer_image_digest"])):
        raise ValueError("STORAGE_RUNTIME_POLICY_OBSERVER_INVALID")
    started = _time(evidence["window_started_at"], "STORAGE_RUNTIME_POLICY_WINDOW_INVALID")
    ended = _time(evidence["window_ended_at"], "STORAGE_RUNTIME_POLICY_WINDOW_INVALID")
    window_seconds = (ended - started).total_seconds()
    evidence_age = (now - ended).total_seconds()
    if evidence_age < 0:
        raise ValueError("STORAGE_RUNTIME_POLICY_WINDOW_INVALID")
    if evidence_age > _MAX_D12_EVIDENCE_AGE_SECONDS and not continuous_collection and not delegated:
        raise ValueError("STORAGE_RUNTIME_POLICY_EVIDENCE_STALE")
    if bootstrap and (approval["bootstrap"] != _VM113_COLLECTION_BOOTSTRAP
                      or instance_id != "news-ru-production-vm113" or policy["profile"] != "news"
                      or (not continuous_collection
                          and (valid_until - valid_from).total_seconds() > 86400)
                      or evidence["throughput_per_hour"] is not None):
        raise ValueError("STORAGE_RUNTIME_POLICY_BOOTSTRAP_INVALID")
    startup_baseline = bootstrap and deferred_peaks and not (approval.keys() & exception_fields)
    minimum_window = _MIN_BOOTSTRAP_BASELINE_SECONDS if startup_baseline else _MIN_D12_WINDOW_SECONDS
    minimum_samples = 2
    if short_control:
        journal_sha = _sha(approval.get("window_journal_sha256"), "STORAGE_RUNTIME_POLICY_WINDOW_EXCEPTION_INVALID")
        if ((not delegated and (schema != "storage-policy-v3" or policy.get("continuity_mode") != "bounded"))
                or bootstrap
                or instance_id != "news-ru-production-vm113" or policy["profile"] != "news"
                or set(policy["allowed_operations"]) != _VM113_SHORT_CONTROL_OPERATIONS
                or evidence["window_id"] != _VM113_SHORT_CONTROL_WINDOW_PREFIX + journal_sha
                or (not delegated and (valid_until - valid_from).total_seconds() > _VM113_SHORT_CONTROL_MAX_VALIDITY_SECONDS)):
            raise ValueError("STORAGE_RUNTIME_POLICY_WINDOW_EXCEPTION_INVALID")
        minimum_window = _VM113_SHORT_CONTROL_MIN_SECONDS
        minimum_samples = 3
    elif approval.keys() & exception_fields:
        if (approval.get("window_exception") != _VM113_WINDOW_EXCEPTION
                or approval.get("window_journal_sha256") != _VM113_APPROVED_JOURNAL_SHA256
                or instance_id != "news-ru-production-vm113" or policy["profile"] != "news"
                or evidence["window_id"] != _VM113_APPROVED_WINDOW_ID
                or window_seconds != _VM113_APPROVED_WINDOW_SECONDS):
            raise ValueError("STORAGE_RUNTIME_POLICY_WINDOW_EXCEPTION_INVALID")
        minimum_window -= 1
    if (window_seconds < minimum_window or ended > now
            or type(evidence["sample_count"]) is not int or evidence["sample_count"] < minimum_samples
            or type(evidence["sample_interval_seconds"]) is not int
            or evidence["sample_interval_seconds"] < 1
            or (evidence["sample_count"] - 1) * evidence["sample_interval_seconds"] < window_seconds
            or (not bootstrap and not continuous_collection
                and (type(evidence["throughput_per_hour"]) is not int
                     or evidence["throughput_per_hour"] < 1))):
        raise ValueError("STORAGE_RUNTIME_POLICY_WINDOW_INVALID")
    guest_fraction = evidence["minimum_guest_elapsed_fraction"]
    if (type(guest_fraction) not in (int, float) or not math.isfinite(guest_fraction)
            or not 0 < guest_fraction <= 1):
        raise ValueError("STORAGE_RUNTIME_POLICY_EVIDENCE_GUEST_RATIO_INVALID")
    volume_ids = [volume["volume_id"] for volume in policy["volumes"]]
    evidence_volume_ids = evidence["volume_ids"]
    if (not isinstance(evidence_volume_ids, list)
            or any(not isinstance(item, str) for item in evidence_volume_ids)
            or set(evidence_volume_ids) != set(volume_ids)
            or len(evidence["volume_ids"]) != len(volume_ids)
            or evidence["registry_coverage"] != "complete"):
        raise ValueError("STORAGE_RUNTIME_POLICY_COVERAGE_INCOMPLETE")
    peaks = evidence["volume_peaks"]
    if not deferred_peaks and (not isinstance(peaks, list) or len(peaks) != len(policy["volumes"])):
        raise ValueError("STORAGE_RUNTIME_POLICY_PEAK_EVIDENCE_INVALID")
    minimum_peak = 0 if short_control else 1
    peak_index = {}
    for peak in peaks or ():
        if (not isinstance(peak, dict) or set(peak) != {"volume_id", "measured_peak_bytes", "measured_peak_inodes"}
                or not isinstance(peak["volume_id"], str)
                or type(peak["measured_peak_bytes"]) is not int or peak["measured_peak_bytes"] < minimum_peak
                or type(peak["measured_peak_inodes"]) is not int or peak["measured_peak_inodes"] < minimum_peak
                or peak["volume_id"] in peak_index):
            raise ValueError("STORAGE_RUNTIME_POLICY_PEAK_EVIDENCE_INVALID")
        peak_index[peak["volume_id"]] = peak
    for volume in () if deferred_peaks else policy["volumes"]:
        peak = peak_index.get(volume["volume_id"])
        if (peak is None or peak["measured_peak_bytes"] != volume["measured_peak_bytes"]
                or peak["measured_peak_inodes"] != volume["measured_peak_inodes"]):
            raise ValueError("STORAGE_RUNTIME_POLICY_PEAK_EVIDENCE_MISMATCH")

    for field in ("decision_id", "approval_ref", "approved_by"):
        _identity(approval[field], "STORAGE_RUNTIME_POLICY_APPROVAL_INVALID")
    _sha(approval["approval_record_sha256"], "STORAGE_RUNTIME_POLICY_APPROVAL_INVALID")
    approved_at = _time(approval["approved_at"], "STORAGE_RUNTIME_POLICY_APPROVAL_INVALID")
    if not ended <= approved_at <= now:
        raise ValueError("STORAGE_RUNTIME_POLICY_APPROVAL_INVALID")
    if startup_baseline and (approved_at - ended).total_seconds() > _MAX_BOOTSTRAP_BASELINE_APPROVAL_DELAY_SECONDS:
        raise ValueError("STORAGE_RUNTIME_POLICY_BOOTSTRAP_BASELINE_STALE")
    return policy


def evaluate_runtime_storage(snapshot: Any, policy: Any, *, now: datetime | None = None) -> dict[str, Any]:
    """Evaluate v2 metrics after the adapter has verified both Ed25519 signatures.

    This pure evaluator does not load trust keys; production callers must use the
    admission adapter, which verifies policy and snapshot signatures first.
    It never applies retention.
    """
    policy = validate_runtime_policy(policy, now=now)
    if not isinstance(snapshot, dict) or set(snapshot) != _SNAPSHOT_FIELDS:
        raise ValueError("STORAGE_RUNTIME_SNAPSHOT_SHAPE_INVALID")
    if (snapshot["schema"] != "storage-snapshot-v2"
            or snapshot["instance_id"] != policy["instance_id"]
            or snapshot["profile"] != policy["profile"]
            or snapshot["policy_id"] != policy["policy_id"]
            or type(snapshot["policy_revision"]) is not int
            or snapshot["policy_revision"] != policy["revision"]):
        raise ValueError("STORAGE_RUNTIME_SNAPSHOT_SCOPE_MISMATCH")
    validate_signature_envelope(snapshot["signature"])
    _identity(snapshot["snapshot_id"], "STORAGE_RUNTIME_SNAPSHOT_ID_INVALID")
    observed = _time(snapshot["observed_at"], "STORAGE_RUNTIME_SNAPSHOT_TIME_INVALID")
    if observed > (now or datetime.now(timezone.utc)).astimezone(timezone.utc):
        raise ValueError("STORAGE_RUNTIME_SNAPSHOT_TIME_INVALID")

    evidence = policy["measurement_evidence"]
    collector = snapshot["collector"]
    if not isinstance(collector, dict) or set(collector) != _COLLECTOR_FIELDS:
        raise ValueError("STORAGE_RUNTIME_COLLECTOR_INVALID")
    if (collector["observer_id"] != evidence["observer_id"]
            or collector["observer_version"] != evidence["observer_version"]
            or collector["image_digest"] != evidence["observer_image_digest"]
            or collector["config_sha256"] != evidence["observer_config_sha256"]):
        raise ValueError("STORAGE_RUNTIME_COLLECTOR_MISMATCH")

    coverage = snapshot["coverage"]
    expected_components = sorted(_REQUIRED_COMPONENTS)
    if (not isinstance(coverage, dict) or set(coverage) != _COVERAGE_FIELDS
            or coverage["complete"] is not True
            or coverage["expected_components"] != expected_components
            or coverage["missing_components"] != []
            or coverage["unavailable_metrics"] != []):
        raise ValueError("STORAGE_RUNTIME_SNAPSHOT_COVERAGE_INCOMPLETE")
    metrics = snapshot["metrics"]
    if (not isinstance(metrics, dict) or metrics.get("schema") != "storage-snapshot-v1"
            or metrics.get("instance_id") != policy["instance_id"]
            or metrics.get("profile") != policy["profile"]
            or metrics.get("observed_at") != snapshot["observed_at"]):
        raise ValueError("STORAGE_RUNTIME_METRICS_SCOPE_MISMATCH")
    core = {key: policy[key] for key in (
        "policy_id", "revision", "profile", "metric_max_age_seconds", "backup_max_age_seconds",
        "restore_max_age_seconds", "volumes", "data_classes",
    )}
    core.update({"schema": "storage-policy-v1", "mode": "dry_run", "synthetic_only": True})
    report = evaluate_storage(metrics, core, now=now)
    if any(row["component_id"] in _REQUIRED_COMPONENTS and row["state"] == "not_applicable"
           for row in report["components"]):
        raise ValueError("STORAGE_RUNTIME_SNAPSHOT_COVERAGE_INCOMPLETE")
    if "bootstrap" in policy["approval"]:
        for operation in ("new_preparation", "new_generation", "new_send"):
            report["gates"][operation] = "blocked"
    if policy["schema"] in {"storage-policy-v3", "storage-policy-v4"}:
        for operation in _RUNTIME_OPERATIONS - set(policy["allowed_operations"]):
            report["gates"][operation] = "blocked"
    report["policy_schema"] = policy["schema"]
    report["policy_id"] = policy["policy_id"]
    report["policy_revision"] = policy["revision"]
    report["snapshot_id"] = snapshot["snapshot_id"]
    return report
