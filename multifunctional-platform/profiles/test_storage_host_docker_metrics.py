import copy
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import storage_host_docker_metrics as metrics


NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
POLICY_SHA = "1" * 64
COLLECTOR_SHA = "2" * 64
HELPER_CONFIG_SHA = "7" * 64
IMAGE_DIGEST = "sha256:" + "3" * 64
NONCE = "4" * 64


@pytest.mark.skipif(not hasattr(os, "O_PATH"), reason="requires Linux descriptor traversal")
def test_scan_classifies_disappearing_entry_as_changed(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    (root / "runc-process-test").touch()
    device_id = root.stat().st_dev
    device = f"{os.major(device_id)}:{os.minor(device_id)}"
    monkeypatch.setattr(metrics, "_scan_mount_id", lambda fd: lambda child_fd: b"27")
    monkeypatch.setattr(metrics, "_mount_rows", lambda: {
        b"27": {"device": device, "target": str(root), "mount_root": "/"},
    })
    original_open = os.open

    def open_after_removal(path, *args, **kwargs):
        if path == "runc-process-test":
            (root / path).unlink()
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", open_after_removal)
    with pytest.raises(ValueError, match="^STORAGE_HOST_SCAN_CHANGED$"):
        metrics._scan(config(), path=str(root), owner_mount_path=str(root), expected_device=device)


@pytest.mark.skipif(not hasattr(os, "O_PATH"), reason="requires Linux descriptor traversal")
@pytest.mark.parametrize("kind", [
    "overlay", "tmpfs", "absent", "wrong_path", "forbidden", "wrong_device", "root_changed",
])
def test_nested_mount_created_during_scan(tmp_path, monkeypatch, kind):
    root = tmp_path.resolve()
    child = root / "merged"
    child.mkdir()
    inode = child.stat().st_ino
    dev = root.stat().st_dev
    device = f"{os.major(dev)}:{os.minor(dev)}"
    rows = {b"27": {"device": device, "target": str(root), "mount_root": "/"}}
    calls = []

    def mount_rows():
        calls.append(True)
        if len(calls) == 1 or kind == "absent":
            return rows
        updated = {} if kind == "root_changed" else rows
        return {**updated, b"99": {
            "device": "0:5" if kind == "wrong_device" else other_device,
            "mount_id": "99", "mount_root": "/",
            "target": str(root if kind == "wrong_path" else child),
            "fstype": "tmpfs" if kind == "tmpfs" else "overlay",
        }}

    monkeypatch.setattr(metrics, "_mount_rows", mount_rows)
    monkeypatch.setattr(metrics, "_scan_mount_id", lambda fd: lambda f: (
        b"99" if os.fstat(f).st_ino == inode else b"27"
    ))
    other = os.makedev(0, 3) if dev != os.makedev(0, 3) else os.makedev(0, 4)
    other_device = f"{os.major(other)}:{os.minor(other)}"
    real_fstat = os.fstat

    def fstat(fd):
        result = real_fstat(fd)
        if result.st_ino == inode:
            return os.stat_result((*result[:2], other, *result[3:]))
        return result

    monkeypatch.setattr(os, "fstat", fstat)
    error = "STORAGE_HOST_SCAN_CHANGED" if kind == "overlay" else "STORAGE_HOST_NESTED_MOUNT_REJECTED"
    with pytest.raises(ValueError, match=f"^{error}$"):
        metrics._scan(config(), path=str(root), owner_mount_path=str(root), expected_device=device,
                      excluded_mount_policy=None if kind == "forbidden" else config()["allowed_excluded_mounts"])
    assert len(calls) == (1 if kind == "forbidden" else 2)


@pytest.mark.parametrize("root_statx_id", [27, 99])
def test_scan_statx_requires_fdinfo_agreement_and_falls_back_per_descriptor(
    monkeypatch, root_statx_id,
):
    def statx(fd, path, flags, mask, result):
        assert (path, flags, mask) == (b"", 0x1000, 0x1000)
        entry = result._obj
        entry.mask = mask if fd != 5 else 0
        entry.mount_id = {3: root_statx_id, 4: 31, 5: 0}[fd]
        return 0

    monkeypatch.setattr(metrics.sys, "platform", "linux")
    monkeypatch.setattr(metrics.ctypes, "CDLL", lambda *_args, **_kwargs: SimpleNamespace(statx=statx))
    monkeypatch.setattr(metrics._mount, "_mount_id", lambda fd: {3: b"27", 5: b"42"}[fd])
    if root_statx_id != 27:
        with pytest.raises(ValueError, match="STORAGE_HOST_MOUNT_IDENTITY_MISMATCH"):
            metrics._scan_mount_id(3)
        return
    reader = metrics._scan_mount_id(3)
    assert reader(4) == b"31"
    assert reader(5) == b"42"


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


def config_v2():
    value = config()
    value.update(
        {
            "schema": "storage-host-docker-config-v2",
            "volume_id": "docker-data",
        }
    )
    return value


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


def receipt_v2():
    value = copy.deepcopy(receipt())
    value["schema"] = "storage-host-docker-receipt-v2"
    value["volume_id"] = "docker-data"
    value["components"] = [
        {
            "component_id": "postgres_database",
            "volume_id": "news-project",
            "path": metrics._COMPONENT_SCANS[0]["path"],
            "state": "measured",
            "bytes": 1024,
            "inodes": 3,
        },
        {
            "component_id": "postgres_wal",
            "volume_id": "news-project",
            "path": metrics._COMPONENT_SCANS[1]["path"],
            "state": "measured",
            "bytes": 512,
            "inodes": 2,
        },
        {
            "component_id": "temporal",
            "volume_id": "docker-data",
            "path": metrics._COMPONENT_SCANS[2]["path"],
            "state": "measured",
            "bytes": 4096,
            "inodes": 4,
        },
        {
            "component_id": "temporary",
            "volume_id": "vm-root",
            "path": metrics._TEMPORARY_PRIMARY_PATH,
            "state": "measured",
            "bytes": 256,
            "inodes": 1,
        },
    ]
    return value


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


def validate_v2(value=None, **overrides):
    args = {
        "expected_config": config_v2(),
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
    return metrics.validate_host_docker_receipt(
        receipt_v2() if value is None else value,
        **args,
    )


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


def test_v2_config_is_opt_in_and_keeps_exact_v1_field_set():
    value = config_v2()
    assert set(value) == set(config())
    assert metrics._validate_config(value) is value
    value["volume_id"] = "vm113-root-storage"
    with pytest.raises(ValueError, match="STORAGE_HOST_CONFIG_PIN_MISMATCH"):
        metrics._validate_config(value)


def test_receipt_validator_accepts_complete_exact_scope():
    value = receipt()
    assert validate(value) is value


def test_v2_receipt_accepts_exact_four_fixed_component_rows():
    value = receipt_v2()
    assert validate_v2(value) is value


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "extra",
        "swapped",
        "wrong_path",
        "wrong_volume",
        "not_measured",
        "bool_bytes",
        "negative_inodes",
        "extra_field",
    ],
)
def test_v2_receipt_rejects_component_scope_or_counter_mutation(mutation):
    value = receipt_v2()
    components = value["components"]
    if mutation == "missing":
        components.pop()
    elif mutation == "extra":
        components.append(copy.deepcopy(components[-1]))
    elif mutation == "swapped":
        components[0], components[1] = components[1], components[0]
    elif mutation == "wrong_path":
        components[0]["path"] = "/not-a-component"
    elif mutation == "wrong_volume":
        components[2]["volume_id"] = "vm-root"
    elif mutation == "not_measured":
        components[3]["state"] = "unavailable"
    elif mutation == "bool_bytes":
        components[0]["bytes"] = True
    elif mutation == "negative_inodes":
        components[1]["inodes"] = -1
    elif mutation == "extra_field":
        components[0]["debug"] = "not allowed"
    with pytest.raises(ValueError, match="STORAGE_HOST_COMPONENTS_INVALID"):
        validate_v2(value)


