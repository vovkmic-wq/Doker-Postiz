import json
import hashlib
import os
from pathlib import Path
from contextlib import nullcontext
from subprocess import CompletedProcess
import sys
import threading

import pytest

import a22n_external_observer as observer
import a22n_vm113_forced_probe as forced_probe


@pytest.fixture(autouse=True)
def mock_pve_tcp(monkeypatch):
    monkeypatch.setattr(observer.socket, "create_connection", lambda *_args, **_kwargs: nullcontext())


@pytest.mark.parametrize("command", [
    "", "qm status 113", "a22n-vm113-capacity 0", "a22n-vm113-capacity 91",
    "a22n-vm113-capacity 10; id", "a22n-vm113-capacity 10\n",
])
def test_vm113_forced_probe_rejects_noncanonical_commands(monkeypatch, command):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", command)
    monkeypatch.setattr(forced_probe.subprocess, "run", lambda *_a, **_k: pytest.fail("unexpected process"))
    assert forced_probe.main() == 2


def test_vm113_forced_probe_dispatches_only_generated_wrapper(monkeypatch):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "a22n-vm113-capacity 10")
    expected = observer._remote_wrapper(10, target_vm113=True)

    def run(argv, **kwargs):
        assert argv[1:] == ["-B", "-c", expected]
        assert kwargs["stdin"] == forced_probe.subprocess.DEVNULL
        assert '"exec", "113"' in expected and '"exec", "102"' not in expected
        return CompletedProcess(argv, 0)

    monkeypatch.setattr(forced_probe.subprocess, "run", run)
    assert forced_probe.main() == 0


def sample():
    return {
        "schema": "linux-capacity-v1",
        "boot_id": "00000000-0000-0000-0000-000000000001",
        "device": "8:16",
        "uptime_seconds": 300.0,
        "oom_kills": 0,
        "volume_read_bytes": 100,
        "volume_written_bytes": 200,
        "memory_available_bytes": 4096,
        "memory_total_bytes": 8192,
        "volume_available_bytes": 10_000,
        "volume_available_inodes": 1000,
        "docker_storage": {
            "data_root": "/var/lib/docker", "mountpoint": "/", "device": "8:1",
            "available_bytes": 50_000, "available_inodes": 5000,
            "containerd": {"data_root": "/var/lib/containerd", "mountpoint": "/", "device": "8:1"},
        },
    }


def setup_inputs(tmp_path):
    identity = tmp_path / "identity"
    known_hosts = tmp_path / "known_hosts"
    identity.write_text("key stays local", encoding="utf-8")
    known_hosts.write_text("10.20.30.69 ssh-ed25519 AAAA", encoding="utf-8")
    if hasattr(__import__("os"), "chmod"):
        identity.chmod(0o600)
        known_hosts.chmod(0o600)
    return identity, known_hosts


def test_target_is_strictly_allowlisted_before_any_process(tmp_path, monkeypatch):
    identity, known_hosts = setup_inputs(tmp_path)
    monkeypatch.setattr(observer.subprocess, "run", lambda *a, **k: pytest.fail("must not execute"))
    row = observer.probe_once(identity, known_hosts, vmid="113")
    assert row["probe_failure_code"] == "target_not_allowlisted"


def test_observer_target_is_inspur_and_host_key_pin_matches_verified_ed25519():
    assert observer.PVE_HOST == "10.20.30.69"
    assert observer.PINNED_PVE_HOSTKEY_SHA256 == (
        "SHA256:tXtSfkZpliFdKKHbV7hE4Yc5X7jAoIQXNq84kuZx9Ac"
    )


def test_missing_identity_pin_fails_closed(tmp_path, monkeypatch):
    identity, known_hosts = setup_inputs(tmp_path)
    monkeypatch.setattr(observer, "PINNED_IDENTITY_FILE_SHA256", "")
    assert observer._trust_inputs(identity, known_hosts) is False


def test_vm113_requires_its_own_pins_and_refuses_other_guests(tmp_path, monkeypatch):
    identity, known_hosts = setup_inputs(tmp_path)
    monkeypatch.setattr(observer, "PINNED_IDENTITY_FILE_SHA256", hashlib.sha256(identity.read_bytes()).hexdigest())
    monkeypatch.setattr(observer, "VM113_IDENTITY_FILE_SHA256", "")
    monkeypatch.setattr(observer.subprocess, "run", lambda *a, **k: pytest.fail("must not execute"))
    assert observer.probe_once(
        identity, known_hosts, host=observer.VM113_PVE_HOST, vmid="112", target_vm113=True,
    )["probe_failure_code"] == "target_not_allowlisted"
    assert observer.probe_once(
        identity, known_hosts, host=observer.VM113_PVE_HOST, vmid="113", target_vm113=True,
    )["probe_failure_code"] == "ssh_trust_unpinned_or_invalid"


