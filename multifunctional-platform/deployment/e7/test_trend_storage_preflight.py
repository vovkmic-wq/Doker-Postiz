"""Synthetic structural tests for candidate-only trend-media storage preflight."""

from copy import deepcopy
import hashlib
from pathlib import Path
from pathlib import PurePosixPath
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

ROOT = Path(__file__).resolve().parents[3]
PROFILES = ROOT / "multifunctional-platform" / "profiles"
sys.path.insert(0, str(PROFILES))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from storage_governance import _REQUIRED_COMPONENTS  # noqa: E402
from storage_snapshot_producer import canonical_json  # noqa: E402
from test_storage_governance_runtime import NOW, runtime_policy, signed  # noqa: E402
from trend_storage_preflight import TrendStoragePreflightError, preflight_runtime_inputs  # noqa: E402


POLICY_KEY_ID = "trend-g2-policy-test"
SUPPORT_KEY_ID = "trend-g2-support-test"
OBSERVER_KEY_ID = "trend-g2-observer-test"
OBSERVER_IMAGE = "sha256:" + "c" * 64
INSTANCE = "trend-synthetic-64bf71a32c09"
MOUNT = "/srv/editorial-containers/trend-g2"


def _candidate():
    private = Ed25519PrivateKey.generate()
    policy = deepcopy(runtime_policy())
    policy.pop("signature")
    policy.update({"profile": "trend_media", "instance_id": INSTANCE,
                   "policy_id": "trend-media-storage-candidate"})
    policy["volumes"] = [{
        **policy["volumes"][0], "volume_id": "trend-g2-data", "mount_path": MOUNT,
        "sharing_scope": "shared", "consumers": ["postgres", "media-generation-worker"],
    }]
    evidence = policy["measurement_evidence"]
    evidence["volume_ids"] = ["trend-g2-data"]
    evidence["volume_peaks"] = [{"volume_id": "trend-g2-data",
                                 "measured_peak_bytes": 1000, "measured_peak_inodes": 1000}]

    component_rows = [
        {"component_id": component, "volume_id": "trend-g2-data",
         "path": f"{MOUNT}/components/{component}"}
        for component in sorted(_REQUIRED_COMPONENTS)
    ]
    collector = {
        "schema": "storage-collector-config-v1", "observer_id": evidence["observer_id"],
        "observer_version": evidence["observer_version"],
        "postgres": [{"cluster_id": "trend-g2-cluster", "system_identifier": "123456789",
                       "role": "trend_observer", "databases": ["e7_wan_g2_64bf71a32c09_fixture"],
                       "host": "postgres", "port": 5432, "passfile": "observer.pgpass"}],
        "components": {
            "schema": "storage-component-layout-v1",
            "volumes": [{"volume_id": "trend-g2-data", "mount_path": MOUNT,
                         "mount_root": "/", "device": "8:16",
                         "consumers": ["postgres", "media-generation-worker"]}],
            "components": component_rows,
        },
        "max_entries": 10000, "budget_seconds": 30,
        "policy_key_id": POLICY_KEY_ID, "support_key_id": SUPPORT_KEY_ID,
        "observer_key_id": OBSERVER_KEY_ID,
    }
    collector_bytes = canonical_json(collector)
    evidence["observer_config_sha256"] = hashlib.sha256(collector_bytes).hexdigest()
    signed(policy, key_id=POLICY_KEY_ID, private_key=private)
    policy_bytes = canonical_json(policy)

    readiness = {
        "schema": "storage-readiness-plan-v1", "instance_id": INSTANCE, "profile": "trend_media",
        "cluster_id": "trend-g2-cluster", "database": "e7_wan_g2_64bf71a32c09_fixture",
        "journal_role": "trend_media_writer", "journal_relations": ["editorial_media.jobs"],
        "job_api": "http://editorial-api:4007/health",
        "artifact_store": "http://c05-store:8090/health/ready",
    }
    readiness_bytes = canonical_json(readiness)
    public = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    kwargs = {
        "policy_bytes": policy_bytes, "collector_bytes": collector_bytes,
        "readiness_plan_bytes": readiness_bytes, "policy_public_key_pem": public,
        "policy_sha256": hashlib.sha256(policy_bytes).hexdigest(),
        "readiness_plan_sha256": hashlib.sha256(readiness_bytes).hexdigest(),
        "trusted_policy_public_key_sha256": hashlib.sha256(public).hexdigest(),
        "policy_key_id": POLICY_KEY_ID, "support_key_id": SUPPORT_KEY_ID,
        "observer_key_id": OBSERVER_KEY_ID, "observer_image_digest": OBSERVER_IMAGE,
        "instance_id": INSTANCE, "now": NOW,
    }
    return kwargs, policy, collector, readiness


def _resign_candidate(kwargs, policy, collector):
    collector_bytes = canonical_json(collector)
    policy["measurement_evidence"]["observer_config_sha256"] = hashlib.sha256(collector_bytes).hexdigest()
    policy.pop("signature", None)
    private = Ed25519PrivateKey.generate()
    signed(policy, key_id=POLICY_KEY_ID, private_key=private)
    policy_bytes = canonical_json(policy)
    public = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    kwargs.update(collector_bytes=collector_bytes, policy_bytes=policy_bytes,
                  policy_sha256=hashlib.sha256(policy_bytes).hexdigest(), policy_public_key_pem=public,
                  trusted_policy_public_key_sha256=hashlib.sha256(public).hexdigest())


