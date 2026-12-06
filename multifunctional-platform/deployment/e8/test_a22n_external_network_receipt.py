"""Synthetic adversarial tests for the offline A22 network receipt contract."""

from __future__ import annotations

import base64
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import a22n_external_network_receipt as contract
from strict_json import loads as strict_json_loads


NOW = datetime(2026, 12, 2, 12, 13, tzinfo=timezone.utc)
KEY_ID = "synthetic-owner-key-v1"


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def identifier(seed: str) -> str:
    return hashlib.sha256(seed.encode()).hexdigest()


def endpoint(*, project, service, seed, image_id, ip, mac_octet):
    return {
        "container_id": identifier(seed + "-container"),
        "container_name": seed + "-container",
        "compose_project": project,
        "service": service,
        "image_id": image_id,
        "endpoint_id": identifier(seed + "-endpoint"),
        "mac_address": f"02:00:00:00:00:{mac_octet:02x}",
        "ipv4_address": ip,
        "ipv6_address": f"fd20::{mac_octet:x}",
    }


def sign_receipt(value, key):
    unsigned = {name: item for name, item in value.items() if name != "signature"}
    return {
        **unsigned,
        "signature": {
            "algorithm": "Ed25519",
            "key_id": KEY_ID,
            "value": base64.b64encode(key.sign(canonical(unsigned))).decode("ascii"),
        },
    }


@pytest.fixture
def signed_bundle():
    key = Ed25519PrivateKey.generate()
    public = key.public_key()
    public_raw = public.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    public_pem = public.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    owner_images = {
        "profile-control-init": "sha256:" + "a" * 64,
        "profile-control-postgres": "sha256:" + "b" * 64,
    }
    news_images = {"profile-api": "sha256:" + "c" * 64}
    policy = {
        "schema_version": "a22n-external-network-policy-v1",
        "policy_id": "synthetic-a22n-pair-01",
        "issued_at": "2026-12-02T12:00:00Z",
        "expires_at": "2026-12-02T13:00:00Z",
        "key_id": KEY_ID,
        "public_key_sha256": sha(public_raw),
        "host_id": "synthetic-pve-node-01",
        "max_receipt_age_seconds": 900,
        "max_pair_gap_seconds": 300,
        "owner": {
            "compose_project": "profile-control",
            "compose_sha256": "1" * 64,
            "service_allowlist": sorted(owner_images),
            "service_image_ids": owner_images,
        },
        "news": {
            "instance_id": "news-ru-test",
            "compose_project": "news-ru-test",
            "compose_sha256": "2" * 64,
            "lock_sha256": "3" * 64,
            "service_image_ids": news_images,
        },
        "network": {
            "name": "editorial-control-news-ru-test",
            "driver": "bridge",
            "compose_owner_external": False,
            "compose_news_external": True,
            "docker_internal": True,
            "options": {},
            "ipam": {
                "driver": "default",
                "config": [{
                    "subnet": "172.20.40.0/24",
                    "gateway": "172.20.40.1",
                    "ip_range": None,
                    "aux_addresses": {},
                }, {
                    "subnet": "fd20::/64",
                    "gateway": "fd20::1",
                    "ip_range": None,
                    "aux_addresses": {},
                }],
            },
        },
    }
    policy_bytes = canonical(policy)
    policy_pin = sha(policy_bytes)
    docker_network = {
        "id": identifier("network"),
        "name": policy["network"]["name"],
        "driver": policy["network"]["driver"],
        "internal": policy["network"]["docker_internal"],
        "options": policy["network"]["options"],
        "ipam": policy["network"]["ipam"],
    }
    compose_network = {
        "owner_external": False,
        "news_external": True,
    }
    owner_endpoints = [
        endpoint(project="profile-control", service="profile-control-init", seed="owner-init",
                 image_id=owner_images["profile-control-init"], ip="172.20.40.2", mac_octet=2),
        endpoint(project="profile-control", service="profile-control-postgres", seed="owner-db",
                 image_id=owner_images["profile-control-postgres"], ip="172.20.40.3", mac_octet=3),
    ]
    news_endpoints = [
        endpoint(project="news-ru-test", service="profile-api", seed="news-api",
                 image_id=news_images["profile-api"], ip="172.20.40.4", mac_octet=4),
    ]

    def base_receipt(stage, observed_at, endpoints, precreate_digest=None):
        return {
            "schema_version": "a22n-external-network-receipt-v1",
            "stage": stage,
            "policy_sha256": policy_pin,
            "pair_id": policy["policy_id"],
            "precreate_receipt_sha256": precreate_digest,
            "owner": {
                "compose_project": policy["owner"]["compose_project"],
                "service_allowlist": policy["owner"]["service_allowlist"],
                "compose_sha256": policy["owner"]["compose_sha256"],
            },
            "news": {
                "instance_id": policy["news"]["instance_id"],
                "compose_project": policy["news"]["compose_project"],
                "compose_sha256": policy["news"]["compose_sha256"],
                "lock_sha256": policy["news"]["lock_sha256"],
            },
            "host": {"host_id": policy["host_id"], "observed_at": observed_at},
            "network": {"compose": deepcopy(compose_network), "docker": deepcopy(docker_network)},
            "endpoints": deepcopy(endpoints),
        }

    precreate_value = sign_receipt(
        base_receipt("precreate", "2026-12-02T12:10:00Z", owner_endpoints), key,
    )
    precreate_bytes = canonical(precreate_value)
    postcreate_value = sign_receipt(
        base_receipt(
            "postcreate", "2026-12-02T12:12:00Z", owner_endpoints + news_endpoints,
            sha(precreate_bytes),
        ),
        key,
    )
    return {
        "key": key,
        "public_pem": public_pem,
        "policy": policy,
        "policy_bytes": policy_bytes,
        "policy_pin": policy_pin,
        "precreate": precreate_value,
        "precreate_bytes": precreate_bytes,
        "postcreate": postcreate_value,
        "postcreate_bytes": canonical(postcreate_value),
        "owner_endpoints": owner_endpoints,
        "news_endpoints": news_endpoints,
    }


