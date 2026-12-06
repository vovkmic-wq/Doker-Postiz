"""Synthetic offline tests for policy/Compose/lock cross-binding."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import base64
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import a22n_control_network_binding as binding
import a22n_canonical_prestart as canonical
import a22n_candidate_binding as candidate_binding
from a22n_execution_gate import ExecutionGateError, require_news_russian_executable_plan
from test_a22n_canonical_prestart import (
    SYNTHETIC_SECRET,
    _synthetic_file_metadata,
    canonical_fixture,
)


NOW = datetime(2026, 12, 2, 12, 30, tzinfo=timezone.utc)
CONTROL_NAME = "editorial-control-news-synthetic"


def canonical_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def image_pin(seed: str) -> tuple[str, str]:
    digest = hashlib.sha256(seed.encode()).hexdigest()
    return f"registry.invalid/{seed}@sha256:{digest}", f"sha256:{digest}"


@pytest.fixture
def bundle():
    compose, news_bindings, news_lock, news_manifest = canonical_fixture()
    news_compose = deepcopy(compose)
    news_compose["networks"]["control"] = {"external": True, "name": CONTROL_NAME}
    news_compose["services"]["profile-api"]["networks"]["control"] = {}
    news_lock["services"]["profile-api"]["effective_config"]["networks"].append({
        "name": "control", "aliases": [], "ipv4_address": None, "ipv6_address": None,
    })
    news_lock["services"]["profile-api"]["effective_config"]["networks"].sort(
        key=lambda row: row["name"],
    )
    news_lock["external_network_bindings"] = {
        "control": {
            "owner_project": "editorial-profile-control",
            "owner_network_key": "control",
            "network_name": CONTROL_NAME,
            "driver": "bridge",
            "owner_external": False,
            "news_external": True,
            "expected_internal": True,
            "services": ["profile-api"],
        },
    }
    news_lock["canonical_compose_sha256"] = binding._canonical_sha(news_compose)
    news_compose_bytes = canonical_bytes(news_compose)
    news_lock_bytes = canonical_bytes(news_lock)
    news_sources = {"fixture.invalid/compose.yaml": b"synthetic canonical compose source"}
    news_lock["compose_inputs"][0]["sha256"] = sha(news_sources["fixture.invalid/compose.yaml"])
    news_lock["canonical_compose_sha256"] = binding._canonical_sha(news_compose)
    news_lock_bytes = canonical_bytes(news_lock)

    source_bytes = {
        binding._OWNER_RENDERER_PATH: b"synthetic captured instance_plan renderer source",
        binding._OWNER_TEMPLATE_PATH: b"synthetic captured control compose template",
    }
    platform_ref, platform_id = image_pin("editorial-platform")
    postgres_ref, postgres_id = image_pin("editorial-postgres")
    owner_compose = {
        "name": "editorial-profile-control",
        "services": {
            "platform-image-check": {"image": platform_ref, "network_mode": "none"},
            "profile-control-postgres": {"image": postgres_ref, "networks": {"control": {}}},
            "profile-control-init": {"image": platform_ref, "networks": {"control": {}}},
        },
        "networks": {
            "control": {"name": CONTROL_NAME, "driver": "bridge", "internal": True},
        },
    }
    owner_compose_bytes = canonical_bytes(owner_compose)
    owner_lock = {
        "schema_version": "a22n-control-owner-lock-v1",
        "scope": "candidate_only_external_network_binding",
        "project_name": "editorial-profile-control",
        "renderer": {
            "path": binding._OWNER_RENDERER_PATH,
            "sha256": sha(source_bytes[binding._OWNER_RENDERER_PATH]),
        },
        "source_files": [
            {"path": path, "sha256": sha(raw)} for path, raw in sorted(source_bytes.items())
        ],
        "rendered_compose_sha256": sha(owner_compose_bytes),
        "control_network": {
            "key": "control", "name": CONTROL_NAME, "driver": "bridge",
            "internal": True, "external": False, "options": {},
            "ipam": {
                "driver": "default",
                "config": [
                    {"subnet": "172.20.40.0/24", "gateway": "172.20.40.1",
                     "ip_range": None, "aux_addresses": {}},
                    {"subnet": "fd20::/64", "gateway": "fd20::1",
                     "ip_range": None, "aux_addresses": {}},
                ],
            },
        },
        "services": {
            "platform-image-check": {
                "role": "owner_image_preflight", "image_ref": platform_ref,
                "image_id": platform_id, "image_config_sha256": "1" * 64,
                "source_receipt_sha256": "2" * 64, "build_receipt_sha256": "3" * 64,
                "networks": [], "network_attachments": [],
            },
            "profile-control-postgres": {
                "role": "owner_control_database", "image_ref": postgres_ref,
                "image_id": postgres_id, "image_config_sha256": "4" * 64,
                "source_receipt_sha256": "5" * 64, "build_receipt_sha256": "6" * 64,
                "networks": ["control"], "network_attachments": [
                    {"name": "control", "aliases": [], "ipv4_address": None, "ipv6_address": None},
                ],
            },
            "profile-control-init": {
                "role": "owner_control_initializer", "image_ref": platform_ref,
                "image_id": platform_id, "image_config_sha256": "1" * 64,
                "source_receipt_sha256": "2" * 64, "build_receipt_sha256": "3" * 64,
                "networks": ["control"], "network_attachments": [
                    {"name": "control", "aliases": [], "ipv4_address": None, "ipv6_address": None},
                ],
            },
        },
    }
    owner_lock_bytes = canonical_bytes(owner_lock)
    news_lock["external_network_bindings"]["control"]["owner_lock_sha256"] = sha(owner_lock_bytes)
    news_lock_bytes = canonical_bytes(news_lock)
    private = Ed25519PrivateKey.generate()
    raw_key = private.public_key().public_bytes(
        encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw,
    )
    policy = {
        "schema_version": "a22n-external-network-policy-v1",
        "policy_id": "synthetic-binding-01",
        "issued_at": "2026-12-02T12:00:00Z", "expires_at": "2026-12-02T13:00:00Z",
        "key_id": "synthetic-owner-key", "public_key_sha256": sha(raw_key),
        "host_id": "synthetic-pve-node", "max_receipt_age_seconds": 900,
        "max_pair_gap_seconds": 300,
        "owner": {
            "compose_project": owner_lock["project_name"],
            "compose_sha256": sha(owner_compose_bytes),
            "service_allowlist": ["profile-control-init", "profile-control-postgres"],
            "service_image_ids": {
                "profile-control-init": platform_id,
                "profile-control-postgres": postgres_id,
            },
        },
        "news": {
            "instance_id": news_lock["instance_id"],
            "compose_project": news_lock["project_name"],
            "compose_sha256": sha(news_compose_bytes),
            "lock_sha256": sha(news_lock_bytes),
            "service_image_ids": {
                "profile-api": news_lock["services"]["profile-api"]["image_id"],
            },
        },
        "network": {
            "name": CONTROL_NAME, "driver": "bridge",
            "compose_owner_external": False, "compose_news_external": True,
            "docker_internal": True, "options": {},
            "ipam": owner_lock["control_network"]["ipam"],
        },
    }
    policy_bytes = canonical_bytes(policy)
    return {
        "policy": policy, "policy_bytes": policy_bytes, "policy_sha256": sha(policy_bytes),
        "owner_lock": owner_lock, "owner_lock_bytes": owner_lock_bytes,
        "owner_pin": sha(owner_lock_bytes), "owner_source_bytes": source_bytes,
        "owner_compose": owner_compose, "owner_compose_bytes": owner_compose_bytes,
        "news_lock": news_lock, "news_lock_bytes": news_lock_bytes,
        "news_sources": news_sources, "news_compose": news_compose,
        "news_compose_bytes": news_compose_bytes,
        "bindings": news_bindings, "manifest": news_manifest,
    }


def test_vm113_owner_lock_accepts_only_exact_local_ids_and_explicit_matching_subnet(bundle):
    lock = deepcopy(bundle["owner_lock"])
    compose = deepcopy(bundle["owner_compose"])
    lock["project_name"] = "a22n-vm113-control-audit"
    for name, pin in lock["services"].items():
        pin["image_ref"] = pin["image_id"]
        compose["services"][name]["image"] = pin["image_id"]
    compose["networks"]["control"]["ipam"] = {
        "config": [{"subnet": row["subnet"]} for row in lock["control_network"]["ipam"]["config"]],
    }
    binding._check_service_inventory(compose, lock, owner=True)
    binding._owner_network(compose["networks"], lock, bundle["policy"]["network"])
    compose["networks"]["control"]["ipam"]["config"][0]["subnet"] = "198.19.128.48/28"
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_OWNER_NETWORK_MISMATCH"):
        binding._owner_network(compose["networks"], lock, bundle["policy"]["network"])
    name = next(iter(lock["services"]))
    lock["services"][name]["image_ref"] = compose["services"][name]["image"] = "sha256:" + "0" * 64
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_OWNER_SERVICE_IMAGE_RECEIPT_REFERENCE_INVALID"):
        binding._check_service_inventory(compose, lock, owner=True)


def bind(bundle, *, trusted_owner_lock_sha256="default", policy=None,
         owner_lock=None, owner_source_bytes=None, owner_compose=None,
         news_source_bytes=None, news_compose=None, news_lock=None):
    owner_lock = bundle["owner_lock"] if owner_lock is None else owner_lock
    owner_lock_bytes = canonical_bytes(owner_lock)
    owner_compose_bytes = canonical_bytes(
        bundle["owner_compose"] if owner_compose is None else owner_compose,
    )
    news_compose = bundle["news_compose"] if news_compose is None else news_compose
    update_owner_binding = news_lock is None
    news_lock = deepcopy(bundle["news_lock"] if news_lock is None else news_lock)
    if update_owner_binding and "external_network_bindings" in news_lock:
        news_lock["external_network_bindings"]["control"]["owner_lock_sha256"] = sha(owner_lock_bytes)
    news_compose_bytes = canonical_bytes(news_compose)
    news_lock["canonical_compose_sha256"] = binding._canonical_sha(news_compose)
    news_lock_bytes = canonical_bytes(news_lock)
    policy = deepcopy(bundle["policy"] if policy is None else policy)
    policy["owner"]["compose_sha256"] = sha(owner_compose_bytes)
    policy["news"]["compose_sha256"] = sha(news_compose_bytes)
    policy["news"]["lock_sha256"] = sha(news_lock_bytes)
    policy_bytes = canonical_bytes(policy)
    return binding.bind_control_network_candidate(
        policy_bytes=policy_bytes,
        owner_lock_bytes=owner_lock_bytes,
        trusted_owner_lock_sha256=(sha(owner_lock_bytes) if trusted_owner_lock_sha256 == "default"
                                   else trusted_owner_lock_sha256),
        owner_source_bytes=(bundle["owner_source_bytes"] if owner_source_bytes is None
                            else owner_source_bytes),
        owner_compose_bytes=owner_compose_bytes,
        news_source_bytes=(bundle["news_sources"] if news_source_bytes is None else news_source_bytes),
        news_compose_bytes=news_compose_bytes,
        news_lock_bytes=news_lock_bytes,
        policy_sha256=sha(policy_bytes), now=NOW,
    )


def test_vm113_binding_matches_three_news_services_and_only_live_owner_endpoint(bundle):
    owner_project, project = "a22n-vm113-control-audit", "a22n-vm113-news-audit"
    owner_lock, owner_compose, news_lock, news_compose, policy = (
        deepcopy(bundle[key]) for key in ("owner_lock", "owner_compose", "news_lock", "news_compose", "policy")
    )
    owner_lock["project_name"] = owner_compose["name"] = policy["owner"]["compose_project"] = owner_project
    news_lock["project_name"] = news_compose["name"] = policy["news"]["compose_project"] = project
    owner_lock["rendered_compose_sha256"] = sha(canonical_bytes(owner_compose))
    owner_service = "profile-control-postgres"
    policy["owner"]["service_allowlist"] = [owner_service]
    policy["owner"]["service_image_ids"] = {owner_service: owner_lock["services"][owner_service]["image_id"]}
    for name in ("news-poll-worker", "news-prepare"):
        news_compose["services"][name]["networks"]["control"] = {}
        networks = news_lock["services"][name]["effective_config"]["networks"]
        networks.append({"name": "control", "aliases": [], "ipv4_address": None, "ipv6_address": None})
        networks.sort(key=lambda row: row["name"])
    services = ["news-poll-worker", "news-prepare", "profile-api"]
    news_lock["external_network_bindings"]["control"].update(
        owner_project=owner_project, owner_lock_sha256=sha(canonical_bytes(owner_lock)), services=services,
    )
    policy["news"]["service_image_ids"] = {name: news_lock["services"][name]["image_id"] for name in services}
    result = bind(bundle, owner_lock=owner_lock, owner_compose=owner_compose,
                  news_lock=news_lock, news_compose=news_compose, policy=policy)
    assert result["news_network_services"] == services and result["executable"] is False
    policy["owner"]["service_allowlist"].append("profile-control-init")
    policy["owner"]["service_image_ids"]["profile-control-init"] = owner_lock["services"]["profile-control-init"]["image_id"]
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_POLICY_OWNER_SERVICE_MAP_MISMATCH"):
        bind(bundle, owner_lock=owner_lock, owner_compose=owner_compose,
             news_lock=news_lock, news_compose=news_compose, policy=policy)


def test_synthetic_exact_binding_is_candidate_only_and_execution_stays_denied(bundle):
    result = bind(bundle)
    assert result["plan_status"] == "candidate_only"
    assert result["binding_status"] == "bound_candidate_only"
    assert result["executable"] is False
    assert result["owner_network_services"] == ["profile-control-init", "profile-control-postgres"]
    assert result["news_network_services"] == ["profile-api"]
    with pytest.raises(ExecutionGateError, match="A22N_CANDIDATE_PLAN_NOT_EXECUTABLE"):
        require_news_russian_executable_plan(result)


def test_missing_or_changed_external_owner_pin_never_accepts(bundle):
    result = bind(bundle, trusted_owner_lock_sha256=None)
    assert result["binding_status"] == "incomplete"
    assert result["owner_lock_pin_matched"] is False
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_OWNER_LOCK_PIN_MISMATCH"):
        bind(bundle, trusted_owner_lock_sha256="0" * 64)


def test_tampered_source_or_swapped_compose_is_rejected(bundle):
    sources = dict(bundle["owner_source_bytes"])
    sources[binding._OWNER_RENDERER_PATH] += b" changed"
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_OWNER_SOURCE_HASH_MISMATCH"):
        bind(bundle, owner_source_bytes=sources)
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_OWNER_COMPOSE_HASH_MISMATCH"):
        binding.bind_control_network_candidate(
            policy_bytes=bundle["policy_bytes"], owner_lock_bytes=bundle["owner_lock_bytes"],
            trusted_owner_lock_sha256=bundle["owner_pin"],
            owner_source_bytes=bundle["owner_source_bytes"],
            owner_compose_bytes=bundle["news_compose_bytes"],
            news_source_bytes=bundle["news_sources"],
            news_compose_bytes=bundle["news_compose_bytes"],
            news_lock_bytes=bundle["news_lock_bytes"],
            policy_sha256=bundle["policy_sha256"], now=NOW,
        )


def test_changed_news_rendered_bytes_and_news_project_swap_are_rejected(bundle):
    changed = deepcopy(bundle["news_compose"])
    changed["services"]["profile-api"]["image"] = "registry.invalid/other@sha256:" + "c" * 64
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_COMPOSE_OR_LOCK_HASH_MISMATCH"):
        binding.bind_control_network_candidate(
            policy_bytes=bundle["policy_bytes"], owner_lock_bytes=bundle["owner_lock_bytes"],
            trusted_owner_lock_sha256=bundle["owner_pin"],
            owner_source_bytes=bundle["owner_source_bytes"],
            owner_compose_bytes=bundle["owner_compose_bytes"],
            news_source_bytes=bundle["news_sources"],
            news_compose_bytes=canonical_bytes(changed),
            news_lock_bytes=bundle["news_lock_bytes"],
            policy_sha256=bundle["policy_sha256"], now=NOW,
        )

    swapped = deepcopy(bundle["news_compose"])
    swapped["name"] = bundle["owner_lock"]["project_name"]
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_PROJECT_IDENTITY_MISMATCH"):
        bind(bundle, news_compose=swapped)


def test_policy_extra_owner_or_news_image_map_is_not_authoritative(bundle):
    altered = deepcopy(bundle["policy"])
    altered["owner"]["service_allowlist"].append("attacker-service")
    altered["owner"]["service_image_ids"]["attacker-service"] = "sha256:" + "d" * 64
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_POLICY_OWNER_SERVICE_MAP_MISMATCH"):
        bind(bundle, policy=altered)
    altered = deepcopy(bundle["policy"])
    altered["news"]["service_image_ids"]["postiz"] = "sha256:" + "e" * 64
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_POLICY_NEWS_SERVICE_MAP_MISMATCH"):
        bind(bundle, policy=altered)


def test_extra_or_wrongly_attached_services_are_rejected(bundle):
    altered_news = deepcopy(bundle["news_compose"])
    altered_news["services"]["news-prepare"]["networks"]["control"] = {}
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_NETWORK_ATTACHMENT_MISMATCH"):
        bind(bundle, news_compose=altered_news)
    altered_news = deepcopy(bundle["news_compose"])
    altered_news["services"]["postiz"]["networks"]["control"] = {}
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_NETWORK_ATTACHMENT_MISMATCH"):
        bind(bundle, news_compose=altered_news)
    altered_news = deepcopy(bundle["news_compose"])
    altered_news["services"]["news-prepare-opencode"]["networks"]["control"] = {}
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_NETWORK_ATTACHMENT_MISMATCH"):
        bind(bundle, news_compose=altered_news)
    altered_news = deepcopy(bundle["news_compose"])
    altered_news["services"]["unexpected-news-service"] = {
        "image": "registry.invalid/extra@sha256:" + "a" * 64,
        "networks": {"control": {}},
    }
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_SERVICE_INVENTORY_MISMATCH"):
        bind(bundle, news_compose=altered_news)
    altered_owner = deepcopy(bundle["owner_compose"])
    altered_owner["services"]["unexpected-owner"] = {
        "image": "registry.invalid/extra@sha256:" + "b" * 64,
        "networks": {"control": {}},
    }
    altered_owner_lock = deepcopy(bundle["owner_lock"])
    altered_owner_lock["rendered_compose_sha256"] = sha(canonical_bytes(altered_owner))
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_OWNER_SERVICE_INVENTORY_MISMATCH"):
        bind(bundle, owner_lock=altered_owner_lock, owner_compose=altered_owner)


def test_detached_profile_api_and_external_network_drift_are_rejected(bundle):
    altered_news = deepcopy(bundle["news_compose"])
    altered_news["services"]["profile-api"]["networks"].pop("control")
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_NETWORK_ATTACHMENT_MISMATCH"):
        bind(bundle, news_compose=altered_news)


@pytest.mark.parametrize("field,value", [("enable_ipv6", True), ("attachable", True), ("labels", {"x": "y"})])
def test_owner_control_network_rejects_unknown_definition_fields(bundle, field, value):
    altered_compose = deepcopy(bundle["owner_compose"])
    altered_compose["networks"]["control"][field] = value
    altered_lock = deepcopy(bundle["owner_lock"])
    altered_lock["rendered_compose_sha256"] = sha(canonical_bytes(altered_compose))
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_OWNER_NETWORK_MISMATCH"):
        bind(bundle, owner_compose=altered_compose, owner_lock=altered_lock)


@pytest.mark.parametrize("field,value", [("enable_ipv6", True), ("attachable", True), ("driver", "bridge")])
def test_news_external_control_network_rejects_unknown_or_owned_properties(bundle, field, value):
    altered_compose = deepcopy(bundle["news_compose"])
    altered_compose["networks"]["control"][field] = value
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_EXTERNAL_NETWORK_MISMATCH"):
        bind(bundle, news_compose=altered_compose)
    altered_news = deepcopy(bundle["news_compose"])
    altered_news["networks"]["control"]["name"] = "wrong-control-net"
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_EXTERNAL_NETWORK_MISMATCH"):
        bind(bundle, news_compose=altered_news)
    altered_news = deepcopy(bundle["news_compose"])
    altered_news["networks"]["unexpected-external"] = {
        "external": True, "name": "unlocked-external",
    }
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_NETWORK_INVENTORY_MISMATCH"):
        bind(bundle, news_compose=altered_news)


@pytest.mark.parametrize("service_name", ["news-poll-worker", "model-gateway"])
def test_other_news_roles_cannot_attach_to_owner_control_edge(bundle, service_name):
    altered_news = deepcopy(bundle["news_compose"])
    altered_news["services"][service_name]["networks"]["control"] = {}
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_NETWORK_ATTACHMENT_MISMATCH"):
        bind(bundle, news_compose=altered_news)


def test_policy_must_match_owner_lock_images_and_compose_image_ids(bundle):
    altered = deepcopy(bundle["owner_lock"])
    altered["services"]["profile-control-init"]["image_id"] = "sha256:" + "f" * 64
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_POLICY_OWNER_SERVICE_MAP_MISMATCH"):
        bind(bundle, owner_lock=altered)
    altered = deepcopy(bundle["news_lock"])
    altered["services"]["profile-api"]["image_id"] = "sha256:" + "f" * 64
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_POLICY_NEWS_SERVICE_MAP_MISMATCH"):
        bind(bundle, news_lock=altered)
    altered = deepcopy(bundle["news_compose"])
    altered["services"]["profile-api"]["image"] = "registry.invalid/replaced@sha256:" + "f" * 64
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_SERVICE_IMAGE_REF_MISMATCH"):
        bind(bundle, news_compose=altered)


def test_registry_manifest_digest_is_not_mistaken_for_local_image_config_id(bundle):
    altered_owner = deepcopy(bundle["owner_compose"])
    registry_ref = "registry.invalid/repackaged@sha256:" + "9" * 64
    altered_owner["services"]["profile-control-init"]["image"] = registry_ref
    altered_lock = deepcopy(bundle["owner_lock"])
    altered_lock["services"]["profile-control-init"]["image_ref"] = registry_ref
    altered_lock["rendered_compose_sha256"] = sha(canonical_bytes(altered_owner))
    assert altered_lock["services"]["profile-control-init"]["image_id"] != "sha256:" + "9" * 64
    result = bind(bundle, owner_lock=altered_lock, owner_compose=altered_owner)
    assert result["executable"] is False


def test_external_news_binding_pins_exact_owner_lock_hash(bundle):
    altered = deepcopy(bundle["news_lock"])
    altered["external_network_bindings"]["control"]["owner_lock_sha256"] = "0" * 64
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_EXTERNAL_NETWORK_LOCK_MISMATCH"):
        bind(bundle, news_lock=altered)


@pytest.mark.parametrize("side", ["owner", "news"])
def test_network_alias_and_address_attachments_are_compared_to_lock(bundle, side):
    if side == "owner":
        altered = deepcopy(bundle["owner_compose"])
        altered["services"]["profile-control-init"]["networks"]["control"] = {
            "aliases": ["unexpected-alias"],
        }
        altered_lock = deepcopy(bundle["owner_lock"])
        altered_lock["rendered_compose_sha256"] = sha(canonical_bytes(altered))
        with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_OWNER_NETWORK_ATTACHMENT_MISMATCH"):
            bind(bundle, owner_compose=altered, owner_lock=altered_lock)
    else:
        altered = deepcopy(bundle["news_compose"])
        altered["services"]["profile-api"]["networks"]["control"] = {
            "aliases": ["unexpected-alias"], "ipv4_address": "172.20.40.10",
        }
        with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_NETWORK_ATTACHMENT_MISMATCH"):
            bind(bundle, news_compose=altered)


def test_owner_role_drift_and_project_identity_swap_are_rejected(bundle):
    altered_lock = deepcopy(bundle["owner_lock"])
    altered_lock["services"]["profile-control-init"]["role"] = "unexpected_role"
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_OWNER_ROLE_INVENTORY_MISMATCH"):
        bind(bundle, owner_lock=altered_lock)
    altered_owner = deepcopy(bundle["owner_compose"])
    altered_owner["name"] = bundle["news_lock"]["project_name"]
    altered_lock = deepcopy(bundle["owner_lock"])
    altered_lock["project_name"] = bundle["news_lock"]["project_name"]
    altered_lock["rendered_compose_sha256"] = sha(canonical_bytes(altered_owner))
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_PROJECT_IDENTITY_MISMATCH"):
        bind(bundle, owner_lock=altered_lock, owner_compose=altered_owner)


def test_lock_hash_drift_is_rejected_before_binding(bundle):
    altered = deepcopy(bundle["news_lock"])
    altered["roles"]["profile-api"] = "wrong_role"
    lock_bytes = canonical_bytes(altered)
    with pytest.raises(binding.ControlNetworkBindingError, match="A22N_BIND_NEWS_COMPOSE_OR_LOCK_HASH_MISMATCH"):
        binding.bind_control_network_candidate(
            policy_bytes=bundle["policy_bytes"], owner_lock_bytes=bundle["owner_lock_bytes"],
            trusted_owner_lock_sha256=bundle["owner_pin"],
            owner_source_bytes=bundle["owner_source_bytes"],
            owner_compose_bytes=bundle["owner_compose_bytes"],
            news_source_bytes=bundle["news_sources"],
            news_compose_bytes=bundle["news_compose_bytes"], news_lock_bytes=lock_bytes,
            policy_sha256=bundle["policy_sha256"], now=NOW,
        )


def test_legacy_canonical_builder_and_execution_allowlist_remain_closed(bundle):
    compose, bound, lock, manifest = canonical_fixture()
    compose["networks"]["control"] = {"external": True, "name": CONTROL_NAME}
    compose["services"]["profile-api"]["networks"]["control"] = {}
    lock["external_network_bindings"] = {
        "control": {
            "owner_project": "editorial-profile-control", "owner_network_key": "control",
            "network_name": CONTROL_NAME, "driver": "bridge", "owner_external": False,
            "news_external": True, "expected_internal": True, "services": ["profile-api"],
        },
    }
    lock["canonical_compose_sha256"] = canonical._sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError):
        canonical.build_candidate(compose, bound, lock, manifest)


def _sign_receipt(value, key, key_id):
    unsigned = {name: item for name, item in value.items() if name != "signature"}
    return {
        **unsigned,
        "signature": {
            "algorithm": "Ed25519", "key_id": key_id,
            "value": base64.b64encode(key.sign(canonical_bytes(unsigned))).decode("ascii"),
        },
    }


def _receipt_endpoint(project, service, seed, image_id, *, ipv4, ordinal):
    return {
        "container_id": hashlib.sha256((seed + "-container").encode()).hexdigest(),
        "container_name": seed,
        "compose_project": project,
        "service": service,
        "image_id": image_id,
        "endpoint_id": hashlib.sha256((seed + "-endpoint").encode()).hexdigest(),
        "mac_address": f"02:00:00:00:00:{ordinal:02x}",
        "ipv4_address": ipv4,
        "ipv6_address": f"fd20::{ordinal:x}",
    }


def _candidate_evidence(bundle, signed_key):
    compose = deepcopy(bundle["news_compose"])
    lock = deepcopy(bundle["news_lock"])
    compose_bytes = canonical_bytes(compose)
    lock_bytes = canonical_bytes(lock)
    policy = deepcopy(bundle["policy"])
    public_key = signed_key.public_key()
    public_raw = public_key.public_bytes(
        encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw,
    )
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    policy["public_key_sha256"] = sha(public_raw)
    policy["owner"]["compose_sha256"] = sha(bundle["owner_compose_bytes"])
    policy["news"]["compose_sha256"] = sha(compose_bytes)
    policy["news"]["lock_sha256"] = sha(lock_bytes)
    policy["network"]["name"] = CONTROL_NAME
    policy["network"]["ipam"] = deepcopy(bundle["owner_lock"]["control_network"]["ipam"])
    policy_bytes = canonical_bytes(policy)
    policy_sha = sha(policy_bytes)
    network = {
        "id": sha(b"network-id"), "name": CONTROL_NAME, "driver": "bridge",
        "internal": True, "options": {}, "ipam": policy["network"]["ipam"],
    }
    owner_project = policy["owner"]["compose_project"]
    news_project = policy["news"]["compose_project"]
    owner_endpoints = [
        _receipt_endpoint(owner_project, service, service, image_id,
                          ipv4=f"172.20.40.{ordinal}", ordinal=ordinal)
        for ordinal, (service, image_id) in enumerate(
            policy["owner"]["service_image_ids"].items(), start=2,
        )
    ]
    news_endpoints = [
        _receipt_endpoint(news_project, service, service, image_id,
                          ipv4="172.20.40.10", ordinal=10)
        for service, image_id in policy["news"]["service_image_ids"].items()
    ]

    def receipt_value(stage, observed_at, endpoints, previous_sha=None):
        unsigned = {
            "schema_version": "a22n-external-network-receipt-v1",
            "stage": stage, "policy_sha256": policy_sha, "pair_id": policy["policy_id"],
            "precreate_receipt_sha256": previous_sha,
            "owner": {
                "compose_project": owner_project,
                "service_allowlist": policy["owner"]["service_allowlist"],
                "compose_sha256": policy["owner"]["compose_sha256"],
            },
            "news": {
                "instance_id": policy["news"]["instance_id"],
                "compose_project": news_project,
                "compose_sha256": policy["news"]["compose_sha256"],
                "lock_sha256": policy["news"]["lock_sha256"],
            },
            "host": {"host_id": policy["host_id"], "observed_at": observed_at},
            "network": {
                "compose": {"owner_external": False, "news_external": True},
                "docker": network,
            },
            "endpoints": endpoints,
        }
        return _sign_receipt(unsigned, signed_key, policy["key_id"])

    precreate = receipt_value("precreate", "2026-12-02T12:28:00Z", owner_endpoints)
    precreate_bytes = canonical_bytes(precreate)
    postcreate = receipt_value(
        "postcreate", "2026-12-02T12:29:00Z", owner_endpoints + news_endpoints,
        sha(precreate_bytes),
    )
    return {
        "policy_bytes": policy_bytes, "policy_sha256": policy_sha,
        "precreate_receipt_bytes": precreate_bytes,
        "postcreate_receipt_bytes": canonical_bytes(postcreate),
        "public_key_pem": public_pem,
        "trusted_owner_lock_sha256": bundle["owner_pin"],
        "owner_lock_bytes": bundle["owner_lock_bytes"],
        "owner_source_bytes": bundle["owner_source_bytes"],
        "owner_compose_bytes": bundle["owner_compose_bytes"],
        "news_source_bytes": bundle["news_sources"],
    }


def _candidate_filesystem(compose, lock, root):
    instance_root = root / "srv" / "max-postiz-e1" / lock["instance_id"]
    settings = instance_root / "settings"
    secrets = instance_root / "secrets"
    settings.mkdir(parents=True, exist_ok=True)
    secrets.mkdir(parents=True, exist_ok=True)
    (settings / "source.json").write_bytes(b'{"fixture":"stable"}\n')
    secret_file = secrets / "model_gateway_token.fixture"
    secret_file.write_bytes(SYNTHETIC_SECRET)
    if os.name != "nt":
        os.chmod(instance_root.parent, 0o755)  # noqa: S103 - isolated fixture
        os.chmod(instance_root, 0o700)
        os.chmod(secrets, 0o700)
        os.chmod(secret_file, 0o400)
    for service_name, service in compose["services"].items():
        for mount in service.get("volumes", []):
            if mount.get("type") != "bind":
                continue
            digest = canonical._bind_source_digest(mount["source"], root, test_filesystem=True)
            for expected in lock["services"][service_name]["effective_config"]["mounts"]:
                if (expected.get("type"), expected.get("source"), expected.get("target")) == (
                    "bind", mount["source"], mount["target"],
                ):
                    expected["source_sha256"] = digest
    lock["secret_file_refs"]["model_gateway_token"] = sha(SYNTHETIC_SECRET)
    metadata = _synthetic_file_metadata(secret_file.stat(), secret_file)
    lock["secret_file_policy"]["model_gateway_token"] = {
        "uid": metadata[0], "gid": metadata[1], "mode": metadata[2],
    }


def test_signed_receipt_pair_is_bound_into_candidate_and_gate_stays_closed(bundle, tmp_path):
    compose = deepcopy(bundle["news_compose"])
    lock = deepcopy(bundle["news_lock"])
    compose_bytes = canonical_bytes(compose)
    manifest = deepcopy(bundle["manifest"])
    key = Ed25519PrivateKey.generate()
    root = tmp_path / "filesystem"
    root.mkdir()
    _candidate_filesystem(compose, lock, root)
    manifest["compose_inputs_in_merge_order"] = deepcopy(lock["compose_inputs"])
    lock["manifest_sha256"] = canonical._manifest_hash(manifest)
    lock_bytes = canonical_bytes(lock)
    evidence = _candidate_evidence({**bundle, "news_compose": compose, "news_lock": lock,
                                    "news_compose_bytes": compose_bytes,
                                    "news_lock_bytes": lock_bytes}, key)
    def metadata_for_host(info, path=None):
        uid, gid, mode = _synthetic_file_metadata(info, path)
        if path is not None and Path(path).name == "max-postiz-e1":
            return 0, 0, mode
        return uid, gid, mode

    with patch.object(canonical, "_file_metadata", side_effect=metadata_for_host):
        candidate = candidate_binding.build_candidate_with_external_control(
            news_compose_bytes=compose_bytes, bindings=bundle["bindings"],
            news_lock_bytes=lock_bytes, manifest=manifest, evidence=evidence,
            now=NOW, filesystem_root=root, test_filesystem=True,
        )
    binding_evidence = candidate["external_network_binding_evidence"]
    assert candidate["plan_status"] == "candidate_only"
    assert candidate["executable"] is False
    assert binding_evidence["network_id"] == sha(b"network-id")
    assert binding_evidence["policy_sha256"] == evidence["policy_sha256"]
    assert binding_evidence["precreate_receipt_sha256"] == sha(evidence["precreate_receipt_bytes"])
    assert binding_evidence["postcreate_receipt_sha256"] == sha(evidence["postcreate_receipt_bytes"])
    assert binding_evidence["owner_lock_sha256"] == evidence["trusted_owner_lock_sha256"]
    assert binding_evidence["news_compose_sha256"] == sha(compose_bytes)
    assert binding_evidence["news_lock_sha256"] == sha(lock_bytes)
    receipt_value = json.loads(evidence["postcreate_receipt_bytes"])
    identity_fields = (
        "compose_project", "service", "container_id", "container_name", "image_id",
        "endpoint_id", "mac_address", "ipv4_address", "ipv6_address",
    )
    identities = [
        {field: row[field] for field in identity_fields}
        for row in receipt_value["endpoints"]
    ]
    identities.sort(key=lambda row: (row["compose_project"], row["service"]))
    assert binding_evidence["endpoint_identity_sha256"] == sha(canonical_bytes(identities))
    assert candidate["external_networks"]["control"]["network_id"] == sha(b"network-id")
    with pytest.raises(ExecutionGateError, match="A22N_CANDIDATE_PLAN_NOT_EXECUTABLE"):
        require_news_russian_executable_plan(candidate)


def test_receipt_candidate_rejects_missing_owner_pin_or_tampered_receipt(bundle):
    key = Ed25519PrivateKey.generate()
    with pytest.raises(candidate_binding.CandidateBindingError, match="A22N_CANDIDATE_EVIDENCE_INCOMPLETE"):
        candidate_binding.build_candidate_with_external_control(
            news_compose_bytes=bundle["news_compose_bytes"], bindings=bundle["bindings"],
            news_lock_bytes=bundle["news_lock_bytes"], manifest=bundle["manifest"],
            evidence={"receipt_verifier_result": {"network_id": sha(b"network-id")}}, now=NOW,
        )
    evidence = _candidate_evidence(bundle, key)
    evidence["trusted_owner_lock_sha256"] = "0" * 64
    with pytest.raises(candidate_binding.CandidateBindingError, match="A22N_BIND_OWNER_LOCK_PIN_MISMATCH"):
        candidate_binding.build_candidate_with_external_control(
            news_compose_bytes=bundle["news_compose_bytes"], bindings=bundle["bindings"],
            news_lock_bytes=bundle["news_lock_bytes"], manifest=bundle["manifest"],
            evidence=evidence, now=NOW,
        )
    evidence = _candidate_evidence(bundle, key)
    evidence["trusted_owner_lock_sha256"] = None
    with pytest.raises(candidate_binding.CandidateBindingError, match="A22N_CANDIDATE_OWNER_PIN_REQUIRED"):
        candidate_binding.build_candidate_with_external_control(
            news_compose_bytes=bundle["news_compose_bytes"], bindings=bundle["bindings"],
            news_lock_bytes=bundle["news_lock_bytes"], manifest=bundle["manifest"],
            evidence=evidence, now=NOW,
        )
    evidence = _candidate_evidence(bundle, key)
    altered_receipt = json.loads(evidence["postcreate_receipt_bytes"])
    altered_receipt["endpoints"][-1]["container_name"] = "tampered-container"
    evidence["postcreate_receipt_bytes"] = canonical_bytes(altered_receipt)
    with pytest.raises(candidate_binding.CandidateBindingError,
                       match="A22N_EXT_NET_RECEIPT_SIGNATURE_INVALID"):
        candidate_binding.build_candidate_with_external_control(
            news_compose_bytes=bundle["news_compose_bytes"], bindings=bundle["bindings"],
            news_lock_bytes=bundle["news_lock_bytes"], manifest=bundle["manifest"],
            evidence=evidence, now=NOW,
        )
