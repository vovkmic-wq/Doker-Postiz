"""Artifact-only A22-N plan assembly and rejection tests."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
from pathlib import Path
import socket
import subprocess

import pytest

import a22n_plan as plan_builder
from a22n_runtime_image_pin import EXPECTED as PINNED_LOCK


ROLE_SERVICES = {
    "ingestion": "news-poll-worker",
    "prepare": "news-prepare",
    "verify_prepare": "news-prepare-opencode",
    "dispatch": "editorial-integration",
    "backlog": "postiz-db",
    "api": "profile-api",
}
WORKLOAD_SERVICES = {"postiz_ui": "postiz-ui", "profile_api": "profile-api"}


@pytest.fixture
def synthetic_lock(monkeypatch):
    """Use obviously synthetic UI/API pins only within pure unit tests."""
    lock = copy.deepcopy(PINNED_LOCK)
    lock["target_descriptor_ids"].update(
        postiz_ui="sha256:" + "a" * 64,
        profile_api="sha256:" + "b" * 64,
        news_opencode_rpc="sha256:" + "c" * 64,
    )
    aliases = {
        **plan_builder.LOCKED_IMAGE_ALIAS_PREFIXES,
        "postgres": "max-postiz-a22n-postgres",
        "postiz_ui": "max-postiz-a22n-postiz-ui",
        "profile_api": "max-postiz-a22n-profile-api",
        "news_opencode_rpc": "max-postiz-a22n-news-opencode-rpc",
    }
    monkeypatch.setattr(plan_builder, "EXPECTED", lock)
    monkeypatch.setattr(plan_builder, "LOCKED_IMAGE_ALIAS_PREFIXES", aliases)
    return lock


def bundle(lock):
    role_keys = {
        "news-poll-worker": "news_prepare",
        "news-prepare": "news_prepare",
        "news-prepare-opencode": "news_opencode_rpc",
        "editorial-integration": "model_gateway",
        "postiz-db": "postgres",
        "profile-api": "profile_api",
        "postiz-ui": "postiz_ui",
    }
    services = list(role_keys)
    network_names = ("news-private", "opencode_rpc", "profile_model")
    network_ids = {name: f"{index:064x}" for index, name in enumerate(network_names, start=1)}
    subnets = {name: f"172.30.{40 + index}.0/24"
               for index, name in enumerate(network_names)}
    gateways = {name: f"172.30.{40 + index}.1"
                for index, name in enumerate(network_names)}
    network_options = {"com.docker.network.bridge.enable_icc": "false"}
    network_definitions = {
        name: {
            "driver": "bridge", "internal": True, "external": False,
            "name": f"a22n-news-test-{name}", "driver_opts": copy.deepcopy(network_options),
            "ipam": {"driver": "default", "config": [{"subnet": subnets[name],
                                                                  "gateway": gateways[name]}]},
        }
        for name in network_names
    }
    networks = {name: copy.deepcopy(value) for name, value in network_definitions.items()}
    compose_security = {
        "privileged": False,
        "mounts": [],
        "cap_add": [],
        "cap_drop": ["ALL"],
        "devices": [],
        "pid_mode": "private",
        "ipc_mode": "private",
        "security_opt": ["no-new-privileges:true"],
        "entrypoint": ["/opt/venv/bin/python"],
        "command": ["-m", "synthetic_fixture"],
        "user": "10001:10001",
        "read_only": True,
    }
    runtime_security = {
        "mounts": [],
        "capabilities": [],
        "devices": [],
        "pid_mode": "private",
        "ipc_mode": "private",
        "security_opt": ["no-new-privileges:true"],
        "entrypoint": ["/opt/venv/bin/python"],
        "command": ["-m", "synthetic_fixture"],
        "user": "10001:10001",
        "read_only": True,
    }
    compose_services = {}
    runtime_services = {}
    runtime_attachments = {name: {} for name in network_names}
    network_attachments = {name: {} for name in network_names}
    for index, name in enumerate(services, start=10):
        cid = f"{index:064x}"
        member_networks = {
            "news-prepare": ("news-private", "opencode_rpc"),
            "news-prepare-opencode": ("opencode_rpc", "profile_model"),
        }.get(name, ("news-private",))
        compose_attachments = {}
        actual_attachments = {}
        for network_name in member_networks:
            ipv4 = f"172.30.{40 + network_names.index(network_name)}.{index}"
            endpoint_number = index * 10 + network_names.index(network_name) + 100
            endpoint_id = f"{endpoint_number:064x}"
            mac = f"02:00:00:00:{network_names.index(network_name):02x}:{index:02x}"
            static_attachment = {"ipv4_address": ipv4, "ipv6_address": None}
            compose_attachments[network_name] = {"ipv4_address": ipv4}
            network_attachments[network_name][name] = static_attachment
            actual_attachments[network_name] = {
                "network_id": network_ids[network_name], "ipv4_address": ipv4,
                "ipv6_address": None,
            }
            runtime_attachments[network_name][name] = {
                "container_id": cid, "endpoint_id": endpoint_id, "mac_address": mac,
                "ipv4_address": ipv4, "ipv6_address": None,
            }
        network_mode = member_networks[0]
        compose_service = {
            "image": plan_builder.locked_image_alias(lock, role_keys[name]),
            "pull_policy": "never",
            "ports": [],
            "networks": compose_attachments,
            "privileged": False,
            **copy.deepcopy(compose_security),
        }
        is_sidecar = name == "news-prepare-opencode"
        if is_sidecar:
            compose_service["networks"] = {
                network_name: compose_attachments[network_name]
                for network_name in ("opencode_rpc", "profile_model")
            }
        compose_services[name] = compose_service
        runtime_services[name] = {
            "container_id": cid, "image_id": lock["target_descriptor_ids"][role_keys[name]],
            "project": "a22n-news-test",
            "service": name,
            "running": True,
            "privileged": False,
            "network_mode": network_mode,
            "network_mode_raw": network_definitions[network_mode]["name"],
            "network_namespace_container_id": None,
            "networks": actual_attachments,
            "inherited_networks": {},
            "published_ports": [],
            **copy.deepcopy(runtime_security),
        }
    compose = {"name": "a22n-news-test", "services": compose_services, "networks": networks}
    runtime_networks = {
        name: {
            "network_id": network_ids[name], "name": network_definitions[name]["name"],
            "driver": "bridge", "internal": True, "options": copy.deepcopy(network_options),
            "ipam": copy.deepcopy(network_definitions[name]["ipam"]),
            "attachments": runtime_attachments[name],
        }
        for name in network_names
    }

    def network_attachments_for_service(service):
        return {
            name: network_attachments[name][service]
            for name in network_names if service in network_attachments[name]
        }

    security_pin = {
        **compose_security,
        "capabilities": [],
    }
    lock["full_stack_security"] = {
        "schema_version": 1,
        "compose_sha256": hashlib.sha256(
            json.dumps(compose, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
                "utf-8"
            )
        ).hexdigest(),
        "services": {
            service: {
                "image_key": role_keys[service],
                "image_id": lock["target_descriptor_ids"][role_keys[service]],
                "image_ref": compose_services[service]["image"],
                "security": copy.deepcopy(security_pin),
                "network_mode": next(iter(compose_services[service]["networks"])),
                "network_attachments": copy.deepcopy(network_attachments_for_service(service)),
            }
            for service in services
        },
        "networks": {
            name: {
                "definition": {
                    "driver": "bridge", "internal": True, "external": False,
                    "name": network_definitions[name]["name"],
                    "options": copy.deepcopy(network_options),
                    "ipam": copy.deepcopy(network_definitions[name]["ipam"]),
                },
                "services": copy.deepcopy(network_attachments[name]),
            }
            for name in network_names
        },
    }
    verify_args = [
        "--start",
        "{start}",
        "--instance",
        "a22n-news-test",
        "--profile-revision",
        "{profile_revision}",
        "--observation-id",
        "{observation_id}",
        "--draft-id",
        "{draft_id}",
        "--control-dsn-file",
        "/run/secrets/control-dsn",
        "--events-dsn-file",
        "/run/secrets/events-dsn",
        "--hub-dsn-file",
        "/run/secrets/hub-dsn",
        "--settings-root",
        plan_builder.RUN_ROOT + "/settings",
        "--hour",
        "{hour}",
    ]
    prepare_args = [
        "/opt/venv/bin/python",
        "/run/e8/soak_news_prepare.py",
        "--root",
        plan_builder.RUN_ROOT + "/settings",
        "--dsn-file",
        "/run/secrets/hub-dsn",
        "--inbox-dir",
        plan_builder.RUN_ROOT + "/inboxes",
        "--control-dsn-file",
        "/run/secrets/control-dsn",
        "--events-dsn-file",
        "/run/secrets/events-dsn",
        "--permit-file",
        plan_builder.RUN_ROOT + "/permit.json",
        "--journal",
        plan_builder.RUN_ROOT + "/prepare.jsonl",
        "--hour",
        "{hour}",
        "--start",
        "{start}",
        "--pinned-models",
        "--russian-worker",
        "--worker-readback",
    ]
    role_templates = {
        "ingestion": {
            "argv": [
                "/opt/venv/bin/python",
                "/run/e8/soak_ingestion.py",
                "--dsn-file",
                "/run/secrets/events-dsn",
                "--instance",
                "a22n-news-test",
                "--profile",
                "news",
                "--start",
                "{start}",
                "--hour",
                "{hour}",
                "--poll-seconds",
                "60",
                "--report-only",
                "--news-russian",
                "--russian-worker-fixture",
            ]
        },
        "prepare": {"argv": prepare_args},
        "verify_prepare": {"arguments": verify_args},
        "dispatch": {
            "settings_root": plan_builder.RUN_ROOT + "/settings",
            "inbox_dir": plan_builder.RUN_ROOT + "/inboxes",
            "dsn_file": "/run/secrets/hub-dsn",
        },
        "backlog": {"dsn_file": "/run/secrets/hub-dsn", "max_jobs": 20, "max_routes": 20},
        "api": {},
    }
    bindings = {
        "schema_version": 1,
        "instance_id": "a22n-news-test",
        "role_services": dict(ROLE_SERVICES),
        "workload_services": dict(WORKLOAD_SERVICES),
        "image_keys": role_keys,
        "support_services": [],
        "controller": {
            "instance_id": "a22n-news-test",
            "volume_path": plan_builder.VOLUME_PATH,
            "volume_uuid": lock["test_volume_uuid"],
            "min_free_volume_bytes": 1024 * 1024 * 1024,
            "min_free_volume_inodes": 1000,
            "preparation_offset_seconds": 300,
            "prepare_timeout": 900,
            "roles": role_templates,
        },
    }
    runtime = {
        "schema_version": 1, "instance_id": "a22n-news-test",
        "services": runtime_services, "networks": runtime_networks,
    }
    return compose, runtime, bindings, copy.deepcopy(lock)


def assemble(lock, source=None):
    compose, runtime, bindings, lock = bundle(lock)
    if source:
        source(compose, runtime, bindings, lock)
    hashes = {
        key: (str(index) * 64)[:64]
        for index, key in enumerate(("compose", "runtime", "bindings", "lock"), start=1)
    }
    return plan_builder.assemble_plan(compose, runtime, bindings, lock, hashes)


def add_secondary_network(compose, runtime, _bindings, lock, *, network_id="2" * 64):
    """Add a fully consistent second logical network to synthetic artifacts."""
    name = "news-private-secondary"
    service = "profile-api"
    ipv4 = "172.30.50.20"
    cid = runtime["services"][service]["container_id"]
    network_definition = {
        "driver": "bridge", "internal": True, "external": False,
        "name": "a22n-news-test-secondary",
        "driver_opts": {"com.docker.network.bridge.enable_icc": "false"},
        "ipam": {"driver": "default", "config": [{
            "subnet": "172.30.50.0/24", "gateway": "172.30.50.1"
        }]},
    }
    compose["networks"][name] = copy.deepcopy(network_definition)
    compose["services"][service]["networks"][name] = {"ipv4_address": ipv4}
    static_attachment = {"ipv4_address": ipv4, "ipv6_address": None}
    runtime["services"][service]["networks"][name] = {
        "network_id": network_id, **static_attachment
    }
    runtime["networks"][name] = {
        "network_id": network_id, "name": network_definition["name"],
        "driver": "bridge", "internal": True,
        "options": copy.deepcopy(network_definition["driver_opts"]),
        "ipam": copy.deepcopy(network_definition["ipam"]),
        "attachments": {service: {
            "container_id": cid, "endpoint_id": "8" * 64,
            "mac_address": "02:00:00:00:00:44",
            "ipv4_address": ipv4, "ipv6_address": None,
        }},
    }
    full_stack = lock["full_stack_security"]
    full_stack["services"][service]["network_attachments"][name] = static_attachment
    full_stack["networks"][name] = {
        "definition": {
            "driver": "bridge", "internal": True, "external": False,
            "name": network_definition["name"],
            "options": copy.deepcopy(network_definition["driver_opts"]),
            "ipam": copy.deepcopy(network_definition["ipam"]),
        },
        "services": {service: static_attachment},
    }
    full_stack["compose_sha256"] = hashlib.sha256(
        json.dumps(compose, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
            "utf-8"
        )
    ).hexdigest()


@pytest.mark.parametrize("collision", ["id", "name"])
def test_assembly_rejects_runtime_network_identity_collisions(
    synthetic_lock, monkeypatch, collision
):
    def add_and_collide(compose, runtime, bindings, lock):
        add_secondary_network(compose, runtime, bindings, lock)
        monkeypatch.setattr(plan_builder, "EXPECTED", copy.deepcopy(lock))
        if collision == "id":
            colliding_id = runtime["networks"]["news-private"]["network_id"]
            runtime["networks"]["news-private-secondary"]["network_id"] = colliding_id
            runtime["services"]["profile-api"]["networks"]["news-private-secondary"][
                "network_id"
            ] = colliding_id
        else:
            runtime["networks"]["news-private-secondary"]["name"] = "a22n-news-test-news-private"

    with pytest.raises(plan_builder.PlanError, match="A22N_RUNTIME_NETWORK_ID_COLLISION"):
        assemble(synthetic_lock, add_and_collide)


@pytest.mark.parametrize("collision", ["id", "name"])
def test_plan_validation_rejects_runtime_network_identity_collisions(
    synthetic_lock, monkeypatch, collision
):
    validation_lock = {}

    def add_and_update_expected(compose, runtime, bindings, lock):
        add_secondary_network(compose, runtime, bindings, lock)
        validation_lock["lock"] = copy.deepcopy(lock)
        monkeypatch.setattr(plan_builder, "EXPECTED", validation_lock["lock"])

    plan = assemble(synthetic_lock, add_and_update_expected)
    secondary = plan["provenance"]["networks"]["news-private-secondary"]
    if collision == "id":
        secondary["network_id"] = plan["provenance"]["networks"]["news-private"][
            "network_id"
        ]
    else:
        secondary["definition"]["name"] = plan["provenance"]["networks"][
            "news-private"
        ]["definition"]["name"]
    with pytest.raises(plan_builder.PlanError, match="A22N_RUNTIME_NETWORK_ID_COLLISION"):
        plan_builder.validate_plan(plan, validation_lock["lock"])


def deny_external_io(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("plan construction must not start processes or use the network")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(os, "system", forbidden)
    monkeypatch.setattr(os, "popen", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(socket.socket, "sendto", forbidden)


def test_assembles_controller_compatible_plan_from_synthetic_artifacts(
    synthetic_lock, monkeypatch
):
    deny_external_io(monkeypatch)
    plan = assemble(synthetic_lock)
    assert plan["profile"] == "news" and plan["agent_version"] == "0.15.28"
    assert set(plan["profiles"]) == {"news"}
    cfg = plan["profiles"]["news"]
    assert set(plan_builder.ROLE_NAMES) <= set(cfg)
    assert {item["role"] for item in plan["workload_containers"]} == {"postiz_ui", "profile_api"}
    assert cfg["api"]["container_id"] == next(
        item["container_id"]
        for item in plan["workload_containers"]
        if item["role"] == "profile_api"
    )
    assert cfg["postiz_ui"]["container_id"] != cfg["api"]["container_id"]
    assert set(plan["provenance"]["services"]) == set(plan["provenance"]["compose_service_names"])
    assert set(plan["provenance"]["networks"]) == {"news-private", "opencode_rpc", "profile_model"}
    assert plan["provenance"]["networks"]["news-private"]["network_id"] == f"{1:064x}"
    assert plan["provenance"]["services"]["news-prepare"]["security_opt"] == [
        "no-new-privileges:true"
    ]
    sidecar = plan["provenance"]["services"]["news-prepare-opencode"]
    assert sidecar["network_mode"] == "opencode_rpc"
    assert sidecar["network_mode_raw"] == "a22n-news-test-opencode_rpc"
    assert sidecar["network_namespace_container_id"] is None
    assert set(sidecar["network_attachments"]) == {"opencode_rpc", "profile_model"}
    assert set(sidecar["runtime_network_attachments"]) == {"opencode_rpc", "profile_model"}
    assert sidecar["inherited_networks"] == {}


def test_network_lock_is_static_while_runtime_evidence_contains_assigned_ids(synthetic_lock):
    _compose, runtime, _bindings, lock = bundle(synthetic_lock)
    network_pin = lock["full_stack_security"]["networks"]["news-private"]
    assert set(network_pin) == {"definition", "services"}
    assert "network_id" not in network_pin
    assert all(
        set(attachment) == {"ipv4_address", "ipv6_address"}
        for attachment in network_pin["services"].values()
    )
    runtime_network = runtime["networks"]["news-private"]
    assert set(runtime_network) == {
        "network_id", "name", "driver", "internal", "options", "ipam", "attachments"
    }
    assert set(runtime_network["attachments"]["news-prepare"]) == {
        "container_id", "endpoint_id", "mac_address", "ipv4_address", "ipv6_address"
    }


def test_build_from_files_hashes_exact_input_bytes(synthetic_lock, tmp_path, monkeypatch):
    deny_external_io(monkeypatch)
    compose, runtime, bindings, lock = bundle(synthetic_lock)
    artifacts = {
        "compose": compose,
        "runtime": runtime,
        "bindings": bindings,
        "lock": lock,
    }
    paths = {}
    raw_inputs = {}
    for name, value in artifacts.items():
        path = tmp_path / f"{name}.json"
        raw = json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")
        path.write_bytes(raw)
        paths[name] = path
        raw_inputs[name] = raw

    plan = plan_builder.build_from_files(
        paths["compose"], paths["runtime"], paths["bindings"], paths["lock"]
    )
    assert plan["provenance"]["source_sha256"] == {
        name: hashlib.sha256(raw).hexdigest() for name, raw in raw_inputs.items()
    }

    # Whitespace changes the exact source bytes even when parsed JSON is unchanged.
    paths["runtime"].write_bytes(raw_inputs["runtime"] + b"\n")
    updated = plan_builder.build_from_files(
        paths["compose"], paths["runtime"], paths["bindings"], paths["lock"]
    )
    expected_hashes = dict(plan["provenance"]["source_sha256"])
    expected_hashes["runtime"] = hashlib.sha256(raw_inputs["runtime"] + b"\n").hexdigest()
    assert updated["provenance"]["source_sha256"] == expected_hashes


@pytest.mark.parametrize(
    "mutation,code",
    [
        (lambda c, r, b, lock_obj: b["role_services"].pop("prepare"), "A22N_ROLE_MISSING"),
        (
            lambda c, r, b, lock_obj: b["role_services"].update(prepare="missing"),
            "A22N_ROLE_SERVICE_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: b["workload_services"].pop("postiz_ui"),
            "A22N_WORKLOAD_CONTAINERS_REQUIRED",
        ),
        (
            lambda c, r, b, lock_obj: b["workload_services"].update(profile_api="other-api"),
            "A22N_WORKLOAD_API_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: b["controller"].update(
                volume_uuid="00000000-0000-0000-0000-000000000000"
            ),
            "A22N_VOLUME_UUID_MISMATCH",
        ),
        (lambda c, r, b, lock_obj: r.update(instance_id="foreign"), "A22N_INSTANCE_MISMATCH"),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare"].update(pull_policy="always"),
            "A22N_PULL_POLICY_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare"].update(
                ports=[{"published": "8080"}]
            ),
            "A22N_PUBLISHED_PORT_FORBIDDEN",
        ),
        (
            lambda c, r, b, lock_obj: c["networks"]["news-private"].update(internal=False),
            "A22N_NETWORK_DEFINITION_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: c["networks"]["news-private"].update(driver="macvlan"),
            "A22N_NETWORK_DEFINITION_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: c["networks"]["news-private"]["driver_opts"].update(
                {"com.example.unsafe": "true"}
            ),
            "A22N_NETWORK_OPTIONS_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: c["networks"]["news-private"]["ipam"]["config"][0].update(
                subnet="172.30.50.0/24", gateway="172.30.50.1"
            ),
            "A22N_NETWORK_LOCK_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: lock_obj["full_stack_security"]["networks"][
                "news-private"
            ]["definition"].update(name="different-static-network-name"),
            "A22N_RUNTIME_IMAGE_LOCK_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: lock_obj["full_stack_security"]["networks"][
                "news-private"
            ]["definition"]["options"].update(
                {"com.docker.network.bridge.enable_icc": "true"}
            ),
            "A22N_RUNTIME_IMAGE_LOCK_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: lock_obj["full_stack_security"]["networks"][
                "news-private"
            ]["definition"]["ipam"]["config"][0].update(subnet="172.30.40.0/25"),
            "A22N_RUNTIME_IMAGE_LOCK_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: lock_obj["full_stack_security"]["networks"][
                "news-private"
            ]["services"]["news-prepare"].update(ipv4_address="172.30.40.99"),
            "A22N_RUNTIME_IMAGE_LOCK_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare"]["networks"]["news-private"].update(
                ipv4_address="172.30.40.250"
            ),
            "A22N_NETWORK_ATTACHMENT_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: c["networks"].update(
                public={"internal": False, "external": True}
            ),
            "A22N_PRIVATE_NETWORK_REQUIRED",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare"].update(network_mode="host"),
            "A22N_RUNTIME_NETWORK_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: r["networks"]["news-private"].update(driver="macvlan"),
            "A22N_RUNTIME_EVIDENCE_SCHEMA_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: r["networks"]["news-private"]["options"].update(
                {"com.example.unsafe": "true"}
            ),
            "A22N_NETWORK_OPTIONS_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: r["networks"]["news-private"]["ipam"]["config"][0].update(
                subnet="172.30.40.0/25", gateway="172.30.40.1"
            ),
            "A22N_RUNTIME_NETWORK_DEFINITION_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: r["networks"]["news-private"].update(internal=False),
            "A22N_RUNTIME_EVIDENCE_SCHEMA_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: r["networks"]["news-private"]["attachments"]["news-prepare"].update(
                ipv4_address="172.30.60.250"
            ),
            "A22N_NETWORK_ATTACHMENT_OUTSIDE_IPAM",
        ),
        (
            lambda c, r, b, lock_obj: r["networks"]["news-private"]["attachments"].pop("news-prepare"),
            "A22N_RUNTIME_NETWORK_ATTACHMENT_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: r["networks"]["news-private"].update(network_id="f" * 64),
            "A22N_RUNTIME_NETWORK_ATTACHMENT_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: r["networks"]["news-private"]["attachments"].update(
                extra=copy.deepcopy(r["networks"]["news-private"]["attachments"]["news-prepare"])
            ),
            "A22N_RUNTIME_NETWORK_ATTACHMENT_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare"]["networks"]["news-private"].update(
                network_id="f" * 64
            ),
            "A22N_RUNTIME_NETWORK_ATTACHMENT_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare"]["networks"].pop("news-private"),
            "A22N_RUNTIME_NETWORK_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: r["networks"]["news-private"]["attachments"][
                "news-prepare"
            ].update(endpoint_id="not-an-id"),
            "A22N_RUNTIME_EVIDENCE_SCHEMA_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: lock_obj["full_stack_security"]["networks"][
                "news-private"
            ]["services"]["news-prepare"].update(ipv4_address="172.30.50.10"),
            "A22N_RUNTIME_IMAGE_LOCK_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: lock_obj["full_stack_security"]["networks"][
                "news-private"
            ]["services"].pop("news-prepare"),
            "A22N_RUNTIME_IMAGE_LOCK_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: lock_obj["full_stack_security"]["networks"][
                "news-private"
            ]["services"].update(extra={"ipv4_address": "172.30.40.99", "ipv6_address": None}),
            "A22N_RUNTIME_IMAGE_LOCK_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare"].update(
                published_ports=["0.0.0.0:8080"]
            ),
            "A22N_RUNTIME_EVIDENCE_SCHEMA_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare"].update(
                image_id="sha256:" + "f" * 64
            ),
            "A22N_LOCKED_IMAGE_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare"].update(image="fixture:other"),
            "A22N_COMPOSE_IMAGE_ALIAS_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare"].update(container_id="missing"),
            "A22N_RUNTIME_EVIDENCE_SCHEMA_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare"].update(build={"context": "."}),
            "A22N_BUILD_DIRECTIVE_FORBIDDEN",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare"].update(
                environment={"MODEL_TOKEN": "inline-value"}
            ),
            "A22N_INLINE_SECRET_FIELD",
        ),
        (
            lambda c, r, b, lock_obj: b["controller"]["roles"]["dispatch"].update(
                dsn_file="/run/../tmp/secret"
            ),
            "A22N_ROLE_TEMPLATE_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: b["controller"]["roles"]["dispatch"].update(
                settings_root="/srv/untrusted/settings"
            ),
            "A22N_ROLE_TEMPLATE_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: b["controller"]["roles"]["ingestion"]["argv"].__setitem__(
                0, "/bin/sh"
            ),
            "A22N_EXECUTABLE_FORBIDDEN",
        ),
        (
            lambda c, r, b, lock_obj: b["controller"]["roles"]["ingestion"]["argv"].extend(
                ["--token", "value"]
            ),
            "A22N_SENSITIVE_ARGUMENT_FORBIDDEN",
        ),
        (
            lambda c, r, b, lock_obj: b["controller"]["roles"]["ingestion"]["argv"].extend(
                ["--password"]
            ),
            "A22N_SENSITIVE_ARGUMENT_FORBIDDEN",
        ),
        (
            lambda c, r, b, lock_obj: b["controller"]["roles"]["ingestion"]["argv"].extend(
                ["--header", "Authorization: Bearer abcdefghijkl"]
            ),
            "A22N_INLINE_SECRET_VALUE",
        ),
        (
            lambda c, r, b, lock_obj: b["image_keys"].pop("news-prepare-opencode"),
            "A22N_IMAGE_BINDING_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: (
                c["services"].update(
                    extra=copy.deepcopy(c["services"]["news-prepare"])
                ),
                r["services"].update(
                    extra={
                        **copy.deepcopy(r["services"]["news-prepare"]),
                        "container_id": "9" * 64,
                        "service": "extra",
                    }
                ),
                b["image_keys"].update(extra="profile_api"),
            ),
            "A22N_SERVICE_ALLOWLIST_MISMATCH",
        ),
    ],
)
def test_rejects_invalid_artifacts_before_plan_creation(synthetic_lock, mutation, code):
    with pytest.raises(plan_builder.PlanError, match=code):
        assemble(synthetic_lock, mutation)


@pytest.mark.parametrize(
    "required_flag", ["--russian-worker", "--worker-readback", "--pinned-models"]
)
def test_prepare_requires_full_russian_worker_model_readback_contract(
    synthetic_lock, required_flag
):
    def remove_flag(_compose, _runtime, bindings, _lock):
        argv = bindings["controller"]["roles"]["prepare"]["argv"]
        argv.remove(required_flag)

    with pytest.raises(plan_builder.PlanError, match="A22N_NEWS_RU_ARGUMENTS_INVALID"):
        assemble(synthetic_lock, remove_flag)


def test_llama_router_alias_uses_target_descriptor_instead_of_image_config():
    alias = plan_builder.locked_image_alias(PINNED_LOCK, "llama_router")
    descriptor = PINNED_LOCK["target_descriptor_ids"]["llama_router"].removeprefix("sha256:")
    assert alias == "max-postiz-a22n-llama-router-e8:" + descriptor
    with pytest.raises(plan_builder.PlanError, match="A22N_LOCKED_IMAGE_KEY_REQUIRED"):
        plan_builder.locked_image_alias({"config_ids": PINNED_LOCK["config_ids"]}, "llama_router")


def test_exact_production_lock_fails_closed_without_postiz_ui_api_pins(
    synthetic_lock, tmp_path, monkeypatch, capsys
):
    compose, runtime, bindings, _ = bundle(synthetic_lock)
    lock_path = tmp_path / "lock.json"
    lock_path.write_text(json.dumps(PINNED_LOCK, sort_keys=True), encoding="utf-8")
    paths = {"compose": compose, "runtime": runtime, "bindings": bindings}
    artifact_paths = {}
    for name, value in paths.items():
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
        artifact_paths[name] = path
    with monkeypatch.context() as context:
        context.setattr(plan_builder, "EXPECTED", PINNED_LOCK)
        context.setattr(
            plan_builder,
            "LOCKED_IMAGE_ALIAS_PREFIXES",
            {
                "opencode_editorial_base": "max-postiz-e8-editorial-base",
                "news_prepare": "max-postiz-news-prepare-e8",
                "model_gateway": "max-postiz-news-model-gateway-e8",
            },
        )
        with pytest.raises(plan_builder.PlanError, match="A22N_FULL_STACK_SECURITY_LOCK_REQUIRED"):
            plan_builder.build_from_files(
                artifact_paths["compose"],
                artifact_paths["runtime"],
                artifact_paths["bindings"],
                lock_path,
            )
        with pytest.raises(plan_builder.PlanError, match="A22N_FULL_STACK_SECURITY_LOCK_REQUIRED"):
            plan_builder.validate_plan({}, PINNED_LOCK)
        candidate_path = tmp_path / "plan.json"
        candidate_path.write_text("{}", encoding="utf-8")
        assert plan_builder.main(["--validate", str(candidate_path), "--lock", str(lock_path)]) == 1
        assert "A22N_FULL_STACK_SECURITY_LOCK_REQUIRED" in capsys.readouterr().err


@pytest.mark.parametrize(
    "mutation,code",
    [
        (
            lambda c, r, b, lock_obj: c["services"].update(
                mail_sender=copy.deepcopy(c["services"]["news-prepare"])
            ),
            "A22N_SERVICE_ALLOWLIST_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: (
                c["services"].update(mail_sender=copy.deepcopy(c["services"]["news-prepare"])),
                r["services"].update(mail_sender=copy.deepcopy(r["services"]["news-prepare"])),
                b["support_services"].append("mail_sender"),
                b["image_keys"].update(mail_sender="news_prepare"),
            ),
            "A22N_SERVICE_ALLOWLIST_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: (
                c["services"]["news-prepare"].update(
                    mounts=[
                        {
                            "type": "bind",
                            "source": "/var/run/docker.sock",
                            "target": "/run/docker.sock",
                            "read_only": False,
                        }
                    ]
                ),
                r["services"]["news-prepare"].update(
                    mounts=[
                        {
                            "type": "bind",
                            "source": "/var/run/docker.sock",
                            "target": "/run/docker.sock",
                            "read_only": False,
                        }
                    ]
                ),
            ),
            "A22N_DOCKER_SOCKET_MOUNT_FORBIDDEN",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare"].update(cap_add=["SYS_ADMIN"]),
            "A22N_CAPABILITY_POLICY_VIOLATION",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare"].update(
                capabilities=["SYS_ADMIN"]
            ),
            "A22N_RUNTIME_EVIDENCE_SCHEMA_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare"].update(
                mounts=[{"type": "bind", "source": "C:/host", "target": "/host", "read_only": True}]
            ),
            "A22N_MOUNT_POLICY_UNDEFINED",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare"].update(user="0:0"),
            "A22N_RUNTIME_EVIDENCE_SCHEMA_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare"].update(pid_mode="host"),
            "A22N_HOST_NAMESPACE_FORBIDDEN",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare"].update(
                devices=["/dev/kvm:/dev/kvm"]
            ),
            "A22N_DEVICE_ACCESS_FORBIDDEN",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare"].update(
                entrypoint=["/bin/sh", "-c", "do something"]
            ),
            "A22N_SHELL_OR_CODE_EXECUTION_FORBIDDEN",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare"].update(
                command=["-m", "different"]
            ),
            "A22N_RUNTIME_SECURITY_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare"].update(read_only=False),
            "A22N_READ_ONLY_ROOT_REQUIRED",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare"].update(privileged=True),
            "A22N_PRIVILEGED_CONTAINER_FORBIDDEN",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare"].update(privileged=True),
            "A22N_RUNTIME_EVIDENCE_SCHEMA_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare-opencode"].update(
                network_mode="service:profile-api"
            ),
            "A22N_SERVICE_NAMESPACE_SHARING_FORBIDDEN",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare-opencode"].update(
                networks={"news-private": {}}
            ),
            "A22N_NETWORK_ATTACHMENT_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: c["services"]["news-prepare-opencode"].update(
                ports=[{"published": "4108"}]
            ),
            "A22N_PUBLISHED_PORT_FORBIDDEN",
        ),
        (
            lambda c, r, b, lock_obj: lock_obj["full_stack_security"]["services"][
                "news-prepare-opencode"
            ].update(network_attachments={
                "news-private": {"ipv4_address": "172.30.40.11", "ipv6_address": None}
            }),
            "A22N_RUNTIME_IMAGE_LOCK_INVALID",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare-opencode"].update(
                network_mode_raw="container:" + "f" * 64
            ),
            "A22N_RUNTIME_NETWORK_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare-opencode"].update(
                network_namespace_container_id="f" * 64
            ),
            "A22N_RUNTIME_NETWORK_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare-opencode"].update(
                networks={"news-private": {
                    "network_id": "1" * 64, "ipv4_address": "172.30.40.11", "ipv6_address": None,
                }}
            ),
            "A22N_RUNTIME_NETWORK_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare-opencode"].update(
                inherited_networks={"news-private": {
                    "network_id": "1" * 64, "ipv4_address": "172.30.40.11", "ipv6_address": None,
                }}
            ),
            "A22N_RUNTIME_NETWORK_MISMATCH",
        ),
        (
            lambda c, r, b, lock_obj: r["services"]["news-prepare-opencode"].update(
                network_namespace_container_id="f" * 64
            ),
            "A22N_RUNTIME_NETWORK_MISMATCH",
        ),
    ],
)
def test_full_stack_security_contract_fails_closed(synthetic_lock, mutation, code):
    with pytest.raises(plan_builder.PlanError, match=code):
        assemble(synthetic_lock, mutation)


@pytest.mark.parametrize(
    "artifact,security_opt,expected",
    [
        ("compose", [], "A22N_NO_NEW_PRIVILEGES_REQUIRED"),
        ("compose", ["no-new-privileges:false"], "A22N_NO_NEW_PRIVILEGES_REQUIRED"),
        ("runtime", [], "A22N_RUNTIME_EVIDENCE_SCHEMA_INVALID"),
        ("runtime", ["no-new-privileges:false"], "A22N_RUNTIME_EVIDENCE_SCHEMA_INVALID"),
    ],
)
def test_no_new_privileges_is_required_in_compose_and_runtime(
    synthetic_lock, artifact, security_opt, expected
):
    def remove_or_weaken(compose, runtime, _bindings, _lock):
        target = compose if artifact == "compose" else runtime
        field = "security_opt" if artifact == "compose" else "security_opt"
        target["services"]["news-prepare"][field] = security_opt

    with pytest.raises(plan_builder.PlanError, match=expected):
        assemble(synthetic_lock, remove_or_weaken)


@pytest.mark.parametrize("security_opt", [[], ["no-new-privileges:false"]])
def test_no_new_privileges_is_pinned_in_full_stack_lock(synthetic_lock, security_opt):
    def weaken_lock(_compose, _runtime, _bindings, lock):
        lock["full_stack_security"]["services"]["news-prepare"]["security"][
            "security_opt"
        ] = security_opt

    with pytest.raises(plan_builder.PlanError, match="A22N_FULL_STACK_SECURITY_LOCK_INVALID"):
        assemble(synthetic_lock, weaken_lock)


def test_privileged_false_is_pinned_in_full_stack_lock(synthetic_lock):
    def weaken_lock(_compose, _runtime, _bindings, lock):
        lock["full_stack_security"]["services"]["news-prepare"]["security"][
            "privileged"
        ] = True

    with pytest.raises(plan_builder.PlanError, match="A22N_FULL_STACK_SECURITY_LOCK_INVALID"):
        assemble(synthetic_lock, weaken_lock)


def test_candidate_plan_status_is_not_security_acceptance(synthetic_lock):
    plan = assemble(synthetic_lock)
    assert plan["plan_status"] == "candidate_only"
    plan["plan_status"] = "accepted"
    with pytest.raises(plan_builder.PlanError, match="A22N_PLAN_SCHEMA_REJECTED"):
        plan_builder.validate_plan(plan, synthetic_lock)


def test_validation_cross_checks_provenance_schedule_roles_and_workload(synthetic_lock):
    plan = assemble(synthetic_lock)
    mutations = [
        (
            lambda p: p["provenance"]["compose_service_names"].__setitem__(0, "unknown-service"),
            "A22N_SERVICE_INVENTORY_MISMATCH",
        ),
        (
            lambda p: p["provenance"]["services"]["news-prepare"].update(image_ref="other:tag"),
            "A22N_COMPOSE_IMAGE_ALIAS_MISMATCH",
        ),
        (
            lambda p: p["profiles"]["news"]["prepare"].update(image_ref="other:tag"),
            "A22N_RUNTIME_EVIDENCE_MISMATCH",
        ),
        (
            lambda p: p["workload_containers"][1].update(image_id="sha256:" + "0" * 64),
            "A22N_WORKLOAD_EVIDENCE_MISMATCH",
        ),
        (lambda p: p.update(prepare_timeout=1000), "A22N_SCHEDULE_INVALID"),
        (lambda p: p["profiles"]["news"].update(prepare_timeout=1000), "A22N_SCHEDULE_INVALID"),
        (
            lambda p: p["profiles"]["news"]["prepare"]["argv"].extend(["--cookie", "abc"]),
            "A22N_SENSITIVE_ARGUMENT_FORBIDDEN",
        ),
    ]
    for mutate, error in mutations:
        broken = copy.deepcopy(plan)
        mutate(broken)
        with pytest.raises(plan_builder.PlanError, match=error):
            plan_builder.validate_plan(broken, synthetic_lock)


def test_plan_schema_rejects_required_roles_and_extra_properties(synthetic_lock):
    plan = assemble(synthetic_lock)
    broken = copy.deepcopy(plan)
    broken["profiles"]["news"].pop("prepare")
    with pytest.raises(plan_builder.PlanError, match="A22N_PLAN_SCHEMA_REJECTED"):
        plan_builder.validate_plan(broken, synthetic_lock)
    broken = copy.deepcopy(plan)
    broken["profiles"]["news"]["prepare"]["unexpected"] = True
    with pytest.raises(plan_builder.PlanError, match="A22N_PLAN_SCHEMA_REJECTED"):
        plan_builder.validate_plan(broken, synthetic_lock)


def test_plan_schema_is_version_two_and_self_validating():
    schema = json.loads(
        (Path(__file__).with_name("a22n-plan.schema.json")).read_text(encoding="utf-8")
    )
    assert schema["$id"].endswith("a22n-plan-v2.json")
    assert schema["properties"]["schema_version"]["const"] == 2
    plan_builder.Draft202012Validator.check_schema(schema)


def test_full_stack_lock_schema_rejects_service_network_namespace_sharing():
    schema = json.loads(
        (Path(__file__).with_name("a22n-full-stack-security-lock.schema.json"))
        .read_text(encoding="utf-8")
    )
    pattern = schema["$defs"]["servicePin"]["properties"]["network_mode"]["pattern"]
    assert re.fullmatch(pattern, "opencode_rpc")
    assert re.fullmatch(pattern, "service:news-prepare") is None


def test_artifact_reader_rejects_symlink_oversize_secret_and_toctou(tmp_path, monkeypatch):
    target = tmp_path / "source.json"
    target.write_text("{}", encoding="utf-8")
    link = tmp_path / "linked.json"
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pass
    else:
        with pytest.raises(plan_builder.PlanError, match="A22N_ARTIFACT_INVALID"):
            plan_builder._read_json(link)

    large = tmp_path / "large.json"
    with large.open("wb") as stream:
        stream.truncate(plan_builder.MAX_ARTIFACT_BYTES + 1)
    with pytest.raises(plan_builder.PlanError, match="A22N_ARTIFACT_INVALID"):
        plan_builder._read_json(large)

    with pytest.raises(plan_builder.PlanError, match="A22N_INLINE_SECRET_VALUE"):
        plan_builder._check_no_inline_secrets({"safe": "postgres://user:password@localhost/db"})
    with pytest.raises(plan_builder.PlanError, match="A22N_INLINE_SECRET_FIELD"):
        plan_builder._check_no_inline_secrets({"secrets": {"model": {"environment": "TOKEN"}}})

    original_read = os.read
    changed = False

    def replace_while_open(fd, size):
        nonlocal changed
        content = original_read(fd, size)
        if content and not changed:
            changed = True
            try:
                target.write_text('{"changed":true}', encoding="utf-8")
            except OSError:
                pytest.skip("Windows denied concurrent modification of the open fixture")
        return content

    monkeypatch.setattr(plan_builder.os, "read", replace_while_open)
    with pytest.raises(plan_builder.PlanError, match="A22N_ARTIFACT_CHANGED_DURING_READ"):
        plan_builder._read_json(target)


def test_output_creation_is_exclusive_and_validation_is_offline(synthetic_lock, tmp_path):
    plan = assemble(synthetic_lock)
    destination = tmp_path / "a22n-plan.json"
    plan_builder.write_plan(destination, plan)
    with pytest.raises(plan_builder.PlanError, match="A22N_OUTPUT_PATH_INVALID"):
        plan_builder.write_plan(destination, plan)
    parsed = json.loads(destination.read_text(encoding="utf-8"))
    plan_builder.validate_plan(parsed, synthetic_lock)
