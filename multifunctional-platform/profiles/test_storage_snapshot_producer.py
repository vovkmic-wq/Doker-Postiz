from datetime import timedelta
from copy import deepcopy
import hashlib
import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from storage_admission import SNAPSHOT_READY_FILE, SNAPSHOT_READY_SCHEMA, check_storage_admission
from storage_snapshot_producer import canonical_json, produce_storage_snapshot
import storage_host_docker_metrics as host_metrics
from test_storage_governance import snapshot
from test_storage_governance_runtime import (
    NOW, POLICY_KEY_ID, POLICY_PRIVATE_KEY, SNAPSHOT_KEY_ID, SNAPSHOT_PRIVATE_KEY,
    public_key_pem, runtime_policy, signed,
)


@pytest.fixture
def inputs():
    policy = runtime_policy()
    raw = canonical_json(policy)
    pin = hashlib.sha256(raw).hexdigest()
    support_key = Ed25519PrivateKey.generate()
    source = snapshot()
    support = {
        "schema": "storage-support-evidence-v2", "instance_id": "news-a", "profile": "news",
        "policy_sha256": pin, "observed_at": source["observed_at"],
        "backup_receipt_sha256": "1" * 64, "restore_receipt_sha256": "2" * 64, "boundary_sha256": "3" * 64,
        **{key: source[key] for key in ("data_class_bytes", "critical_services", "backup_restore")},
    }
    evidence = policy["measurement_evidence"]
    kwargs = {
        "policy_bytes": raw, "policy_pin": pin, "boundary_pin": support["boundary_sha256"],
        "policy_key": POLICY_PRIVATE_KEY.public_key(),
        "policy_key_id": POLICY_KEY_ID, "support_key": support_key.public_key(),
        "support_key_id": "independent-support-test",
        "observer_key": SNAPSHOT_PRIVATE_KEY, "observer_key_id": SNAPSHOT_KEY_ID,
        "collector": {
            "observer_id": evidence["observer_id"], "observer_version": evidence["observer_version"],
            "image_digest": evidence["observer_image_digest"], "config_sha256": evidence["observer_config_sha256"],
        },
        "collect": lambda: {key: source[key] for key in ("volumes", "postgres", "components")},
        "clock": lambda: NOW,
    }
    return kwargs, support, support_key, source


def _host_opt_in(inputs):
    kwargs, support, support_key, source = inputs
    policy = json.loads(kwargs["policy_bytes"])
    policy["instance_id"] = "news-ru-production-vm113"
    policy["volumes"][0]["mount_path"] = "/srv/editorial-containers"
    source["instance_id"] = policy["instance_id"]
    source["volumes"][0]["mount_path"] = "/srv/editorial-containers"
    for row in source["components"]:
        row["path"] = row["path"].replace("/srv/news", "/srv/editorial-containers", 1)
    source["components"] = [row for row in source["components"] if row["component_id"] != "docker"]
    helper_config = {
        "schema": "storage-host-docker-config-v1", "instance_id": policy["instance_id"], "profile": "news",
        "component_id": "docker", "volume_id": "news-data",
        "policy_path": "/etc/max-postiz/storage-observer/storage-policy.json",
        "expected_device": {"major": 8, "minor": 16}, "max_age_seconds": 300,
        "max_entries": 5_000_000, "deadline_seconds": 120,
        "allowed_excluded_mounts": {"mode": "exclude-nested", "allowed_fstypes": ["overlay"],
                                    "require_different_device": True, "descend": False},
        "helper_id": "storage-docker-stat", "helper_version": "1.0.0", "helper_sha256": "a" * 64,
    }
    helper_config_sha = hashlib.sha256(canonical_json(helper_config)).hexdigest()
    host_block = {"schema": "storage-host-docker-observer-config-v1", "helper_config": helper_config,
                  "helper_config_sha256": helper_config_sha}
    config = {"schema": "storage-collector-config-v2", "observer_id": "fixture-observer",
              "observer_version": "test-only", "postgres": [], "components": {}, "max_entries": 100,
              "budget_seconds": 5, "policy_key_id": POLICY_KEY_ID,
              "support_key_id": "independent-support-test", "observer_key_id": SNAPSHOT_KEY_ID,
              "host_docker_receipt": host_block}
    config_pin = hashlib.sha256(canonical_json(config)).hexdigest()
    policy["measurement_evidence"]["observer_config_sha256"] = config_pin
    del policy["signature"]
    signed(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)
    kwargs["policy_bytes"] = canonical_json(policy)
    kwargs["policy_pin"] = hashlib.sha256(kwargs["policy_bytes"]).hexdigest()
    kwargs["collector"]["config_sha256"] = config_pin
    kwargs["host_docker_config"] = host_block
    kwargs["collect"] = lambda: {"volumes": source["volumes"], "postgres": source["postgres"],
                                 "components": [row for row in source["components"] if row["component_id"] != "docker"]}
    receipt = {
        "schema": "storage-host-docker-receipt-v1", "instance_id": policy["instance_id"], "profile": "news",
        "helper_config_sha256": helper_config_sha, "policy_sha256": kwargs["policy_pin"],
        "collector_config_sha256": config_pin, "image_digest": kwargs["collector"]["image_digest"],
        "nonce": "9" * 64, "observed_at": "2026-11-28T12:00:00Z", "expires_at": "2026-11-28T12:05:00Z",
        "component_id": "docker", "volume_id": "news-data", "path": "/srv/editorial-containers/docker",
        "device": {"major": 8, "minor": 16, "mount_id": "42", "mount_root": "/"},
        "metrics": {"allocated_bytes": 793, "allocated_inodes": 45, "entries_scanned": 50,
                    "elapsed_ms": 4, "complete": True},
        "nested_mounts": {"policy_sha256": hashlib.sha256(canonical_json(host_metrics._OVERLAY_POLICY)).hexdigest(),
                           "excluded_count": 23, "excluded_digest": "b" * 64},
    }
    support["schema"] = "storage-support-evidence-v3"
    support["instance_id"] = policy["instance_id"]
    support["policy_sha256"] = kwargs["policy_pin"]
    support["host_docker"] = {"receipt_sha256": hashlib.sha256(canonical_json(receipt)).hexdigest(),
                              "helper_config_sha256": helper_config_sha, "receipt": receipt}
    signed(support, key_id=kwargs["support_key_id"], private_key=support_key)
    return kwargs, support, support_key, source, host_block


