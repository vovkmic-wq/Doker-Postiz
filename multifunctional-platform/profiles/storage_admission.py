"""Fail-closed runtime admission from a read-only D11 storage snapshot.

The adapter does not collect metrics or mutate storage. Production admission is
deliberately unavailable until a non-synthetic runtime policy is supported by
the governance evaluator. A narrowly marked E8 synthetic mode exercises the
same existing gate calculation without making its fixtures production policy.
"""

from __future__ import annotations

from datetime import datetime
import json
import hashlib
import os
from pathlib import Path
import re
import stat
from typing import Any, Mapping

from storage_governance import evaluate_storage


_PROFILES = {"science_legacy", "news", "recipes", "finance", "trend_media"}
_OPERATIONS = {"new_collection", "new_preparation", "new_generation"}
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_MAX_INPUT_BYTES = 2 * 1024 * 1024
_ISSUE_REASONS = {
    "CAPACITY_SAMPLE_STALE": "STORAGE_ADMISSION_SAMPLE_STALE",
    "VOLUME_SAMPLE_MISSING": "STORAGE_ADMISSION_VOLUME_UNAVAILABLE",
    "REQUIRED_MOUNT_MISSING": "STORAGE_ADMISSION_VOLUME_UNAVAILABLE",
    "VOLUME_CONSUMERS_MISMATCH": "STORAGE_ADMISSION_VOLUME_SCOPE_MISMATCH",
    "HARD_CAPACITY_FLOOR": "STORAGE_ADMISSION_HARD_FLOOR",
    "DATA_CLASS_WITHOUT_POLICY": "STORAGE_ADMISSION_CLASS_UNBUDGETED",
    "DATA_CLASS_METRIC_MISSING": "STORAGE_ADMISSION_METRIC_UNAVAILABLE",
    "HOT_DATA_CLASS_BUDGET_EXCEEDED": "STORAGE_ADMISSION_CLASS_BUDGET_EXCEEDED",
    "POSTGRES_RELATION_ACCOUNTING_UNSAFE": "STORAGE_ADMISSION_METRIC_UNSAFE",
    "STORAGE_COMPONENT_SAMPLE_INVALID": "STORAGE_ADMISSION_METRIC_INVALID",
    "COMPONENT_METRIC_UNAVAILABLE": "STORAGE_ADMISSION_METRIC_UNAVAILABLE",
    "COMPONENT_METRIC_MISSING": "STORAGE_ADMISSION_METRIC_UNAVAILABLE",
    "CRITICAL_SERVICE_NOT_READY": "STORAGE_ADMISSION_SERVICE_UNAVAILABLE",
}


def _blocked(code: str) -> dict[str, Any]:
    return {"allowed": False, "state": "blocked", "reason_code": code,
            "policy_id": None, "policy_revision": None}


