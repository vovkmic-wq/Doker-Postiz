"""Synthetic regression tests for exact full-stack capacity sampling."""

import pytest

import soak_controller


def plan_with_services(count=15):
    service_names = [f"news-service-{index}" for index in range(count)]
    role_names = ("ingestion", "prepare", "verify_prepare", "dispatch", "backlog", "api")
    roles = {role: service_names[index] for index, role in enumerate(role_names)}
    workloads = {"postiz_ui": service_names[6], "profile_api": service_names[5]}
    support = service_names[7:]
    evidence = {
        service: {
            "container_id": f"{index + 1:064x}",
            "image_id": "sha256:" + f"{index + 100:064x}",
        }
        for index, service in enumerate(service_names)
    }
    workload_rows = [
        {"role": role, "service": service, **evidence[service]}
        for role, service in workloads.items()
    ]
    return {
        "profiles": {"news": {}},
        "workload_containers": workload_rows,
        "provenance": {
            "service_inventory": {"roles": roles, "workloads": workloads, "support": support},
            "compose_service_names": service_names,
            "services": evidence,
        },
    }


def test_sampler_inspects_all_news_roles_workloads_and_support_by_exact_pins(monkeypatch):
    plan = plan_with_services()
    expected_ids = sorted(
        row["container_id"] for row in plan["provenance"]["services"].values()
    )
    calls = []

    def fake_docker(args, **_kwargs):
        calls.append(args)
        assert args[0:2] == ["inspect", "--format"]
        assert args[2] == "{{.Id}} {{.Image}} {{.State.Pid}} {{.State.StartedAt}}"
        assert args[3:] == expected_ids
        return "\n".join(
            f"{cid} {next(row['image_id'] for row in plan['provenance']['services'].values() if row['container_id'] == cid)} 123 2026-12-02T00:00:00Z"
            for cid in expected_ids
        ).encode("ascii")

    monkeypatch.setattr(soak_controller, "docker", fake_docker)
    monkeypatch.setattr(
        soak_controller,
        "container_memory",
        lambda _cid, _pid: {"memory_current_bytes": 42},
    )

    samples = soak_controller.sample_workload_memory(plan)

    assert len(samples) == 15
    assert calls
    all_roles = [role for row in samples.values() for role in row["roles"]]
    assert "postiz_ui" in all_roles
    assert "profile_api" in all_roles
    assert "support" in all_roles
    assert all("image_id" in row and row["memory_current_bytes"] == 42 for row in samples.values())


def test_sampler_rejects_missing_service_pin_even_when_profile_roles_exist():
    plan = plan_with_services()
    plan["provenance"]["services"].pop("news-service-14")
    with pytest.raises(soak_controller.SoakError, match="E8_CAPACITY_SERVICE_INVENTORY_INVALID"):
        soak_controller._capacity_container_pins(plan)


def test_sampler_requires_profile_api_to_match_api_role():
    plan = plan_with_services()
    plan["provenance"]["service_inventory"]["workloads"]["profile_api"] = "news-service-4"
    with pytest.raises(soak_controller.SoakError, match="E8_CAPACITY_SERVICE_INVENTORY_INVALID"):
        soak_controller._capacity_container_pins(plan)


def test_sampler_rejects_duplicate_container_identity_across_services():
    plan = plan_with_services()
    plan["provenance"]["services"]["news-service-14"]["container_id"] = plan[
        "provenance"
    ]["services"]["news-service-0"]["container_id"]
    with pytest.raises(soak_controller.SoakError, match="E8_CAPACITY_RUNTIME_PIN_REQUIRED"):
        soak_controller._capacity_container_pins(plan)


def test_sampler_rejects_inspected_image_mismatch(monkeypatch):
    plan = plan_with_services()
    evidence = next(iter(plan["provenance"]["services"].values()))
    monkeypatch.setattr(
        soak_controller,
        "docker",
        lambda _args, **_kwargs: f"{evidence['container_id']} sha256:{'0' * 64} 123 2026-12-02T00:00:00Z".encode(),
    )
    monkeypatch.setattr(soak_controller, "container_memory", lambda *_args: {"memory_current_bytes": 1})
    with pytest.raises(soak_controller.SoakError, match="E8_CAPACITY_SCOPE_MISMATCH"):
        soak_controller.sample_workload_memory(plan)


def test_legacy_profile_mapping_remains_supported_with_image_pins(monkeypatch):
    container_id = "a" * 64
    image_id = "sha256:" + "b" * 64
    monkeypatch.setattr(
        soak_controller,
        "docker",
        lambda _args, **_kwargs: f"{container_id} {image_id} 123 2026-12-02T00:00:00Z".encode(),
    )
    monkeypatch.setattr(soak_controller, "container_memory", lambda *_args: {"memory_current_bytes": 9})
    samples = soak_controller.sample_workload_memory(
        {"news": {"postiz_ui": {"container_id": container_id, "image_id": image_id}}}
    )
    assert samples[container_id]["roles"] == ["news/postiz_ui"]