def _host_opt_in_v2(inputs):
    kwargs, support, support_key, source, host_block = _host_opt_in(inputs)
    policy = json.loads(kwargs["policy_bytes"])
    base_volume = deepcopy(policy["volumes"][0])
    volume_mounts = {
        "news-data": "/srv/news", "news-project": "/srv/max-postiz-e1",
        "docker-data": "/srv/editorial-containers", "vm-root": "/",
        "checkpoint-archive": "/srv/archive",
    }
    policy["volumes"] = []
    source["volumes"] = []
    for volume_id, mount_path in volume_mounts.items():
        volume = deepcopy(base_volume)
        volume.update(volume_id=volume_id, mount_path=mount_path)
        policy["volumes"].append(volume)
        source["volumes"].append({
            "volume_id": volume_id, "mount_path": mount_path, "mounted": True,
            "consumers": volume["consumers"], "total_bytes": 10000, "free_bytes": 5000,
            "total_inodes": 10000, "free_inodes": 5000,
        })
    evidence = policy["measurement_evidence"]
    evidence["volume_ids"] = list(volume_mounts)
    evidence["volume_peaks"] = [{"volume_id": volume_id, "measured_peak_bytes": 1000,
                                 "measured_peak_inodes": 1000} for volume_id in volume_mounts]
    policy["measurement_evidence"]["observer_config_sha256"] = "0" * 64
    source["components"] = [row for row in source["components"] if row["component_id"] in {
        "postiz", "search", "c05_media_raw", "backup_archive",
    }]
    local_paths = {
        "postiz": ("docker-data", "/srv/editorial-containers/docker/volumes/postiz-uploads"),
        "search": ("docker-data", "/srv/editorial-containers/docker/volumes/search"),
        "c05_media_raw": ("docker-data", "/srv/editorial-containers/docker/volumes/artifact-store"),
        "backup_archive": ("checkpoint-archive", "/srv/archive/news"),
    }
    source["components"] = [
        {**row, "volume_id": local_paths[row["component_id"]][0],
         "path": local_paths[row["component_id"]][1]} for row in source["components"]
    ]
    helper_config = dict(host_block["helper_config"], schema="storage-host-docker-config-v2", volume_id="docker-data")
    helper_config_sha = hashlib.sha256(canonical_json(helper_config)).hexdigest()
    host_block = {"schema": "storage-host-docker-observer-config-v1", "helper_config": helper_config,
                  "helper_config_sha256": helper_config_sha}
    # Keep the collector pin exact and shared by the signed policy and host receipt.
    config = {"schema": "storage-collector-config-v2", "observer_id": "fixture-observer",
              "observer_version": "test-only", "postgres": [],
              "components": {"volumes": [{"volume_id": volume_id, "mount_path": f"/observer/{index}",
                                               "mount_root": "/", "device": f"8:{index + 16}",
                                               "consumers": ["test"]}
                                             for index, volume_id in enumerate(volume_mounts)]},
              "max_entries": 100, "budget_seconds": 5,
              "policy_key_id": POLICY_KEY_ID, "support_key_id": kwargs["support_key_id"],
              "observer_key_id": SNAPSHOT_KEY_ID,
              "host_docker_receipt": host_block,
              "volume_aliases": []}
    config_pin = hashlib.sha256(canonical_json(config)).hexdigest()
    evidence["observer_config_sha256"] = config_pin
    del policy["signature"]
    signed(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)
    kwargs["policy_bytes"] = canonical_json(policy)
    kwargs["policy_pin"] = hashlib.sha256(kwargs["policy_bytes"]).hexdigest()
    kwargs["collector"]["config_sha256"] = config_pin
    kwargs["host_docker_config"] = host_block
    kwargs["collect"] = lambda: {"volumes": source["volumes"], "postgres": source["postgres"],
                                 "components": [dict(row) for row in source["components"]]}
    receipt = support["host_docker"]["receipt"]
    receipt.update({
        "schema": "storage-host-docker-receipt-v2", "helper_config_sha256": helper_config_sha,
        "volume_id": "docker-data",
        "policy_sha256": kwargs["policy_pin"], "collector_config_sha256": config_pin,
        "components": [
            {"component_id": "postgres_database", "volume_id": "news-project",
             "path": "/srv/max-postiz-e1/news-ru-production-vm113/instance-data/news-ru-production-vm113/postgres/base",
             "state": "measured", "bytes": 1200, "inodes": 30},
            {"component_id": "postgres_wal", "volume_id": "news-project",
             "path": "/srv/max-postiz-e1/news-ru-production-vm113/instance-data/news-ru-production-vm113/postgres/pg_wal",
             "state": "measured", "bytes": 300, "inodes": 5},
            {"component_id": "temporal", "volume_id": "docker-data",
             "path": "/srv/editorial-containers/docker/volumes/news-ru-vm113-postiz_postiz-db-data/_data/base/17775",
             "state": "measured", "bytes": 200, "inodes": 40},
            {"component_id": "temporary", "volume_id": "vm-root", "path": chr(47) + "tmp",
             "state": "measured", "bytes": 100, "inodes": 8},
        ],
    })
    support["host_docker"].update(
        receipt_sha256=hashlib.sha256(canonical_json(receipt)).hexdigest(),
        helper_config_sha256=helper_config_sha,
    )
    support["policy_sha256"] = kwargs["policy_pin"]
    support.pop("signature", None)
    signed(support, key_id=kwargs["support_key_id"], private_key=support_key)
    return kwargs, support, support_key, source, host_block


