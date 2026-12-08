"""Fail-closed structural verification for the NEWS RU production data map.

This verifies exact byte pins and cross-inventory bindings. It does not
authenticate who collected an inventory, approve a retention policy, or grant
production authority; callers must preserve those trust boundaries separately.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any

from jsonschema import Draft202012Validator

from storage_class_metrics import _under_path
from storage_volume_metrics import _absolute_path


_SCHEMA_PATH = Path(__file__).with_name("news-ru-production-runtime-data-registry.schema.json")
_PIN_NAMES = {
    "registry",
    "runtime_tables",
    "classification",
    "source_inventory",
    "postgres_mounts",
    "database_mount_readback",
    "volume_mount_identity",
    "filesystem_readback",
    "anchor_mount_inventory",
}
_PROTECTED_HOLDS = {
    "active",
    "sending",
    "unknown",
    "quarantine",
    "disputed",
    "claim",
    "approval",
    "dispatch",
    "receipt",
    "pinned",
    "used",
    "cancelled",
}
_DEVICE = re.compile(r"^(0|[1-9][0-9]{0,9}):(0|[1-9][0-9]{0,9})$")
_UUID = re.compile(r"^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$")


def _require(value: bool, code: str) -> None:
    if not value:
        raise ValueError(code)


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("NEWS_RUNTIME_REGISTRY_JSON_DUPLICATE_KEY")
        result[key] = value
    return result


def _json_object(raw: bytes, code: str) -> dict[str, Any]:
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicate_pairs)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(code) from exc
    _require(isinstance(value, dict), code)
    return value


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _parse_source_table_inventory(raw: bytes) -> set[tuple[str, str, str]]:
    try:
        lines = raw.decode("utf-8").splitlines()
    except UnicodeError as exc:
        raise ValueError("NEWS_RUNTIME_REGISTRY_SOURCE_INVENTORY_INVALID") from exc
    rows = set()
    for line in lines:
        fields = line.split("|")
        _require(
            len(fields) == 4 and all(fields[:3]), "NEWS_RUNTIME_REGISTRY_SOURCE_INVENTORY_INVALID"
        )
        _require(fields[3].isdigit(), "NEWS_RUNTIME_REGISTRY_SOURCE_INVENTORY_INVALID")
        key = (fields[0], fields[1], fields[2])
        _require(key not in rows, "NEWS_RUNTIME_REGISTRY_SOURCE_INVENTORY_DUPLICATE")
        rows.add(key)
    _require(bool(rows), "NEWS_RUNTIME_REGISTRY_SOURCE_INVENTORY_EMPTY")
    return rows


def _table_key(database: str, reference: str) -> tuple[str, str, str]:
    _require(
        isinstance(reference, str) and reference.count(".") == 1,
        "NEWS_RUNTIME_REGISTRY_TABLE_REFERENCE_INVALID",
    )
    schema, table = reference.split(".")
    _require(bool(schema) and bool(table), "NEWS_RUNTIME_REGISTRY_TABLE_REFERENCE_INVALID")
    return database, schema, table


def _parse_volume_mount_identity(raw: bytes) -> dict[str, dict[str, str]]:
    try:
        lines = raw.decode("utf-8").splitlines()
    except UnicodeError as exc:
        raise ValueError("NEWS_RUNTIME_REGISTRY_VOLUME_IDENTITY_INVALID") from exc
    result = {}
    while lines and not lines[-1].strip():
        lines.pop()
    _require(bool(lines) and len(lines) % 2 == 0, "NEWS_RUNTIME_REGISTRY_VOLUME_IDENTITY_INVALID")
    for index in range(0, len(lines), 2):
        fields = lines[index].split()
        owner_fields = lines[index + 1].split()
        _require(
            len(fields) == 5 and len(owner_fields) == 3,
            "NEWS_RUNTIME_REGISTRY_VOLUME_IDENTITY_INVALID",
        )
        mount_path, mount_root, device, filesystem_type, filesystem_uuid = fields
        owner_path, mode, owner = owner_fields
        _require(
            _absolute_path(mount_path)
            and _absolute_path(mount_root)
            and bool(_DEVICE.fullmatch(device))
            and filesystem_type == "ext4"
            and bool(_UUID.fullmatch(filesystem_uuid))
            and owner_path == mount_path
            and re.fullmatch(r"[0-7]{3,4}", mode) is not None
            and re.fullmatch(r"[0-9]+:[0-9]+", owner) is not None,
            "NEWS_RUNTIME_REGISTRY_VOLUME_IDENTITY_INVALID",
        )
        _require(mount_path not in result, "NEWS_RUNTIME_REGISTRY_VOLUME_IDENTITY_DUPLICATE")
        result[mount_path] = {
            "mount_path": mount_path,
            "mount_root": mount_root,
            "device": device,
            "filesystem_type": filesystem_type,
            "filesystem_uuid": filesystem_uuid,
        }
    _require(bool(result), "NEWS_RUNTIME_REGISTRY_VOLUME_IDENTITY_EMPTY")
    return result


def _parse_postgres_mounts(raw: bytes) -> dict[str, dict[str, str | None]]:
    try:
        lines = [line.split() for line in raw.decode("utf-8").splitlines() if line.strip()]
    except UnicodeError as exc:
        raise ValueError("NEWS_RUNTIME_REGISTRY_POSTGRES_MOUNTS_INVALID") from exc
    _require(bool(lines), "NEWS_RUNTIME_REGISTRY_POSTGRES_MOUNTS_EMPTY")
    _require(all(len(row) == 3 for row in lines), "NEWS_RUNTIME_REGISTRY_POSTGRES_MOUNTS_INVALID")
    result: dict[str, dict[str, str | None]] = {}
    pending_container = None
    for row in lines:
        if row[0] == "volume":
            _require(
                pending_container is not None and _absolute_path(row[1]) and _absolute_path(row[2]),
                "NEWS_RUNTIME_REGISTRY_POSTGRES_MOUNTS_INVALID",
            )
            _require(
                row[2] == result[pending_container]["container_path"]
                and result[pending_container]["host_path"] is None,
                "NEWS_RUNTIME_REGISTRY_POSTGRES_MOUNTS_INVALID",
            )
            result[pending_container]["host_path"] = row[1]
            result[pending_container]["source_kind"] = "volume"
            pending_container = None
            continue
        container_id, container_path, wal_path = row
        _require(
            container_id
            and _absolute_path(container_path)
            and _absolute_path(wal_path)
            and _under_path(wal_path, container_path),
            "NEWS_RUNTIME_REGISTRY_POSTGRES_MOUNTS_INVALID",
        )
        _require(container_id not in result, "NEWS_RUNTIME_REGISTRY_POSTGRES_MOUNTS_DUPLICATE")
        result[container_id] = {
            "container_id": container_id,
            "container_path": container_path,
            "wal_path": wal_path,
            "host_path": None,
            "source_kind": "bind",
        }
        pending_container = container_id
    _require(bool(result), "NEWS_RUNTIME_REGISTRY_POSTGRES_MOUNTS_EMPTY")
    return result


def _parse_database_mount_readback(raw: bytes, instance_id: str) -> dict[str, dict[str, str]]:
    value = _json_object(raw, "NEWS_RUNTIME_REGISTRY_DATABASE_MOUNT_READBACK_INVALID")
    _require(
        set(value) == {"schema", "state", "instance_id", "observed_at", "mounts"}
        and value["schema"] == "news-ru-postgres-container-mount-inventory-v1"
        and value["state"] == "candidate"
        and value["instance_id"] == instance_id
        and isinstance(value["mounts"], list)
        and value["mounts"],
        "NEWS_RUNTIME_REGISTRY_DATABASE_MOUNT_READBACK_INVALID",
    )
    try:
        from datetime import datetime

        observed_at = datetime.fromisoformat(value["observed_at"].replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("NEWS_RUNTIME_REGISTRY_DATABASE_MOUNT_READBACK_INVALID") from exc
    _require(
        observed_at.tzinfo is not None, "NEWS_RUNTIME_REGISTRY_DATABASE_MOUNT_READBACK_INVALID"
    )
    result = {}
    for row in value["mounts"]:
        _require(
            isinstance(row, dict)
            and set(row)
            == {
                "container_id",
                "container_path",
                "host_path",
                "source_kind",
            }
            and isinstance(row["container_id"], str)
            and row["container_id"]
            and _absolute_path(row["container_path"])
            and _absolute_path(row["host_path"])
            and row["source_kind"] in {"bind", "volume"},
            "NEWS_RUNTIME_REGISTRY_DATABASE_MOUNT_READBACK_INVALID",
        )
        _require(
            row["container_id"] not in result, "NEWS_RUNTIME_REGISTRY_DATABASE_MOUNT_DUPLICATE"
        )
        result[row["container_id"]] = row
    return result


def _parse_filesystem_readback(raw: bytes) -> set[str]:
    try:
        lines = raw.decode("utf-8").splitlines()
    except UnicodeError as exc:
        raise ValueError("NEWS_RUNTIME_REGISTRY_FILESYSTEM_READBACK_INVALID") from exc
    _require(len(lines) >= 2, "NEWS_RUNTIME_REGISTRY_FILESYSTEM_READBACK_INVALID")
    try:
        from datetime import datetime

        timestamp = lines[0].replace("Z", "+00:00")
        parsed = datetime.fromisoformat(timestamp)
    except ValueError as exc:
        raise ValueError("NEWS_RUNTIME_REGISTRY_FILESYSTEM_READBACK_INVALID") from exc
    _require(parsed.tzinfo is not None, "NEWS_RUNTIME_REGISTRY_FILESYSTEM_READBACK_INVALID")
    anchors = set()
    for line in lines[1:]:
        if not line:
            continue
        fields = line.rsplit(" ", maxsplit=1)
        _require(
            len(fields) == 2 and fields[1].isdigit(),
            "NEWS_RUNTIME_REGISTRY_FILESYSTEM_READBACK_INVALID",
        )
        reference = fields[0]
        _require(reference not in anchors, "NEWS_RUNTIME_REGISTRY_FILESYSTEM_DUPLICATE")
        anchors.add(reference)
    _require(bool(anchors), "NEWS_RUNTIME_REGISTRY_FILESYSTEM_READBACK_EMPTY")
    return anchors


def _table_inventory(
    runtime: dict[str, Any],
) -> tuple[set[tuple[str, str, str, str]], dict[str, str]]:
    _require(
        set(runtime) == {"schema", "tables"}
        and runtime["schema"] == "storage-class-tables-v1"
        and isinstance(runtime["tables"], list)
        and runtime["tables"],
        "NEWS_RUNTIME_REGISTRY_TABLE_INVENTORY_INVALID",
    )
    rows = set()
    database_cluster = {}
    for row in runtime["tables"]:
        _require(
            isinstance(row, dict)
            and set(row) == {"cluster_id", "database", "reference"}
            and all(isinstance(row[key], str) and row[key] for key in row),
            "NEWS_RUNTIME_REGISTRY_TABLE_INVENTORY_INVALID",
        )
        key = (
            row["cluster_id"],
            row["database"],
            *_table_key(row["database"], row["reference"])[1:],
        )
        _require(key not in rows, "NEWS_RUNTIME_REGISTRY_TABLE_INVENTORY_DUPLICATE")
        rows.add(key)
        prior_cluster = database_cluster.setdefault(row["database"], row["cluster_id"])
        _require(
            prior_cluster == row["cluster_id"], "NEWS_RUNTIME_REGISTRY_DATABASE_CLUSTER_AMBIGUOUS"
        )
    return rows, database_cluster


def _validate_preservation_policy(policy: dict[str, Any], code: str) -> None:
    _require(
        policy["retention"]
        == {
            "decision": "preserve",
            "auto_archive": False,
            "auto_expire": False,
        }
        and set(policy["holds"]) == _PROTECTED_HOLDS
        and len(policy["holds"]) == len(_PROTECTED_HOLDS),
        code,
    )


def verify_news_ru_production_runtime_registry(
    registry_bytes: bytes,
    *,
    runtime_tables_bytes: bytes,
    classification_bytes: bytes,
    source_inventory_bytes: bytes,
    postgres_mounts_bytes: bytes,
    database_mount_readback_bytes: bytes,
    volume_mount_identity_bytes: bytes,
    filesystem_readback_bytes: bytes,
    anchor_mount_inventory_bytes: bytes,
    expected_reference_sha256: dict[str, str],
) -> dict[str, Any]:
    """Check exact production inventory-to-policy coverage without granting authority.

    The expected hashes must arrive through a separately trusted channel. A
    successful structural check only binds the supplied bytes; it does not
    authenticate their collector or approve production retention actions.
    """
    raw_inputs = {
        "registry": registry_bytes,
        "runtime_tables": runtime_tables_bytes,
        "classification": classification_bytes,
        "source_inventory": source_inventory_bytes,
        "postgres_mounts": postgres_mounts_bytes,
        "database_mount_readback": database_mount_readback_bytes,
        "volume_mount_identity": volume_mount_identity_bytes,
        "filesystem_readback": filesystem_readback_bytes,
        "anchor_mount_inventory": anchor_mount_inventory_bytes,
    }
    _require(
        isinstance(expected_reference_sha256, dict)
        and set(expected_reference_sha256) == _PIN_NAMES,
        "NEWS_RUNTIME_REGISTRY_REFERENCE_PINS_INVALID",
    )
    reference_hashes = {name: _sha256(raw) for name, raw in raw_inputs.items()}
    for name, actual in reference_hashes.items():
        _require(
            expected_reference_sha256[name] == actual,
            "NEWS_RUNTIME_REGISTRY_REFERENCE_PIN_MISMATCH",
        )

    registry = _json_object(registry_bytes, "NEWS_RUNTIME_REGISTRY_JSON_INVALID")
    runtime = _json_object(runtime_tables_bytes, "NEWS_RUNTIME_REGISTRY_JSON_INVALID")
    classification = _json_object(classification_bytes, "NEWS_RUNTIME_REGISTRY_JSON_INVALID")
    anchor_inventory = _json_object(
        anchor_mount_inventory_bytes, "NEWS_RUNTIME_REGISTRY_ANCHOR_INVENTORY_INVALID"
    )
    try:
        schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
        errors = list(Draft202012Validator(schema).iter_errors(registry))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("NEWS_RUNTIME_REGISTRY_SCHEMA_UNAVAILABLE") from exc
    _require(not errors, "NEWS_RUNTIME_REGISTRY_SCHEMA_INVALID")

    _require(
        set(classification)
        == {
            "instance_id",
            "profile",
            "state",
            "table_inventory_sha256",
            "tables",
        }
        and classification["instance_id"] == registry["instance_id"]
        and classification["profile"] == registry["profile"] == "news"
        and classification["state"] == "candidate"
        and isinstance(classification["tables"], list),
        "NEWS_RUNTIME_REGISTRY_CLASSIFICATION_INVALID",
    )
    source_rows = _parse_source_table_inventory(source_inventory_bytes)
    _require(
        classification["table_inventory_sha256"] == _sha256(source_inventory_bytes),
        "NEWS_RUNTIME_REGISTRY_CLASSIFICATION_SOURCE_PIN_MISMATCH",
    )
    runtime_rows, database_cluster = _table_inventory(runtime)
    source_joined = set()
    for database, schema_name, table_name in source_rows:
        _require(database in database_cluster, "NEWS_RUNTIME_REGISTRY_SOURCE_DATABASE_UNBOUND")
        source_joined.add((database_cluster[database], database, schema_name, table_name))
    _require(
        runtime_rows == source_joined, "NEWS_RUNTIME_REGISTRY_RUNTIME_SOURCE_INVENTORY_MISMATCH"
    )

    classification_by_table = {}
    for row in classification["tables"]:
        _require(
            isinstance(row, dict)
            and set(row)
            == {
                "database",
                "schema",
                "table",
                "proposed_class_id",
                "retention",
                "measured_total_relation_bytes",
            }
            and all(
                isinstance(row[key], str) and row[key]
                for key in (
                    "database",
                    "schema",
                    "table",
                    "proposed_class_id",
                    "retention",
                )
            )
            and row["retention"] == "preserve"
            and type(row["measured_total_relation_bytes"]) is int
            and row["measured_total_relation_bytes"] >= 0,
            "NEWS_RUNTIME_REGISTRY_CLASSIFICATION_ROW_INVALID",
        )
        key = (row["database"], row["schema"], row["table"])
        _require(
            key not in classification_by_table, "NEWS_RUNTIME_REGISTRY_CLASSIFICATION_DUPLICATE"
        )
        classification_by_table[key] = row
    source_keys = {
        (database, schema_name, table_name) for database, schema_name, table_name in source_rows
    }
    _require(
        set(classification_by_table) == source_keys,
        "NEWS_RUNTIME_REGISTRY_CLASSIFICATION_INCOMPLETE",
    )

    volumes = {row["volume_id"]: row for row in registry["volumes"]}
    _require(len(volumes) == len(registry["volumes"]), "NEWS_RUNTIME_REGISTRY_VOLUME_DUPLICATE")
    observed_volumes = _parse_volume_mount_identity(volume_mount_identity_bytes)
    by_mount = {row["mount_path"]: row for row in volumes.values()}
    _require(
        len(by_mount) == len(volumes) and set(by_mount) <= set(observed_volumes),
        "NEWS_RUNTIME_REGISTRY_VOLUME_INVENTORY_MISMATCH",
    )
    for mount_path, actual in by_mount.items():
        expected = observed_volumes[mount_path]
        _require(
            {
                key: actual[key]
                for key in (
                    "mount_path",
                    "mount_root",
                    "device",
                    "filesystem_type",
                    "filesystem_uuid",
                )
            }
            == expected,
            "NEWS_RUNTIME_REGISTRY_VOLUME_IDENTITY_MISMATCH",
        )

    db_mounts = _parse_postgres_mounts(postgres_mounts_bytes)
    db_readback = _parse_database_mount_readback(
        database_mount_readback_bytes, registry["instance_id"]
    )
    database_bindings = {}
    for row in registry["database_bindings"]:
        key = (row["cluster_id"], row["database"])
        _require(
            key not in database_bindings and row["volume_id"] in volumes,
            "NEWS_RUNTIME_REGISTRY_DATABASE_BINDING_INVALID",
        )
        mount = db_readback.get(row["container_id"])
        physical = db_mounts.get(row["container_id"])
        volume = volumes[row["volume_id"]]
        _require(
            mount is not None
            and physical is not None
            and mount["host_path"] == row["host_path"]
            and mount["source_kind"] == physical["source_kind"]
            and mount["container_path"] == physical["container_path"]
            and (physical["host_path"] is None or physical["host_path"] == mount["host_path"])
            and _under_path(row["host_path"], volume["mount_path"]),
            "NEWS_RUNTIME_REGISTRY_DATABASE_MOUNT_MISMATCH",
        )
        database_bindings[key] = row
    expected_databases = {(cluster_id, database) for cluster_id, database, _, _ in runtime_rows}
    _require(
        set(database_bindings) == expected_databases,
        "NEWS_RUNTIME_REGISTRY_DATABASE_BINDINGS_INCOMPLETE",
    )
    _require(
        {row["container_id"] for row in registry["database_bindings"]}
        == set(db_readback)
        == set(db_mounts),
        "NEWS_RUNTIME_REGISTRY_DATABASE_CONTAINERS_INCOMPLETE",
    )

    classes = {row["class_id"]: row for row in registry["data_classes"]}
    _require(len(classes) == len(registry["data_classes"]), "NEWS_RUNTIME_REGISTRY_CLASS_DUPLICATE")
    for data_class in classes.values():
        _validate_preservation_policy(data_class, "NEWS_RUNTIME_REGISTRY_CLASS_POLICY_INVALID")
        _require(
            data_class["owner"].strip()
            and data_class["class_id"].strip()
            and data_class["volume_id"] in volumes,
            "NEWS_RUNTIME_REGISTRY_CLASS_OWNER_OR_VOLUME_INVALID",
        )

    table_map = {}
    used_classes = set()
    for group in registry["table_groups"]:
        db_key = (group["cluster_id"], group["database"])
        _require(
            db_key in database_bindings and group["class_id"] in classes,
            "NEWS_RUNTIME_REGISTRY_TABLE_GROUP_UNBOUND",
        )
        data_class = classes[group["class_id"]]
        binding = database_bindings[db_key]
        _require(
            data_class["volume_id"] == binding["volume_id"],
            "NEWS_RUNTIME_REGISTRY_TABLE_VOLUME_MISMATCH",
        )
        _require(
            type(group["references"]) is list and group["references"],
            "NEWS_RUNTIME_REGISTRY_TABLE_GROUP_INVALID",
        )
        used_classes.add(group["class_id"])
        for reference in group["references"]:
            key = (
                group["cluster_id"],
                group["database"],
                *_table_key(group["database"], reference)[1:],
            )
            _require(key not in table_map, "NEWS_RUNTIME_REGISTRY_TABLE_DUPLICATE")
            classification_row = classification_by_table.get((key[1], key[2], key[3]))
            _require(
                classification_row is not None
                and classification_row["proposed_class_id"] == group["class_id"],
                "NEWS_RUNTIME_REGISTRY_TABLE_CLASS_UNKNOWN_OR_MISMATCH",
            )
            table_map[key] = group["class_id"]
    _require(set(table_map) == runtime_rows, "NEWS_RUNTIME_REGISTRY_TABLE_COVERAGE_INCOMPLETE")

    observed_anchors = _parse_filesystem_readback(filesystem_readback_bytes)
    _require(
        set(anchor_inventory) == {"schema", "anchors"}
        and anchor_inventory["schema"] == "news-ru-runtime-anchor-mount-inventory-v1"
        and isinstance(anchor_inventory["anchors"], list),
        "NEWS_RUNTIME_REGISTRY_ANCHOR_INVENTORY_INVALID",
    )
    mount_rows = {}
    for row in anchor_inventory["anchors"]:
        _require(
            isinstance(row, dict)
            and set(row)
            == {
                "reference",
                "container_id",
                "container_path",
                "host_path",
                "volume_id",
                "device",
            }
            and isinstance(row["reference"], str)
            and row["reference"]
            and isinstance(row["container_id"], str)
            and row["container_id"]
            and _absolute_path(row["container_path"])
            and _absolute_path(row["host_path"])
            and isinstance(row["volume_id"], str)
            and row["volume_id"] in volumes
            and isinstance(row["device"], str)
            and _DEVICE.fullmatch(row["device"]),
            "NEWS_RUNTIME_REGISTRY_ANCHOR_INVENTORY_INVALID",
        )
        _require(row["reference"] not in mount_rows, "NEWS_RUNTIME_REGISTRY_ANCHOR_DUPLICATE")
        volume = volumes[row["volume_id"]]
        _require(
            row["device"] == volume["device"]
            and _under_path(row["host_path"], volume["mount_path"]),
            "NEWS_RUNTIME_REGISTRY_ANCHOR_MOUNT_MISMATCH",
        )
        mount_rows[row["reference"]] = row

    anchors = {row["reference"]: row for row in registry["filesystem_anchors"]}
    _require(
        len(anchors) == len(registry["filesystem_anchors"])
        and set(anchors) == observed_anchors == set(mount_rows),
        "NEWS_RUNTIME_REGISTRY_FILESYSTEM_COVERAGE_INCOMPLETE",
    )
    for reference, anchor in anchors.items():
        _require(
            anchor["class_id"] in classes and anchor["volume_id"] in volumes,
            "NEWS_RUNTIME_REGISTRY_FILESYSTEM_CLASS_UNKNOWN",
        )
        _validate_preservation_policy(anchor, "NEWS_RUNTIME_REGISTRY_FILESYSTEM_POLICY_INVALID")
        data_class = classes[anchor["class_id"]]
        mount = mount_rows[reference]
        _require(
            anchor["volume_id"] == mount["volume_id"]
            and anchor["container_id"] == mount["container_id"]
            and anchor["container_path"] == mount["container_path"]
            and anchor["host_path"] == mount["host_path"]
            and data_class["volume_id"] == anchor["volume_id"],
            "NEWS_RUNTIME_REGISTRY_FILESYSTEM_MOUNT_MISMATCH",
        )
        used_classes.add(anchor["class_id"])
    _require(used_classes == set(classes), "NEWS_RUNTIME_REGISTRY_UNUSED_CLASS")

    return {
        "schema": "news-ru-production-runtime-data-registry-verification-v1",
        "instance_id": registry["instance_id"],
        "reference_bytes_sha256": reference_hashes,
        "reference_pins": "matched",
        "inventory_cross_reference": "exact_match",
        "database_cluster_mount_binding": "registry_declared_only",
        "table_count": len(runtime_rows),
        "database_count": len(database_bindings),
        "filesystem_anchor_count": len(anchors),
        "coverage": "exact_within_declared_scope",
        "coverage_scope": ["postgres_tables", "declared_filesystem_anchors"],
        "scope_exclusions": [
            "host_docker_data_root",
            "containerd",
            "checkpoint_archive",
            "temporary_host_paths",
        ],
        "inventory_evidence_provenance": "not_authenticated_by_this_check",
        "production_approval": "not_provided",
        "authorization": "none",
    }
