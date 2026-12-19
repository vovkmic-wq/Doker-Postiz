from copy import deepcopy
from uuid import UUID

import pytest

from a22n_prestart_contract import (
    PrestartContractError,
    build_candidate,
    validate_candidate,
)
from a22n_execution_gate import ExecutionGateError, require_news_russian_executable_plan


def fixture():
    services = {}
    lock_services = {}
    roles = {"web": "ui", "profile_api": "api", "postgres": "support"}
    volume = "news_state"
    networks = {"profile_internal": {"internal": True}}
    compose_volumes = {volume: {"name": volume, "external": False}}
    for index, (name, role) in enumerate(roles.items(), 1):
        digest = f"{index:064x}"
        image_ref = f"registry.invalid/{name}@sha256:{digest}"
        security = {
            "read_only": True,
            "user": "10001:10001",
            "cap_drop": ["ALL"],
            "cap_add": [],
            "devices": [],
            "pid_mode": "private",
            "ipc_mode": "private",
            "security_opt": ["no-new-privileges:true"],
            "mounts": [{"source": volume, "target": f"/data/{name}", "read_only": role != "support"}],
            "networks": ["profile_internal"],
            "ports": [],
            "resources": {"cpus": 1.0, "memory_bytes": 1024**3},
            "entrypoint": [],
            "command": ["/app/start"],
        }
        services[name] = {
            "image": image_ref,
            "read_only": True,
            "user": "10001:10001",
            "cap_drop": ["ALL"],
            "cap_add": [],
            "devices": [],
            "security_opt": ["no-new-privileges:true"],
            "ports": [],
            "networks": {"profile_internal": {}},
            "volumes": [{"type": "volume", "source": volume,
                         "target": f"/data/{name}", "read_only": role != "support"}],
            "deploy": {"resources": {"limits": {"cpus": "1.0", "memory": "1G"}}},
            "command": ["/app/start"],
        }
        lock_services[name] = {
            "role": role,
            "image_ref": image_ref,
            "image_id": f"sha256:{digest}",
            "source_receipt_sha256": "a" * 64,
            "build_receipt_sha256": "b" * 64,
            "security": security,
        }
    compose = {"services": services, "networks": networks, "volumes": compose_volumes}
    bindings = {"schema_version": 1, "instance_id": "news-synthetic", "services": roles.copy()}
    lock = {
        "schema_version": 1,
        "scope": "a22n-prestart-candidate-only",
        "instance_id": "news-synthetic",
        "agent_version": "0.15.28",
        "volume": {"path": "/srv/synthetic", "uuid": str(UUID(int=1))},
        "services": lock_services,
    }
    return compose, bindings, lock


def test_synthetic_prestart_lock_builds_candidate_only_plan():
    compose, bindings, lock = fixture()
    candidate = build_candidate(compose, bindings, lock)
    validate_candidate(candidate)
    assert candidate["plan_status"] == "candidate_only"
    assert set(candidate["services"]) == {"web", "profile_api", "postgres"}
    assert candidate["provenance"]["prestart_lock_sha256"]
    assert "not signatures or approval" in candidate["provenance"]["note"]


@pytest.mark.parametrize("missing", ["web", "profile_api"])
def test_missing_ui_or_api_role_fails_closed(missing):
    compose, bindings, lock = fixture()
    for value in (compose["services"], bindings["services"], lock["services"]):
        value.pop(missing)
    with pytest.raises(PrestartContractError, match="A22N_PRESTART_REQUIRED_ROLE_MISSING"):
        build_candidate(compose, bindings, lock)


def test_service_inventory_drift_fails_closed():
    compose, bindings, lock = fixture()
    compose["services"]["unexpected"] = deepcopy(compose["services"]["web"])
    with pytest.raises(PrestartContractError, match="A22N_PRESTART_SERVICE_INVENTORY_MISMATCH"):
        build_candidate(compose, bindings, lock)


def test_unpinned_image_alias_fails_closed():
    compose, bindings, lock = fixture()
    compose["services"]["web"]["image"] = "registry.invalid/web:latest"
    with pytest.raises(PrestartContractError, match="A22N_PRESTART_IMAGE_PIN_MISMATCH"):
        build_candidate(compose, bindings, lock)


@pytest.mark.parametrize("unsafe", [
    {"type": "bind", "source": "/var/run/docker.sock", "target": "/var/run/docker.sock", "read_only": False},
    {"type": "volume", "source": "../../host", "target": "/data", "read_only": True},
])
def test_unsafe_mounts_fail_closed(unsafe):
    compose, bindings, lock = fixture()
    compose["services"]["web"]["volumes"] = [unsafe]
    with pytest.raises(PrestartContractError, match="A22N_PRESTART_MOUNT_UNSAFE"):
        build_candidate(compose, bindings, lock)


