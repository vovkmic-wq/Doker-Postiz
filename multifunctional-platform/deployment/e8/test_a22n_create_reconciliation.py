"""Offline fake-artifact tests for candidate-only A22-N reconciliation."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json

import pytest

import a22n_create_reconciliation as reconcile
import test_a22n_canonical_prestart as canonical_fixture


def _bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _fixture():
    compose, _, lock, _ = canonical_fixture.canonical_fixture()
    compose_bytes = _bytes(compose)
    source_path = lock["compose_inputs"][0]["path"]
    source_bytes = b"synthetic compose source input"
    lock["compose_inputs"][0]["sha256"] = _digest(source_bytes)
    lock_bytes = _bytes(lock)

    net_ids = {key: f"{i:064x}" for i, key in enumerate(lock["networks"], start=101)}
    vol_ids = {key: f"{i:064x}" for i, key in enumerate(lock["volumes"], start=201)}
    networks = {
        key: {"name": f"{lock['project_name']}_{key}", "id": net_ids[key]}
        for key in lock["networks"]
    }
    volumes = {
        key: {"name": f"{lock['project_name']}_{key}", "identity_sha256": vol_ids[key]}
        for key in lock["volumes"]
    }
    source_hashes = {source_path: _digest(source_bytes)}
    service_labels = {
        name: {
            "com.docker.compose.project": lock["project_name"],
            "com.docker.compose.service": name,
            "com.docker.compose.config-hash": f"{i:064x}",
            "fixture-label": "pinned-value",
        }
        for i, name in enumerate(lock["services"], 301)
    }
    network_labels = {
        key: {"com.docker.compose.project": lock["project_name"],
              "com.docker.compose.network": key, "fixture-label": "pinned-value"}
        for key in lock["networks"]
    }
    volume_labels = {
        key: {"com.docker.compose.project": lock["project_name"],
              "com.docker.compose.volume": key, "fixture-label": "pinned-value"}
        for key in lock["volumes"]
    }
    runtime_receipt = {
        "schema_version": "a22n-postcreate-expected-v1",
        "project_name": lock["project_name"],
        "compose_sha256": lock["canonical_compose_sha256"],
        "service_config_hashes": {name: f"{i:064x}" for i, name in enumerate(lock["services"], 301)},
        "service_labels": service_labels,
        "network_labels": network_labels,
        "volume_labels": volume_labels,
        "networks": networks,
        "volumes": volumes,
        "source_inputs_sha256": source_hashes,
    }
    containers = []
    for index, (service, pin) in enumerate(lock["services"].items(), start=1):
        network_rows = []
        for policy in pin["effective_config"]["networks"]:
            key = policy["name"]
            network_rows.append({
                "key": key, "name": networks[key]["name"], "network_id": net_ids[key],
                "aliases": policy["aliases"], "ipv4_address": policy["ipv4_address"],
                "ipv6_address": policy["ipv6_address"],
            })
        mounts = []
        for policy in pin["effective_config"]["mounts"]:
            source = policy.get("source", "")
            volume_key = source if policy["type"] == "volume" else None
            mounts.append({
                "type": policy["type"],
                "source": volumes[volume_key]["name"] if volume_key else source,
                "target": policy["target"], "read_only": policy["read_only"],
                "source_key": volume_key,
                "volume_identity_sha256": vol_ids[volume_key] if volume_key else None,
                "source_sha256": policy.get("source_sha256"),
            })
        containers.append({
            "id": f"{index:064x}", "service": service,
            "project_name": lock["project_name"], "state": "created", "running": False,
            "image_id": pin["image_id"],
            "labels": {
                **service_labels[service],
            },
            "effective_config": deepcopy(pin["effective_config"]),
            "networks": network_rows, "mounts": mounts,
        })
    observation = {
        "schema_version": "a22n-postcreate-observation-v1",
        "project_name": lock["project_name"],
        "containers": containers,
        "networks": [
            {"key": key, "id": net_ids[key], "name": networks[key]["name"],
             "driver": item["driver"] or "bridge", "internal": item["internal"],
             "ipam_subnets": item["ipam_subnets"], "labels": network_labels[key]}
            for key, item in lock["networks"].items()
        ],
        "volumes": [
            {"key": key, "identity_sha256": vol_ids[key], "name": volumes[key]["name"],
             "driver": item["driver"] or "local", "options": item["options"],
             "labels": volume_labels[key]}
            for key, item in lock["volumes"].items()
        ],
    }
    runtime_receipt_bytes = _bytes(runtime_receipt)
    return {
        "lock": lock, "lock_bytes": lock_bytes, "compose_bytes": compose_bytes,
        "runtime_receipt": runtime_receipt, "runtime_receipt_bytes": runtime_receipt_bytes,
        "source_inputs": {source_path: source_bytes}, "observation": observation,
        "observation_bytes": _bytes(observation),
    }


def _run(data, **options):
    return reconcile.reconcile_postcreate(
        data["observation_bytes"], lock_bytes=data["lock_bytes"],
        expected_lock_sha256=_digest(data["lock_bytes"]), compose_bytes=data["compose_bytes"],
        runtime_receipt_bytes=data["runtime_receipt_bytes"],
        expected_runtime_receipt_sha256=_digest(data["runtime_receipt_bytes"]),
        source_inputs=data["source_inputs"],
        **options,
    )


def _refresh(data):
    data["observation_bytes"] = _bytes(data["observation"])


def test_reconciles_exact_created_stopped_inventory_as_candidate_only():
    result = _run(_fixture())
    assert result["status"] == "reconciled_candidate_only"
    assert result["authorization"] is False
    assert len(result["container_ids"]) == len(result["network_ids"]) + 12


@pytest.mark.parametrize("changed", [
    None, "vmid", "boot_id", "daemon_id", "socket_inode", "socket_peer_uid", "port", "privileged", "network", "device",
])
def test_vm113_reconciliation_requires_original_docker_identity(changed):
    data = _fixture()
    identity = {
        "vmid": 113, "boot_id": "boot", "daemon_id": "docker", "socket_device": 25,
        "socket_inode": 3, "socket_peer_pid": 123, "socket_peer_uid": 0, "socket_peer_gid": 0,
    }
    observed = dict(identity)
    if changed in identity:
        observed[changed] = False if changed == "socket_peer_uid" else "different"
    containers = data["observation"]["containers"]
    ids_by_service = {row["service"]: row["id"] for row in containers}
    for row in containers:
        effective = row["effective_config"]
        mode = effective["network_mode"]
        if mode is None:
            mode = row["networks"][0]["name"]
        elif mode.startswith("service:"):
            mode = "container:" + ids_by_service[mode.removeprefix("service:")]
        row["security"] = {
            **effective["security"], "network_mode": mode, "has_port_bindings": False, "device_requests": [],
        }
    if changed == "port":
        containers[0]["security"]["has_port_bindings"] = True
    elif changed == "privileged":
        containers[0]["security"]["privileged"] = True
    elif changed == "network":
        containers[0]["security"]["network_mode"] = "host"
    elif changed == "device":
        containers[0]["security"]["device_requests"] = [{"Count": -1}]
    data["observation"].update(schema_version="a22n-postcreate-observation-v2", runtime=observed)
    _refresh(data)
    if changed:
        expected = "RUNTIME" if changed in identity else "SECURITY"
        with pytest.raises(reconcile.ReconciliationError, match=f"A22N_RECON_VM113_{expected}_MISMATCH"):
            _run(data, expected_vm113_identity=identity)
    else:
        result = _run(data, expected_vm113_identity=identity)
        assert result["runtime"] == identity
        assert result["authorization"] is False
        with pytest.raises(reconcile.ReconciliationError, match="A22N_RECON_OBSERVATION_INVALID"):
            _run(data)


@pytest.mark.parametrize("mutation,code", [
    ("missing", "A22N_RECON_SERVICE_INVENTORY_MISMATCH"),
    ("extra", "A22N_RECON_SERVICE_INVENTORY_MISMATCH"),
    ("duplicate", "A22N_RECON_CONTAINER_INVENTORY_INVALID"),
    ("running", "A22N_RECON_CONTAINER_NOT_CREATED_STOPPED"),
    ("running_integer", "A22N_RECON_CONTAINER_NOT_CREATED_STOPPED"),
    ("exited", "A22N_RECON_CONTAINER_NOT_CREATED_STOPPED"),
    ("unknown", "A22N_RECON_CONTAINER_NOT_CREATED_STOPPED"),
    ("wrong_state_type", "A22N_RECON_CONTAINER_NOT_CREATED_STOPPED"),
    ("wrong_image", "A22N_RECON_IMAGE_ID_MISMATCH"),
    ("wrong_label", "A22N_RECON_COMPOSE_LABEL_MISMATCH"),
    ("extra_label", "A22N_RECON_COMPOSE_LABEL_MISMATCH"),
    ("extra_network_label", "A22N_RECON_NETWORK_MISMATCH"),
    ("extra_volume_label", "A22N_RECON_VOLUME_MISMATCH"),
    ("wrong_network", "A22N_RECON_NETWORK_ATTACHMENTS_MISMATCH"),
    ("extra_network", "A22N_RECON_NETWORK_ATTACHMENTS_INVALID"),
    ("wrong_mount", "A22N_RECON_MOUNT_POLICY_MISMATCH"),
    ("read_only_integer", "A22N_RECON_MOUNT_INVALID"),
    ("wrong_bind_source_hash", "A22N_RECON_MOUNT_POLICY_MISMATCH"),
    ("wrong_volume_identity", "A22N_RECON_VOLUME_IDENTITY_MISMATCH"),
    ("wrong_volume_key", "A22N_RECON_VOLUME_IDENTITY_MISMATCH"),
    ("wrong_network_id", "A22N_RECON_NETWORK_ATTACHMENTS_MISMATCH"),
    ("wrong_network_topology", "A22N_RECON_NETWORK_MISMATCH"),
    ("internal_integer", "A22N_RECON_NETWORK_INVALID"),
    ("wrong_volume_topology", "A22N_RECON_VOLUME_MISMATCH"),
    ("foreign_network_collision", "A22N_RECON_NETWORK_MISMATCH"),
    ("foreign_volume_collision", "A22N_RECON_VOLUME_MISMATCH"),
])
def test_rejects_runtime_inventory_mismatches(mutation, code):
    data = _fixture()
    containers = data["observation"]["containers"]
    first = containers[0]
    if mutation == "missing":
        containers.pop()
    elif mutation == "extra":
        extra = deepcopy(first)
        extra["service"] = "unexpected-service"
        containers.append(extra)
    elif mutation == "duplicate":
        containers.append(deepcopy(first))
    elif mutation == "running":
        first["running"] = True
    elif mutation == "running_integer":
        first["running"] = 0
    elif mutation == "exited":
        first["state"] = "exited"
    elif mutation == "unknown":
        first["state"] = "unknown"
    elif mutation == "wrong_state_type":
        first["state"] = 0
    elif mutation == "wrong_image":
        first["image_id"] = "sha256:" + "f" * 64
    elif mutation == "wrong_label":
        first["labels"]["com.docker.compose.config-hash"] = "f" * 64
    elif mutation == "extra_label":
        first["labels"]["unreviewed"] = "value"
    elif mutation == "extra_network_label":
        data["observation"]["networks"][0]["labels"]["unreviewed"] = "value"
    elif mutation == "extra_volume_label":
        data["observation"]["volumes"][0]["labels"]["unreviewed"] = "value"
    elif mutation == "wrong_network":
        first["networks"][0]["name"] = "unexpected-network"
    elif mutation == "extra_network":
        first["networks"].append(deepcopy(first["networks"][0]))
    elif mutation == "wrong_mount":
        containers[-1]["mounts"].append({
            "type": "bind", "source": "/unexpected", "target": "/unexpected",
            "read_only": True, "source_key": None, "volume_identity_sha256": None,
            "source_sha256": None,
        })
    elif mutation == "read_only_integer":
        target = next(item for row in containers for item in row["mounts"] if item["type"] == "volume")
        target["read_only"] = 0
    elif mutation == "wrong_bind_source_hash":
        target = next(item for row in containers for item in row["mounts"] if item["type"] == "bind")
        target["source_sha256"] = "0" * 64
    elif mutation == "wrong_volume_identity":
        target = next(item for row in containers for item in row["mounts"] if item["type"] == "volume")
        target["volume_identity_sha256"] = "f" * 64
    elif mutation == "wrong_volume_key":
        target = next(item for row in containers for item in row["mounts"] if item["type"] == "volume")
        target["source_key"] = "attacker-alias"
    elif mutation == "wrong_network_id":
        first["networks"][0]["network_id"] = "f" * 64
    elif mutation == "wrong_network_topology":
        data["observation"]["networks"][0]["internal"] = not data["observation"]["networks"][0]["internal"]
    elif mutation == "internal_integer":
        data["observation"]["networks"][0]["internal"] = int(data["observation"]["networks"][0]["internal"])
    elif mutation == "wrong_volume_topology":
        data["observation"]["volumes"][0]["driver"] = "unexpected"
    elif mutation == "foreign_network_collision":
        data["observation"]["networks"][0]["labels"]["com.docker.compose.project"] = "foreign-project"
    elif mutation == "foreign_volume_collision":
        data["observation"]["volumes"][0]["labels"]["com.docker.compose.project"] = "foreign-project"
    _refresh(data)
    with pytest.raises(reconcile.ReconciliationError, match=code):
        _run(data)


@pytest.mark.parametrize("raw,code", [
    (b"{", "A22N_RECON_OBSERVATION_INVALID"),
    (b'{"a":1,"a":2}', "A22N_RECON_OBSERVATION_INVALID"),
    (b" " * (reconcile.MAX_ARTIFACT_BYTES + 1), "A22N_RECON_OBSERVATION_BOUNDS"),
], ids=["invalid-json", "duplicate-key", "oversize"])
def test_rejects_malformed_duplicate_and_unbounded_observation(raw, code):
    data = _fixture()
    data["observation_bytes"] = raw
    with pytest.raises(reconcile.ReconciliationError, match=code):
        _run(data)


def test_rejects_wrong_lock_or_receipt_pin_and_compose_bytes():
    data = _fixture()
    with pytest.raises(reconcile.ReconciliationError, match="A22N_RECON_LOCK_PIN_MISMATCH"):
        reconcile.reconcile_postcreate(
            data["observation_bytes"], lock_bytes=data["lock_bytes"], expected_lock_sha256="0" * 64,
            compose_bytes=data["compose_bytes"], runtime_receipt_bytes=data["runtime_receipt_bytes"],
            expected_runtime_receipt_sha256=_digest(data["runtime_receipt_bytes"]),
            source_inputs=data["source_inputs"],
        )
    data["compose_bytes"] += b" "
    with pytest.raises(reconcile.ReconciliationError, match="A22N_RECON_COMPOSE_PIN_MISMATCH"):
        _run(data)


def test_rejects_source_input_drift_and_missing_runtime_services():
    data = _fixture()
    data["source_inputs"][next(iter(data["source_inputs"]))] = b"changed"
    with pytest.raises(reconcile.ReconciliationError, match="A22N_RECON_SOURCE_INPUTS_MISMATCH"):
        _run(data)

    data = _fixture()
    data["runtime_receipt"]["service_config_hashes"].pop(next(iter(data["lock"]["services"])))
    data["runtime_receipt_bytes"] = _bytes(data["runtime_receipt"])
    with pytest.raises(reconcile.ReconciliationError, match="A22N_RECON_RUNTIME_RECEIPT_INVALID"):
        _run(data)


def test_rejects_duplicate_physical_volume_names_in_pinned_receipt():
    data = _fixture()
    lock = data["lock"]
    compose = json.loads(data["compose_bytes"])
    existing_key = next(iter(lock["volumes"]))
    extra_key = "extra-runtime"
    lock["volumes"][extra_key] = deepcopy(lock["volumes"][existing_key])
    compose["volumes"][extra_key] = {}
    lock["canonical_compose_sha256"] = canonical_fixture._sha(compose)
    data["lock_bytes"] = _bytes(lock)
    data["compose_bytes"] = _bytes(compose)
    receipt = data["runtime_receipt"]
    receipt["compose_sha256"] = lock["canonical_compose_sha256"]
    receipt["volumes"][extra_key] = deepcopy(receipt["volumes"][existing_key])
    receipt["volume_labels"][extra_key] = {
        "com.docker.compose.project": lock["project_name"],
        "com.docker.compose.volume": extra_key,
    }
    data["runtime_receipt_bytes"] = _bytes(data["runtime_receipt"])
    with pytest.raises(reconcile.ReconciliationError, match="A22N_RECON_RUNTIME_RECEIPT_INVALID"):
        _run(data)


@pytest.mark.parametrize("mutation,code", [
    ("privileged", "A22N_RECON_EFFECTIVE_CONFIG_MISMATCH"),
    ("ports", "A22N_RECON_EFFECTIVE_CONFIG_MISMATCH"),
    ("environment", "A22N_RECON_EFFECTIVE_CONFIG_MISMATCH"),
    ("command", "A22N_RECON_EFFECTIVE_CONFIG_MISMATCH"),
    ("resources", "A22N_RECON_EFFECTIVE_CONFIG_MISMATCH"),
    ("bool_as_int", "A22N_RECON_EFFECTIVE_CONFIG_MISMATCH"),
])
def test_rejects_full_effective_config_mismatches(mutation, code):
    data = _fixture()
    containers = data["observation"]["containers"]
    target = next(item for item in containers if item["service"] == "news-prepare")
    config = target["effective_config"]
    if mutation == "privileged":
        config["security"]["privileged"] = True
    elif mutation == "ports":
        config["ports"] = [8080]
    elif mutation == "environment":
        config["environment"]["EDITORIAL_NEWS_TRANSLATION_MODE"] = "enabled"
    elif mutation == "command":
        config["command"] = ["unexpected"]
    elif mutation == "resources":
        config["resources"]["memory_bytes"] += 1
    elif mutation == "bool_as_int":
        config["security"]["read_only"] = 1
    _refresh(data)
    with pytest.raises(reconcile.ReconciliationError, match=code):
        _run(data)


def test_rejects_duplicate_compose_input_paths_before_mapping():
    data = _fixture()
    data["lock"]["compose_inputs"].append(deepcopy(data["lock"]["compose_inputs"][0]))
    data["lock_bytes"] = _bytes(data["lock"])
    with pytest.raises(reconcile.ReconciliationError, match="A22N_RECON_LOCK_DUPLICATE_COMPOSE_INPUT"):
        _run(data)


def test_compose_canonicalization_recursion_fails_closed(monkeypatch):
    data = _fixture()
    original_dumps = reconcile.json.dumps

    def recursive_dumps(value, *args, **kwargs):
        if kwargs.get("sort_keys"):
            raise RecursionError("synthetic depth overflow")
        return original_dumps(value, *args, **kwargs)

    monkeypatch.setattr(reconcile.json, "dumps", recursive_dumps)
    with pytest.raises(reconcile.ReconciliationError, match="A22N_RECON_COMPOSE_INVALID"):
        _run(data)