@pytest.mark.parametrize("free_bytes,result", [(5000, "STORAGE_ADMISSION_ALLOWED"), (1, "STORAGE_ADMISSION_HARD_FLOOR")])
@pytest.mark.parametrize("policy_mode", ["normal", "window_exception", "bootstrap", "bootstrap_deferred_peaks"])
def test_snapshot_is_accepted_by_the_normal_admission_verifier(
        tmp_path, inputs, free_bytes, result, policy_mode, monkeypatch):
    import storage_admission

    # This fixture validates signed governance behavior, not a Linux mount.
    monkeypatch.setattr(storage_admission, "_read_directory_file",
                        lambda directory, filename, _env: (directory / filename).read_bytes())
    kwargs, support, key, source = inputs
    instance_id = "news-a"
    if policy_mode != "normal":
        instance_id = "news-ru-production-vm113"
        policy = json.loads(kwargs["policy_bytes"])
        policy["instance_id"] = instance_id
        policy["approval"]["window_exception"] = "vm113-news-ru-resource-window-shortfall-v1"
        policy["approval"]["window_journal_sha256"] = (
            "62def0cd9f05d7771e862a4b113822e9abb50eab7a4a57119bb80e7c6cbdccb1"
        )
        policy["measurement_evidence"]["window_id"] = "d12-vm113-omv-20261201T043009Z"
        policy["measurement_evidence"]["window_ended_at"] = "2026-11-28T11:59:59.137138Z"
        if policy_mode.startswith("bootstrap"):
            policy.update(valid_from="2026-11-28T12:00:00Z", valid_until="2026-11-29T12:00:00Z")
            policy["approval"]["bootstrap"] = "vm113-news-ru-measure-on-start-v1"
            policy["measurement_evidence"]["throughput_per_hour"] = None
        if policy_mode == "bootstrap_deferred_peaks":
            policy["measurement_evidence"]["volume_peaks"] = None
            policy["volumes"][0].update(
                measured_peak_bytes=0, measured_peak_inodes=0, hard_free_bytes=700, hard_free_inodes=250,
            )
        del policy["signature"]
        signed(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)
        kwargs["policy_bytes"] = canonical_json(policy)
        kwargs["policy_pin"] = hashlib.sha256(kwargs["policy_bytes"]).hexdigest()
        support.update(instance_id=instance_id, policy_sha256=kwargs["policy_pin"])
    source["volumes"][0]["free_bytes"] = free_bytes
    support.pop("signature", None)
    signed(support, key_id=kwargs["support_key_id"], private_key=key)
    receipt = produce_storage_snapshot(**kwargs, support=support)
    root = tmp_path / "inputs"
    root.mkdir()
    (root / "policy.json").write_bytes(kwargs["policy_bytes"])
    payload = canonical_json(receipt)
    (root / "snapshot.json").write_bytes(payload)
    (root / SNAPSHOT_READY_FILE).write_bytes(canonical_json({
        "schema": SNAPSHOT_READY_SCHEMA, "snapshot_sha256": hashlib.sha256(payload).hexdigest(),
    }))
    policy_public = tmp_path / "policy.pem"
    policy_public.write_bytes(public_key_pem(POLICY_PRIVATE_KEY))
    observer_public = tmp_path / "observer.pem"
    observer_public.write_bytes(public_key_pem(SNAPSHOT_PRIVATE_KEY))
    env = {
        "EDITORIAL_STORAGE_ADMISSION_MODE": "required", "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(root),
        "STORAGE_ADMISSION_DEVICE": "8:1", "STORAGE_ADMISSION_MOUNT_ROOT": "/",
        "STORAGE_ADMISSION_DIRECTORY_INODE": "1",
        "EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256": kwargs["policy_pin"],
        "EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID": POLICY_KEY_ID,
        "EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE": str(policy_public),
        "EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID": SNAPSHOT_KEY_ID,
        "EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE": str(observer_public),
    }
    operation = "new_send" if policy_mode == "normal" else "new_collection"
    decision = check_storage_admission(operation, instance_id=instance_id, profile="news", env=env, now=NOW)
    assert decision["reason_code"] == result
    if policy_mode.startswith("bootstrap"):
        for operation in ("new_preparation", "new_generation", "new_send"):
            assert not check_storage_admission(operation, instance_id=instance_id, profile="news",
                                               env=env, now=NOW)["allowed"]