def test_published_port_fails_closed():
    compose, bindings, lock = fixture()
    compose["services"]["web"]["ports"] = [{"target": 80, "published": 8080}]
    with pytest.raises(PrestartContractError, match="A22N_PRESTART_PUBLISHED_PORT_FORBIDDEN"):
        build_candidate(compose, bindings, lock)


@pytest.mark.parametrize("change,code", [
    (lambda service: service.update(privileged=True), "A22N_PRESTART_UNKNOWN_SERVICE_FIELD"),
    (lambda service: service.update(devices=["/dev/kvm:/dev/kvm"]), "A22N_PRESTART_DEVICE_FORBIDDEN"),
    (lambda service: service.update(cap_add=["SYS_ADMIN"]), "A22N_PRESTART_CAPABILITIES_UNSAFE"),
    (lambda service: service.update(user="root"), "A22N_PRESTART_HARDENING_REQUIRED"),
    (lambda service: service.update(user="00:10001"), "A22N_PRESTART_HARDENING_REQUIRED"),
    (lambda service: service.update(user="0000:10001"), "A22N_PRESTART_HARDENING_REQUIRED"),
    (lambda service: service.update(user="10001:001"), "A22N_PRESTART_HARDENING_REQUIRED"),
    (lambda service: service.pop("security_opt"), "A22N_PRESTART_NO_NEW_PRIVILEGES_REQUIRED"),
    (lambda service: service.update(security_opt=["no-new-privileges:false"]), "A22N_PRESTART_NO_NEW_PRIVILEGES_REQUIRED"),
    (lambda service: service.update(command=["/bin/sh", "-c", "id"]), "A22N_PRESTART_SHELL_COMMAND_FORBIDDEN"),
])
def test_unsafe_security_settings_fail_closed(change, code):
    compose, bindings, lock = fixture()
    change(compose["services"]["web"])
    with pytest.raises(PrestartContractError, match=code):
        build_candidate(compose, bindings, lock)


def test_host_network_definition_fails_closed():
    compose, bindings, lock = fixture()
    compose["networks"]["profile_internal"]["driver"] = "host"
    with pytest.raises(PrestartContractError, match="A22N_PRESTART_NETWORK_UNSUPPORTED"):
        build_candidate(compose, bindings, lock)


def test_boolean_cpu_limit_fails_closed():
    compose, bindings, lock = fixture()
    compose["services"]["web"]["deploy"]["resources"]["limits"]["cpus"] = True
    with pytest.raises(PrestartContractError, match="A22N_PRESTART_RESOURCE_INVALID"):
        build_candidate(compose, bindings, lock)


def test_candidate_status_cannot_be_promoted_by_validator():
    compose, bindings, lock = fixture()
    candidate = build_candidate(compose, bindings, lock)
    candidate["plan_status"] = "approved"
    with pytest.raises(PrestartContractError, match="A22N_PRESTART_CANDIDATE_INVALID"):
        validate_candidate(candidate)


def test_candidate_plan_is_still_refused_by_execution_gate():
    compose, bindings, lock = fixture()
    candidate = build_candidate(compose, bindings, lock)
    with pytest.raises(ExecutionGateError, match="A22N_CANDIDATE_PLAN_NOT_EXECUTABLE"):
        require_news_russian_executable_plan(candidate)


def test_candidate_role_coverage_rejects_missing_support_even_with_unknown_role():
    compose, bindings, lock = fixture()
    candidate = build_candidate(compose, bindings, lock)
    candidate["services"]["postgres"]["role"] = "unexpected"
    with pytest.raises(PrestartContractError, match="A22N_PRESTART_REQUIRED_ROLE_MISSING"):
        validate_candidate(candidate)


def test_candidate_validator_rejects_malformed_service_record_stably():
    with pytest.raises(PrestartContractError, match="A22N_PRESTART_CANDIDATE_INVALID"):
        validate_candidate({"plan_status": "candidate_only", "agent_version": "0.15.28", "services": {"x": None}})


def test_noncanonical_mount_alias_fails_closed():
    compose, bindings, lock = fixture()
    compose["services"]["web"]["volumes"][0]["target"] = "/app//data"
    with pytest.raises(PrestartContractError, match="A22N_PRESTART_MOUNT_TARGET_NONCANONICAL"):
        build_candidate(compose, bindings, lock)


def test_mount_targets_duplicate_after_normalization_fail_closed():
    compose, bindings, lock = fixture()
    existing = compose["services"]["web"]["volumes"][0]
    existing["target"] = "/app/data"
    duplicate = deepcopy(existing)
    duplicate["target"] = "/app/data/"
    compose["services"]["web"]["volumes"].append(duplicate)
    with pytest.raises(PrestartContractError, match="A22N_PRESTART_MOUNT_DUPLICATE_TARGET"):
        build_candidate(compose, bindings, lock)