def test_vm113_probe_reads_only_its_fixed_host_and_guest(tmp_path, monkeypatch):
    identity, known_hosts = setup_inputs(tmp_path)
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        if argv[0] == "ip":
            return CompletedProcess(argv, 0, b"10.20.30.142 dev eth0 src 10.20.30.143", b"")
        packet = json.dumps({
            "status": "returned", "returncode": 0, "stdout": "{}",
            "stderr_nonempty": False,
        }).encode()
        return CompletedProcess(argv, 0, packet, b"")

    monkeypatch.setattr(observer, "_trust_inputs", lambda *args: args[-1] is True)
    monkeypatch.setattr(observer.subprocess, "run", run)
    row = observer.probe_once(
        identity, known_hosts, host=observer.VM113_PVE_HOST, vmid="113", target_vm113=True,
    )
    assert row["probe_failure_code"] == "guest_output_invalid"
    assert calls[0] == ["ip", "route", "get", "10.20.30.142"]
    assert calls[1][-2] == "root@10.20.30.142"
    assert calls[1][-1] == "a22n-vm113-capacity 60"


@pytest.mark.parametrize(
    ("pin", "trusts_files", "error_code"),
    [
        ("", True, "A22N_IDENTITY_PIN_INVALID"),
        ("not-a-sha256", True, "A22N_IDENTITY_PIN_INVALID"),
        ("a" * 64, False, "A22N_OBSERVER_TRUST_PREFLIGHT_FAILED"),
    ],
)
def test_read_only_trust_preflight_rejects_invalid_or_mismatched_pins(
    tmp_path, monkeypatch, pin, trusts_files, error_code
):
    identity, known_hosts = setup_inputs(tmp_path)
    monkeypatch.setattr(observer, "PINNED_IDENTITY_FILE_SHA256", pin)
    monkeypatch.setattr(observer, "_trust_inputs", lambda *_: trusts_files)
    with pytest.raises(ValueError, match=error_code):
        observer.require_trust_preflight(identity, known_hosts)


@pytest.mark.parametrize("plan_status", [None, "candidate_only", "unknown", "accepted"])
def test_observer_cli_execution_gate_precedes_lock_journal_and_probe(
    tmp_path, monkeypatch, capsys, plan_status
):
    identity, known_hosts = setup_inputs(tmp_path)
    output = tmp_path / "observations.jsonl"
    monkeypatch.setattr(observer, "PINNED_IDENTITY_FILE_SHA256", "a" * 64)
    monkeypatch.setattr(
        observer, "require_trust_preflight", lambda *_: pytest.fail("trust check passed gate")
    )
    monkeypatch.setattr(observer, "_exclusive_lock", lambda *_a, **_k: pytest.fail("lock opened"))
    monkeypatch.setattr(
        observer, "append_observation", lambda *_a, **_k: pytest.fail("journal written")
    )
    monkeypatch.setattr(
        observer, "probe_with_retry", lambda *_a, **_k: pytest.fail("probe started")
    )
    args = [
        "--identity",
        str(identity),
        "--known-hosts",
        str(known_hosts),
        "--output",
        str(output),
        "--count",
        "1",
    ]
    if plan_status is not None:
        args.extend(["--plan-status", plan_status])

    with pytest.raises(SystemExit) as exc:
        observer.main(args)
    assert exc.value.code == 2
    assert "A22N_CANDIDATE_PLAN_NOT_EXECUTABLE" in capsys.readouterr().err
    assert not output.exists()
    assert not output.with_suffix(".jsonl.lock").exists()


def test_retry_is_limited_to_one_and_retains_first_reason(monkeypatch, tmp_path):
    identity, known_hosts = setup_inputs(tmp_path)
    failures = iter(
        [
            {"state": "probe_unavailable", "probe_failure_code": "pve_tcp_unavailable"},
            {"state": "probe_unavailable", "probe_failure_code": "pve_tcp_unavailable"},
            {"state": "probe_unavailable", "probe_failure_code": "pve_tcp_unavailable"},
        ]
    )
    calls = []

    def fake(*_args, **_kwargs):
        calls.append(1)
        return next(failures)

    monkeypatch.setattr(observer, "probe_once", fake)
    row = observer.probe_with_retry(
        identity, known_hosts, slot_deadline=observer.time.monotonic() + 100
    )
    assert len(calls) == 2
    assert row["probe_attempts"] == 2
    assert row["retry_failure_code"] == "pve_tcp_unavailable"


