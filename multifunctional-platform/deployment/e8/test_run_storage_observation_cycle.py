import hashlib
import json
import sys

import pytest

import run_storage_observation_cycle as cycle
from run_storage_observation_cycle import _check_sequence, _cycle_networks, run_stages


PINS = {field: "4" * 64 for field in ("policy", "tables", "readiness", "plan", "backup", "restore", "boundary")}
OPTIONS = {"load_pins": lambda: {"pins": PINS, "policy_key_id": "test-key"}, "image": "sha256:" + "5" * 64}


@pytest.mark.parametrize("stderr, expected", [
    (b"private progress\nSTORAGE_PUBLISH_BUSY\n", "STORAGE_PUBLISH_BUSY"),
    (b"private progress\nSTORAGE_PUBLISH_PRIVATE_DETAIL\n", None),
    (b"STORAGE_PUBLISH_BUSY\nSTORAGE_PUBLISH_FAILED\n", None),
    (b"STORAGE_PUBLISH_BUSY\n" + b"x" * 8192, None),
])
def test_publish_failure_diagnostic_reports_only_bounded_known_codes(stderr, expected):
    completed = cycle.subprocess.CompletedProcess([], 2, b"private stdout", stderr)
    assert cycle._failure_code(completed) is None
    assert cycle._publish_failure_diagnostic(completed) == {
        "event": "storage_publish_child_failure", "exit_code": 2, "stdout_present": True,
        "stderr_bytes": len(stderr), "unverified_child_code": expected,
    }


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
    replies = {"classes": class_bytes, "readiness": application_bytes,
               "support": b"6" * 64 + b"\n", "publish": json.dumps(receipt).encode()}
    staged = []

    def run(role, *args):
        calls.append((role, args))
        return replies[role]

    def stage(kind, data):
        staged.append((kind, data))
        return hashlib.sha256(data).hexdigest()

    assert run_stages(run, stage, **OPTIONS) == receipt
    assert [name for name, _ in calls] == ["classes", "readiness", "support", "publish"]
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
    assert calls[-2:] == [role, "suspend"]
    assert "publish" not in calls


@pytest.mark.parametrize(("role", "code", "invalidate"), [
    ("classes", "STORAGE_CLASS_BUDGET_EXPIRED", False),
    ("support", "STORAGE_SUPPORT_BUSY", False),
    ("publish", "STORAGE_PUBLISH_BUSY", False),
    ("publish", "STORAGE_PUBLISH_GENERATION_CHANGED", False),
    ("publish", "STORAGE_PRODUCER_UNSAFE_METRICS", True),
    ("classes", "STORAGE_COMPONENT_MOUNT_BOUNDARY", True),
    ("publish", "STORAGE_CYCLE_EXECUTION_UNKNOWN", True),
])
def test_observation_failure_preserves_or_invalidates_ready_without_resuming_manual_pause(
    tmp_path, role, code, invalidate,
):
    ready = tmp_path / "snapshot.ready.json"
    ready.write_bytes(b"existing-ready")
    manual = tmp_path / "manual-pause"
    manual.write_bytes(b"paused-by-owner")
    calls = []

    def run(name, *_args):
        calls.append(name)
        if name == "suspend":
            ready.unlink()
            return b""
        assert ready.read_bytes() == b"existing-ready"
        if name == role:
            raise ValueError(code)
        return b"6" * 64 if name == "support" else b'{}'

    with pytest.raises(ValueError, match=f"^{code}$"):
        run_stages(run, lambda *_: "8" * 64, **OPTIONS)
    if invalidate:
        assert calls[-2:] == [role, "suspend"]
        assert not ready.exists()
    else:
        assert calls[-1] == role
        assert "suspend" not in calls
        assert ready.read_bytes() == b"existing-ready"
    assert manual.read_bytes() == b"paused-by-owner"


def test_failed_invalidation_is_reported_as_unsafe():
    def run(role, *_args):
        if role == "suspend":
            raise ValueError("STORAGE_PUBLISH_LOCK_INVALID")
        raise ValueError("STORAGE_COMPONENT_MOUNT_BOUNDARY")

    with pytest.raises(ValueError, match="^STORAGE_CYCLE_INVALIDATION_FAILED$"):
        run_stages(run, lambda *_: "8" * 64, **OPTIONS)