def verify(bundle, *, precreate=None, postcreate=None, policy=None, policy_pin=None, now=NOW):
    return contract.verify_receipt_pair(
        policy_bytes=bundle["policy_bytes"] if policy is None else canonical(policy),
        policy_sha256=bundle["policy_pin"] if policy_pin is None else policy_pin,
        precreate_bytes=bundle["precreate_bytes"] if precreate is None else canonical(precreate),
        postcreate_bytes=bundle["postcreate_bytes"] if postcreate is None else canonical(postcreate),
        public_key_pem=bundle["public_pem"], now=now,
    )


def resign(bundle, receipt):
    return canonical(sign_receipt(receipt, bundle["key"]))


def verify_with_policy_change(bundle, mutate_policy, mutate_post=None):
    """Resign a synthetic pair after a policy mutation, preserving its bindings."""
    policy = deepcopy(bundle["policy"])
    mutate_policy(policy)
    policy_bytes = canonical(policy)
    policy_pin = sha(policy_bytes)
    docker_network = {
        "id": identifier("network"),
        "name": policy["network"]["name"],
        "driver": policy["network"]["driver"],
        "internal": policy["network"]["docker_internal"],
        "options": deepcopy(policy["network"]["options"]),
        "ipam": deepcopy(policy["network"]["ipam"]),
    }
    pre = deepcopy(bundle["precreate"])
    pre["policy_sha256"] = policy_pin
    pre["network"]["docker"] = deepcopy(docker_network)
    pre_bytes = resign(bundle, pre)
    post = deepcopy(bundle["postcreate"])
    post["policy_sha256"] = policy_pin
    post["network"]["docker"] = deepcopy(docker_network)
    post["precreate_receipt_sha256"] = sha(pre_bytes)
    if mutate_post:
        mutate_post(post)
    post_bytes = resign(bundle, post)
    return contract.verify_receipt_pair(
        policy_bytes=policy_bytes, policy_sha256=policy_pin,
        precreate_bytes=pre_bytes, postcreate_bytes=post_bytes,
        public_key_pem=bundle["public_pem"], now=NOW,
    )