def test_retry_is_skipped_when_first_attempt_consumes_slot(monkeypatch, tmp_path):
    identity, known_hosts = setup_inputs(tmp_path)
    now = [10.0]
    calls = []

    def fake(*_args, **_kwargs):
        calls.append(1)
        now[0] = 19.0
        return {"state": "probe_unavailable", "probe_failure_code": "pve_tcp_unavailable"}

    monkeypatch.setattr(observer.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(observer, "probe_once", fake)
    row = observer.probe_with_retry(identity, known_hosts, slot_deadline=20.0)
    assert len(calls) == 1
    assert row["probe_attempts"] == 1
    assert row["retry_skipped_code"] == "slot_budget_exhausted"


def test_retry_passes_same_deadline_and_completes_inside_slot(monkeypatch, tmp_path):
    identity, known_hosts = setup_inputs(tmp_path)
    now = [10.0]
    deadlines = []

    def fake(*_args, slot_deadline=None, **_kwargs):
        deadlines.append(slot_deadline)
        now[0] += 1
        if len(deadlines) == 1:
            return {"state": "probe_unavailable", "probe_failure_code": "pve_tcp_unavailable"}
        return {"state": "observed", "sample": sample(), "probe_failure_code": None}

    monkeypatch.setattr(observer.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(observer, "probe_once", fake)
    row = observer.probe_with_retry(identity, known_hosts, slot_deadline=20.0)
    assert deadlines == [20.0, 20.0]
    assert row["state"] == "observed"
    assert row["probe_attempts"] == 2


@pytest.mark.skipif(os.name == "nt", reason="POSIX flock behavior is not available on Windows")
def test_observer_lock_wait_is_bounded(tmp_path):
    import fcntl

    path = tmp_path / "observer.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    elapsed = []

    def contend():
        started = observer.time.monotonic()
        with pytest.raises(ValueError, match="A22N_LOCK_TIMEOUT"):
            with observer._exclusive_lock(path, timeout=0.1):
                pass
        elapsed.append(observer.time.monotonic() - started)

    thread = threading.Thread(target=contend)
    thread.start()
    thread.join(timeout=2)
    try:
        assert not thread.is_alive()
        assert elapsed and 0.1 <= elapsed[0] < 1
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def test_qga_wrapper_is_fixed_to_vm102_and_mount_uuid():
    source = observer._remote_wrapper(40)
    compile(source, "a22n-qga-wrapper", "exec")
    guest_code = observer._guest_loader_code()
    compile(guest_code, "a22n-guest-loader", "exec")
    assert '"102"' in source
    assert observer.MOUNT_UUID in source
    assert observer.GUEST_SCRIPT in source
    assert '"guest", "exec"' in source
    assert guest_code.index("findmnt") < guest_code.index("os.open")
    assert "os.O_NOFOLLOW" in guest_code
    assert "exec(compile(bytes(data)" in guest_code
    assert "open(helper).read" not in guest_code
    assert "stderr=subprocess.DEVNULL" in guest_code


def test_guest_capacity_helper_hash_pin_matches_checked_in_bytes():
    helper = Path(__file__).with_name("guest_capacity.py")
    digest = hashlib.sha256(helper.read_bytes()).hexdigest()
    assert digest == observer.PINNED_GUEST_CAPACITY_SHA256


def test_vm113_guest_bundle_accepts_the_pinned_capacity_helper():
    from omv_vm113_capacity_probe import _guest_argv

    argv = _guest_argv()
    assert argv[:2] == ["python3", "-B"]
    assert argv[2] == "-c"
    assert "guest_capacity" in argv[3]


def test_guest_capacity_stable_error_codes_are_all_observer_allowlisted():
    from guest_capacity import STABLE_GUEST_ERROR_CODES

    assert STABLE_GUEST_ERROR_CODES <= observer.GUEST_HELPER_FAILURE_CODES
    assert observer._guest_helper_error(json.dumps({
        "error_code": "CAPACITY_DATA_VOLUME_NOT_MOUNTED",
    })) == "CAPACITY_DATA_VOLUME_NOT_MOUNTED"
    assert observer._guest_helper_error(json.dumps({
        "error_code": "CAPACITY_DOCKER_ROOT_UNAVAILABLE",
    })) == "CAPACITY_DOCKER_ROOT_UNAVAILABLE"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('{"error_code":"guest_helper_hash_mismatch"}', "guest_helper_hash_mismatch"),
        ('{"error_code":"secret-value"}', None),
        ('{"error_code":["guest_helper_failed"]}', None),
        ('{"error_code":"guest_helper_failed","extra":"ignored"}', None),
    ],
)
def test_guest_helper_error_parser_only_returns_allowlisted_codes(raw, expected):
    assert observer._guest_helper_error(raw) == expected


