import hashlib
import json

import pytest

import run_storage_observation_cycle as cycle
from run_storage_observation_cycle import _check_sequence, _cycle_networks, run_stages


PINS = {field: "4" * 64 for field in ("policy", "tables", "readiness", "plan", "backup", "restore", "boundary")}
OPTIONS = {"load_pins": lambda: {"pins": PINS, "policy_key_id": "test-key"}, "image": "sha256:" + "5" * 64}


def test_observation_networks_enable_overlay_only_with_both_distinct_database_networks():
    base = {"STORAGE_POSTGRES_NETWORK": "news", "STORAGE_HEALTH_NETWORK": "health"}
    assert _cycle_networks(base) == (["news", "health"], False)
    optional = {"STORAGE_CONTROL_POSTGRES_NETWORK": "control", "STORAGE_POSTIZ_POSTGRES_NETWORK": "postiz"}
    assert _cycle_networks(base | optional) == (["news", "health", "control", "postiz"], True)
    for rejected in ({"STORAGE_CONTROL_POSTGRES_NETWORK": "control"},
                     optional | {"STORAGE_POSTIZ_POSTGRES_NETWORK": "news"}):
        with pytest.raises(ValueError, match="STORAGE_CYCLE_NETWORK_SCOPE_INVALID"):
            _cycle_networks(base | rejected)


def test_observation_cycle_pins_exact_stage_bytes():
    calls = []
    class_bytes, application_bytes = b'{"class": 5}\n', b'{"application": 6}\n'
    receipt = {"snapshot_id": "obs-" + "7" * 64, "published": True}
    replies = {"suspend": b"", "classes": class_bytes, "readiness": application_bytes,
               "support": b"6" * 64 + b"\n", "publish": json.dumps(receipt).encode()}
    staged = []

    def run(role, *args):
        calls.append((role, args))
        return replies[role]

    def stage(kind, data):
        staged.append((kind, data))
        return hashlib.sha256(data).hexdigest()

    assert run_stages(run, stage, **OPTIONS) == receipt
    assert [name for name, _ in calls] == ["suspend", "classes", "readiness", "support", "publish"]
    assert staged == [("classes", class_bytes), ("application", application_bytes)]
    readiness, support = dict(calls)["readiness"], dict(calls)["support"]
    assert readiness[readiness.index("--classes-pin") + 1] == hashlib.sha256(class_bytes).hexdigest()
    assert support[support.index("--application-pin") + 1] == hashlib.sha256(application_bytes).hexdigest()
    assert support[support.index("--backup-pin") + 1] == PINS["backup"]
    for role in ("support", "publish"):
        arguments = dict(calls)[role]
        assert arguments[arguments.index("--boundary-pin") + 1] == PINS["boundary"]
    publish = dict(calls)["publish"]
    assert publish[publish.index("--support-pin") + 1] == "6" * 64


@pytest.mark.parametrize("role", ["classes", "readiness", "support", "pins"])
def test_failure_cannot_publish_or_reopen_readiness(role):
    calls = []

    def run(name, *args):
        calls.append(name)
        if name == role:
            raise RuntimeError("controlled failure")
        return b"fixture"

    options = dict(OPTIONS)
    if role == "pins":
        options["load_pins"] = lambda: run("pins")
    with pytest.raises(RuntimeError, match="controlled failure"):
        run_stages(run, lambda *_: "8" * 64, **options)
    assert calls[0] == "suspend" and calls[-1] == role
    assert "publish" not in calls


def test_manifest_sequence_refuses_rollback_and_equivocation():
    current = {"sequence": 8, "manifest_sha256": "8" * 64}
    _check_sequence(current, current)
    _check_sequence({"sequence": 9, "manifest_sha256": "9" * 64}, current)
    with pytest.raises(ValueError, match="STORAGE_CYCLE_MANIFEST_ROLLBACK"):
        _check_sequence({"sequence": 7, "manifest_sha256": "7" * 64}, current)
    with pytest.raises(ValueError, match="STORAGE_CYCLE_MANIFEST_ROLLBACK"):
        _check_sequence({"sequence": 8, "manifest_sha256": "1" * 64}, current)


