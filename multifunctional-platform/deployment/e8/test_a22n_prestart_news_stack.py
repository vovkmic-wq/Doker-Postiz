"""Full synthetic NEWS RU stack contract against the canonical builder."""

from __future__ import annotations

from copy import deepcopy
import json

import pytest

import a22n_canonical_prestart as canonical
from strict_json import loads as strict_json_loads
from test_a22n_canonical_prestart import (
    EXPECTED_RUNTIME_SERVICES,
    _build_candidate,
    _sha,
    canonical_fixture,
)


def test_complete_synthetic_news_ru_inventory_is_candidate_only_and_exactly_pinned():
    compose, bindings, lock, manifest = canonical_fixture()
    candidate = _build_candidate(compose, bindings, lock, manifest)

    assert set(compose["services"]) == EXPECTED_RUNTIME_SERVICES
    assert set(bindings["services"]) == EXPECTED_RUNTIME_SERVICES
    assert set(lock["roles"]) == EXPECTED_RUNTIME_SERVICES
    assert set(lock["services"]) == EXPECTED_RUNTIME_SERVICES
    assert set(candidate["services"]) == EXPECTED_RUNTIME_SERVICES
    assert lock["roles"] == {name: pin["role"] for name, pin in lock["services"].items()}
    effective_fields = set(json.loads(canonical.SCHEMA_PATH.read_text(encoding="utf-8"))["$defs"]["effectiveConfig"]["required"])
    for service_name, pin in lock["services"].items():
        assert set(pin["effective_config"]) == effective_fields
        assert set(pin["effective_config"]["environment"]) <= set(pin["environment_allowlist"])
        assert len(pin["image_config_sha256"]) == 64
        assert len(pin["source_receipt_sha256"]) == 64
        assert len(pin["build_receipt_sha256"]) == 64
        assert candidate["services"][service_name]["image_config_sha256"] == pin["image_config_sha256"]
    assert "postiz" in candidate["services"]
    assert candidate["services"]["postiz"]["image_ref"].startswith("registry.invalid/")
    assert candidate["services"]["news-prepare-opencode"]["role"] == "opencode_service_sidecar"
    assert compose["services"]["news-prepare"]["networks"].keys() >= {"news-internal", "opencode_rpc"}
    assert compose["services"]["news-prepare-opencode"]["networks"].keys() == {"opencode_rpc", "profile_model"}
    assert "network_mode" not in compose["services"]["news-prepare-opencode"]
    assert candidate["services"]["news-prepare-opencode"]["security_policy"]["pid_mode"] == "private"
    assert all(
        service["security_policy"]["security_opt"] == ["no-new-privileges:true"]
        for service in candidate["services"].values()
    )
    assert all(service["image_id"].startswith("sha256:") for service in candidate["services"].values())
    prepare_config = lock["services"]["news-prepare"]["effective_config"]
    assert prepare_config["environment"]["EDITORIAL_NEWS_TRANSLATION_MODE"] == "none"
    assert prepare_config["secrets"][0]["file_ref_sha256"]
    assert prepare_config["lifecycle"]["stop_grace_period_ms"] == 10_000
    assert prepare_config["healthcheck"]["retries"] == 3
    assert prepare_config["depends_on"]["model-gateway"]["condition"] == "service_healthy"
    assert {mount["type"] for mount in prepare_config["mounts"]} == {"bind", "volume", "tmpfs"}
    assert prepare_config["resources"]["memory_bytes"] == 1024**3
    assert candidate["plan_status"] == "candidate_only"
    with pytest.raises(canonical.ExecutionGateError):
        canonical.require_news_russian_executable_plan(candidate)


@pytest.mark.parametrize("where", ["compose", "roles", "services", "bindings"])
def test_full_stack_service_inventory_fails_closed_on_missing_or_extra_services(where):
    compose, bindings, lock, manifest = canonical_fixture()
    mapping = {
        "compose": compose["services"],
        "roles": lock["roles"],
        "services": lock["services"],
        "bindings": bindings["services"],
    }[where]
    mapping.pop("postiz")
    if where == "compose":
        lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError):
        _build_candidate(compose, bindings, lock, manifest)

    compose, bindings, lock, manifest = canonical_fixture()
    mapping = {
        "compose": compose["services"],
        "roles": lock["roles"],
        "services": lock["services"],
        "bindings": bindings["services"],
    }[where]
    mapping["unreviewed-extra"] = deepcopy(next(iter(mapping.values())))
    if where == "compose":
        lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError):
        _build_candidate(compose, bindings, lock, manifest)


@pytest.mark.parametrize(
    "mutation,expected",
    [
        (lambda service: service.update(security_opt=[]), "A22N_CANONICAL_SECURITY_OPT_UNSAFE"),
        (lambda service: service.update(ports=["8080:80"]), "A22N_CANONICAL_PUBLISHED_PORT_FORBIDDEN"),
        (lambda service: service.update(image="registry.invalid/news/prepare:latest"), "A22N_CANONICAL_IMAGE_PIN_MISMATCH"),
        (lambda service: service.update(unreviewed=True), "A22N_CANONICAL_SERVICE_FIELD_UNSUPPORTED"),
        (lambda service: service.update(network_mode="host"), "A22N_CANONICAL_NETWORK_MODE_FORBIDDEN"),
    ],
)
def test_unsafe_merged_stack_changes_fail_closed(mutation, expected):
    compose, bindings, lock, manifest = canonical_fixture()
    mutation(compose["services"]["news-prepare"])
    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError, match=expected):
        _build_candidate(compose, bindings, lock, manifest)


def test_opencode_sidecar_must_not_share_a_service_network_namespace():
    compose, bindings, lock, manifest = canonical_fixture()
    compose["services"]["news-prepare-opencode"]["networks"] = {}
    compose["services"]["news-prepare-opencode"]["network_mode"] = "service:news-prepare"
    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError, match="A22N_CANONICAL_SERVICE_NAMESPACE_SHARING_FORBIDDEN"):
        _build_candidate(compose, bindings, lock, manifest)


@pytest.mark.parametrize("raw", ["{", "", "[]", '{"services":{},"services":{}}', '{"x":{"id":1,"id":2}}'])
def test_strict_json_parser_and_compose_object_validation_are_distinct(raw):
    if raw == "[]":
        parsed = strict_json_loads(raw)
        assert parsed == []
        compose, bindings, lock, manifest = canonical_fixture()
        with pytest.raises(canonical.CanonicalPrestartError, match="A22N_CANONICAL_COMPOSE_INVALID"):
            _build_candidate(parsed, bindings, lock, manifest)
        return
    with pytest.raises(ValueError):
        strict_json_loads(raw)


def test_checked_in_production_manifest_stays_incomplete_and_cannot_build_candidate():
    manifest = json.loads(canonical.MANIFEST_PATH.read_text(encoding="utf-8"))
    assert manifest["status"] == "incomplete"
    assert len(manifest["production_acceptance_compose_inputs"]["expected_runtime_services_from_sources"]) == 15
    assert manifest["required_production_services_not_in_a22n_model_fixture"]
    assert manifest["missing_production_pins"]
    with pytest.raises(canonical.CanonicalPrestartError, match="A22N_CANONICAL_FULL_STACK_INPUTS_INCOMPLETE"):
        canonical.build_candidate({}, {}, {}, manifest)
