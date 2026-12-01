"""Combine scoped class measurements with read-only readiness observations."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit

import httpx
import psycopg
from cryptography.hazmat.primitives import serialization
from max_postiz_agent.config import AgentError, parse_json

from storage_admission import _input_directory, _read_only_json
from storage_governance_runtime import _time, validate_runtime_policy
from storage_postgres_metrics import _NAME, _require_observer_session
from storage_snapshot_producer import _verify
from storage_snapshot_publish import _postgres_connector, _read_bytes


_PLAN_FIELDS = {"schema", "instance_id", "profile", "cluster_id", "database", "journal_role",
                "journal_relations", "job_api", "artifact_store"}
_CLASS_FIELDS = {"instance_id", "profile", "policy_sha256", "observed_at", "data_class_bytes"}
_JOURNAL = """
SELECT relation.relpersistence = 'p'
   AND pg_catalog.has_table_privilege(writer.rolname, relation.oid, 'INSERT')
   AND pg_catalog.current_setting('fsync') = 'on'
FROM pg_catalog.pg_class AS relation
JOIN pg_catalog.pg_namespace AS namespace ON namespace.oid = relation.relnamespace
JOIN pg_catalog.pg_roles AS writer ON writer.rolname = %s
WHERE namespace.nspname = %s AND relation.relname = %s AND relation.relkind = 'r'
"""


def _health_url(value: object, path: str) -> str:
    if not isinstance(value, str) or any(ord(char) <= 32 for char in value):
        raise ValueError("STORAGE_APPLICATION_URL_INVALID")
    parsed = urlsplit(value)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.path != path
            or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment
            or parsed.port is None):
        raise ValueError("STORAGE_APPLICATION_URL_INVALID")
    return value


def _http_ready(client: httpx.Client, url: str, expected: dict) -> bool:
    deadline = time.monotonic() + 3
    try:
        with client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as response:
            if response.status_code != 200 or response.headers.get("content-encoding", "identity") != "identity":
                return False
            data = bytearray()
            for block in response.iter_raw():
                data.extend(block)
                if len(data) > 4096 or time.monotonic() >= deadline:
                    return False
        if time.monotonic() >= deadline:
            return False
        observed = parse_json(data.decode("utf-8"))
        return isinstance(observed, dict) and all(observed.get(key) == value for key, value in expected.items())
    except (httpx.HTTPError, AgentError, ValueError):
        return False


def _database_ready(plan: dict, config: dict, keys: Path) -> tuple[bool, bool]:
    candidates = [target for target in config["postgres"] if target["cluster_id"] == plan["cluster_id"]]
    if len(candidates) != 1 or plan["database"] not in candidates[0]["databases"]:
        raise ValueError("STORAGE_APPLICATION_DATABASE_SCOPE_INVALID")
    target = candidates[0]
    writer, relations = plan["journal_role"], plan["journal_relations"]
    if (not isinstance(writer, str) or not _NAME.fullmatch(writer)
            or not isinstance(relations, list) or not 1 <= len(relations) <= 16
            or any(not isinstance(item, str) for item in relations) or len(set(relations)) != len(relations)):
        raise ValueError("STORAGE_APPLICATION_JOURNAL_PLAN_INVALID")
    parts = [relation.split(".") for relation in relations]
    if any(len(pair) != 2 or not all(_NAME.fullmatch(item) for item in pair) for pair in parts):
        raise ValueError("STORAGE_APPLICATION_JOURNAL_PLAN_INVALID")
    database_ready = False
    try:
        connect = _postgres_connector(target, keys)
        with connect(plan["database"]) as connection, connection.cursor() as cursor:
            _require_observer_session(cursor, role=target["role"], database=plan["database"],
                                      system_identifier=target["system_identifier"])
            database_ready = True
            for namespace, relation in parts:
                cursor.execute(_JOURNAL, (writer, namespace, relation))
                if cursor.fetchone() != (True,):
                    return True, False
    except psycopg.Error:
        return database_ready, False
    return True, True


def collect_application_evidence(
    *, policy: dict, pin: str, classes: dict, plan: dict, config: dict, keys: Path,
    clock=lambda: datetime.now(timezone.utc),
) -> dict:
    started = clock()
    if (not isinstance(plan, dict) or set(plan) != _PLAN_FIELDS or plan["schema"] != "storage-readiness-plan-v1"
            or (plan["instance_id"], plan["profile"]) != (policy["instance_id"], policy["profile"])):
        raise ValueError("STORAGE_APPLICATION_PLAN_SCOPE_INVALID")
    if (not isinstance(classes, dict) or set(classes) != _CLASS_FIELDS
            or (classes["instance_id"], classes["profile"], classes["policy_sha256"])
            != (policy["instance_id"], policy["profile"], pin)
            or not isinstance(classes["data_class_bytes"], dict)
            or set(classes["data_class_bytes"]) != {item["class_id"] for item in policy["data_classes"]}
            or any(type(value) is not int or value < 0 for value in classes["data_class_bytes"].values())):
        raise ValueError("STORAGE_APPLICATION_CLASS_SCOPE_INVALID")
    observed = _time(classes["observed_at"], "STORAGE_APPLICATION_TIME_INVALID")
    maximum_age = policy["metric_max_age_seconds"]
    if not 0 <= (started - observed).total_seconds() <= maximum_age:
        raise ValueError("STORAGE_APPLICATION_TIME_INVALID")

    if policy["profile"] == "recipes":
        job_url, expected = _health_url(plan["job_api"], "/health/ready"), {"state": "ready"}
    else:
        job_url = _health_url(plan["job_api"], "/health")
        expected = {"status": "ready", "version": "0.15.28", "interface": "postiz_only", "worker_mode": "api_only"}
    artifact_url = _health_url(plan["artifact_store"], "/health/ready")
    database, journal = _database_ready(plan, config, keys)
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=3) as client:
        job = _http_ready(client, job_url, expected)
        artifact = _http_ready(client, artifact_url, {"state": "ready"})
    finished = clock()
    if finished < started or (finished - observed).total_seconds() > maximum_age:
        raise ValueError("STORAGE_APPLICATION_TIME_INVALID")
    validate_runtime_policy(policy, now=finished)
    services = {"editorial_db": database, "durable_attempt_journal": journal, "job_api": job, "artifact_store": artifact}
    return {**classes, "schema": "storage-application-evidence-v1",
            "critical_services": {name: "ready" if state else "not_ready" for name, state in services.items()}}


def _pinned_json(directory: Path, name: str, pin: str, reason: str) -> dict:
    value, digest = _read_only_json(directory, name)
    if digest != pin:
        raise ValueError(reason)
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "keys", "policy-pin", "policy-key-id", "classes-pin", "readiness-plan-pin"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args(argv)
    if not sys.platform.startswith("linux"):
        print("STORAGE_APPLICATION_LINUX_REQUIRED", file=sys.stderr)
        return 2
    try:
        inputs, keys = (_input_directory({"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": path})
                        for path in (args.inputs, args.keys))
        if inputs.is_relative_to(keys) or keys.is_relative_to(inputs):
            raise ValueError("STORAGE_APPLICATION_INPUT_SCOPE_INVALID")
        policy = _pinned_json(inputs, "policy.json", args.policy_pin, "STORAGE_APPLICATION_POLICY_PIN_MISMATCH")
        public = serialization.load_pem_public_key(_read_bytes(keys / "policy.pub.pem", 4096))
        _verify(policy, public, args.policy_key_id, "STORAGE_APPLICATION_POLICY_SIGNATURE_INVALID")
        validate_runtime_policy(policy)
        config = _pinned_json(inputs, "collector.json", policy["measurement_evidence"]["observer_config_sha256"],
                              "STORAGE_APPLICATION_CONFIG_PIN_MISMATCH")
        classes = _pinned_json(inputs, "class-metrics.json", args.classes_pin, "STORAGE_APPLICATION_CLASS_PIN_MISMATCH")
        plan = _pinned_json(inputs, "readiness-plan.json", args.readiness_plan_pin, "STORAGE_APPLICATION_PLAN_PIN_MISMATCH")
        evidence = collect_application_evidence(policy=policy, pin=args.policy_pin, classes=classes, plan=plan,
                                                config=config, keys=keys)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        message = str(exc)
        print(message if re.fullmatch(r"STORAGE_[A-Z0-9_]+", message) else "STORAGE_APPLICATION_FAILED", file=sys.stderr)
        return 2
    print(json.dumps(evidence, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