def test_manifest_change_during_run_blocks_publication():
    calls = []

    def run(role, *args):
        calls.append(role)
        return b"6" * 64 if role == "support" else b"fixture"

    versions = iter(({"pins": PINS, "policy_key_id": "test-key", "sequence": 1},
                     {"pins": PINS, "policy_key_id": "test-key", "sequence": 2}))
    with pytest.raises(ValueError, match="STORAGE_CYCLE_MANIFEST_CHANGED"):
        run_stages(run, lambda *_: "8" * 64, load_pins=versions.__next__, image=OPTIONS["image"])
    assert calls == ["suspend", "classes", "readiness", "support"]


@pytest.mark.parametrize(("config_schema", "receipt_schema"), [
    ("storage-host-docker-config-v1", "storage-host-docker-receipt-v1"),
    ("storage-host-docker-config-v2", "storage-host-docker-receipt-v2"),
])
def test_host_docker_receipt_is_nonce_pinned_and_sent_only_to_support(config_schema, receipt_schema):
    calls = []
    staged = []
    config_bytes = b'{"collector":"pinned"}'
    host = {"schema": "storage-host-docker-observer-config-v1",
            "helper_config": {"schema": config_schema},
            "helper_config_sha256": "a" * 64}
    receipt_base = {
        "schema": receipt_schema, "instance_id": "news-ru-production-vm113",
        "profile": "news", "policy_sha256": PINS["policy"],
        "collector_config_sha256": hashlib.sha256(config_bytes).hexdigest(),
        "image_digest": OPTIONS["image"], "component_id": "docker", "volume_id": "docker-data",
        "path": "/srv/editorial-containers/docker", "observed_at": "2026-12-08T10:00:00Z",
        "expires_at": "2026-12-08T10:05:00Z",
        "helper_config_sha256": "a" * 64,
        "device": {"major": 8, "minor": 16, "mount_id": "44", "mount_root": "/"},
        "metrics": {"allocated_bytes": 123, "allocated_inodes": 45, "entries_scanned": 50,
                    "elapsed_ms": 4, "complete": True},
        "nested_mounts": {"policy_sha256": "b" * 64, "excluded_count": 23, "excluded_digest": "c" * 64},
    }
    def run(role, *args):
        calls.append((role, args))
        return {"suspend": b"", "classes": b'{"class":1}', "readiness": b'{"application":1}',
                "support": b"d" * 64 + b"\n", "publish": b'{"snapshot_id":"obs-' + b"e" * 64 + b'","published":true}'}[role]

    def stage(kind, payload, *, name=None):
        staged.append((kind, name, payload))
        return hashlib.sha256(payload).hexdigest()

    def measure(**scope):
        receipt = receipt_base | {"nonce": scope["nonce"]}
        assert scope == {"policy_sha256": PINS["policy"],
                        "collector_config_sha256": hashlib.sha256(config_bytes).hexdigest(),
                        "image_digest": OPTIONS["image"], "nonce": receipt["nonce"]}
        return json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()

    result = run_stages(
        run, stage, load_pins=OPTIONS["load_pins"], image=OPTIONS["image"],
        load_host_docker_config=lambda: (config_bytes, host), measure_host_docker=measure,
    )
    assert result["published"] is True
    assert [name for name, _ in calls] == ["suspend", "classes", "readiness", "support", "publish"]
    assert staged[0] == ("collector", None, config_bytes)
    receipt_kind, receipt_name, receipt_bytes = staged[1]
    assert receipt_kind == "docker-host" and receipt_name.startswith("host-docker-")
    receipt = json.loads(receipt_bytes)
    assert receipt_name == f"host-docker-{receipt['nonce']}.json"
    support_args = dict(calls)["support"]
    assert support_args[support_args.index("--docker-receipt-name") + 1] == receipt_name
    assert support_args[support_args.index("--docker-receipt-pin") + 1] == hashlib.sha256(receipt_bytes).hexdigest()
    assert support_args[support_args.index("--docker-receipt-nonce") + 1] == receipt["nonce"]


