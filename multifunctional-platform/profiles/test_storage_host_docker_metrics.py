from datetime import datetime, timedelta, timezone

import pytest

import storage_host_docker_metrics as metrics


NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
POLICY_SHA = "1" * 64
COLLECTOR_SHA = "2" * 64
HELPER_CONFIG_SHA = "7" * 64
IMAGE_DIGEST = "sha256:" + "3" * 64
NONCE = "4" * 64


def config():
    return {
        "schema": "storage-host-docker-config-v1",
        "instance_id": "news-ru-production-vm113",
        "profile": "news",
        "component_id": "docker",
        "volume_id": "vm113-root-storage",
        "policy_path": "/etc/max-postiz/storage-observer/policy.json",
        "expected_device": {"major": 8, "minor": 16},
        "max_age_seconds": 180,
        "max_entries": 1_200_000,
        "deadline_seconds": 120,
        "allowed_excluded_mounts": {
            "mode": "exclude-nested",
            "allowed_fstypes": ["overlay"],
            "require_different_device": True,
            "descend": False,
        },
        "helper_id": "max-postiz-storage-docker-stat",
        "helper_version": "1.0.0",
        "helper_sha256": "5" * 64,
    }


def receipt():
    return {
        "schema": "storage-host-docker-receipt-v1",
        "instance_id": "news-ru-production-vm113",
        "profile": "news",
        "helper_config_sha256": HELPER_CONFIG_SHA,
        "policy_sha256": POLICY_SHA,
        "collector_config_sha256": COLLECTOR_SHA,
        "image_digest": IMAGE_DIGEST,
        "nonce": NONCE,
        "observed_at": NOW.isoformat().replace("+00:00", "Z"),
        "expires_at": (NOW + timedelta(seconds=180)).isoformat().replace("+00:00", "Z"),
        "component_id": "docker",
        "volume_id": "vm113-root-storage",
        "path": "/srv/editorial-containers/docker",
        "device": {"major": 8, "minor": 16, "mount_id": "72", "mount_root": "/"},
        "metrics": {
            "allocated_bytes": 12_345_678,
            "allocated_inodes": 999_219,
            "entries_scanned": 999_220,
            "elapsed_ms": 10_000,
            "complete": True,
        },
        "nested_mounts": {
            "policy_sha256": metrics._sha(metrics._canonical(metrics._OVERLAY_POLICY)),
            "excluded_count": 1,
            "excluded_digest": "6" * 64,
        },
    }


def validate(value=None, **overrides):
    args = {
        "expected_config": config(),
        "instance_id": "news-ru-production-vm113",
        "profile": "news",
        "helper_config_sha256": HELPER_CONFIG_SHA,
        "policy_sha256": POLICY_SHA,
        "collector_config_sha256": COLLECTOR_SHA,
        "image_digest": IMAGE_DIGEST,
        "nonce": NONCE,
        "now": NOW,
        "max_age_seconds": 180,
    }
    args.update(overrides)
    return metrics.validate_host_docker_receipt(receipt() if value is None else value, **args)


def test_config_pins_news_vm113_docker_root_and_exact_overlay_exclusion():
    value = config()
    assert metrics._validate_config(value) is value
    value["expected_device"] = {"major": 8, "minor": 32}
    with pytest.raises(ValueError, match="STORAGE_HOST_CONFIG_PIN_MISMATCH"):
        metrics._validate_config(value)


def test_nested_overlay_is_excluded_only_when_device_differs():
    policy = config()["allowed_excluded_mounts"]
    mount = {"fstype": "overlay", "device": "0:23"}
    assert metrics._require_excludable_nested_mount(mount, "8:16", policy) is mount
    for rejected in (
        None,
        {"fstype": "overlay", "device": "8:16"},
        {"fstype": "ext4", "device": "0:23"},
    ):
        with pytest.raises(ValueError, match="STORAGE_HOST_NESTED_MOUNT_REJECTED"):
            metrics._require_excludable_nested_mount(rejected, "8:16", policy)


def test_cli_config_path_is_fixed_to_root_owned_observer_file():
    assert metrics._CONFIG_PATH == "/etc/max-postiz/storage-observer/docker-host.json"


def test_receipt_validator_accepts_complete_exact_scope():
    value = receipt()
    assert validate(value) is value


@pytest.mark.parametrize(
    "field",
    [
        "schema",
        "instance_id",
        "profile",
        "helper_config_sha256",
        "policy_sha256",
        "collector_config_sha256",
        "image_digest",
        "nonce",
        "component_id",
        "volume_id",
        "path",
    ],
)
def test_receipt_validator_rejects_scope_mutation(field):
    value = receipt()
    value[field] = "unexpected"
    with pytest.raises(ValueError, match="STORAGE_HOST_RECEIPT_SCOPE_MISMATCH"):
        validate(value)


def test_receipt_validator_rejects_incomplete_or_over_budget_metrics():
    value = receipt()
    value["metrics"]["complete"] = False
    with pytest.raises(ValueError, match="STORAGE_HOST_RECEIPT_METRICS_INVALID"):
        validate(value)
    value = receipt()
    value["metrics"]["entries_scanned"] = config()["max_entries"] + 1
    with pytest.raises(ValueError, match="STORAGE_HOST_RECEIPT_METRICS_INVALID"):
        validate(value)


def test_receipt_validator_rejects_stale_future_wrong_device_and_bad_nested_digest():
    with pytest.raises(ValueError, match="STORAGE_HOST_RECEIPT_STALE"):
        validate(receipt(), now=NOW + timedelta(seconds=181))
    value = receipt()
    value["observed_at"] = (NOW + timedelta(seconds=1)).isoformat().replace("+00:00", "Z")
    with pytest.raises(ValueError, match="STORAGE_HOST_RECEIPT_STALE"):
        validate(value)
    with pytest.raises(ValueError, match="STORAGE_HOST_RECEIPT_STALE"):
        validate(receipt(), now=NOW + timedelta(seconds=180))
    value = receipt()
    with pytest.raises(ValueError, match="STORAGE_HOST_RECEIPT_STALE"):
        validate(value, now=NOW + timedelta(seconds=180))
    value = receipt()
    value["device"]["minor"] = 32
    with pytest.raises(ValueError, match="STORAGE_HOST_RECEIPT_DEVICE_INVALID"):
        validate(value)
    value = receipt()
    value["nested_mounts"]["excluded_digest"] = "bad"
    with pytest.raises(ValueError, match="STORAGE_HOST_RECEIPT_NESTED_MOUNTS_INVALID"):
        validate(value)


def test_receipt_validator_rejects_added_fields_and_invalid_counter_types():
    value = receipt()
    value["debug"] = "not part of the receipt contract"
    with pytest.raises(ValueError, match="STORAGE_HOST_RECEIPT_INVALID"):
        validate(value)
    value = receipt()
    value["metrics"]["allocated_inodes"] = True
    with pytest.raises(ValueError, match="STORAGE_HOST_RECEIPT_METRICS_INVALID"):
        validate(value)
