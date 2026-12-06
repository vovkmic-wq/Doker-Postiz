"""Fail-closed admission from a read-only, pinned D11 storage snapshot.

The adapter does not collect metrics or mutate storage. Runtime policy v2 must
be pinned by deployment configuration. The explicitly marked E8 synthetic mode
continues to exercise the v1 calculation without making fixtures runtime policy.
"""

from __future__ import annotations

from datetime import datetime
from contextlib import contextmanager
import errno
import json
import hashlib
import os
from pathlib import Path
import re
import stat
import base64
import sys
from typing import Any, Mapping

from storage_governance import evaluate_storage


_PROFILES = {"science_legacy", "news", "recipes", "finance", "trend_media"}
_OPERATIONS = {"new_collection", "new_preparation", "new_generation", "new_send"}
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_MAX_INPUT_BYTES = 2 * 1024 * 1024
SNAPSHOT_READY_FILE = "snapshot.ready.json"
SNAPSHOT_READY_SCHEMA = "storage-snapshot-ready-v1"
SNAPSHOT_LOCK_FILE = ".snapshot.lock"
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
    "POSTGRES_WAL_ACCOUNTING_UNSAFE": "STORAGE_ADMISSION_METRIC_UNSAFE",
    "STORAGE_COMPONENT_SAMPLE_INVALID": "STORAGE_ADMISSION_METRIC_INVALID",
    "COMPONENT_METRIC_UNAVAILABLE": "STORAGE_ADMISSION_METRIC_UNAVAILABLE",
    "COMPONENT_METRIC_MISSING": "STORAGE_ADMISSION_METRIC_UNAVAILABLE",
    "CRITICAL_SERVICE_NOT_READY": "STORAGE_ADMISSION_SERVICE_UNAVAILABLE",
}
_WAIT_REASONS = frozenset({
    "STORAGE_ADMISSION_PUBLICATION_UNAVAILABLE",
    "STORAGE_ADMISSION_SAMPLE_STALE",
    "STORAGE_ADMISSION_HARD_FLOOR",
    "STORAGE_ADMISSION_CLASS_BUDGET_EXCEEDED",
    "STORAGE_ADMISSION_SERVICE_UNAVAILABLE",
})