def test_host_docker_receipt_replay_nonce_blocks_support():
    calls = []
    config_bytes = b'{"collector":"pinned"}'
    host = {"schema": "storage-host-docker-observer-config-v1",
            "helper_config": {"schema": "storage-host-docker-config-v1"},
            "helper_config_sha256": "a" * 64}
    receipt = {"schema": "storage-host-docker-receipt-v1", "nonce": "0" * 64}

    def run(role, *_args):
        calls.append(role)
        return b"" if role == "suspend" else b"{}"

    def measure(**_scope):
        return json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()

    with pytest.raises(ValueError, match="STORAGE_CYCLE_DOCKER_HOST_RECEIPT_INVALID"):
        run_stages(
            run, lambda *_args, **_kwargs: "1" * 64, load_pins=OPTIONS["load_pins"], image=OPTIONS["image"],
            load_host_docker_config=lambda: (config_bytes, host), measure_host_docker=measure,
        )
    assert calls == ["suspend"]


def _host_config_fixture(helper_schema="storage-host-docker-config-v1"):
    helper_config = {
        "schema": helper_schema, "instance_id": "news-ru-production-vm113",
        "profile": "news", "component_id": "docker", "volume_id": "docker-data",
        "policy_path": "/etc/max-postiz/storage-observer/storage-policy.json",
        "expected_device": {"major": 8, "minor": 16}, "max_age_seconds": 300,
        "max_entries": 5_000_000, "deadline_seconds": 120,
        "allowed_excluded_mounts": {"mode": "exclude-nested", "allowed_fstypes": ["overlay"],
                                    "require_different_device": True, "descend": False},
        "helper_id": "storage-docker-stat", "helper_version": "1.0.0", "helper_sha256": "a" * 64,
    }
    observer = {"mount_path": "/volume/docker", "mount_root": "/", "device": "8:16", "consumers": ["docker"]}
    config = {
        "schema": "storage-collector-config-v2", "observer_id": "observer", "observer_version": "0.15.28",
        "postgres": [], "components": {"volumes": [{"volume_id": "docker-data", **observer}]},
        "max_entries": 100, "budget_seconds": 5, "policy_key_id": "policy", "support_key_id": "support",
        "observer_key_id": "observer", "volume_aliases": [{
            "volume_id": "docker-data", "filesystem_uuid": "aaaaaaaa-1111-2222-3333-bbbbbbbbbbbb",
            "policy_mount_path": "/srv/editorial-containers", "observer": observer,
        }],
        "host_docker_receipt": {"schema": "storage-host-docker-observer-config-v1",
                                "helper_config": helper_config,
                                "helper_config_sha256": hashlib.sha256(cycle._canonical_json(helper_config)).hexdigest()},
    }
    return config


@pytest.mark.parametrize("helper_schema", ["storage-host-docker-config-v1", "storage-host-docker-config-v2"])
def test_v2_collector_config_binds_fixed_host_helper_and_volume_aliases(tmp_path, helper_schema):
    config = _host_config_fixture(helper_schema)
    raw = cycle._canonical_json(config)
    (tmp_path / "collector.json").write_bytes(raw)
    loaded, host = cycle._load_host_docker_config(tmp_path)
    assert loaded == raw
    assert host == config["host_docker_receipt"]


def test_v2_collector_config_rejects_observer_target_drift(tmp_path):
    config = _host_config_fixture()
    config["volume_aliases"][0]["observer"]["device"] = "8:17"
    raw = cycle._canonical_json(config)
    (tmp_path / "collector.json").write_bytes(raw)
    with pytest.raises(ValueError, match="STORAGE_CYCLE_VOLUME_ALIAS_MISMATCH"):
        cycle._load_host_docker_config(tmp_path)


def test_host_measurement_invokes_only_fixed_root_helper(monkeypatch):
    observed = {}
    def fake_run(args, **kwargs):
        observed["args"] = args
        observed["kwargs"] = kwargs
        class Result:
            returncode = 0
            stdout = b"{}"
        return Result()

    monkeypatch.setattr(cycle.subprocess, "run", fake_run)
    assert cycle._measure_host_docker(policy_sha256="1" * 64, collector_config_sha256="2" * 64,
                                      image_digest=OPTIONS["image"], nonce="3" * 64) == b"{}"
    assert observed["args"][:3] == ["/usr/bin/sudo", "-n", cycle._HOST_DOCKER_HELPER]
    assert observed["args"][observed["args"].index("--config") + 1] == cycle._HOST_DOCKER_CONFIG
    assert "DOCKER_HOST" not in observed["kwargs"]["env"]