@pytest.mark.parametrize("case,reason", [
    ("tampered", "STORAGE_PRODUCER_SUPPORT_SIGNATURE_INVALID"),
    ("wrong_policy", "STORAGE_PRODUCER_SUPPORT_SCOPE_MISMATCH"),
    ("wrong_boundary", "STORAGE_PRODUCER_SUPPORT_SCOPE_MISMATCH"),
    ("legacy_support", "STORAGE_PRODUCER_SUPPORT_SCOPE_MISMATCH"),
    ("stale", "STORAGE_PRODUCER_SUPPORT_TIME_INVALID"),
    ("slow_run", "STORAGE_PRODUCER_UNSAFE_METRICS"),
    ("missing_component", "STORAGE_PRODUCER_COVERAGE_INCOMPLETE"),
    ("missing_mount", "STORAGE_PRODUCER_UNSAFE_METRICS"),
    ("backup_after_restore", "STORAGE_PRODUCER_RECOVERY_INVALID"),
])
def test_incomplete_or_unbound_snapshot_is_refused(inputs, case, reason):
    kwargs, support, key, source = inputs
    if case == "wrong_policy":
        support["policy_sha256"] = "0" * 64
    elif case == "wrong_boundary":
        support["boundary_sha256"] = "0" * 64
    elif case == "legacy_support":
        support["schema"] = "storage-support-evidence-v1"
        del support["boundary_sha256"]
    elif case == "stale":
        support["observed_at"] = "2026-11-28T11:00:00Z"
    elif case == "slow_run":
        kwargs["clock"] = iter((NOW, NOW + timedelta(hours=1))).__next__
    elif case == "missing_component":
        source["components"].pop()
    elif case == "missing_mount":
        source["volumes"][0]["mounted"] = False
    elif case == "backup_after_restore":
        support["backup_restore"]["last_verified_backup_at"] = "2026-11-28T12:00:01Z"
    signed(support, key_id=kwargs["support_key_id"], private_key=key)
    if case == "tampered":
        support["restore_receipt_sha256"] = "a" * 64
    with pytest.raises(ValueError, match=reason):
        produce_storage_snapshot(**kwargs, support=support)