@pytest.mark.parametrize("stage", ["precreate", "postcreate"])
def test_precreate_baseline_can_be_verified_before_news_exists(signed_bundle, stage):
    kwargs = {
        "policy_bytes": signed_bundle["policy_bytes"], "policy_sha256": signed_bundle["policy_pin"],
        "precreate_bytes": signed_bundle[f"{stage}_bytes"], "public_key_pem": signed_bundle["public_pem"],
        "now": NOW,
    }
    if stage == "postcreate":
        with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_RECEIPT_PAIR_MISMATCH"):
            contract.verify_precreate_receipt(**kwargs)
    else:
        result = contract.verify_precreate_receipt(**kwargs)
        assert result["status"] == "signed_precreate_baseline_consistent"
        assert result["owner_endpoints"] == len(signed_bundle["owner_endpoints"])


def test_valid_precreate_postcreate_pair_is_artifact_consistent_only(signed_bundle):
    result = verify(signed_bundle)
    assert result["status"] == "signed_receipt_pair_consistent"
    assert result["verification_scope"] == (
        "artifact_signature_and_policy_consistency_only_not_runtime_acceptance"
    )
    assert result["owner_endpoints"] == 2
    assert result["news_endpoints"] == 1
    assert result["network_id"] == signed_bundle["precreate"]["network"]["docker"]["id"]


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (lambda value: value.update(host={**value["host"], "host_id": "other-host"}),
         "A22N_EXT_NET_RECEIPT_SCOPE_MISMATCH"),
        (lambda value: value["news"].update(lock_sha256="4" * 64),
         "A22N_EXT_NET_RECEIPT_SCOPE_MISMATCH"),
        (lambda value: value["network"]["docker"].update(internal=False),
         "A22N_EXT_NET_NETWORK_PROPERTIES_MISMATCH"),
        (lambda value: value["network"]["compose"].update(news_external=False),
         "A22N_EXT_NET_COMPOSE_OWNERSHIP_MISMATCH"),
    ],
)
def test_signed_scope_or_network_drift_is_rejected(signed_bundle, mutate, code):
    post = deepcopy(signed_bundle["postcreate"])
    mutate(post)
    post_bytes = resign(signed_bundle, post)
    with pytest.raises(contract.ExternalNetworkReceiptError, match=code):
        verify(signed_bundle, postcreate=json.loads(post_bytes))


def test_policy_pin_and_trust_key_are_required(signed_bundle):
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_POLICY_PIN_MISMATCH"):
        verify(signed_bundle, policy_pin="0" * 64)
    wrong_policy = deepcopy(signed_bundle["policy"])
    wrong_policy["host_id"] = "different-host"
    wrong_policy_bytes = canonical(wrong_policy)
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_POLICY_PIN_MISMATCH"):
        contract.verify_receipt_pair(
            policy_bytes=wrong_policy_bytes,
            policy_sha256=signed_bundle["policy_pin"],
            precreate_bytes=signed_bundle["precreate_bytes"],
            postcreate_bytes=signed_bundle["postcreate_bytes"],
            public_key_pem=signed_bundle["public_pem"], now=NOW,
        )
    whitespace_variant = json.dumps(signed_bundle["policy"], indent=2).encode()
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_POLICY_PIN_MISMATCH"):
        contract.verify_receipt_pair(
            policy_bytes=whitespace_variant,
            policy_sha256=signed_bundle["policy_pin"],
            precreate_bytes=signed_bundle["precreate_bytes"],
            postcreate_bytes=signed_bundle["postcreate_bytes"],
            public_key_pem=signed_bundle["public_pem"], now=NOW,
        )


def test_receipt_signature_and_pair_hash_are_checked(signed_bundle):
    altered = deepcopy(signed_bundle["postcreate"])
    altered["endpoints"][0]["container_name"] = "tampered-container"
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_RECEIPT_SIGNATURE_INVALID"):
        verify(signed_bundle, postcreate=altered)
    altered = deepcopy(signed_bundle["postcreate"])
    altered["precreate_receipt_sha256"] = "0" * 64
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_RECEIPT_PAIR_MISMATCH"):
        verify(signed_bundle, postcreate=json.loads(resign(signed_bundle, altered)))