def test_manifest_sequence_refuses_rollback_and_equivocation():
    current = {"sequence": 8, "manifest_sha256": "8" * 64}
    _check_sequence(current, current)
    _check_sequence({"sequence": 9, "manifest_sha256": "9" * 64}, current)
    with pytest.raises(ValueError, match="STORAGE_CYCLE_MANIFEST_ROLLBACK"):
        _check_sequence({"sequence": 7, "manifest_sha256": "7" * 64}, current)
    with pytest.raises(ValueError, match="STORAGE_CYCLE_MANIFEST_ROLLBACK"):
        _check_sequence({"sequence": 8, "manifest_sha256": "1" * 64}, current)


def test_read_ready_token_distinguishes_absence_opaque_bytes_and_oversized_file(tmp_path):
    ready = tmp_path / "snapshot.ready.json"
    assert cycle._read_ready_token(tmp_path) == "absent"
    payload = b'{"schema":"storage-snapshot-suspended-v1","generation":"opaque"}'
    ready.write_bytes(payload)
    assert cycle._read_ready_token(tmp_path) == hashlib.sha256(payload).hexdigest()
    ready.write_bytes(b"x" * 4097)
    with pytest.raises(ValueError, match="^STORAGE_CYCLE_CONFIG_INVALID$"):
        cycle._read_ready_token(tmp_path)