def test_v2_component_scanner_uses_exact_owner_device_and_rejects_nested_mounts():
    calls = []
    temp_seen = None

    def fake_scan(_config, **kwargs):
        nonlocal temp_seen
        calls.append(kwargs)
        temp_paths = {item["path"] for item in metrics._TEMPORARY_SCANS}
        if kwargs["path"] in temp_paths:
            assert kwargs["visited_inodes"] is not None
            assert kwargs["excluded_mount_policy"] is None
            if kwargs["path"] == metrics._TEMPORARY_SCANS[0]["path"]:
                temp_seen = kwargs["visited_inodes"]
                temp_seen.add((8, 1))
                amount = 100
                inodes = 1
            else:
                assert kwargs["visited_inodes"] is temp_seen
                assert (8, 1) in temp_seen
                amount = 0
                inodes = 0
        else:
            assert kwargs.get("visited_inodes") is None
            assert kwargs["excluded_mount_policy"] is None
            amount = 1000
            inodes = 2
        return {"allocated_bytes": amount, "allocated_inodes": inodes}, [], "0" * 64, "1", "/"

    rows = metrics._collect_v2_component_rows(
        config_v2(), deadline_at=100.0, scan_budget={"entries": 0}, scan_fn=fake_scan
    )
    assert [row["component_id"] for row in rows] == list(metrics._COMPONENT_ROW_IDS)
    assert rows[-1]["path"] == metrics._TEMPORARY_PRIMARY_PATH
    assert rows[-1]["bytes"] == 100
    assert rows[-1]["inodes"] == 1
    assert [
        (call["path"], call["owner_mount_path"], call["expected_device"]) for call in calls
    ] == [
        (row["path"], row["owner_mount_path"], row["expected_device"])
        for row in metrics._COMPONENT_SCANS
    ] + [
        (row["path"], row["owner_mount_path"], row["expected_device"])
        for row in metrics._TEMPORARY_SCANS
    ]