def test_expired_policy_and_stale_receipt_are_rejected(signed_bundle):
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_POLICY_STALE"):
        verify(signed_bundle, now=datetime(2026, 12, 2, 13, 0, tzinfo=timezone.utc))
    stale = deepcopy(signed_bundle["postcreate"])
    stale["host"]["observed_at"] = "2026-12-02T11:00:00Z"
    stale["precreate_receipt_sha256"] = sha(signed_bundle["precreate_bytes"])
    stale_bytes = resign(signed_bundle, stale)
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_RECEIPT_TIME_INVALID"):
        verify(signed_bundle, postcreate=json.loads(stale_bytes))

    policy = deepcopy(signed_bundle["policy"])
    policy["max_receipt_age_seconds"] = 120
    policy_bytes = canonical(policy)
    policy_pin = sha(policy_bytes)
    pre = deepcopy(signed_bundle["precreate"])
    pre["policy_sha256"] = policy_pin
    pre_bytes = resign(signed_bundle, pre)
    post = deepcopy(signed_bundle["postcreate"])
    post["policy_sha256"] = policy_pin
    post["precreate_receipt_sha256"] = sha(pre_bytes)
    post_bytes = resign(signed_bundle, post)
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_RECEIPT_STALE"):
        contract.verify_receipt_pair(
            policy_bytes=policy_bytes, policy_sha256=policy_pin,
            precreate_bytes=pre_bytes, postcreate_bytes=post_bytes,
            public_key_pem=signed_bundle["public_pem"], now=NOW,
        )


def test_candidate_endpoint_on_precreate_is_rejected(signed_bundle):
    pre = deepcopy(signed_bundle["precreate"])
    pre["endpoints"].append(signed_bundle["news_endpoints"][0])
    pre_bytes = resign(signed_bundle, pre)
    post = deepcopy(signed_bundle["postcreate"])
    post["precreate_receipt_sha256"] = sha(pre_bytes)
    post_bytes = resign(signed_bundle, post)
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_CANDIDATE_ATTACHED_PRECREATE"):
        contract.verify_receipt_pair(
            policy_bytes=signed_bundle["policy_bytes"], policy_sha256=signed_bundle["policy_pin"],
            precreate_bytes=pre_bytes, postcreate_bytes=post_bytes,
            public_key_pem=signed_bundle["public_pem"], now=NOW,
        )


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda rows: rows.pop(), "A22N_EXT_NET_POSTCREATE_ENDPOINTS_INCOMPLETE"),
        (lambda rows: rows.append({
            **rows[0], "service": "unlocked-news-service",
            "container_id": identifier("extra-container"),
            "container_name": "extra-container",
            "endpoint_id": identifier("extra-endpoint"),
            "mac_address": "02:00:00:00:00:fe",
            "ipv4_address": "172.20.40.5", "ipv6_address": "fd20::5",
        }),
         "A22N_EXT_NET_UNEXPECTED_ENDPOINT"),
        (lambda rows: rows[1].update(container_id=rows[0]["container_id"]),
         "A22N_EXT_NET_ENDPOINT_IDENTITY_DUPLICATE"),
        (lambda rows: rows[1].update(endpoint_id=rows[0]["endpoint_id"]),
         "A22N_EXT_NET_ENDPOINT_IDENTITY_DUPLICATE"),
        (lambda rows: rows[1].update(mac_address=rows[0]["mac_address"]),
         "A22N_EXT_NET_ENDPOINT_IDENTITY_DUPLICATE"),
        (lambda rows: rows[1].update(ipv4_address=rows[0]["ipv4_address"]),
         "A22N_EXT_NET_ENDPOINT_IDENTITY_DUPLICATE"),
    ],
)
def test_endpoint_set_and_unique_identity_are_enforced(signed_bundle, change, code):
    post = deepcopy(signed_bundle["postcreate"])
    change(post["endpoints"])
    post_bytes = resign(signed_bundle, post)
    with pytest.raises(contract.ExternalNetworkReceiptError, match=code):
        verify(signed_bundle, postcreate=json.loads(post_bytes))


