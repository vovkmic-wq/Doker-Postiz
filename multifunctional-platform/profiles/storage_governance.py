"""Read-only storage budget evaluation and retention planning for D10-D12.

All observations are caller supplied. This module never queries services,
archives data, deletes files, runs SQL, or invokes the C05 purge authorizer.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
import re
from typing import Any


_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_PROFILES = {"science_legacy", "news", "recipes", "finance", "trend_media"}
_RESERVE_FIELDS = ("wal_peak_bytes", "temporary_peak_bytes", "restore_reserve_bytes",
                   "log_reserve_bytes", "backup_build_reserve_bytes", "measured_peak_bytes")
_INODE_RESERVE_FIELDS = ("temporary_peak_inodes", "restore_reserve_inodes",
                         "log_reserve_inodes", "backup_build_reserve_inodes",
                         "measured_peak_inodes")
_REQUIRED_COMPONENTS = {"postgres_database", "postgres_wal", "c05_media_raw", "postiz",
                        "temporal", "search", "backup_archive", "docker", "temporary"}
_HOLD_FIELDS = ("active", "pinned", "has_live_links", "has_claim", "has_approval",
                "has_dispatch", "has_receipt", "sending_or_unknown", "quarantined",
                "disputed", "legal_hold")


def _integer(value: Any, code: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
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


def validate_storage_policy(policy: Any) -> dict[str, Any]:
    """Validate a versioned dry-run policy; missing classes imply preserve."""
    expected = {"schema", "policy_id", "revision", "profile", "mode", "synthetic_only",
                "metric_max_age_seconds", "backup_max_age_seconds", "restore_max_age_seconds",
                "volumes", "data_classes"}
    if not isinstance(policy, dict) or set(policy) != expected:
        raise ValueError("STORAGE_POLICY_SHAPE_INVALID")
    if (policy["schema"] != "storage-policy-v1" or not isinstance(policy["policy_id"], str)
            or not _ID.fullmatch(policy["policy_id"]) or policy["profile"] not in _PROFILES
            or policy["mode"] != "dry_run" or policy["synthetic_only"] is not True):
        raise ValueError("STORAGE_POLICY_IDENTITY_INVALID")
    _integer(policy["revision"], "STORAGE_POLICY_REVISION_INVALID", minimum=1)
    for field in ("metric_max_age_seconds", "backup_max_age_seconds", "restore_max_age_seconds"):
        _integer(policy[field], "STORAGE_POLICY_AGE_INVALID", minimum=1)
    volumes = policy["volumes"]
    classes = policy["data_classes"]
    if not isinstance(volumes, list) or not 1 <= len(volumes) <= 64:
        raise ValueError("STORAGE_POLICY_VOLUMES_INVALID")
    if not isinstance(classes, list) or len(classes) > 256:
        raise ValueError("STORAGE_POLICY_CLASSES_INVALID")
    volume_ids: set[str] = set()
    mount_paths: set[str] = set()
    for volume in volumes:
        required = {"volume_id", "mount_path", "sharing_scope", "consumers", "hard_free_bytes",
                    "soft_free_bytes", "hard_free_inodes", "soft_free_inodes", *_RESERVE_FIELDS,
                    *_INODE_RESERVE_FIELDS}
        if not isinstance(volume, dict) or set(volume) != required:
            raise ValueError("STORAGE_POLICY_VOLUME_SHAPE_INVALID")
        if (not isinstance(volume["volume_id"], str) or not _ID.fullmatch(volume["volume_id"])
                or volume["volume_id"] in volume_ids or not isinstance(volume["mount_path"], str)
                or not volume["mount_path"].startswith("/") or volume["mount_path"] in mount_paths
                or ".." in volume["mount_path"].split("/")
                or volume["sharing_scope"] not in {"instance", "shared"}):
            raise ValueError("STORAGE_POLICY_VOLUME_ID_INVALID")
        volume_ids.add(volume["volume_id"])
        mount_paths.add(volume["mount_path"])
        consumers = volume["consumers"]
        if (not isinstance(consumers, list) or not consumers
                or any(not isinstance(item, str) or not _ID.fullmatch(item) for item in consumers)
                or len(consumers) != len(set(consumers))
                or (volume["sharing_scope"] == "instance" and len(consumers) != 1)):
            raise ValueError("STORAGE_POLICY_CONSUMERS_INVALID")
        for field in ("hard_free_bytes", "soft_free_bytes", "hard_free_inodes", "soft_free_inodes",
                      *_RESERVE_FIELDS, *_INODE_RESERVE_FIELDS):
            _integer(volume[field], "STORAGE_POLICY_RESERVE_INVALID")
        if (volume["soft_free_bytes"] < volume["hard_free_bytes"]
                or volume["soft_free_inodes"] < volume["hard_free_inodes"]):
            raise ValueError("STORAGE_POLICY_WATERMARK_ORDER_INVALID")
    class_ids: set[str] = set()
    for data_class in classes:
        required = {"class_id", "owner", "locations", "restore_procedure", "dedupe_keys_hot",
                    "protected_states", "max_hot_bytes", "hot_retention_days", "archive_allowed",
                    "archive_after_days", "archive_retention_days", "auto_expire"}
        if not isinstance(data_class, dict) or set(data_class) != required:
            raise ValueError("STORAGE_POLICY_CLASS_SHAPE_INVALID")
        class_id = data_class["class_id"]
        if (not isinstance(class_id, str) or not _ID.fullmatch(class_id) or class_id in class_ids
                or not isinstance(data_class["owner"], str) or not _ID.fullmatch(data_class["owner"])):
            raise ValueError("STORAGE_POLICY_CLASS_ID_INVALID")
        class_ids.add(class_id)
        locations = data_class["locations"]
        if (not isinstance(locations, list) or not locations
                or any(not isinstance(location, dict) or set(location) != {"kind", "reference"}
                       or location["kind"] not in {"table", "path"}
                       or not isinstance(location["reference"], str) or not location["reference"].strip()
                       for location in locations)
                or not isinstance(data_class["restore_procedure"], str)
                or not data_class["restore_procedure"].strip()
                or type(data_class["dedupe_keys_hot"]) is not bool
                or not isinstance(data_class["protected_states"], list)
                or any(not isinstance(state, str) or not _ID.fullmatch(state)
                       for state in data_class["protected_states"])
                or not {"sending", "unknown", "quarantine", "disputed"}.issubset(
                    set(data_class["protected_states"]))):
            raise ValueError("STORAGE_POLICY_CLASS_REGISTRY_INVALID")
        _integer(data_class["max_hot_bytes"], "STORAGE_POLICY_CLASS_BUDGET_INVALID")
        for field in ("hot_retention_days", "archive_after_days", "archive_retention_days"):
            if data_class[field] is not None:
                _integer(data_class[field], "STORAGE_POLICY_RETENTION_INVALID")
        if type(data_class["archive_allowed"]) is not bool or type(data_class["auto_expire"]) is not bool:
            raise ValueError("STORAGE_POLICY_RETENTION_INVALID")
        if data_class["auto_expire"] and (data_class["archive_allowed"] or data_class["hot_retention_days"] is None):
            raise ValueError("STORAGE_POLICY_AUTO_EXPIRY_INVALID")
    return policy


def validate_archive_restore_proof(proof: Any, policy: Any, record: Any) -> dict[str, Any]:
    """Validate a C05 synthetic archive proof against its exact current policy and row.

    The digest detects accidental or partial alteration; it is not a signature and
    does not authorize deletion. C05 purge still requires its separate authorizer.
    """
    policy = validate_storage_policy(policy)
    expected = {
        "schema", "instance_id", "profile", "policy_id", "policy_revision", "operation_id",
        "resource_id", "asset", "byte_length", "source_volume_id", "archive_volume_id",
        "archive_ref", "source_checkpoint_id", "source_manifest_sha256", "source_manifest_count",
        "archive_checkpoint_id", "archive_manifest_sha256", "archive_seal_state",
        "archive_readback_checkpoint_id", "archive_readback_manifest_sha256",
        "archive_readback_count", "source_content_sha256", "archive_content_sha256",
        "package_state", "source_preserved", "source_purge_invoked", "verified", "proof_sha256",
    }
    if not isinstance(proof, dict) or set(proof) != expected or not isinstance(record, dict):
        raise ValueError("RETENTION_ARCHIVE_PROOF_INVALID")
    digest = proof.get("proof_sha256")
    unsigned = dict(proof)
    unsigned.pop("proof_sha256", None)
    calculated = hashlib.sha256(json.dumps(
        unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()
    if not isinstance(digest, str) or digest != calculated:
        raise ValueError("RETENTION_ARCHIVE_PROOF_HASH_INVALID")
    if (proof["schema"] != "c05-archive-restore-proof-v1"
            or proof["instance_id"] != record.get("instance_id")
            or proof["profile"] != policy["profile"]
            or proof["profile"] != record.get("profile")
            or proof["policy_id"] != policy["policy_id"]
            or proof["policy_revision"] != policy["revision"]
            or proof["resource_id"] != record.get("resource_id")
            or proof["archive_ref"] != record.get("archive_ref")
            or proof["archive_checkpoint_id"] != proof["archive_ref"]
            or proof["source_preserved"] is not True
            or proof["source_purge_invoked"] is not False
            or proof["verified"] is not True or proof["package_state"] != "verified"
            or proof["archive_seal_state"] != "verified"):
        raise ValueError("RETENTION_ARCHIVE_PROOF_IDENTITY_INVALID")
    asset = proof["asset"]
    if (not isinstance(asset, dict) or set(asset) != {"asset_id", "revision", "sha256"}
            or asset.get("asset_id") != record.get("resource_id")
            or asset.get("sha256") != record.get("sha256")
            or type(asset.get("revision")) is not int or asset["revision"] < 1
            or asset.get("revision") != record.get("asset_revision")
            or proof["byte_length"] != record.get("bytes")
            or type(proof["byte_length"]) is not int or proof["byte_length"] < 0):
        raise ValueError("RETENTION_ARCHIVE_PROOF_ASSET_INVALID")
    policy_volumes = {volume["volume_id"] for volume in policy["volumes"]}
    if (proof["source_volume_id"] not in policy_volumes
            or proof["archive_volume_id"] not in policy_volumes
            or proof["source_volume_id"] == proof["archive_volume_id"]):
        raise ValueError("RETENTION_ARCHIVE_PROOF_VOLUME_INVALID")
    for key in ("operation_id", "archive_ref", "source_checkpoint_id", "archive_checkpoint_id",
                "archive_readback_checkpoint_id"):
        if not isinstance(proof[key], str) or not _ID.fullmatch(proof[key]):
            raise ValueError("RETENTION_ARCHIVE_PROOF_ID_INVALID")
    for key in ("source_manifest_sha256", "archive_manifest_sha256",
                "archive_readback_manifest_sha256", "source_content_sha256",
                "archive_content_sha256", "proof_sha256"):
        if not isinstance(proof[key], str) or not _SHA256.fullmatch(proof[key]):
            raise ValueError("RETENTION_ARCHIVE_PROOF_DIGEST_INVALID")
    if (proof["source_content_sha256"] != record.get("sha256")
            or proof["archive_content_sha256"] != record.get("sha256")):
        raise ValueError("RETENTION_ARCHIVE_PROOF_CONTENT_INVALID")
    for key in ("source_manifest_count", "archive_readback_count"):
        if type(proof[key]) is not int or proof[key] < 1:
            raise ValueError("RETENTION_ARCHIVE_PROOF_COUNT_INVALID")
    return proof


def _volume_growth(history: list[dict[str, Any]], volume_id: str,
                   current: dict[str, Any], now: datetime, policy_volume: dict[str, Any]) -> dict[str, Any]:
    samples = []
    for snapshot in history + [current["_snapshot"]]:
        observed = _time(snapshot.get("observed_at"), "STORAGE_SAMPLE_TIME_INVALID")
        row = next((item for item in snapshot.get("volumes", [])
                    if isinstance(item, dict) and item.get("volume_id") == volume_id), None)
        if row and row.get("mounted") is True and type(row.get("free_bytes")) is int:
            samples.append((observed, row["free_bytes"]))
    samples.sort(key=lambda item: item[0])
    if len(samples) < 2:
        return {"state": "insufficient_history", "growth_bytes_per_day": None,
                "hours_to_hard_floor": None}
    start, end = samples[0], samples[-1]
    elapsed = (end[0] - start[0]).total_seconds()
    if elapsed <= 0:
        return {"state": "invalid_history", "growth_bytes_per_day": None,
                "hours_to_hard_floor": None}
    growth = (start[1] - end[1]) * 86400 / elapsed
    floor = max(policy_volume["hard_free_bytes"],
                math.ceil(policy_volume["measured_peak_bytes"] * 0.25)
                + sum(policy_volume[key] for key in _RESERVE_FIELDS[:-1]))
    hours = max(0.0, (current["free_bytes"] - floor) / (growth / 24)) if growth > 0 else None
    return {"state": "measured", "growth_bytes_per_day": growth,
            "hours_to_hard_floor": hours, "period_seconds": elapsed}


def _volume_hard_floors(volume: dict[str, Any]) -> tuple[int, int]:
    calculated_bytes = (math.ceil(volume["measured_peak_bytes"] * 0.25)
                        + sum(volume[key] for key in _RESERVE_FIELDS[:-1]))
    calculated_inodes = (math.ceil(volume["measured_peak_inodes"] * 0.25)
                         + sum(volume[key] for key in _INODE_RESERVE_FIELDS[:-1]))
    return max(volume["hard_free_bytes"], calculated_bytes), max(volume["hard_free_inodes"], calculated_inodes)


def evaluate_storage(snapshot: Any, policy: Any, *, history: list[dict[str, Any]] | None = None,
                     now: datetime | None = None) -> dict[str, Any]:
    """Report budgets and admission gates from one bounded, read-only observation."""
    policy = validate_storage_policy(policy)
    required = {"schema", "instance_id", "profile", "observed_at", "volumes", "postgres",
                "components", "data_class_bytes", "critical_services", "backup_restore"}
    if not isinstance(snapshot, dict) or set(snapshot) != required or snapshot["schema"] != "storage-snapshot-v1":
        raise ValueError("STORAGE_SNAPSHOT_SHAPE_INVALID")
    if (not isinstance(snapshot["instance_id"], str) or not _ID.fullmatch(snapshot["instance_id"])
            or snapshot["profile"] != policy["profile"]):
        raise ValueError("STORAGE_SNAPSHOT_IDENTITY_INVALID")
    observed = _time(snapshot["observed_at"], "STORAGE_SAMPLE_TIME_INVALID")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("STORAGE_EVALUATION_TIME_INVALID")
    now_utc = now.astimezone(timezone.utc)
    if observed > now_utc:
        raise ValueError("STORAGE_SAMPLE_TIME_INVALID")
    age = (now_utc - observed).total_seconds()
    issues: list[dict[str, str]] = []
    if age > policy["metric_max_age_seconds"]:
        issues.append({"code": "CAPACITY_SAMPLE_STALE", "scope": "snapshot"})
    volumes = snapshot["volumes"]
    if not isinstance(volumes, list):
        raise ValueError("STORAGE_SNAPSHOT_VOLUMES_INVALID")
    observed_volumes: dict[str, dict[str, Any]] = {}
    for row in volumes:
        expected = {"volume_id", "mount_path", "mounted", "consumers", "total_bytes", "free_bytes",
                    "total_inodes", "free_inodes"}
        if not isinstance(row, dict) or set(row) != expected:
            raise ValueError("STORAGE_VOLUME_SAMPLE_INVALID")
        volume_id = row["volume_id"]
        if not isinstance(volume_id, str) or volume_id in observed_volumes:
            raise ValueError("STORAGE_VOLUME_ID_DUPLICATE")
        for field in ("total_bytes", "free_bytes", "total_inodes", "free_inodes"):
            _integer(row[field], "STORAGE_VOLUME_COUNTER_INVALID")
        if (type(row["mounted"]) is not bool or row["free_bytes"] > row["total_bytes"]
                or row["free_inodes"] > row["total_inodes"]):
            raise ValueError("STORAGE_VOLUME_COUNTER_INVALID")
        observed_volumes[volume_id] = row

    volume_reports = []
    for configured in policy["volumes"]:
        row = observed_volumes.get(configured["volume_id"])
        if row is None:
            issues.append({"code": "VOLUME_SAMPLE_MISSING", "scope": configured["volume_id"]})
            continue
        if (row["mounted"] is not True or row["mount_path"] != configured["mount_path"]):
            issues.append({"code": "REQUIRED_MOUNT_MISSING", "scope": configured["volume_id"]})
        if (not isinstance(row["consumers"], list)
                or any(not isinstance(value, str) for value in row["consumers"])
                or set(row["consumers"]) != set(configured["consumers"])):
            issues.append({"code": "VOLUME_CONSUMERS_MISMATCH", "scope": configured["volume_id"]})
        hard_floor, hard_inode_floor = _volume_hard_floors(configured)
        soft_floor = max(configured["soft_free_bytes"], hard_floor)
        soft_inode_floor = max(configured["soft_free_inodes"], hard_inode_floor)
        hard = row["free_bytes"] <= hard_floor or row["free_inodes"] <= hard_inode_floor
        soft = row["free_bytes"] <= soft_floor or row["free_inodes"] <= soft_inode_floor
        if hard:
            issues.append({"code": "HARD_CAPACITY_FLOOR", "scope": configured["volume_id"]})
        elif soft:
            issues.append({"code": "SOFT_CAPACITY_FLOOR", "scope": configured["volume_id"]})
        growth = _volume_growth(history or [], configured["volume_id"],
                                {**row, "_snapshot": snapshot}, now, configured)
        volume_reports.append({"volume_id": configured["volume_id"], "mount_path": row["mount_path"],
                               "sharing_scope": configured["sharing_scope"],
                               "consumers": configured["consumers"], "mounted": row["mounted"],
                               "total_bytes": row["total_bytes"], "free_bytes": row["free_bytes"],
                               "used_bytes": row["total_bytes"] - row["free_bytes"],
                               "total_inodes": row["total_inodes"], "free_inodes": row["free_inodes"],
                               "hard_free_floor_bytes": hard_floor, "soft_free_floor_bytes": soft_floor,
                               "hard_free_floor_inodes": hard_inode_floor,
                               "soft_free_floor_inodes": soft_inode_floor,
                               "growth": growth, "threshold": "hard" if hard else "soft" if soft else "clear"})

    services = snapshot["critical_services"]
    required_services = {"editorial_db", "job_api", "artifact_store", "durable_attempt_journal"}
    if not isinstance(services, dict) or set(services) != required_services:
        raise ValueError("STORAGE_SERVICE_SAMPLE_INVALID")
    for service in ("editorial_db", "job_api", "artifact_store", "durable_attempt_journal"):
        if services.get(service) != "ready":
            issues.append({"code": "CRITICAL_SERVICE_NOT_READY", "scope": service})
    class_bytes = snapshot["data_class_bytes"]
    if not isinstance(class_bytes, dict):
        raise ValueError("STORAGE_CLASS_SAMPLE_INVALID")
    configured_volume_ids = {item["volume_id"] for item in policy["volumes"]}
    configured_mounts = {item["volume_id"]: item["mount_path"] for item in policy["volumes"]}
    components = snapshot["components"]
    if not isinstance(components, list) or not 1 <= len(components) <= 64:
        raise ValueError("STORAGE_COMPONENT_SAMPLE_INVALID")
    component_reports = []
    component_ids: set[str] = set()
    for component in components:
        if (not isinstance(component, dict)
                or set(component) != {"component_id", "volume_id", "path", "state", "bytes", "inodes"}
                or not isinstance(component["component_id"], str) or not _ID.fullmatch(component["component_id"])
                or component["component_id"] in component_ids
                or not isinstance(component["volume_id"], str)
                or component["volume_id"] not in configured_volume_ids
                or not isinstance(component["path"], str) or not component["path"].startswith("/")
                or ".." in component["path"].split("/")
                or not isinstance(component["state"], str)
                or component["state"] not in {"measured", "unavailable", "not_applicable"}):
            raise ValueError("STORAGE_COMPONENT_SAMPLE_INVALID")
        mount = configured_mounts[component["volume_id"]].rstrip("/")
        if component["path"] != mount and not component["path"].startswith(mount + "/"):
            raise ValueError("STORAGE_COMPONENT_OUTSIDE_MOUNT")
        component_ids.add(component["component_id"])
        if component["state"] == "measured":
            _integer(component["bytes"], "STORAGE_COMPONENT_COUNTER_INVALID")
            _integer(component["inodes"], "STORAGE_COMPONENT_COUNTER_INVALID")
        elif component["bytes"] is not None or component["inodes"] is not None:
            raise ValueError("STORAGE_COMPONENT_COUNTER_INVALID")
        component_reports.append(dict(component))
        if component["state"] == "unavailable":
            issues.append({"code": "COMPONENT_METRIC_UNAVAILABLE", "scope": component["component_id"]})
    for component_id in sorted(_REQUIRED_COMPONENTS - component_ids):
        issues.append({"code": "COMPONENT_METRIC_MISSING", "scope": component_id})
    class_reports = []
    configured_classes = {item["class_id"]: item for item in policy["data_classes"]}
    for class_id, amount in class_bytes.items():
        _integer(amount, "STORAGE_CLASS_COUNTER_INVALID")
        limits = configured_classes.get(class_id)
        if limits is None:
            class_reports.append({"class_id": class_id, "bytes": amount, "state": "unbudgeted_preserve"})
            issues.append({"code": "DATA_CLASS_WITHOUT_POLICY", "scope": str(class_id)})
        else:
            over = amount > limits["max_hot_bytes"]
            class_reports.append({"class_id": class_id, "bytes": amount,
                                  "max_hot_bytes": limits["max_hot_bytes"],
                                  "state": "budget_exceeded" if over else "within_budget"})
            if over:
                issues.append({"code": "HOT_DATA_CLASS_BUDGET_EXCEEDED", "scope": class_id})
    for class_id in configured_classes.keys() - class_bytes.keys():
        class_reports.append({"class_id": class_id, "bytes": None, "state": "unobserved"})
        issues.append({"code": "DATA_CLASS_METRIC_MISSING", "scope": class_id})

    backup = snapshot["backup_restore"]
    if not isinstance(backup, dict) or set(backup) != {
        "last_verified_backup_at", "last_restore_test_at", "last_restore_test_state"
    }:
        raise ValueError("STORAGE_BACKUP_SAMPLE_INVALID")
    backup_age = None
    restore_age = None
    backup_ready = False
    restore_ready = False
    if backup["last_verified_backup_at"] is not None:
        backup_at = _time(backup["last_verified_backup_at"], "STORAGE_BACKUP_TIME_INVALID")
        if backup_at > now_utc:
            raise ValueError("STORAGE_BACKUP_TIME_INVALID")
        backup_age = (now_utc - backup_at).total_seconds()
        backup_ready = backup_age <= policy["backup_max_age_seconds"]
    if backup["last_restore_test_at"] is not None:
        restore_at = _time(backup["last_restore_test_at"], "STORAGE_RESTORE_TIME_INVALID")
        if restore_at > now_utc:
            raise ValueError("STORAGE_RESTORE_TIME_INVALID")
        restore_age = (now_utc - restore_at).total_seconds()
        restore_ready = (backup["last_restore_test_state"] == "passed"
                         and restore_age <= policy["restore_max_age_seconds"])
    if not backup_ready:
        issues.append({"code": "VERIFIED_BACKUP_MISSING_OR_STALE", "scope": snapshot["instance_id"]})
    if not restore_ready:
        issues.append({"code": "RESTORE_TEST_MISSING_OR_STALE", "scope": snapshot["instance_id"]})
    admission_blockers = {"CAPACITY_SAMPLE_STALE", "VOLUME_SAMPLE_MISSING", "REQUIRED_MOUNT_MISSING",
                          "VOLUME_CONSUMERS_MISMATCH", "HARD_CAPACITY_FLOOR", "CRITICAL_SERVICE_NOT_READY",
                          "DATA_CLASS_WITHOUT_POLICY", "DATA_CLASS_METRIC_MISSING",
                          "HOT_DATA_CLASS_BUDGET_EXCEEDED", "POSTGRES_RELATION_ACCOUNTING_UNSAFE",
                          "POSTGRES_WAL_ACCOUNTING_UNSAFE",
                          "STORAGE_COMPONENT_SAMPLE_INVALID", "COMPONENT_METRIC_UNAVAILABLE",
                          "COMPONENT_METRIC_MISSING"}
    postgres = snapshot["postgres"]
    if not isinstance(postgres, list) or not 1 <= len(postgres) <= 64:
        raise ValueError("STORAGE_POSTGRES_SAMPLE_INVALID")
    postgres_report = []
    seen_databases: set[tuple[str, str]] = set()
    wal_by_cluster: dict[str, set[int]] = {}
    for database in postgres:
        expected = {"cluster_id", "database", "database_bytes", "wal_bytes",
                    "relation_size_method", "relation_scope", "relations"}
        if not isinstance(database, dict) or set(database) != expected:
            raise ValueError("STORAGE_DATABASE_SAMPLE_INVALID")
        if (not isinstance(database["cluster_id"], str) or not _ID.fullmatch(database["cluster_id"])
                or not isinstance(database["database"], str) or not _ID.fullmatch(database["database"])):
            raise ValueError("STORAGE_DATABASE_ID_INVALID")
        cluster_id, database_name = database["cluster_id"], database["database"]
        identity = (cluster_id, database_name)
        if identity in seen_databases:
            raise ValueError("STORAGE_DATABASE_SAMPLE_DUPLICATE")
        seen_databases.add(identity)
        if (database["relation_size_method"] != "pg_total_relation_size"
                or database["relation_scope"] != "non_toast_user_tables"):
            issues.append({"code": "POSTGRES_RELATION_ACCOUNTING_UNSAFE", "scope": str(database["database"])})
        _integer(database["database_bytes"], "STORAGE_DATABASE_COUNTER_INVALID")
        wal_bytes = _integer(database["wal_bytes"], "STORAGE_WAL_COUNTER_INVALID")
        wal_by_cluster.setdefault(cluster_id, set()).add(wal_bytes)
        relations = database["relations"]
        if not isinstance(relations, list) or len(relations) > 10000:
            raise ValueError("STORAGE_RELATIONS_INVALID")
        names: set[str] = set()
        for relation in relations:
            if (not isinstance(relation, dict) or set(relation) != {"name", "total_bytes"}
                    or not isinstance(relation["name"], str) or relation["name"] in names):
                raise ValueError("STORAGE_RELATION_INVALID")
            names.add(relation["name"])
            _integer(relation["total_bytes"], "STORAGE_RELATION_SIZE_INVALID")
        postgres_report.append({"cluster_id": database["cluster_id"], "database": database["database"],
                                "database_bytes": database["database_bytes"], "wal_bytes_cluster_total": wal_bytes,
                                "top_relations": sorted(relations, key=lambda item: item["total_bytes"], reverse=True)[:10],
                                "relation_sizes_include_indexes_and_toast": True})
    postgres_clusters = []
    for cluster_id, wal_samples in sorted(wal_by_cluster.items()):
        total = None
        if len(wal_samples) == 1:
            total = next(iter(wal_samples))
        else:
            issues.append({"code": "POSTGRES_WAL_ACCOUNTING_UNSAFE", "scope": cluster_id})
        postgres_clusters.append({"cluster_id": cluster_id, "wal_bytes_cluster_total": total})
    blockers = admission_blockers.intersection(issue["code"] for issue in issues)
    blocked = bool(blockers)
    # A class budget overrun can trigger archive review while capacity evidence is valid.
    retention_allowed = backup_ready and restore_ready and not (
        blockers - {"HOT_DATA_CLASS_BUDGET_EXCEEDED"}
    )
    state = "blocked" if blocked else "warning" if issues else "ready"
    admission = "blocked" if blocked else "allowed_with_warning" if issues else "allowed"
    gates = {
        "new_collection": admission,
        "new_preparation": admission,
        "new_generation": admission,
        "new_send": admission,
        "retention_apply": "requires_concrete_archive_package" if retention_allowed else "blocked",
    }
    return {"schema": "storage-report-v1", "instance_id": snapshot["instance_id"],
            "profile": snapshot["profile"], "observed_at": snapshot["observed_at"], "sample_age_seconds": age,
            "state": state, "issues": sorted(issues, key=lambda item: (item["code"], item["scope"])),
            "volumes": volume_reports, "postgres": postgres_report, "postgres_clusters": postgres_clusters,
            "components": sorted(component_reports, key=lambda item: item["component_id"]),
            "data_classes": sorted(class_reports, key=lambda item: item["class_id"]),
            "backup_restore_age_seconds": {"verified_backup": backup_age, "restore_test": restore_age},
            "retention_apply_allowed": retention_allowed, "gates": gates,
            "accounting_note": "Volume free bytes are authoritative; DB, WAL, logical classes and component path sizes are separate, non-additive views."}


def plan_retention(records: Any, policy: Any, *, now: datetime | None = None,
                   archive_proofs: dict[str, Any] | None = None) -> dict[str, Any]:
    """Produce candidates only. No record is archived, expired, or purged here."""
    policy = validate_storage_policy(policy)
    if not isinstance(records, list) or len(records) > 10_000:
        raise ValueError("RETENTION_RECORDS_INVALID")
    if archive_proofs is None:
        archive_proofs = {}
    if (not isinstance(archive_proofs, dict) or len(archive_proofs) > 10_000
            or any(not isinstance(key, str) or not _ID.fullmatch(key) for key in archive_proofs)):
        raise ValueError("RETENTION_ARCHIVE_PROOFS_INVALID")
    now = now or datetime.now(timezone.utc)
    classes = {item["class_id"]: item for item in policy["data_classes"]}
    planned = []
    seen_resources: set[tuple[str, str]] = set()
    for record in records:
        required = {"resource_id", "instance_id", "profile", "data_class", "state", "created_at",
                    "bytes", "sha256", "asset_revision", "ref_count", "dedup_key_hot", "used_or_cancelled",
                    "temporary", "expires_at", "archive_ref", "archive_readback_verified",
                    "archive_restore_verified", *_HOLD_FIELDS}
        if not isinstance(record, dict) or set(record) != required:
            raise ValueError("RETENTION_RECORD_SHAPE_INVALID")
        for field in _HOLD_FIELDS + ("dedup_key_hot", "used_or_cancelled", "temporary",
                                     "archive_readback_verified", "archive_restore_verified"):
            if type(record[field]) is not bool:
                raise ValueError("RETENTION_RECORD_FLAGS_INVALID")
        _integer(record["bytes"], "RETENTION_RECORD_SIZE_INVALID")
        _integer(record["ref_count"], "RETENTION_REFERENCE_COUNT_INVALID")
        if (record["asset_revision"] is not None
                and (type(record["asset_revision"]) is not int or record["asset_revision"] < 1)):
            raise ValueError("RETENTION_ASSET_REVISION_INVALID")
        if (not isinstance(record["sha256"], str) or not _SHA256.fullmatch(record["sha256"])
                or not isinstance(record["resource_id"], str) or not _ID.fullmatch(record["resource_id"])):
            raise ValueError("RETENTION_RECORD_IDENTITY_INVALID")
        if (not isinstance(record["instance_id"], str) or not _ID.fullmatch(record["instance_id"])
                or record["profile"] != policy["profile"]
                or not isinstance(record["state"], str) or not _ID.fullmatch(record["state"])):
            raise ValueError("RETENTION_RECORD_IDENTITY_INVALID")
        key = (record["instance_id"], record["resource_id"])
        if key in seen_resources:
            raise ValueError("RETENTION_RESOURCE_DUPLICATE")
        seen_resources.add(key)
        if record["archive_ref"] is not None and (
                not isinstance(record["archive_ref"], str) or not _ID.fullmatch(record["archive_ref"])):
            raise ValueError("RETENTION_ARCHIVE_REF_INVALID")
        if record["archive_ref"] is not None and record["asset_revision"] is None:
            raise ValueError("RETENTION_ARCHIVE_ASSET_REVISION_REQUIRED")
        data_policy = classes.get(record["data_class"])
        created = _time(record["created_at"], "RETENTION_RECORD_TIME_INVALID")
        age_days = max(0.0, (now.astimezone(timezone.utc) - created).total_seconds() / 86400)
        reason = "NO_EXPLICIT_DATA_CLASS_POLICY"
        action = "preserve"
        if data_policy is not None:
            if any(record[field] for field in _HOLD_FIELDS) or record["ref_count"] > 0:
                reason = "ACTIVE_REFERENCE_OR_HOLD"
            elif record["used_or_cancelled"] and (
                    not record["dedup_key_hot"] or not data_policy["dedupe_keys_hot"]):
                reason = "DEDUP_HISTORY_NOT_RETAINED_HOT"
            elif (record["state"] in data_policy["protected_states"]
                  or (record["state"] != "completed" and not record["temporary"])):
                reason = "NOT_COMPLETED_DATA"
            elif record["archive_ref"] is not None:
                try:
                    validate_archive_restore_proof(
                        archive_proofs.get(record["resource_id"]), policy, record,
                    )
                except (TypeError, ValueError):
                    reason = "ARCHIVE_READBACK_OR_RESTORE_UNVERIFIED"
                else:
                    reason = "PURGE_REQUIRES_C05_AUTHORIZER"
                action = "preserve"
            elif data_policy["archive_allowed"] and data_policy["archive_after_days"] is not None \
                    and age_days >= data_policy["archive_after_days"]:
                action, reason = "archive_candidate", "DRY_RUN_ONLY"
            elif (data_policy["auto_expire"] and record["temporary"] and record["expires_at"] is not None
                  and now.astimezone(timezone.utc) >= _time(record["expires_at"], "RETENTION_EXPIRY_INVALID")):
                action, reason = "expire_candidate", "DRY_RUN_ONLY"
            elif data_policy["hot_retention_days"] is None or age_days < data_policy["hot_retention_days"]:
                reason = "WITHIN_HOT_RETENTION"
            else:
                reason = "NO_AUTHORIZED_RETENTION_ACTION"
        planned.append({"resource_id": record["resource_id"], "sha256": record["sha256"],
                        "data_class": record["data_class"], "action": action, "reason": reason,
                        "age_days": age_days, "state": "dry_run_not_applied"})
    return {"schema": "retention-plan-v1", "policy_id": policy["policy_id"],
            "revision": policy["revision"], "mode": "dry_run", "applied": False,
            "items": planned, "purge_invoked": False}