@pytest.mark.skipif(os.name != "posix", reason="guest loader fd walk requires POSIX openat")
@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() != 0,
                    reason="synthetic protected guest tree requires root ownership")
def test_guest_loader_runs_only_hash_pinned_bytes_and_detects_path_swap(tmp_path):
    root = tmp_path / "guest-root"
    parent = root / "srv" / "max-postiz-e1" / "a22n"
    parent.mkdir(parents=True)
    helper_path = parent / "guest_capacity.py"
    helper_script = "import json\nprint(json.dumps({'synthetic': True}))\n"
    helper_path.write_text(helper_script, encoding="utf-8")
    helper_path.chmod(0o644)
    for path in (root / "srv", root / "srv" / "max-postiz-e1", parent):
        path.chmod(0o755)
    findmnt_dir = tmp_path / "bin"
    findmnt_dir.mkdir()
    findmnt = findmnt_dir / "findmnt"
    findmnt.write_text("#!/bin/sh\nprintf fixture-uuid\n", encoding="utf-8")
    findmnt.chmod(0o755)
    environment = os.environ.copy()
    environment["PATH"] = str(findmnt_dir) + os.pathsep + environment.get("PATH", "")

    def run_loader(helper_bytes, expected=None):
        helper_path.write_bytes(helper_bytes)
        helper_path.chmod(0o644)
        expected_hash = expected or hashlib.sha256(helper_bytes).hexdigest()
        helper_relative = "srv/max-postiz-e1/a22n/guest_capacity.py"
        code = observer._guest_loader_code(
            guest_script=helper_relative,
            mount="/fixture-mount",
            mount_uuid="fixture-uuid",
            helper_sha256=expected_hash,
            root=str(root),
        )
        completed = __import__("subprocess").run(
            [sys.executable, "-c", code], capture_output=True, timeout=10,
            check=False, cwd=root, env=environment,
        )
        assert completed.returncode == 0
        assert completed.stderr == b""
        return json.loads(completed.stdout)

    assert run_loader(helper_script.encode()) == {"synthetic": True}
    assert run_loader(helper_script.encode(), expected="0" * 64) == {
        "error_code": "guest_helper_hash_mismatch"
    }
    parent.chmod(0o777)
    assert run_loader(helper_script.encode()) == {"error_code": "guest_helper_path_untrusted"}
    parent.chmod(0o755)

    replace_script = (
        "import json, os\n"
        "os.replace(__file__, __file__ + '.old')\n"
        "with open(__file__, 'w', encoding='utf-8') as f: f.write('tampered')\n"
        "print(json.dumps({'synthetic': True}))\n"
    ).encode()
    result = run_loader(replace_script)
    assert result == {"error_code": "guest_helper_changed"}


@pytest.mark.skipif(os.name != "posix", reason="guest loader command harness requires POSIX executable")
def test_guest_loader_checks_mount_uuid_before_opening_helper(tmp_path):
    findmnt_dir = tmp_path / "bin"
    findmnt_dir.mkdir()
    findmnt = findmnt_dir / "findmnt"
    findmnt.write_text("#!/bin/sh\nprintf wrong-uuid\n", encoding="utf-8")
    findmnt.chmod(0o755)
    environment = os.environ.copy()
    environment["PATH"] = str(findmnt_dir) + os.pathsep + environment.get("PATH", "")
    code = observer._guest_loader_code(
        mount="/fixture-mount",
        mount_uuid="expected-uuid",
        root=str(tmp_path / "nonexistent-root"),
    )
    completed = __import__("subprocess").run(
        [sys.executable, "-c", code], capture_output=True, timeout=10,
        check=False, env=environment,
    )
    assert completed.returncode == 0
    assert completed.stderr == b""
    assert json.loads(completed.stdout) == {"error_code": "guest_mount_uuid_mismatch"}