@pytest.mark.parametrize(
    ("address_field", "address", "code"),
    [
        ("ipv4_address", "172.20.41.2", "A22N_EXT_NET_ENDPOINT_IPAM_SUBNET_MISMATCH"),
        ("ipv6_address", "fd21::2", "A22N_EXT_NET_ENDPOINT_IPAM_SUBNET_MISMATCH"),
        ("ipv4_address", "172.20.40.0", "A22N_EXT_NET_ENDPOINT_IP_RESERVED"),
        ("ipv4_address", "172.20.40.255", "A22N_EXT_NET_ENDPOINT_IP_RESERVED"),
        ("ipv6_address", "fd20::", "A22N_EXT_NET_ENDPOINT_IP_RESERVED"),
        ("ipv4_address", "172.20.40.1", "A22N_EXT_NET_ENDPOINT_IP_RESERVED"),
    ],
)
def test_endpoint_addresses_must_match_ipam_and_avoid_reserved_values(
    signed_bundle, address_field, address, code,
):
    post = deepcopy(signed_bundle["postcreate"])
    post["endpoints"][-1][address_field] = address
    post_bytes = resign(signed_bundle, post)
    with pytest.raises(contract.ExternalNetworkReceiptError, match=code):
        verify(signed_bundle, postcreate=json.loads(post_bytes))


def test_endpoint_addresses_must_be_inside_allocation_range_and_avoid_aux(signed_bundle):
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_ENDPOINT_IPAM_RANGE_MISMATCH"):
        verify_with_policy_change(
            signed_bundle,
            lambda policy: policy["network"]["ipam"]["config"][0].update(
                ip_range="172.20.40.10/31",
            ),
        )
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_ENDPOINT_IP_RESERVED"):
        verify_with_policy_change(
            signed_bundle,
            lambda policy: policy["network"]["ipam"]["config"][0]["aux_addresses"].update(
                reserved="172.20.40.4",
            ),
        )


@pytest.mark.parametrize("family", [4, 6])
def test_present_address_requires_family_subnet(signed_bundle, family):
    row_index = 0 if family == 4 else 1
    address_key = "ipv4_address" if family == 4 else "ipv6_address"

    def remove_subnet(policy):
        row = policy["network"]["ipam"]["config"][row_index]
        row.update(subnet=None, gateway=None, ip_range=None, aux_addresses={})

    def verify_address_missing_subnet(post):
        post["endpoints"][-1][address_key] = (
            "172.20.40.4" if family == 4 else "fd20::4"
        )

    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_ENDPOINT_IPAM_SUBNET_MISSING"):
        verify_with_policy_change(signed_bundle, remove_subnet, verify_address_missing_subnet)


def test_overlapping_subnets_are_ambiguous(signed_bundle):
    def add_overlap(policy):
        policy["network"]["ipam"]["config"].append({
            "subnet": "172.20.40.0/25", "gateway": None, "ip_range": None,
            "aux_addresses": {},
        })

    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_ENDPOINT_IPAM_AMBIGUOUS"):
        verify_with_policy_change(signed_bundle, add_overlap)


def test_container_names_are_unique(signed_bundle):
    post = deepcopy(signed_bundle["postcreate"])
    post["endpoints"][1]["container_name"] = post["endpoints"][0]["container_name"]
    post_bytes = resign(signed_bundle, post)
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_ENDPOINT_IDENTITY_DUPLICATE"):
        verify(signed_bundle, postcreate=json.loads(post_bytes))


def test_json_depth_limit_returns_stable_receipt_error(signed_bundle):
    too_deep = (
        b"{" * (contract._MAX_JSON_DEPTH + 1) + b'"x":0'
        + b"}" * (contract._MAX_JSON_DEPTH + 1)
    )
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_JSON_DEPTH_EXCEEDED"):
        contract.verify_receipt_pair(
            policy_bytes=too_deep, policy_sha256=signed_bundle["policy_pin"],
            precreate_bytes=signed_bundle["precreate_bytes"],
            postcreate_bytes=signed_bundle["postcreate_bytes"],
            public_key_pem=signed_bundle["public_pem"], now=NOW,
        )


def test_owner_endpoint_and_network_id_must_remain_unchanged(signed_bundle):
    post = deepcopy(signed_bundle["postcreate"])
    post["endpoints"][0]["container_name"] = "replaced-owner-container"
    post_bytes = resign(signed_bundle, post)
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_OWNER_ENDPOINT_DRIFT"):
        verify(signed_bundle, postcreate=json.loads(post_bytes))
    post = deepcopy(signed_bundle["postcreate"])
    post["network"]["docker"]["id"] = identifier("replacement-network")
    post_bytes = resign(signed_bundle, post)
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_NETWORK_ID_CHANGED"):
        verify(signed_bundle, postcreate=json.loads(post_bytes))


