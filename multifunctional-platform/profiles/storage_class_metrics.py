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
from storage_governance_runtime import validate_runtime_policy
from storage_postgres_metrics import collect_relation_bytes
from storage_snapshot_producer import _verify
from storage_snapshot_publish import _postgres_connector, _read_bytes
from storage_volume_metrics import _absolute_path, _validated_targets


def collect_class_bytes(policy: dict, config: dict, bindings: object, keys: Path) -> dict[str, int]:
    """Return all class totals or fail without publishing partial budgets."""
    volumes = _validated_targets({"schema": "storage-volume-layout-v1", "volumes": config["components"]["volumes"]})
    expected_volumes = {item["volume_id"]: (item["mount_path"], set(item["consumers"])) for item in policy["volumes"]}
    if {key: (item["mount_path"], set(item["consumers"])) for key, item in volumes.items()} != expected_volumes:
        raise ValueError("STORAGE_CLASS_VOLUME_SCOPE_MISMATCH")
    if (type(config["budget_seconds"]) is not int or not 1 <= config["budget_seconds"] <= 300
            or type(config["max_entries"]) is not int or not 1 <= config["max_entries"] <= 1_000_000):
        raise ValueError("STORAGE_CLASS_CONFIG_INVALID")
    if (not isinstance(bindings, dict) or set(bindings) != {"schema", "tables"}
            or bindings["schema"] != "storage-class-tables-v1" or not isinstance(bindings["tables"], list)):
        raise ValueError("STORAGE_CLASS_TABLE_BINDINGS_INVALID")

    tables = {location["reference"] for data_class in policy["data_classes"]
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
    for data_class in policy["data_classes"]:
        visited: set[tuple[int, int]] = set()
        total_bytes = 0
        locations = {(item["kind"], item["reference"]) for item in data_class["locations"]}
        for kind, reference in sorted(locations):
            if kind == "table":
                total_bytes += relation_bytes[reference]
                continue
            if not _absolute_path(reference):
                raise ValueError("STORAGE_CLASS_PATH_INVALID")
            candidates = [target for target in volumes.values()
                          if reference == target["mount_path"] or reference.startswith(target["mount_path"].rstrip("/") + "/")]
            if not candidates:
                raise ValueError("STORAGE_CLASS_PATH_UNBOUND")
            owned = max(candidates, key=lambda target: len(target["mount_path"]))
            allocated, _ = _measure_component(reference, owned, config["max_entries"], deadline, visited_inodes=visited)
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
        if not isinstance(config, dict) or config.get("schema") != "storage-collector-config-v1":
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