def test_ssh_arguments_pin_identity_and_host_key(tmp_path):
    identity, known_hosts = setup_inputs(tmp_path)
    command = observer._ssh_command(identity, known_hosts, "remote")
    assert "IdentitiesOnly=yes" in command
    assert "StrictHostKeyChecking=yes" in command
    assert "PasswordAuthentication=no" in command
    assert "UserKnownHostsFile=" + str(known_hosts) in command


def test_happy_path_is_sanitized_and_compatible(monkeypatch, tmp_path):
    identity, known_hosts = setup_inputs(tmp_path)
    monkeypatch.setattr(observer, "_trust_inputs", lambda *_: True)
    sequence = [
        CompletedProcess([], 0, b"10.20.30.1 dev eth0 src 10.20.30.2\n", b""),
        CompletedProcess(
            [],
            0,
            json.dumps(
                {
                    "status": "returned",
                    "returncode": 0,
                    "stdout": json.dumps({**sample(), "pressure": {
                        "schema": "linux-psi-v1", "cpu": {"some": {"avg10": 1, "avg60": 1, "avg300": 1, "total_us": 10}},
                        "memory": {"some": {"avg10": 2, "avg60": 2, "avg300": 2, "total_us": 20}, "full": {"avg10": 3, "avg60": 3, "avg300": 3, "total_us": 30}},
                        "io": {"some": {"avg10": 4, "avg60": 4, "avg300": 4, "total_us": 40}, "full": {"avg10": 5, "avg60": 5, "avg300": 5, "total_us": 50}},
                    }}),
                    "stderr_nonempty": False,
                    "qga_elapsed_ms": 4,
                }
            ).encode(),
            b"",
        ),
    ]
    monkeypatch.setattr(observer.subprocess, "run", lambda *a, **k: sequence.pop(0))
    row = observer.probe_once(identity, known_hosts)
    assert row["state"] == "observed"
    assert row["sample"]["device"] == "8:16"
    assert row["probe_failure_code"] is None
    assert row["probe_stage_durations_ms"]["qga_exec"] == 4
    assert row["sample"]["pressure"]["io"]["full"]["total_us"] == 50
    assert row["sample"]["docker_storage"]["device"] == "8:1"


def test_invalid_psi_is_not_transferred_to_a22_journal(monkeypatch, tmp_path):
    identity, known_hosts = setup_inputs(tmp_path)
    monkeypatch.setattr(observer, "_trust_inputs", lambda *_: True)
    payload = {**sample(), "pressure": {"schema": "linux-psi-v1", "cpu": {"some": {"avg10": float("nan")}}}}
    sequence = [
        CompletedProcess([], 0, b"10.20.30.1 dev eth0 src 10.20.30.2\n", b""),
        CompletedProcess([], 0, json.dumps({"status": "returned", "returncode": 0,
            "stdout": json.dumps(payload), "stderr_nonempty": False}).encode(), b""),
    ]
    monkeypatch.setattr(observer.subprocess, "run", lambda *a, **k: sequence.pop(0))
    row = observer.probe_once(identity, known_hosts)
    assert row["state"] == "probe_unavailable"
    assert row["probe_failure_code"] == "guest_pressure_invalid"
    assert "sample" not in row


def test_invalid_docker_storage_is_not_transferred_to_a22_journal(monkeypatch, tmp_path):
    identity, known_hosts = setup_inputs(tmp_path)
    monkeypatch.setattr(observer, "_trust_inputs", lambda *_: True)
    payload = {**sample(), "docker_storage": {"data_root": "/var/lib/docker"},
               "pressure": {"schema": "linux-psi-v1", "cpu": {"some": {
                   "avg10": 1, "avg60": 1, "avg300": 1, "total_us": 10}},
                   "memory": {"some": {"avg10": 1, "avg60": 1, "avg300": 1, "total_us": 10},
                              "full": {"avg10": 1, "avg60": 1, "avg300": 1, "total_us": 10}},
                   "io": {"some": {"avg10": 1, "avg60": 1, "avg300": 1, "total_us": 10},
                          "full": {"avg10": 1, "avg60": 1, "avg300": 1, "total_us": 10}}}}
    sequence = [
        CompletedProcess([], 0, b"10.20.30.1 dev eth0 src 10.20.30.2\n", b""),
        CompletedProcess([], 0, json.dumps({"status": "returned", "returncode": 0,
            "stdout": json.dumps(payload), "stderr_nonempty": False}).encode(), b""),
    ]
    monkeypatch.setattr(observer.subprocess, "run", lambda *a, **k: sequence.pop(0))
    row = observer.probe_once(identity, known_hosts)
    assert row["state"] == "probe_unavailable"
    assert row["probe_failure_code"] == "guest_docker_storage_invalid"
    assert "sample" not in row