def test_v2_policy_requires_exact_filesystem_owners():
    policy = {
        "volumes": [
            {"volume_id": volume_id, "mount_path": mount_path}
            for volume_id, mount_path in metrics._V2_POLICY_VOLUMES.items()
        ]
    }
    metrics._validate_v2_policy_volumes(policy)
    policy["volumes"][0]["mount_path"] = "/srv/other"
    with pytest.raises(ValueError, match="STORAGE_HOST_POLICY_SCOPE_MISMATCH"):
        metrics._validate_v2_policy_volumes(policy)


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

def test_volume_receipt_cannot_replace_directory_scan_under_old_policy():
    value = receipt_v2()
    value.update(schema="storage-host-docker-receipt-v3", path="/srv/editorial-containers")
    value["metrics"]["entries_scanned"] = 0
    config3 = dict(config_v2(), schema="storage-host-docker-config-v3")
    assert validate_v2(value, expected_config=config3) is value
    with pytest.raises(ValueError):
        validate_v2(value)
    with pytest.raises(ValueError):
        validate_v2(receipt_v2(), expected_config=config3)
    value["metrics"]["entries_scanned"] = 1
    with pytest.raises(ValueError):
        validate_v2(value, expected_config=config3)


def test_docker_volume_uses_fresh_counters_without_walking(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    rows = {b"72": dict(target="/srv/editorial-containers", mount_root="/", device="8:16", mount_id="72")}
    monkeypatch.setattr(metrics, "_mount_rows", lambda: rows)
    monkeypatch.setattr(metrics._mount, "_open_directory", lambda path: nullcontext(1234))
    monkeypatch.setattr(metrics, "_scan_mount_id", lambda fd: lambda current: b"72")
    monkeypatch.setattr(metrics, "os", SimpleNamespace(
        fstat=lambda fd: SimpleNamespace(st_dev=1), major=lambda dev: 8, minor=lambda dev: 16,
        fstatvfs=lambda fd: SimpleNamespace(f_blocks=100, f_bfree=40, f_frsize=4096, f_files=1000, f_ffree=250),
    ))
    monkeypatch.setattr(metrics, "_scan", lambda *a, **k: pytest.fail("directory walk"))
    cfg = dict(config_v2(), schema="storage-host-docker-config-v3")
    counters, *_ = metrics._volume_usage(cfg)
    assert counters["allocated_bytes"] == 60 * 4096
    assert counters["allocated_inodes"] == 750
    assert counters["entries_scanned"] == 0
    rows[b"72"]["device"] = "8:32"
    with pytest.raises(ValueError, match="IDENTITY"):
        metrics._volume_usage(cfg)