def test_complete_static_inputs_remain_candidate_only_and_do_not_authorize_model():
    kwargs, _, collector, _ = _candidate()
    paths = [row["path"] for row in collector["components"]["components"]]
    assert len(paths) == len(set(paths))
    normalized = [PurePosixPath(path) for path in paths]
    assert not any(
        left == right or left.is_relative_to(right) or right.is_relative_to(left)
        for index, left in enumerate(normalized)
        for right in normalized[index + 1:]
    )
    report = preflight_runtime_inputs(**kwargs)
    assert report["status"] == "candidate_only"
    assert report["static_inputs"] == "validated"
    assert report["runtime_admission"] == "not_assessed"
    assert report["model_authorized"] is False
    assert "fresh_signed_snapshot_and_snapshot.ready.json" in report["missing_live_evidence"]
    assert "instance-scoped_backup_restore_and_support_receipts" in report["missing_live_evidence"]


@pytest.mark.parametrize("field,value,code", [
    ("instance_id", "trend-other-instance", "STORAGE_G2_POLICY_SCOPE_MISMATCH"),
    ("profile", "news", "STORAGE_G2_POLICY_SCOPE_MISMATCH"),
])
def test_policy_scope_drift_fails_closed(field, value, code):
    kwargs, policy, *_ = _candidate()
    private = Ed25519PrivateKey.generate()
    # Re-sign with the supplied ephemeral test key; no bundle is written or trusted.
    policy[field] = value
    policy.pop("signature")
    signed(policy, key_id=POLICY_KEY_ID, private_key=private)
    raw = canonical_json(policy)
    public = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    kwargs.update(policy_bytes=raw, policy_sha256=hashlib.sha256(raw).hexdigest(),
                  policy_public_key_pem=public,
                  trusted_policy_public_key_sha256=hashlib.sha256(public).hexdigest())
    if field == "instance_id":
        kwargs["instance_id"] = INSTANCE
    with pytest.raises(TrendStoragePreflightError) as error:
        preflight_runtime_inputs(**kwargs)
    assert error.value.code == code


def test_policy_pin_and_policy_key_pin_are_required():
    kwargs, *_ = _candidate()
    kwargs["trusted_policy_public_key_sha256"] = "0" * 64
    with pytest.raises(TrendStoragePreflightError, match="STORAGE_G2_POLICY_KEY_PIN_MISMATCH"):
        preflight_runtime_inputs(**kwargs)


def test_collector_must_cover_all_nine_components_and_match_policy_volume():
    kwargs, policy, collector, _ = _candidate()
    collector["components"]["components"].pop()
    raw = canonical_json(collector)
    policy["measurement_evidence"]["observer_config_sha256"] = hashlib.sha256(raw).hexdigest()
    policy.pop("signature")
    private = Ed25519PrivateKey.generate()
    signed(policy, key_id=POLICY_KEY_ID, private_key=private)
    policy_raw = canonical_json(policy)
    public = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    kwargs.update(collector_bytes=raw, policy_bytes=policy_raw,
                  policy_sha256=hashlib.sha256(policy_raw).hexdigest(), policy_public_key_pem=public,
                  trusted_policy_public_key_sha256=hashlib.sha256(public).hexdigest())
    with pytest.raises(TrendStoragePreflightError, match="STORAGE_G2_COMPONENT_COVERAGE_INCOMPLETE"):
        preflight_runtime_inputs(**kwargs)


def test_current_collector_cannot_claim_absent_components_as_not_applicable():
    kwargs, *_ = _candidate()
    kwargs["declared_absent_components"] = ("postiz", "temporal", "search")
    with pytest.raises(TrendStoragePreflightError, match="STORAGE_G2_COMPONENT_ABSENCE_UNSUPPORTED"):
        preflight_runtime_inputs(**kwargs)


@pytest.mark.parametrize("path_rows", [
    "duplicate", "nested", "mount-root",
])
def test_component_path_aliases_fail_closed_without_filesystem_probes(path_rows):
    kwargs, policy, collector, _ = _candidate()
    rows = collector["components"]["components"]
    if path_rows == "duplicate":
        rows[1]["path"] = rows[0]["path"]
    elif path_rows == "nested":
        rows[0]["path"] = f"{MOUNT}/components/parent"
        rows[1]["path"] = f"{MOUNT}/components/parent/child"
    else:
        rows[0]["path"] = MOUNT
    _resign_candidate(kwargs, policy, collector)
    with pytest.raises(TrendStoragePreflightError, match="STORAGE_G2_COMPONENT_PATH_ALIAS"):
        preflight_runtime_inputs(**kwargs)


def test_readiness_plan_hash_is_an_external_input_pin():
    kwargs, *_ = _candidate()
    kwargs["readiness_plan_sha256"] = "0" * 64
    with pytest.raises(TrendStoragePreflightError, match="STORAGE_G2_READINESS_PIN_MISMATCH"):
        preflight_runtime_inputs(**kwargs)