@pytest.mark.skipif(sys.platform != "linux", reason="cycle takes a real Linux flock")
@pytest.mark.parametrize("concurrent_publish", [False, True])
def test_cycle_passes_initial_generation_to_preflight_publish_and_guarded_suspend(
    monkeypatch, tmp_path, capsys, concurrent_publish,
):
    ready = tmp_path / "snapshot.ready.json"
    initial = b"initial readiness marker"
    ready.write_bytes(initial)
    for key, value in {
        "STORAGE_OBSERVATION_PROJECT": "test-editorial",
        "STORAGE_OBSERVER_IMAGE": OPTIONS["image"],
        "STORAGE_PINS_KEY_ID": "test-key",
        "STORAGE_OBSERVATION_INSTANCE": "test-news",
        "STORAGE_OBSERVATION_PROFILE": "news",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(cycle, "_verify_environment", lambda _env: {"ADMISSION_DIR": tmp_path})
    monkeypatch.setattr(cycle, "_cycle_networks", lambda _env: ([], False))
    docker_calls = []

    def docker(argv, **_kwargs):
        docker_calls.append(argv)
        return cycle.subprocess.CompletedProcess(argv, 0, b"", b"")

    def run_stages(run_role, *_args, **_kwargs):
        if concurrent_publish:
            ready.write_bytes(b"newer readiness marker")
        else:
            run_role("volume-preflight", "--preflight-volumes")
            run_role("publish", "--policy-pin", PINS["policy"])
        run_role("suspend")
        return {"published": False}

    monkeypatch.setattr(cycle.subprocess, "run", docker)
    monkeypatch.setattr(cycle, "run_stages", run_stages)
    if concurrent_publish:
        assert cycle.main() == 2
        assert capsys.readouterr().err.strip() == "STORAGE_PUBLISH_GENERATION_CHANGED"
        assert not docker_calls and ready.read_bytes() == b"newer readiness marker"
    else:
        assert cycle.main() == 0
        preflight, publish, command = docker_calls
        initial_token = hashlib.sha256(initial).hexdigest()
        assert preflight[-4:] == [
            "storage-observation-volume-preflight", "--preflight-volumes", "--expected-ready", initial_token,
        ]
        assert publish[-5:] == [
            "storage-observation-publish", "--policy-pin", PINS["policy"], "--expected-ready", initial_token,
        ]
        assert command[-5:] == [
            "--inputs", "/run/admission", "--suspend", "--expected-ready", initial_token,
        ]


def test_manifest_change_during_run_blocks_publication():
    calls = []

    def run(role, *args):
        calls.append(role)
        return b"6" * 64 if role == "support" else b"fixture"

    versions = iter(({"pins": PINS, "policy_key_id": "test-key", "sequence": 1},
                     {"pins": PINS, "policy_key_id": "test-key", "sequence": 2}))
    with pytest.raises(ValueError, match="STORAGE_CYCLE_MANIFEST_CHANGED"):
        run_stages(run, lambda *_: "8" * 64, load_pins=versions.__next__, image=OPTIONS["image"])
    assert calls == ["classes", "readiness", "support", "suspend"]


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
        return {"volume-preflight": b'{"volumes_checked":true}\n',
                "classes": b'{"class":1}', "readiness": b'{"application":1}',
                "support": b"d" * 64 + b"\n", "publish": b'{"snapshot_id":"obs-' + b"e" * 64 + b'","published":true}'}[role]

    def stage(kind, payload, *, name=None):
        staged.append((kind, name, payload))
        return hashlib.sha256(payload).hexdigest()

    def measure(**scope):
        assert [name for name, _ in calls] == ["volume-preflight"]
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
    assert [name for name, _ in calls] == ["volume-preflight", "classes", "readiness", "support", "publish"]
    preflight_args = dict(calls)["volume-preflight"]
    assert "--preflight-volumes" in preflight_args and "--tables-pin" not in preflight_args
    assert preflight_args[preflight_args.index("--policy-pin") + 1] == PINS["policy"]
    assert preflight_args[preflight_args.index("--image-digest") + 1] == OPTIONS["image"]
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
        return b'{"volumes_checked":true}' if role == "volume-preflight" else b""

    def measure(**_scope):
        return json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()

    with pytest.raises(ValueError, match="STORAGE_CYCLE_DOCKER_HOST_RECEIPT_INVALID"):
        run_stages(
            run, lambda *_args, **_kwargs: "1" * 64, load_pins=OPTIONS["load_pins"], image=OPTIONS["image"],
            load_host_docker_config=lambda: (config_bytes, host), measure_host_docker=measure,
        )
    assert calls == ["volume-preflight", "suspend"]


@pytest.mark.parametrize(("recheck_error", "reason"), [
    (None, "STORAGE_HOST_SCAN_LIMIT"),
    ("STORAGE_PUBLISH_BUSY", "STORAGE_HOST_SCAN_LIMIT"),
    ("STORAGE_PUBLISH_HARD_CAPACITY_FLOOR", "STORAGE_PUBLISH_HARD_CAPACITY_FLOOR"),
    ("STORAGE_PUBLISH_VOLUME_SCOPE_MISMATCH", "STORAGE_PUBLISH_VOLUME_SCOPE_MISMATCH"),
    ("STORAGE_CYCLE_EXECUTION_UNKNOWN", "STORAGE_CYCLE_EXECUTION_UNKNOWN"),
    ("STORAGE_CYCLE_VOLUME_PREFLIGHT_OUTPUT_INVALID", "STORAGE_CYCLE_VOLUME_PREFLIGHT_OUTPUT_INVALID"),
    ("STORAGE_PUBLISH_GENERATION_CHANGED", "STORAGE_HOST_SCAN_LIMIT"),
])
def test_host_scan_timeout_rechecks_volumes_before_preserving_current_publication(
    tmp_path, recheck_error, reason,
):
    ready = tmp_path / "snapshot.ready.json"
    original = b"ready at cycle start"
    ready.write_bytes(original)
    calls = []

    def measure(**_scope):
        calls.append("host-scan")
        raise ValueError("STORAGE_HOST_SCAN_LIMIT")

    def run(role, *_args):
        calls.append(role)
        if role == "volume-preflight":
            assert ready.read_bytes() == original
            if recheck_error and calls.count("volume-preflight") == 2:
                if recheck_error == "STORAGE_PUBLISH_GENERATION_CHANGED":
                    ready.write_bytes(b"newer readiness")
                raise ValueError(recheck_error)
            return b'{"volumes_checked":true}'
        assert role == "suspend"
        assert ready.read_bytes() == original
        ready.write_bytes(b"suspended by same-generation guard")
        return b""

    with pytest.raises(ValueError, match=f"^{reason}$"):
        run_stages(
            run, lambda *_args, **_kwargs: "1" * 64, **OPTIONS,
            load_host_docker_config=lambda: (
                b'{"collector":"pinned"}',
                {"schema": "storage-host-docker-observer-config-v1",
                 "helper_config": {"schema": "storage-host-docker-config-v1"},
                 "helper_config_sha256": "a" * 64},
            ),
            measure_host_docker=measure,
        )
    expected = ["volume-preflight", "host-scan", "volume-preflight"]
    if recheck_error == "STORAGE_PUBLISH_GENERATION_CHANGED":
        assert ready.read_bytes() == b"newer readiness"
    elif reason == "STORAGE_HOST_SCAN_LIMIT":
        assert ready.read_bytes() == original
    else:
        expected.append("suspend")
        assert ready.read_bytes() == b"suspended by same-generation guard"
    assert calls == expected


@pytest.mark.parametrize(("preflight_reply", "reason"), [
    (None, "STORAGE_PUBLISH_HARD_CAPACITY_FLOOR"),
    (None, "STORAGE_PUBLISH_VOLUME_SCOPE_MISMATCH"),
    (b'{"volumes_checked":false}', "STORAGE_CYCLE_VOLUME_PREFLIGHT_OUTPUT_INVALID"),
])
def test_unsafe_volume_preflight_stops_before_host_scanner(preflight_reply, reason):
    calls = []

    def run(role, *_args):
        calls.append(role)
        if role == "volume-preflight":
            if preflight_reply is not None:
                return preflight_reply
            raise ValueError(reason)
        if role == "suspend":
            # A different publisher already advanced generation before this suspend.
            raise ValueError("STORAGE_PUBLISH_GENERATION_CHANGED")
        pytest.fail(f"unexpected role after unsafe volume preflight: {role}")

    with pytest.raises(ValueError, match=f"^{reason}$"):
        run_stages(
            run, lambda *_args, **_kwargs: "1" * 64, **OPTIONS,
            load_host_docker_config=lambda: (
                b'{"collector":"pinned"}',
                {"schema": "storage-host-docker-observer-config-v1",
                 "helper_config": {"schema": "storage-host-docker-config-v2"},
                 "helper_config_sha256": "a" * 64},
            ),
            measure_host_docker=lambda **_scope: pytest.fail("unsafe volumes reached host scanner"),
        )
    assert calls == ["volume-preflight", "suspend"]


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


@pytest.mark.parametrize("return_code, stderr, expected_calls, succeeds", [
    (0, b"", 2, True),
    (2, b"STORAGE_HOST_SCAN_CHANGED\n", 2, False),
    (2, b"STORAGE_HOST_MOUNT_CHANGED\n", 1, False),
])
def test_host_measurement_retries_only_directory_scan_changes(
        monkeypatch, return_code, stderr, expected_calls, succeeds):
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        if expected_calls == 2 and len(calls) == 1:
            return cycle.subprocess.CompletedProcess(args, 2, b"", b"STORAGE_HOST_SCAN_CHANGED\n")
        return cycle.subprocess.CompletedProcess(args, return_code, b"{}" if succeeds else b"", stderr)

    monkeypatch.setattr(cycle.subprocess, "run", fake_run)
    options = dict(policy_sha256="1" * 64, collector_config_sha256="2" * 64,
                   image_digest=OPTIONS["image"], nonce="3" * 64)
    if succeeds:
        assert cycle._measure_host_docker(**options) == b"{}"
    else:
        with pytest.raises(ValueError, match=f"^{stderr.decode().strip()}$"):
            cycle._measure_host_docker(**options)
    assert len(calls) == expected_calls
    assert 0 < calls[0][1]["timeout"] <= 120
    if expected_calls == 2:
        assert calls[0][0] == calls[1][0]
        assert 0 < calls[1][1]["timeout"] <= calls[0][1]["timeout"]


@pytest.mark.parametrize(("retry_at", "budgets"), [(183, [119, 37]), (220, [119])])
def test_host_probe_attempts_share_the_monotonic_deadline(monkeypatch, retry_at, budgets):
    elapsed = iter((100, 101, retry_at))
    monkeypatch.setattr(cycle.time, "monotonic", lambda: next(elapsed))
    calls = []

    def fake_run(args, *, timeout, **_kwargs):
        calls.append(timeout)
        if len(calls) == 1:
            return cycle.subprocess.CompletedProcess(args, 2, b"", b"STORAGE_HOST_SCAN_CHANGED")
        raise cycle.subprocess.TimeoutExpired(args, timeout)

    monkeypatch.setattr(cycle.subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="^STORAGE_CYCLE_DOCKER_HOST_TIMEOUT$"):
        cycle._measure_host_docker(
            policy_sha256="1" * 64, collector_config_sha256="2" * 64,
            image_digest=OPTIONS["image"], nonce="3" * 64,
        )
    assert calls == budgets