def test_missing_owner_baseline_or_network_property_drift_is_rejected(signed_bundle):
    pre = deepcopy(signed_bundle["precreate"])
    pre["endpoints"].pop()
    pre_bytes = resign(signed_bundle, pre)
    post = deepcopy(signed_bundle["postcreate"])
    post["precreate_receipt_sha256"] = sha(pre_bytes)
    post_bytes = resign(signed_bundle, post)
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_PRECREATE_OWNER_BASELINE_MISMATCH"):
        contract.verify_receipt_pair(
            policy_bytes=signed_bundle["policy_bytes"], policy_sha256=signed_bundle["policy_pin"],
            precreate_bytes=pre_bytes, postcreate_bytes=post_bytes,
            public_key_pem=signed_bundle["public_pem"], now=NOW,
        )

    post = deepcopy(signed_bundle["postcreate"])
    post["network"]["docker"]["ipam"]["config"][0]["gateway"] = "172.20.40.254"
    post_bytes = resign(signed_bundle, post)
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_NETWORK_PROPERTIES_MISMATCH"):
        verify(signed_bundle, postcreate=json.loads(post_bytes))


def test_empty_ipv6_is_explicitly_supported_when_no_v6_address_exists(signed_bundle):
    pre = deepcopy(signed_bundle["precreate"])
    for row in pre["endpoints"]:
        row["ipv6_address"] = ""
    pre_bytes = resign(signed_bundle, pre)
    post = deepcopy(signed_bundle["postcreate"])
    for row in post["endpoints"]:
        row["ipv6_address"] = ""
    post["precreate_receipt_sha256"] = sha(pre_bytes)
    post_bytes = resign(signed_bundle, post)
    result = contract.verify_receipt_pair(
        policy_bytes=signed_bundle["policy_bytes"], policy_sha256=signed_bundle["policy_pin"],
        precreate_bytes=pre_bytes, postcreate_bytes=post_bytes,
        public_key_pem=signed_bundle["public_pem"], now=NOW,
    )
    assert result["status"] == "signed_receipt_pair_consistent"


def test_strict_json_rejects_duplicate_nested_keys(signed_bundle):
    duplicate = b'{"network":{"docker":{"internal":true,"internal":false}}}'
    with pytest.raises(ValueError, match="JSON_DUPLICATE_KEY"):
        strict_json_loads(duplicate)
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_POLICY_INVALID"):
        contract.verify_receipt_pair(
            policy_bytes=b'{"schema_version":"a","schema_version":"b"}',
            policy_sha256=signed_bundle["policy_pin"],
            precreate_bytes=signed_bundle["precreate_bytes"],
            postcreate_bytes=signed_bundle["postcreate_bytes"],
            public_key_pem=signed_bundle["public_pem"], now=NOW,
        )


def test_cli_verifies_artifacts_without_docker_actions(signed_bundle, tmp_path, capsys, monkeypatch):
    policy_path = tmp_path / "policy.json"
    pre_path = tmp_path / "pre.json"
    post_path = tmp_path / "post.json"
    key_path = tmp_path / "owner.pub"
    for path, content in (
        (policy_path, signed_bundle["policy_bytes"]),
        (pre_path, signed_bundle["precreate_bytes"]),
        (post_path, signed_bundle["postcreate_bytes"]),
        (key_path, signed_bundle["public_pem"]),
    ):
        path.write_bytes(content)
    monkeypatch.setattr(contract, "datetime", type("FixedDateTime", (), {
        "now": staticmethod(lambda _tz: NOW),
        "fromisoformat": staticmethod(datetime.fromisoformat),
    }))
    code = contract.main([
        "verify", "--policy", str(policy_path), "--policy-sha256", signed_bundle["policy_pin"],
        "--precreate", str(pre_path), "--postcreate", str(post_path), "--public-key", str(key_path),
    ])
    assert code == 0
    assert json.loads(capsys.readouterr().out)["status"] == "signed_receipt_pair_consistent"


