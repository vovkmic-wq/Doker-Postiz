"""Measure every declared table and directory in a D11 class budget."""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time

import psycopg
from cryptography.hazmat.primitives import serialization

from storage_admission import _input_directory, _read_only_json
from storage_component_metrics import _measure_component
from storage_governance import _REQUIRED_COMPONENTS
from storage_governance_runtime import validate_runtime_policy
from storage_postgres_metrics import collect_relation_bytes
from storage_snapshot_producer import _verify
from storage_snapshot_publish import _collect_policy_bound_volumes, _postgres_connector, _read_bytes
from storage_volume_metrics import _absolute_path, _validated_targets, _verified_mount


def _under_path(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _component_scan_aliases(layout: object, volumes: dict[str, dict], *, class_paths: bool = False) -> list[dict]:
    """Validate v2 path aliases; v1 remains the original direct-volume contract."""
    if not isinstance(layout, dict):
        raise ValueError("STORAGE_CLASS_CONFIG_INVALID")
    schema = layout.get("schema", "storage-component-layout-v1")
    if schema == "storage-component-layout-v1":
        if "schema" in layout and (
            set(layout) != {"schema", "volumes", "components"}
            or not isinstance(layout["components"], list)
            or any(not isinstance(row, dict) or set(row) != {"component_id", "volume_id", "path"}
                   for row in layout["components"])
        ):
            raise ValueError("STORAGE_CLASS_COMPONENT_LAYOUT_INVALID")
        return []
    if (schema != "storage-component-layout-v2" or set(layout) != {"schema", "volumes", "components"}
            or not isinstance(layout["components"], list)
            or not 1 <= len(layout["components"]) <= (256 if class_paths else 9)):
        raise ValueError("STORAGE_CLASS_COMPONENT_LAYOUT_INVALID")

    aliases = []
    seen_components = set()
    base_fields = {"component_id", "volume_id", "path"}
    for row in layout["components"]:
        if (not isinstance(row, dict)
                or frozenset(row) not in {frozenset(base_fields), frozenset(base_fields | {"scan_mount"})}
                or not isinstance(row["component_id"], str)
                or not class_paths and row["component_id"] not in _REQUIRED_COMPONENTS
                or row["component_id"] in seen_components
                or not isinstance(row["volume_id"], str) or row["volume_id"] not in volumes
                or not _absolute_path(row["path"])):
            raise ValueError("STORAGE_CLASS_COMPONENT_LAYOUT_INVALID")
        seen_components.add(row["component_id"])
        if "scan_mount" not in row:
            continue
        scan = row["scan_mount"]
        required_scan_fields = {"mount_path", "mount_root", "device", "policy_root", "read_only"}
        if (not isinstance(scan, dict) or set(scan) != required_scan_fields
                or not all(_absolute_path(scan[field]) for field in ("mount_path", "mount_root", "policy_root"))
                or scan["read_only"] is not True
                or scan["device"] != volumes[row["volume_id"]]["device"]
                or not _under_path(row["path"], scan["mount_path"])):
            raise ValueError("STORAGE_CLASS_SCAN_BINDING_INVALID")
        owner = volumes[row["volume_id"]]
        target = {
            **owner, "mount_path": scan["mount_path"], "mount_root": scan["mount_root"],
            "device": scan["device"], "read_only": True,
        }
        aliases.append({
            "component_id": row["component_id"], "volume_id": row["volume_id"],
            "policy_root": scan["policy_root"], "scan_path": row["path"],
            "owner_target": owner, "scan_target": target,
        })
    return aliases


def _resolve_class_path(reference: str, volumes: dict[str, dict], aliases: list[dict]) -> dict:
    matching = [alias for alias in aliases if _under_path(reference, alias["policy_root"])]
    if matching:
        longest = max(len(alias["policy_root"]) for alias in matching)
        specific = [alias for alias in matching if len(alias["policy_root"]) == longest]
        if len(specific) != 1:
            raise ValueError("STORAGE_CLASS_SCAN_BINDING_AMBIGUOUS")
        alias = specific[0]
        suffix = reference[len(alias["policy_root"]):].lstrip("/")
        path = alias["scan_path"] if not suffix else alias["scan_path"].rstrip("/") + "/" + suffix
        return {"path": path, "target": alias["scan_target"], "alias": alias}

    candidates = [target for target in volumes.values() if _under_path(reference, target["mount_path"])]
    if not candidates:
        raise ValueError("STORAGE_CLASS_PATH_UNBOUND")
    owned = max(candidates, key=lambda target: len(target["mount_path"]))
    return {"path": reference, "target": owned, "alias": None}


def collect_class_bytes(policy: dict, config: dict, bindings: object, keys: Path) -> dict[str, int]:
    """Return all class totals or fail without publishing partial budgets."""
    volumes = _validated_targets({"schema": "storage-volume-layout-v1", "volumes": config["components"]["volumes"]})
    expected_volumes = {item["volume_id"]: (item["mount_path"], set(item["consumers"])) for item in policy["volumes"]}
    scope_rows = volumes.values()
    if config.get("schema") == "storage-collector-config-v2":
        if (policy.get("instance_id"), policy.get("profile")) != ("news-ru-production-vm113", "news"):
            raise ValueError("STORAGE_CLASS_CONFIG_INVALID")
        scope_rows = _collect_policy_bound_volumes(config, host_docker_enabled=True)
    if {item["volume_id"]: (item["mount_path"], set(item["consumers"])) for item in scope_rows} != expected_volumes:
        raise ValueError("STORAGE_CLASS_VOLUME_SCOPE_MISMATCH")
    if (type(config["budget_seconds"]) is not int or not 1 <= config["budget_seconds"] <= 300
            or type(config["max_entries"]) is not int or not 1 <= config["max_entries"] <= 1_000_000):
        raise ValueError("STORAGE_CLASS_CONFIG_INVALID")
    if not isinstance(bindings, dict) or not isinstance(bindings.get("tables"), list):
        raise ValueError("STORAGE_CLASS_TABLE_BINDINGS_INVALID")

    data_classes = policy.get("data_classes")
    if not isinstance(data_classes, list):
        raise ValueError("STORAGE_CLASS_POLICY_INVALID")
    path_references = {
        location["reference"] for data_class in data_classes for location in data_class["locations"]
        if location["kind"] == "path"
    }
    if bindings.get("schema") == "storage-class-tables-v1" and set(bindings) == {"schema", "tables"}:
        aliases = _component_scan_aliases(config["components"], volumes)
    elif (bindings.get("schema") == "storage-class-tables-v2"
          and set(bindings) == {"schema", "tables", "path_aliases"}
          and config.get("schema") == "storage-collector-config-v2"):
        paths = bindings["path_aliases"]
        if (not isinstance(paths, list) or len(paths) != len(path_references)
                or any(not isinstance(row, dict) or set(row) != {"volume_id", "path", "scan_mount"}
                       or not isinstance(row["scan_mount"], dict)
                       or not isinstance(row["scan_mount"].get("policy_root"), str) for row in paths)):
            raise ValueError("STORAGE_CLASS_SCAN_BINDING_INVALID")
        rows = [{"component_id": row["scan_mount"]["policy_root"], **row} for row in paths]
        aliases = _component_scan_aliases({**config["components"], "components": rows}, volumes, class_paths=True)
        if {alias["policy_root"] for alias in aliases} != path_references:
            raise ValueError("STORAGE_CLASS_SCAN_BINDING_INVALID")
        for alias in aliases:
            owner = next(volume for volume in policy["volumes"] if volume["volume_id"] == alias["volume_id"])
            if not _under_path(alias["policy_root"], owner["mount_path"]):
                raise ValueError("STORAGE_CLASS_SCAN_BINDING_INVALID")
    else:
        raise ValueError("STORAGE_CLASS_TABLE_BINDINGS_INVALID")
    path_plans = {}
    for reference in path_references:
        if not _absolute_path(reference):
            raise ValueError("STORAGE_CLASS_PATH_INVALID")
        path_plans[reference] = _resolve_class_path(reference, volumes, aliases)
    verified_aliases = {}
    for plan in path_plans.values():
        alias = plan["alias"]
        if alias is None or alias["component_id"] in verified_aliases:
            continue
        # Fail before any PostgreSQL or directory size query if a bind or its
        # owner is stale, on a different device, or no longer read-only.
        with _verified_mount(alias["owner_target"]):
            pass
        with _verified_mount(alias["scan_target"]):
            pass
        verified_aliases[alias["component_id"]] = alias

    tables = {location["reference"] for data_class in data_classes
              for location in data_class["locations"] if location["kind"] == "table"}
    by_database: dict[tuple[str, str], list[str]] = defaultdict(list)
    declared = set()
    targets = config["postgres"]
    if (not isinstance(targets, list) or not 1 <= len(targets) <= 64
            or any(not isinstance(item, dict) or not isinstance(item.get("cluster_id"), str) for item in targets)):
        raise ValueError("STORAGE_CLASS_CONFIG_INVALID")
    clusters = {item["cluster_id"]: item for item in targets}
    if len(clusters) != len(targets):
        raise ValueError("STORAGE_CLASS_CONFIG_INVALID")
    for row in bindings["tables"]:
        if (not isinstance(row, dict) or set(row) != {"reference", "cluster_id", "database"}
                or any(not isinstance(value, str) for value in row.values())
                or row["reference"] not in tables or row["reference"] in declared
                or row["cluster_id"] not in clusters
                or not isinstance(clusters[row["cluster_id"]].get("databases"), list)
                or row["database"] not in clusters[row["cluster_id"]]["databases"]):
            raise ValueError("STORAGE_CLASS_TABLE_BINDINGS_INVALID")
        declared.add(row["reference"])
        by_database[row["cluster_id"], row["database"]].append(row["reference"])
    if declared != tables:
        raise ValueError("STORAGE_CLASS_TABLE_BINDINGS_INCOMPLETE")

    deadline = time.monotonic() + config["budget_seconds"]
    relation_bytes = {}
    for (cluster_id, database), references in by_database.items():
        target = clusters[cluster_id]
        relation_bytes.update(collect_relation_bytes(
            system_identifier=target["system_identifier"], role=target["role"], database=database,
            references=references, connect=_postgres_connector(target, keys), deadline=deadline,
        ))

    result = {}
    for data_class in data_classes:
        visited: set[tuple[int, int]] = set()
        total_bytes = 0
        locations = {(item["kind"], item["reference"]) for item in data_class["locations"]}
        for kind, reference in sorted(locations):
            if kind == "table":
                total_bytes += relation_bytes[reference]
                continue
            plan = path_plans[reference]
            allocated, _ = _measure_component(
                plan["path"], plan["target"], config["max_entries"], deadline, visited_inodes=visited,
            )
            total_bytes += allocated
        result[data_class["class_id"]] = total_bytes
    if time.monotonic() >= deadline:
        raise ValueError("STORAGE_CLASS_BUDGET_EXPIRED")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "keys", "policy-pin", "policy-key-id", "tables-pin"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args(argv)
    if not sys.platform.startswith("linux"):
        print("STORAGE_CLASS_LINUX_REQUIRED", file=sys.stderr)
        return 2
    try:
        inputs, keys = (_input_directory({"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": path})
                        for path in (args.inputs, args.keys))
        if inputs.is_relative_to(keys) or keys.is_relative_to(inputs):
            raise ValueError("STORAGE_CLASS_INPUT_SCOPE_INVALID")
        observed = datetime.now(timezone.utc)
        policy, pin = _read_only_json(inputs, "policy.json")
        if pin != args.policy_pin:
            raise ValueError("STORAGE_CLASS_POLICY_PIN_MISMATCH")
        key = serialization.load_pem_public_key(_read_bytes(keys / "policy.pub.pem", 4096))
        _verify(policy, key, args.policy_key_id, "STORAGE_CLASS_POLICY_SIGNATURE_INVALID")
        validate_runtime_policy(policy, now=observed)
        config, config_pin = _read_only_json(inputs, "collector.json")
        if config_pin != policy["measurement_evidence"]["observer_config_sha256"]:
            raise ValueError("STORAGE_CLASS_CONFIG_PIN_MISMATCH")
        if not isinstance(config, dict) or config.get("schema") not in {
                "storage-collector-config-v1", "storage-collector-config-v2"}:
            raise ValueError("STORAGE_CLASS_CONFIG_INVALID")
        bindings, tables_pin = _read_only_json(inputs, "class-tables.json")
        if tables_pin != args.tables_pin:
            raise ValueError("STORAGE_CLASS_TABLES_PIN_MISMATCH")
        totals = collect_class_bytes(policy, config, bindings, keys)
        finished = datetime.now(timezone.utc)
        validate_runtime_policy(policy, now=finished)
        if not 0 <= (finished - observed).total_seconds() <= policy["metric_max_age_seconds"]:
            raise ValueError("STORAGE_CLASS_BUDGET_EXPIRED")
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, psycopg.Error) as exc:
        message = str(exc)
        print(message if re.fullmatch(r"STORAGE_[A-Z0-9_]+", message) else "STORAGE_CLASS_METRIC_UNAVAILABLE", file=sys.stderr)
        return 2
    print(json.dumps({"instance_id": policy["instance_id"], "profile": policy["profile"], "policy_sha256": pin,
                      "observed_at": observed.isoformat().replace("+00:00", "Z"), "data_class_bytes": totals}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