def test_observer_key_cannot_also_authorize_support_evidence(inputs):
    kwargs, support, _, _ = inputs
    kwargs["support_key"] = SNAPSHOT_PRIVATE_KEY.public_key()
    signed(support, key_id=kwargs["support_key_id"], private_key=SNAPSHOT_PRIVATE_KEY)
    with pytest.raises(ValueError, match="STORAGE_PRODUCER_KEYS_NOT_SEPARATE"):
        produce_storage_snapshot(**kwargs, support=support)


def test_host_docker_v3_adds_exactly_one_policy_bound_measured_component(inputs):
    kwargs, support, _, _, _ = _host_opt_in(inputs)
    receipt = produce_storage_snapshot(**kwargs, support=support)
    docker = [row for row in receipt["metrics"]["components"] if row["component_id"] == "docker"]
    assert docker == [{"component_id": "docker", "volume_id": "news-data",
                       "path": "/srv/editorial-containers/docker", "state": "measured",
                       "bytes": 793, "inodes": 45}]


def test_host_docker_v2_replaces_four_local_rows_with_exact_signed_bundle(inputs):
    kwargs, support, _, _, _ = _host_opt_in_v2(inputs)
    result = produce_storage_snapshot(**kwargs, support=support)
    rows = {row["component_id"]: row for row in result["metrics"]["components"]}
    assert set(rows) == {
        "docker", "postgres_database", "postgres_wal", "temporal", "temporary",
        "postiz", "search", "c05_media_raw", "backup_archive",
    }
    assert rows["postgres_database"]["bytes"] == 1200
    assert rows["postgres_wal"]["inodes"] == 5
    assert rows["temporal"]["path"].endswith("/base/17775")
    assert rows["temporary"]["path"] == chr(47) + "tmp"


def test_host_docker_v2_rejects_any_local_host_component(inputs):
    kwargs, support, _, _, _ = _host_opt_in_v2(inputs)
    base_collect = kwargs["collect"]

    def collect_with_duplicate():
        measured = base_collect()
        measured["components"].append({
            "component_id": "temporal", "volume_id": "docker-data", "path":
            "/srv/editorial-containers/docker/volumes/news-ru-vm113-postiz_postiz-db-data/_data/base/17775",
            "state": "measured", "bytes": 200, "inodes": 40,
        })
        return measured

    kwargs["collect"] = collect_with_duplicate
    with pytest.raises(ValueError, match="STORAGE_PRODUCER_COVERAGE_INCOMPLETE"):
        produce_storage_snapshot(**kwargs, support=support)


@pytest.mark.parametrize("case,reason", [
    ("missing_opt_in", "STORAGE_PRODUCER_SUPPORT_SCOPE_MISMATCH"),
    ("bad_component", "STORAGE_HOST_RECEIPT_SCOPE_MISMATCH"),
    ("stale_receipt", "STORAGE_HOST_RECEIPT_STALE"),
    ("duplicate_component", "STORAGE_PRODUCER_COVERAGE_INCOMPLETE"),
])
def test_host_docker_receipt_fails_closed(inputs, case, reason):
    kwargs, support, key, source, host_block = _host_opt_in(inputs)
    if case == "missing_opt_in":
        kwargs.pop("host_docker_config")
    elif case == "bad_component":
        support["host_docker"]["receipt"]["volume_id"] = "neighbor"
        support["host_docker"]["receipt_sha256"] = hashlib.sha256(
            canonical_json(support["host_docker"]["receipt"]),
        ).hexdigest()
    elif case == "stale_receipt":
        support["host_docker"]["receipt"]["observed_at"] = "2026-11-28T11:00:00Z"
        support["host_docker"]["receipt"]["expires_at"] = "2026-11-28T11:05:00Z"
        support["host_docker"]["receipt_sha256"] = hashlib.sha256(
            canonical_json(support["host_docker"]["receipt"]),
        ).hexdigest()
    elif case == "duplicate_component":
        duplicate = {"component_id": "docker", "volume_id": "news-data",
                     "path": "/srv/editorial-containers/docker", "state": "unavailable",
                     "bytes": None, "inodes": None}
        kwargs["collect"] = lambda: {"volumes": source["volumes"], "postgres": source["postgres"],
                                     "components": [row for row in source["components"] if row["component_id"] != "docker"]
                                     + [duplicate]}
    support.pop("signature", None)
    signed(support, key_id=kwargs["support_key_id"], private_key=key)
    with pytest.raises(ValueError, match=reason):
        produce_storage_snapshot(**kwargs, support=support)