def test_cli_input_reader_accepts_only_bounded_regular_files(tmp_path):
    ordinary = tmp_path / "ordinary.json"
    ordinary.write_bytes(b'{"ok":true}')
    assert contract._read_bounded(ordinary, 64, "INPUT_ERROR") == b'{"ok":true}'
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_INPUT_TOO_LARGE"):
        contract._read_bounded(ordinary, 2, "INPUT_ERROR")
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_INPUT_NOT_REGULAR"):
        contract._read_bounded(tmp_path, 64, "INPUT_ERROR")


def test_windows_identity_uses_cross_api_stable_fields_only():
    path_info = SimpleNamespace(
        st_dev=11, st_ino=22, st_mode=stat.S_IFREG | 0o600, st_size=2,
        st_mtime_ns=33, st_ctime_ns=44,
    )
    handle_info = SimpleNamespace(
        st_dev=11, st_ino=22, st_mode=stat.S_IFREG | 0o600, st_size=2,
        st_mtime_ns=33, st_ctime_ns=55,
    )
    assert contract._file_identity(path_info) != contract._file_identity(handle_info)
    assert contract._windows_open_identity(path_info) == contract._windows_open_identity(handle_info)


@pytest.mark.skipif(os.name != "nt", reason="Windows path/fstat identity regression")
def test_windows_reader_accepts_stable_regular_file(tmp_path):
    ordinary = tmp_path / "stable-receipt.json"
    ordinary.write_bytes(b'{"stable":true}')
    assert contract._read_bounded(ordinary, 64, "INPUT_ERROR") == b'{"stable":true}'


def test_cli_input_reader_rejects_symlink_or_reparse_point(tmp_path):
    target = tmp_path / "target.json"
    target.write_bytes(b"{}")
    link = tmp_path / "link.json"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Windows symlink creation is unavailable for this account: {type(exc).__name__}")
    code = "A22N_EXT_NET_INPUT_SYMLINK" if os.name == "nt" else "A22N_EXT_NET_INPUT_PATH_UNSAFE"
    with pytest.raises(contract.ExternalNetworkReceiptError, match=code):
        contract._read_bounded(link, 64, "INPUT_ERROR")


def test_windows_path_guard_rejects_reparse_component_without_os_symlink_privilege(
    tmp_path, monkeypatch,
):
    reparse = SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_file_attributes=0x0400)
    assert contract._windows_is_reparse(reparse)
    if os.name != "nt":
        pytest.skip("Windows path traversal is covered by the Windows-only pinned host check")
    target = tmp_path / "junction-like.json"
    target.write_bytes(b"{}")
    original_lstat = Path.lstat

    def lstat_with_reparse(self):
        if os.path.normcase(str(self)) == os.path.normcase(str(target)):
            return SimpleNamespace(
                st_mode=stat.S_IFREG | 0o600, st_dev=1, st_ino=2, st_size=2,
                st_mtime_ns=3, st_ctime_ns=4, st_file_attributes=0x0400,
            )
        return original_lstat(self)

    monkeypatch.setattr(Path, "lstat", lstat_with_reparse)
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_INPUT_SYMLINK"):
        contract._windows_path_snapshot(target)


@pytest.mark.skipif(os.name == "nt", reason="POSIX FIFO/device nodes are not available on Windows")
def test_cli_input_reader_rejects_fifo_without_blocking(tmp_path):
    import subprocess
    import sys

    fifo = tmp_path / "receipt.fifo"
    os.mkfifo(fifo)
    module_dir = str(Path(contract.__file__).parent)
    snippet = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "from pathlib import Path; import a22n_external_network_receipt as m; "
        "m._read_bounded(Path(sys.argv[2]), 128, 'INPUT_ERROR')"
    )
    with pytest.raises(subprocess.CalledProcessError) as result:
        subprocess.run(
            [sys.executable, "-c", snippet, module_dir, str(fifo)],
            capture_output=True, check=True, timeout=3,
        )
    assert b"A22N_EXT_NET_INPUT_NOT_REGULAR" in result.value.stderr


@pytest.mark.skipif(os.name == "nt", reason="POSIX device nodes are not available on Windows")
def test_cli_input_reader_rejects_device_node():
    device = Path("/dev/null")
    if not device.exists():
        pytest.skip("/dev/null is unavailable on this POSIX host")
    with pytest.raises(contract.ExternalNetworkReceiptError, match="A22N_EXT_NET_INPUT_NOT_REGULAR"):
        contract._read_bounded(device, 64, "INPUT_ERROR")