def test_guest_duplicate_pressure_key_is_rejected(monkeypatch, tmp_path):
    identity, known_hosts = setup_inputs(tmp_path)
    monkeypatch.setattr(observer, "_trust_inputs", lambda *_: True)
    raw = json.dumps(sample())[:-1] + ',"pressure":{"schema":"linux-psi-v1","schema":"linux-psi-v1"}}'
    sequence = [
        CompletedProcess([], 0, b"10.20.30.1 dev eth0 src 10.20.30.2\n", b""),
        CompletedProcess([], 0, json.dumps({"status": "returned", "returncode": 0,
            "stdout": raw, "stderr_nonempty": False}).encode(), b""),
    ]
    monkeypatch.setattr(observer.subprocess, "run", lambda *a, **k: sequence.pop(0))
    row = observer.probe_once(identity, known_hosts)
    assert row["probe_failure_code"] == "guest_duplicate_json_key"


@pytest.mark.parametrize(
    "stderr,code",
    [
        (b"Permission denied private-key-material", "ssh_auth_denied"),
        (b"Host key verification failed", "ssh_host_key_mismatch"),
        (b"Connection timed out", "ssh_timeout"),
        (b"private value", "ssh_command_failed"),
    ],
)
def test_ssh_error_codes_never_return_stderr(monkeypatch, tmp_path, stderr, code):
    identity, known_hosts = setup_inputs(tmp_path)
    monkeypatch.setattr(observer, "_trust_inputs", lambda *_: True)
    sequence = [
        CompletedProcess([], 0, b"dev eth0", b""),
        CompletedProcess([], 255, b"", stderr),
    ]
    monkeypatch.setattr(observer.subprocess, "run", lambda *a, **k: sequence.pop(0))
    row = observer.probe_once(identity, known_hosts)
    assert row["probe_failure_code"] == code
    assert stderr.decode() not in json.dumps(row)
    assert all(v is None or type(v) is int for v in row["probe_stage_durations_ms"].values())


@pytest.mark.parametrize(
    "bridge,code",
    [
        (b"not json", "qga_invalid_json"),
        (b'{"status":"returned","status":"timeout"}', "qga_duplicate_json_key"),
        (json.dumps({"status": "timeout"}).encode(), "qga_timeout"),
        (
            json.dumps({"status": "returned", "returncode": 9, "stderr_nonempty": True}).encode(),
            "qga_command_failed",
        ),
        (
            json.dumps({"status": "returned", "returncode": 0, "stdout": "bad"}).encode(),
            "guest_output_invalid",
        ),
        (
            json.dumps({"status": "returned", "returncode": 0,
                        "stdout": json.dumps(sample()), "stderr_nonempty": False}).encode(),
            "guest_pressure_missing",
        ),
    ],
)
def test_qga_failures_are_classified(monkeypatch, tmp_path, bridge, code):
    identity, known_hosts = setup_inputs(tmp_path)
    monkeypatch.setattr(observer, "_trust_inputs", lambda *_: True)
    sequence = [
        CompletedProcess([], 0, b"dev eth0", b""),
        CompletedProcess([], 0, bridge, b""),
    ]
    monkeypatch.setattr(observer.subprocess, "run", lambda *a, **k: sequence.pop(0))
    assert observer.probe_once(identity, known_hosts)["probe_failure_code"] == code


def test_append_is_fsynced_jsonl_and_rejects_repeated_sequence(tmp_path, monkeypatch):
    path = tmp_path / "observations.jsonl"
    calls = []
    monkeypatch.setattr(observer.os, "fsync", lambda fd: calls.append(fd))
    row = {
        "state": "observed",
        "sample": sample(),
        "probe_failure_code": None,
        "probe_stage_durations_ms": {"route": 1},
    }
    first = observer.append_observation(path, row, 0)
    assert first["observed_at"]
    assert json.loads(path.read_text(encoding="utf-8"))["sequence"] == 0
    assert calls
    with pytest.raises(ValueError, match="A22N_JOURNAL_ALREADY_EXISTS"):
        observer.append_observation(path, row, 0)
    assert len(path.read_text(encoding="utf-8").splitlines()) == 1