class SnapshotAdmissionLockError(RuntimeError):
    """Stable refusal to coordinate an admission claim with the snapshot publisher."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@contextmanager
def snapshot_admission_lock(env: Mapping[str, str] | None = None):
    """Hold the publisher's lock shared while final admission and claim commit run.

    This is Linux-only and never creates the lock file. The publisher owns the
    matching exclusive-flock protocol; consumers must see the same local inode.
    """
    if not sys.platform.startswith("linux"):
        raise SnapshotAdmissionLockError("STORAGE_ADMISSION_LOCK_UNSUPPORTED")
    try:
        import fcntl
    except ImportError:
        raise SnapshotAdmissionLockError("STORAGE_ADMISSION_LOCK_UNSUPPORTED") from None

    try:
        directory = _input_directory(os.environ if env is None else env)
        path = directory / SNAPSHOT_LOCK_FILE
        before = path.lstat()
    except FileNotFoundError:
        raise SnapshotAdmissionLockError("STORAGE_ADMISSION_LOCK_MISSING") from None
    except (OSError, RuntimeError, TypeError, ValueError):
        raise SnapshotAdmissionLockError("STORAGE_ADMISSION_LOCK_UNSAFE") from None

    expected_mode = stat.S_IRUSR | stat.S_IWUSR
    if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.geteuid()
            or stat.S_IMODE(before.st_mode) != expected_mode):
        raise SnapshotAdmissionLockError("STORAGE_ADMISSION_LOCK_UNSAFE")

    flags = (os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
             | getattr(os, "O_NONBLOCK", 0))
    try:
        descriptor = os.open(path, flags)
    except FileNotFoundError:
        raise SnapshotAdmissionLockError("STORAGE_ADMISSION_LOCK_MISSING") from None
    except OSError:
        raise SnapshotAdmissionLockError("STORAGE_ADMISSION_LOCK_UNSAFE") from None

    locked = False
    try:
        opened = os.fstat(descriptor)
        if (not stat.S_ISREG(opened.st_mode) or opened.st_uid != os.geteuid()
                or stat.S_IMODE(opened.st_mode) != expected_mode
                or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino)):
            raise SnapshotAdmissionLockError("STORAGE_ADMISSION_LOCK_UNSAFE")
        try:
            fcntl.flock(descriptor, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError as exc:
            if isinstance(exc, BlockingIOError) or exc.errno in {errno.EACCES, errno.EAGAIN}:
                raise SnapshotAdmissionLockError("STORAGE_ADMISSION_PUBLICATION_BUSY") from None
            raise SnapshotAdmissionLockError("STORAGE_ADMISSION_LOCK_UNSAFE") from None
        locked = True
        try:
            current = path.lstat()
        except OSError:
            raise SnapshotAdmissionLockError("STORAGE_ADMISSION_LOCK_UNSAFE") from None
        if ((current.st_dev, current.st_ino, current.st_uid, stat.S_IMODE(current.st_mode))
                != (opened.st_dev, opened.st_ino, opened.st_uid, expected_mode)
                or not stat.S_ISREG(current.st_mode)):
            raise SnapshotAdmissionLockError("STORAGE_ADMISSION_LOCK_UNSAFE")
        yield
    finally:
        try:
            if locked:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)


def storage_admission_recovery(reason_code: str) -> str:
    """Classify a known admission denial without hiding its underlying reason."""
    return "wait" if reason_code in _WAIT_REASONS else "operator"


def _blocked(code: str) -> dict[str, Any]:
    return {"allowed": False, "state": "blocked", "reason_code": code,
            "policy_id": None, "policy_revision": None}


def _published_snapshot_ready(directory: Path, snapshot_sha256: str) -> bool:
    return _published_snapshot_ready_sha256(directory, snapshot_sha256) is not None


def _published_snapshot_ready_sha256(directory: Path, snapshot_sha256: str) -> str | None:
    try:
        ready, ready_sha256 = _read_only_json(directory, SNAPSHOT_READY_FILE)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    if ready != {"schema": SNAPSHOT_READY_SCHEMA, "snapshot_sha256": snapshot_sha256}:
        return None
    return ready_sha256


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
    base_fields = {"allowed", "state", "reason_code", "policy_id", "policy_revision",
                   "policy_sha256", "snapshot_sha256", "operation", "profile", "instance_id"}
    fields = (base_fields, base_fields | {"ready_sha256"})
    state = value.get("state") if isinstance(value, dict) else None
    reason = value.get("reason_code") if isinstance(value, dict) else None
    return (isinstance(value, dict) and set(value) in fields and value.get("allowed") is True
            and (state, reason) in {("allowed", "STORAGE_ADMISSION_ALLOWED"),
                                   ("warning", "STORAGE_ADMISSION_WARNING")}
            and isinstance(value.get("policy_id"), str) and bool(value["policy_id"])
            and type(value.get("policy_revision")) is int and value["policy_revision"] >= 1
            and all(isinstance(value.get(key), str) and _SHA256.fullmatch(value[key])
                    for key in ("policy_sha256", "snapshot_sha256"))
            and ("ready_sha256" not in value
                 or (isinstance(value["ready_sha256"], str)
                     and _SHA256.fullmatch(value["ready_sha256"])))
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


def _verify_runtime_signature(document: dict[str, Any], *, env: Mapping[str, str],
                              input_directory: Path,
                              key_id_env: str, key_file_env: str,
                              failure_code: str) -> None:
    """Verify canonical JSON with a deployment-provisioned Ed25519 public key."""
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        signature = document.get("signature")
        if (not isinstance(signature, dict) or set(signature) != {"algorithm", "key_id", "value"}
                or signature["algorithm"] != "Ed25519"
                or not isinstance(signature["key_id"], str)
                or signature["key_id"] != env.get(key_id_env)
                or not isinstance(signature["value"], str)):
            raise ValueError(failure_code)
        key_path_text = env.get(key_file_env)
        if not isinstance(key_path_text, str) or not key_path_text:
            raise ValueError(failure_code)
        key_path = Path(key_path_text)
        if not key_path.is_absolute() or ".." in key_path.parts:
            raise ValueError(failure_code)
        resolved_key_path = key_path.resolve(strict=True)
        if (resolved_key_path != key_path.absolute()
                or resolved_key_path.is_relative_to(input_directory.resolve(strict=True))):
            raise ValueError(failure_code)
        metadata = key_path.lstat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > 4096:
            raise ValueError(failure_code)
        flags = (os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
                 | getattr(os, "O_NONBLOCK", 0))
        descriptor = os.open(key_path, flags)
        try:
            opened = os.fstat(descriptor)
            if not stat.S_ISREG(opened.st_mode) or opened.st_size > 4096:
                raise ValueError(failure_code)
            key_bytes = bytearray()
            while len(key_bytes) <= 4096:
                chunk = os.read(descriptor, 4097 - len(key_bytes))
                if not chunk:
                    break
                key_bytes.extend(chunk)
        finally:
            os.close(descriptor)
        if len(key_bytes) > 4096:
            raise ValueError(failure_code)
        if len(key_bytes) > 4096:
            raise ValueError(failure_code)
        public_key = serialization.load_pem_public_key(bytes(key_bytes))
        if not isinstance(public_key, Ed25519PublicKey):
            raise ValueError(failure_code)
        signature_bytes = base64.b64decode(signature["value"], validate=True)
        payload = dict(document)
        payload.pop("signature")
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":"), allow_nan=False).encode("utf-8")
        public_key.verify(signature_bytes, canonical)
    except Exception as exc:
        if isinstance(exc, ValueError) and str(exc) == failure_code:
            raise
        raise ValueError(failure_code) from None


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
        if (policy.get("schema") != "storage-policy-v2" or policy.get("mode") != "runtime"
                or policy.get("synthetic_only") is not False):
            return _blocked("STORAGE_ADMISSION_RUNTIME_POLICY_REQUIRED")
        policy_pin = env.get("EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256")
        if not isinstance(policy_pin, str) or not _SHA256.fullmatch(policy_pin):
            return _blocked("STORAGE_ADMISSION_POLICY_PIN_REQUIRED")
        if policy_pin != policy_sha256:
            return _blocked("STORAGE_ADMISSION_POLICY_PIN_MISMATCH")
        try:
            _verify_runtime_signature(
                policy, env=env, input_directory=directory,
                key_id_env="EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID",
                key_file_env="EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE",
                failure_code="STORAGE_ADMISSION_POLICY_SIGNATURE_INVALID",
            )
            _verify_runtime_signature(
                snapshot, env=env, input_directory=directory,
                key_id_env="EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID",
                key_file_env="EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE",
                failure_code="STORAGE_ADMISSION_SNAPSHOT_SIGNATURE_INVALID",
            )
        except ValueError as exc:
            return _blocked(str(exc))
        from storage_governance_runtime import evaluate_runtime_storage

        try:
            report = evaluate_runtime_storage(snapshot, policy, now=now)
        except (TypeError, ValueError, OverflowError):
            return _blocked("STORAGE_ADMISSION_EVALUATION_INVALID")
        if not isinstance(report, dict):
            return _blocked("STORAGE_ADMISSION_REPORT_INVALID")
        gates = report.get("gates")
        result = gates.get(operation) if isinstance(gates, dict) else None
        if (report.get("instance_id") != instance_id or report.get("profile") != profile
                or report.get("policy_schema") != "storage-policy-v2"
                or report.get("policy_id") != policy_id or report.get("policy_revision") != revision):
            return _blocked("STORAGE_ADMISSION_REPORT_SCOPE_MISMATCH")
        if result not in {"allowed", "allowed_with_warning", "blocked"}:
            return _blocked("STORAGE_ADMISSION_GATE_INVALID")
        reason = "STORAGE_ADMISSION_GOVERNANCE_BLOCKED"
        if result == "blocked":
            issue_codes = {row.get("code") for row in report.get("issues", []) if isinstance(row, dict)}
            reason = next((_ISSUE_REASONS[code] for code in sorted(issue_codes)
                           if code in _ISSUE_REASONS), reason)
        else:
            ready_sha256 = _published_snapshot_ready_sha256(directory, snapshot_sha256)
            if ready_sha256 is None:
                return _blocked("STORAGE_ADMISSION_PUBLICATION_UNAVAILABLE")
        if result != "blocked":
            ready_receipt = {"ready_sha256": ready_sha256}
        else:
            ready_receipt = {}
        return {"allowed": result != "blocked",
                "state": "allowed" if result == "allowed" else
                         "warning" if result == "allowed_with_warning" else "blocked",
                "reason_code": "STORAGE_ADMISSION_ALLOWED" if result == "allowed" else
                               "STORAGE_ADMISSION_WARNING" if result == "allowed_with_warning" else reason,
                "policy_id": policy_id, "policy_revision": revision,
                "policy_sha256": policy_sha256, "snapshot_sha256": snapshot_sha256,
                "operation": operation, "profile": profile, "instance_id": instance_id,
                **ready_receipt}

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
