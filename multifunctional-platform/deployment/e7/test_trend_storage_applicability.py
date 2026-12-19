"""Synthetic signed-artifact tests for reduced-topology applicability evidence."""

from datetime import timedelta
import hashlib
from pathlib import Path
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

ROOT = Path(__file__).resolve().parents[3]
PROFILES = ROOT / "multifunctional-platform" / "profiles"
E7 = Path(__file__).resolve().parent
sys.path.insert(0, str(PROFILES))
sys.path.insert(0, str(E7))

from storage_snapshot_producer import canonical_json  # noqa: E402
from test_storage_governance_runtime import NOW  # noqa: E402
from test_trend_storage_preflight import _candidate  # noqa: E402
from trend_storage_preflight import TrendStoragePreflightError  # noqa: E402
from trend_storage_applicability import verify_reduced_topology_applicability  # noqa: E402


INSTANCE = "trend-synthetic-64bf71a32c09"
PROJECT = "trend-synthetic-64bf71a32c09"
HOST_ID = "pve-host-test-1"
DAEMON_ID = "docker-daemon-test-1"
SERVICE_NAMES = ["artifact-store", "durable-journal", "job-api", "media-worker", "postgres"]
ABSENT_COMPONENTS = ["postiz", "search", "temporal"]
SOURCE_BYTES = b"synthetic canonical source manifest v1"


def _public_bytes(private):
    return private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def _sign(document, key_id, private_key):
    import base64

    document.pop("signature", None)
    signature = private_key.sign(canonical_json(document))
    document["signature"] = {
        "algorithm": "Ed25519", "key_id": key_id,
        "value": base64.b64encode(signature).decode("ascii"),
    }
    return canonical_json(document)


def _bundle():
    kwargs, policy, collector, _ = _candidate()
    policy_bytes = kwargs["policy_bytes"]
    collector_bytes = kwargs["collector_bytes"]
    compose = {
        "name": PROJECT,
        "services": {name: {"image": "sha256:" + str(index + 1) * 64}
                     for index, name in enumerate(SERVICE_NAMES)},
    }
    compose_bytes = canonical_json(compose)
    compose_sha = hashlib.sha256(compose_bytes).hexdigest()
    source_sha = hashlib.sha256(SOURCE_BYTES).hexdigest()
    policy_sha = hashlib.sha256(policy_bytes).hexdigest()
    collector_sha = hashlib.sha256(collector_bytes).hexdigest()
    policy_key = kwargs["policy_public_key_pem"]
    declaration_private = Ed25519PrivateKey.generate()
    inventory_private = Ed25519PrivateKey.generate()
    declaration_key_id = "g2-applicability-declaration-test"
    inventory_key_id = "g2-project-inventory-test"

    declaration = {
        "schema": "storage-applicability-declaration-v1",
        "instance_id": INSTANCE, "profile": "trend_media", "project_name": PROJECT,
        "policy_sha256": policy_sha, "collector_sha256": collector_sha,
        "source_manifest_sha256": source_sha, "compose_sha256": compose_sha,
        "expected_services": SERVICE_NAMES, "absent_components": ABSENT_COMPONENTS,
        "host_id": HOST_ID, "daemon_id": DAEMON_ID, "issued_at": NOW.isoformat(),
    }
    declaration_bytes = _sign(declaration, declaration_key_id, declaration_private)
    containers = [{
        "container_id": f"container-{index + 1}", "project_name": PROJECT,
        "service_name": service, "image_id": "sha256:" + str(index + 1) * 64,
        "state": "running",
    } for index, service in enumerate(SERVICE_NAMES)]
    inventory = {
        "schema": "storage-project-inventory-v1",
        "instance_id": INSTANCE, "project_name": PROJECT,
        "policy_sha256": policy_sha, "collector_sha256": collector_sha,
        "source_manifest_sha256": source_sha, "compose_sha256": compose_sha,
        "declaration_sha256": hashlib.sha256(declaration_bytes).hexdigest(),
        "host_id": HOST_ID, "daemon_id": DAEMON_ID,
        "observed_at": NOW.isoformat(), "complete": True, "containers": containers,
    }
    inventory_bytes = _sign(inventory, inventory_key_id, inventory_private)
    parameters = {
        "policy_bytes": policy_bytes, "collector_bytes": collector_bytes,
        "compose_bytes": compose_bytes, "declaration_bytes": declaration_bytes,
        "inventory_bytes": inventory_bytes,
        "policy_public_key_pem": policy_key,
        "declaration_public_key_pem": _public_bytes(declaration_private),
        "inventory_public_key_pem": _public_bytes(inventory_private),
        "trusted_policy_public_key_sha256": hashlib.sha256(policy_key).hexdigest(),
        "trusted_declaration_public_key_sha256": hashlib.sha256(
            _public_bytes(declaration_private)).hexdigest(),
        "trusted_inventory_public_key_sha256": hashlib.sha256(
            _public_bytes(inventory_private)).hexdigest(),
        "trusted_source_manifest_sha256": source_sha,
        "trusted_compose_sha256": compose_sha,
        "policy_key_id": kwargs["policy_key_id"],
        "declaration_key_id": declaration_key_id,
        "inventory_key_id": inventory_key_id,
        "instance_id": INSTANCE, "expected_host_id": HOST_ID,
        "expected_daemon_id": DAEMON_ID, "now": NOW,
    }
    return parameters, declaration, inventory, compose, declaration_private, inventory_private