def _read_only_json(directory: Path, filename: str) -> tuple[Any, str]:
    """Read one bounded regular JSON file without following file symlinks."""
    path = directory / filename
    try:
        before = path.lstat()
    except OSError:
        raise ValueError("STORAGE_ADMISSION_INPUT_INVALID") from None
    if not stat.S_ISREG(before.st_mode):
        raise ValueError("STORAGE_ADMISSION_INPUT_INVALID")
    flags = (os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
             | getattr(os, "O_NONBLOCK", 0))
    descriptor = os.open(path, flags)
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > _MAX_INPUT_BYTES:
            raise ValueError("STORAGE_ADMISSION_INPUT_INVALID")
        chunks = bytearray()
        while len(chunks) <= _MAX_INPUT_BYTES:
            part = os.read(descriptor, min(65536, _MAX_INPUT_BYTES + 1 - len(chunks)))
            if not part:
                break
            chunks.extend(part)
        if len(chunks) > _MAX_INPUT_BYTES:
            raise ValueError("STORAGE_ADMISSION_INPUT_INVALID")
    finally:
        os.close(descriptor)

    def reject_duplicates(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("STORAGE_ADMISSION_INPUT_INVALID")
            result[key] = value
        return result

    def reject_constant(_value):
        raise ValueError("STORAGE_ADMISSION_INPUT_INVALID")

    try:
        raw = bytes(chunks)
        return (json.loads(raw, object_pairs_hook=reject_duplicates,
                           parse_constant=reject_constant), hashlib.sha256(raw).hexdigest())
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("STORAGE_ADMISSION_INPUT_INVALID") from None


def valid_durable_admission_receipt(value: Any, *, operation: str,
                                    instance_id: str | None = None,
                                    profile: str | None = None) -> bool:
    """Validate the compact immutable evidence attached to a durable attempt."""
    fields = {"allowed", "state", "reason_code", "policy_id", "policy_revision",
              "policy_sha256", "snapshot_sha256", "operation", "profile", "instance_id"}
    state = value.get("state") if isinstance(value, dict) else None
    reason = value.get("reason_code") if isinstance(value, dict) else None
    return (isinstance(value, dict) and set(value) == fields and value.get("allowed") is True
            and (state, reason) in {("allowed", "STORAGE_ADMISSION_ALLOWED"),
                                   ("warning", "STORAGE_ADMISSION_WARNING")}
            and isinstance(value.get("policy_id"), str) and bool(value["policy_id"])
            and type(value.get("policy_revision")) is int and value["policy_revision"] >= 1
            and all(isinstance(value.get(key), str) and _SHA256.fullmatch(value[key])
                    for key in ("policy_sha256", "snapshot_sha256"))
            and value.get("operation") == operation and value.get("profile") in _PROFILES
            and isinstance(value.get("instance_id"), str)
            and re.fullmatch(r"[a-z][a-z0-9-]{2,47}", value["instance_id"])
            and (instance_id is None or value["instance_id"] == instance_id)
            and (profile is None or value["profile"] == profile))


def _input_directory(env: Mapping[str, str]) -> Path:
    value = env.get("EDITORIAL_STORAGE_ADMISSION_INPUT_DIR")
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ValueError("STORAGE_ADMISSION_INPUT_DIR_REQUIRED")
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("STORAGE_ADMISSION_INPUT_DIR_INVALID")
    resolved = path.resolve(strict=True)
    if resolved != path.absolute() or not stat.S_ISDIR(resolved.stat().st_mode):
        raise ValueError("STORAGE_ADMISSION_INPUT_DIR_INVALID")
    return resolved


def check_storage_admission(
    operation: str,
    *,
    instance_id: str,
    profile: str,
    env: Mapping[str, str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Check one *new* operation, returning only a bounded decision receipt.

    Unset mode preserves old non-Compose unit harnesses. Compose workers set
    `required` explicitly. Existing reads and durable-attempt recovery must not
    call this function; their paths remain available during capacity faults.
    """
    env = os.environ if env is None else env
    if operation not in _OPERATIONS:
        return _blocked("STORAGE_ADMISSION_OPERATION_INVALID")
    mode = env.get("EDITORIAL_STORAGE_ADMISSION_MODE")
    if mode is None:
        if "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR" in env:
            return _blocked("STORAGE_ADMISSION_MODE_REQUIRED")
        return {"allowed": True, "state": "disabled", "reason_code": "STORAGE_ADMISSION_MODE_UNSET",
                "policy_id": None, "policy_revision": None}
    if mode not in {"required", "synthetic_test"}:
        return _blocked("STORAGE_ADMISSION_MODE_INVALID")
    if profile not in _PROFILES or not isinstance(instance_id, str) or not re.fullmatch(
            r"[a-z][a-z0-9-]{2,47}", instance_id):
        return _blocked("STORAGE_ADMISSION_IDENTITY_INVALID")

    try:
        directory = _input_directory(env)
        policy, policy_sha256 = _read_only_json(directory, "policy.json")
        snapshot, snapshot_sha256 = _read_only_json(directory, "snapshot.json")
    except (OSError, RuntimeError, TypeError, ValueError):
        return _blocked("STORAGE_ADMISSION_INPUT_UNAVAILABLE")
    if not isinstance(policy, dict) or not isinstance(snapshot, dict):
        return _blocked("STORAGE_ADMISSION_INPUT_INVALID")
    policy_id, revision = policy.get("policy_id"), policy.get("revision")
    if policy.get("profile") != profile:
        return _blocked("STORAGE_ADMISSION_PROFILE_MISMATCH")
    if snapshot.get("profile") != profile or snapshot.get("instance_id") != instance_id:
        return _blocked("STORAGE_ADMISSION_SNAPSHOT_SCOPE_MISMATCH")

    if mode == "synthetic_test":
        if env.get("E8_SYNTHETIC_TRANSPORT") != "1":
            return _blocked("STORAGE_ADMISSION_SYNTHETIC_MARKER_REQUIRED")
        if policy.get("mode") != "dry_run" or policy.get("synthetic_only") is not True:
            return _blocked("STORAGE_ADMISSION_SYNTHETIC_POLICY_REQUIRED")
    else:
        if policy.get("synthetic_only") is True or policy.get("mode") == "dry_run":
            return _blocked("STORAGE_ADMISSION_RUNTIME_POLICY_REQUIRED")
        # storage_governance currently validates synthetic dry-run policies only.
        # Never reinterpret such a policy as a runtime budget or weaken that gate.
        return _blocked("STORAGE_ADMISSION_RUNTIME_POLICY_UNSUPPORTED")

    try:
        report = evaluate_storage(snapshot, policy, now=now)
    except (TypeError, ValueError, OverflowError):
        return _blocked("STORAGE_ADMISSION_EVALUATION_INVALID")
    if not isinstance(report, dict):
        return _blocked("STORAGE_ADMISSION_REPORT_INVALID")
    gates = report.get("gates")
    result = gates.get(operation) if isinstance(gates, dict) else None
    if report.get("instance_id") != instance_id or report.get("profile") != profile:
        return _blocked("STORAGE_ADMISSION_REPORT_SCOPE_MISMATCH")
    if result not in {"allowed", "allowed_with_warning", "blocked"}:
        return _blocked("STORAGE_ADMISSION_GATE_INVALID")
    reason = "STORAGE_ADMISSION_GOVERNANCE_BLOCKED"
    if result == "blocked":
        issue_codes = {row.get("code") for row in report.get("issues", []) if isinstance(row, dict)}
        reason = next((_ISSUE_REASONS[code] for code in sorted(issue_codes) if code in _ISSUE_REASONS), reason)
    receipt = {"allowed": result != "blocked",
               "state": "allowed" if result == "allowed" else
                        "warning" if result == "allowed_with_warning" else "blocked",
               "reason_code": "STORAGE_ADMISSION_ALLOWED" if result == "allowed" else
                              "STORAGE_ADMISSION_WARNING" if result == "allowed_with_warning" else
                              reason,
               "policy_id": policy_id if isinstance(policy_id, str) else None,
               "policy_revision": revision if type(revision) is int else None,
               "policy_sha256": policy_sha256, "snapshot_sha256": snapshot_sha256,
               "operation": operation, "profile": profile, "instance_id": instance_id}
    return receipt