def _resign(parameters, declaration, inventory, compose, declaration_private, inventory_private):
    compose_bytes = canonical_json(compose)
    compose_sha = hashlib.sha256(compose_bytes).hexdigest()
    declaration["compose_sha256"] = compose_sha
    declaration["expected_services"] = sorted(compose["services"])
    declaration_bytes = _sign(declaration, parameters["declaration_key_id"], declaration_private)
    inventory.update({
        "compose_sha256": compose_sha,
        "declaration_sha256": hashlib.sha256(declaration_bytes).hexdigest(),
    })
    inventory_bytes = _sign(inventory, parameters["inventory_key_id"], inventory_private)
    parameters.update(compose_bytes=compose_bytes, trusted_compose_sha256=compose_sha,
                      declaration_bytes=declaration_bytes, inventory_bytes=inventory_bytes)


def test_signed_reduced_topology_evidence_remains_candidate_only_and_not_publisher_input():
    parameters, *_ = _bundle()
    report = verify_reduced_topology_applicability(**parameters)
    assert report["status"] == "candidate_only"
    assert report["snapshot_rows_emitted"] is False
    assert report["usable_by_snapshot_publisher"] is False
    assert report["model_authorized"] is False
    assert report["critical_service_readiness"] == "not_assessed"
    assert "G2_job_api_and_durable_attempt_journal_functional_readiness" in report["missing_evidence"]
    assert {row["component_id"] for row in report["applicability"]} == set(ABSENT_COMPONENTS)
    assert all(row["bytes"] is None and row["inodes"] is None
               and row["state"] == "not_applicable" for row in report["applicability"])


@pytest.mark.parametrize("mutation,code", [
    ("compose_present", "STORAGE_G2_APPLICABILITY_SERVICE_PRESENT_IN_COMPOSE"),
    ("runtime_present", "STORAGE_G2_APPLICABILITY_SERVICE_PRESENT_AT_RUNTIME"),
    ("stale", "STORAGE_G2_APPLICABILITY_INVENTORY_STALE"),
    ("incomplete", "STORAGE_G2_APPLICABILITY_INVENTORY_INCOMPLETE"),
    ("duplicate_id", "STORAGE_G2_APPLICABILITY_INVENTORY_INVALID"),
    ("untrusted_source", "STORAGE_G2_APPLICABILITY_DECLARATION_BINDING_MISMATCH"),
])
def test_incomplete_or_drifted_absence_evidence_fails_closed(mutation, code):
    parameters, declaration, inventory, compose, declaration_private, inventory_private = _bundle()
    if mutation == "compose_present":
        compose["services"]["temporal"] = {"image": "sha256:" + "a" * 64}
        _resign(parameters, declaration, inventory, compose, declaration_private, inventory_private)
    elif mutation == "runtime_present":
        inventory["containers"].append({
            "container_id": "container-temporal", "project_name": PROJECT,
            "service_name": "temporal", "image_id": "sha256:" + "b" * 64, "state": "exited",
        })
        _resign(parameters, declaration, inventory, compose, declaration_private, inventory_private)
    elif mutation == "stale":
        inventory["observed_at"] = (NOW - timedelta(seconds=301)).isoformat()
        _resign(parameters, declaration, inventory, compose, declaration_private, inventory_private)
    elif mutation == "incomplete":
        inventory["complete"] = False
        _resign(parameters, declaration, inventory, compose, declaration_private, inventory_private)
    elif mutation == "duplicate_id":
        inventory["containers"][1]["container_id"] = inventory["containers"][0]["container_id"]
        _resign(parameters, declaration, inventory, compose, declaration_private, inventory_private)
    else:
        parameters["trusted_source_manifest_sha256"] = "0" * 64
    with pytest.raises(TrendStoragePreflightError, match=code):
        verify_reduced_topology_applicability(**parameters)


def test_absence_mapping_cannot_be_supplied_or_widened_by_caller():
    parameters, declaration, inventory, compose, declaration_private, inventory_private = _bundle()
    declaration["absent_components"] = ["postiz", "c05_media_raw"]
    _resign(parameters, declaration, inventory, compose, declaration_private, inventory_private)
    with pytest.raises(TrendStoragePreflightError, match="STORAGE_G2_APPLICABILITY_COMPONENT_SCOPE_INVALID"):
        verify_reduced_topology_applicability(**parameters)


def test_all_trusted_signing_roles_must_use_distinct_public_keys():
    parameters, *_ = _bundle()
    parameters["declaration_public_key_pem"] = parameters["policy_public_key_pem"]
    parameters["trusted_declaration_public_key_sha256"] = parameters["trusted_policy_public_key_sha256"]
    with pytest.raises(TrendStoragePreflightError, match="STORAGE_G2_APPLICABILITY_KEYS_NOT_SEPARATE"):
        verify_reduced_topology_applicability(**parameters)


def test_unpinned_compose_bytes_and_tampered_inventory_signature_are_rejected():
    parameters, *_ = _bundle()
    parameters["compose_bytes"] += b" "
    with pytest.raises(TrendStoragePreflightError, match="STORAGE_G2_APPLICABILITY_COMPOSE_PIN_MISMATCH"):
        verify_reduced_topology_applicability(**parameters)

    parameters, *_ = _bundle()
    parameters["inventory_bytes"] = parameters["inventory_bytes"].replace(b"container-1", b"container-x", 1)
    with pytest.raises(TrendStoragePreflightError, match="STORAGE_G2_APPLICABILITY_INVENTORY_SIGNATURE_INVALID"):
        verify_reduced_topology_applicability(**parameters)
