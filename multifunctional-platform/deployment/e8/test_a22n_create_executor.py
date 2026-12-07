"""Synthetic-only tests for the inert A22-N create executor boundary."""

from __future__ import annotations

import hashlib
import json
import multiprocessing
import os
import socket
import sys
import threading
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

import a22n_compose_fd_probe as compose_fd_probe
import a22n_create_executor as executor
from a22n_execution_gate import ExecutionGateError


SYNTHETIC_DAEMON_IDENTITY = {
    "boot_id": "00000000-0000-0000-0000-000000000113",
    "socket_device": 25, "socket_inode": 1214,
    "socket_peer_pid": 1, "socket_peer_uid": 0, "socket_peer_gid": 0,
    "daemon_id": "test",
}


def _write_marker(marker: Path, contents: bytes) -> None:
    marker.write_bytes(contents)
    if os.name == "posix":
        marker.chmod(0o600)


def _process_reserve_then_fake_runner(marker_path, auth_hash, start_event, result_queue):
    marker = Path(marker_path)
    executor.authorization.CONSUME_PRIVATE_DIRECTORY = marker.parent
    executor.authorization._mount_fields = lambda _uuid: (
        str(marker.parent),
        marker.stat().st_dev,
        marker.stat().st_dev,
    )
    start_event.wait(10)
    try:
        executor._reserve_intent(
            marker,
            auth_hash,
            "00000000-0000-0000-0000-000000000002",
        )
        result_queue.put("fake_runner_reached")
    except executor.CreateExecutionError as exc:
        result_queue.put(str(exc))


def _payload():
    receipt = b"independently-read-image-receipt"
    return {
        "target": {"project": "news-a22n", "volume_uuid": "00000000-0000-0000-0000-000000000002"},
        "allowlist": {"services": ["news-api", "news-worker"]},
        "bindings": {"image_receipts": {"news-api": hashlib.sha256(receipt).hexdigest()}},
        "create_command": {
            "argv": [
                "/usr/bin/docker",
                "compose",
                "--project-name",
                "news-a22n",
                "--file",
                "/srv/max-postiz-e1/a22n/news/compose.merged.yaml",
                "create",
                "--pull",
                "never",
                "--no-build",
                "news-api",
                "news-worker",
            ],
            "docker_cli_path": "/usr/bin/docker",
            "merged_compose_path": "/srv/max-postiz-e1/a22n/news/compose.merged.yaml",
            "cwd": "/srv/max-postiz-e1/a22n/news",
            "env": {"PATH": "/usr/bin:/bin"},
        },
    }, receipt


def test_current_empty_gate_rejects_before_any_effect(tmp_path):
    calls = []
    with pytest.raises(ExecutionGateError, match="A22N_CANDIDATE_PLAN_NOT_EXECUTABLE"):
        executor.execute_create_only(
            b"synthetic authorization",
            {},
            plan={"plan_status": "candidate_only"},
            effect_runner=lambda *a, **k: calls.append((a, k)),
        )
    assert calls == []
    assert not (tmp_path / "poison").exists()


def test_vm113_create_remains_subject_to_execution_gate():
    with pytest.raises(ExecutionGateError, match="A22N_CANDIDATE_PLAN_NOT_EXECUTABLE"):
        executor.execute_vm113_create_only(b"", b"", {}, plan={}, target_artifacts={})


def test_vm113_capacity_preflight_failure_stops_before_readback_consume_or_effect(monkeypatch):
    payload, _receipt = _payload()
    project = "a22n-vm113-news-audit"
    payload["target"]["project"] = project
    payload["create_command"]["argv"][2:4] = ["--project-name", project]
    payload["create_command"]["compose_plugin_path"] = "/test/compose"
    raw = json.dumps({"payload": payload}).encode()
    compose = json.dumps({
        "name": project,
        "services": {name: {"image": "sha256:" + "a" * 64, "pull_policy": "never"}
                     for name in payload["allowlist"]["services"]},
    }).encode()
    calls = []
    monkeypatch.setattr(executor, "require_news_russian_executable_plan", lambda _plan: None)
    monkeypatch.setattr(executor.sys, "platform", "linux")
    monkeypatch.setattr(executor.os, "memfd_create", lambda *_args: None, raising=False)
    monkeypatch.setattr(executor, "_sealed_compose_cli", lambda _binary: nullcontext(17))
    monkeypatch.setattr(executor, "sealed_compose_input", lambda _compose: nullcontext(18))
    monkeypatch.setattr(executor, "held_docker_socket", lambda _path: nullcontext((19, SYNTHETIC_DAEMON_IDENTITY)))
    monkeypatch.setattr(executor, "_read_docker_json", lambda *_args, **_kwargs: (
        {"DockerRootDir": "/srv/a22n/docker", "ID": "test"},
        {key: SYNTHETIC_DAEMON_IDENTITY[key] for key in ("socket_peer_pid", "socket_peer_uid", "socket_peer_gid")},
    ))
    monkeypatch.setattr(executor, "read_project_container_ids", lambda *_args: calls.append("read-project"))
    monkeypatch.setattr(Path, "read_bytes", lambda path: compose if path.name == "18" else b"cli")

    def reject_capacity(*_args, **_kwargs):
        calls.append("capacity-preflight")
        raise executor.authorization.CreateAuthorizationError("A22N_CAPACITY_BELOW_RESERVE")

    monkeypatch.setattr(executor.authorization, "verify_vm113_create_preflight", reject_capacity)
    monkeypatch.setattr(
        executor.authorization, "consume_vm113_authorization",
        lambda *_args, **_kwargs: calls.append("consume"),
    )
    monkeypatch.setattr(executor, "_reserve_intent", lambda *_args: calls.append("reserve"))
    monkeypatch.setattr(executor.subprocess, "run", lambda *_args, **_kwargs: calls.append("create"))

    with pytest.raises(executor.authorization.CreateAuthorizationError, match="A22N_CAPACITY_BELOW_RESERVE"):
        executor.execute_vm113_create_only(
            raw, b"binding", {"artifacts": {"merged_compose": compose}}, plan={}, target_artifacts={},
            raw_capacity_policy=b"policy", raw_capacity_first_observation=b"first",
            raw_capacity_second_observation=b"second",
        )
    assert calls == ["capacity-preflight"]


@pytest.mark.parametrize("durable", [True, False])
def test_vm113_create_handoff_uses_only_held_descriptors_after_consume(monkeypatch, durable):
    payload, _ = _payload()
    project = "a22n-vm113-news-audit"
    payload["target"]["project"] = project
    payload["create_command"]["argv"][3] = project
    payload["create_command"]["compose_plugin_path"] = "/test/compose"
    raw = json.dumps({"payload": payload}).encode()
    compose = json.dumps({
        "name": project,
        "services": {name: {"image": "sha256:" + "a" * 64, "pull_policy": "never"}
                     for name in payload["allowlist"]["services"]},
    }).encode()
    calls = []
    monkeypatch.setattr(executor, "require_news_russian_executable_plan", lambda _plan: None)
    monkeypatch.setattr(executor.sys, "platform", "linux")
    monkeypatch.setattr(executor.os, "memfd_create", lambda *_args: None, raising=False)
    monkeypatch.setattr(executor, "_sealed_compose_cli", lambda _binary: nullcontext(17))
    monkeypatch.setattr(executor, "sealed_compose_input", lambda _compose: nullcontext(18))
    monkeypatch.setattr(executor, "held_docker_socket", lambda _path: nullcontext((19, SYNTHETIC_DAEMON_IDENTITY)))
    monkeypatch.setattr(executor, "_read_docker_json", lambda *_args, **_kwargs: (
        {"DockerRootDir": "/srv/a22n/docker", "ID": "test"},
        {key: SYNTHETIC_DAEMON_IDENTITY[key] for key in ("socket_peer_pid", "socket_peer_uid", "socket_peer_gid")},
    ))
    monkeypatch.setattr(executor, "read_project_container_ids", lambda _fd, _project: [])
    monkeypatch.setattr(Path, "read_bytes", lambda path: compose if path.name == "18" else b"cli")
    def preflight(*_args, **_kwargs):
        calls.append("preflight")
        return {"authorization_id": "test"}

    def consume(*_args, **_kwargs):
        calls.append("consume")
        return {"authorization_id": "test", "status": "consumed_before_effect_no_executor" if durable else "other"}

    def effect(argv, **kwargs):
        calls.append("create")
        assert argv[0] == "/proc/self/fd/17"
        assert argv[argv.index("--file") + 1:] == [
            "/proc/self/fd/18", "create", "--pull", "never", "--no-build", "news-api", "news-worker",
        ]
        assert kwargs["env"]["DOCKER_HOST"] == "unix:///proc/self/fd/19"
        assert kwargs["pass_fds"] == (17, 18, 19)
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(executor.authorization, "verify_vm113_create_preflight", preflight)
    monkeypatch.setattr(executor.authorization, "consume_vm113_authorization", consume)
    monkeypatch.setattr(executor, "_reserve_intent", lambda *_args: calls.append("reserve"))
    monkeypatch.setattr(executor.subprocess, "run", effect)
    args = (raw, b"binding", {"artifacts": {"merged_compose": compose}})
    if durable:
        result = executor.execute_vm113_create_only(*args, plan={}, target_artifacts={})
        assert result["status"] == "unknown_read_only_reconciliation_required"
        assert calls == ["preflight", "reserve", "consume", "create"]
    else:
        with pytest.raises(executor.CreateExecutionError, match="A22N_EXECUTOR_INTENT_NOT_DURABLE"):
            executor.execute_vm113_create_only(*args, plan={}, target_artifacts={})
        assert calls == ["preflight", "reserve", "consume"]


@pytest.mark.skipif(
    sys.platform != "linux" or not hasattr(os, "memfd_create") or not hasattr(os, "O_PATH"),
    reason="Linux memfd, seals, O_PATH and Unix socket handoff required",
)
def test_vm113_create_uses_real_held_fds_and_synthetic_unix_compose_child(monkeypatch, tmp_path):
    import shutil
    import tempfile
    from pathlib import Path as RealPath

    project = "a22n-vm113-news-audit"
    compose = json.dumps({
        "name": project,
        "services": {
            "news-prepare": {
                "image": "sha256:" + "a" * 64,
                "pull_policy": "never",
            },
        },
    }, separators=(",", ":")).encode()
    daemon_id = "synthetic-held-fd-daemon"
    daemon_requests = []
    server_errors = []
    stopped = threading.Event()
    with tempfile.TemporaryDirectory(prefix="a22n-", dir="/tmp") as socket_directory:
        socket_path = RealPath(socket_directory) / "d.sock"
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(socket_path))
        listener.listen(8)
        listener.settimeout(0.1)

        def serve_synthetic_docker():
            while not stopped.is_set():
                try:
                    connection, _address = listener.accept()
                except socket.timeout:
                    continue
                except OSError:
                    return
                with connection:
                    try:
                        request = bytearray()
                        while b"\r\n\r\n" not in request:
                            chunk = connection.recv(4096)
                            if not chunk:
                                break
                            request.extend(chunk)
                        request_line = bytes(request).split(b"\r\n", 1)[0].decode("ascii")
                        method, endpoint, _version = request_line.split(" ", 2)
                        daemon_requests.append((method, endpoint))
                        if method == "GET" and endpoint == "/info":
                            body = json.dumps({"ID": daemon_id}).encode()
                            status = b"200 OK"
                        elif method == "GET" and endpoint.startswith("/containers/json?"):
                            body, status = b"[]", b"200 OK"
                        elif method == "GET" and endpoint == "/__a22n_fd_handoff":
                            body, status = b'{"synthetic":true}', b"200 OK"
                        else:
                            body, status = b'{"error":"read-only synthetic endpoint only"}', b"404 Not Found"
                        response = (
                            b"HTTP/1.1 " + status + b"\r\nContent-Type: application/json\r\n"
                            + b"Content-Length: " + str(len(body)).encode("ascii")
                            + b"\r\nConnection: close\r\n\r\n" + body
                        )
                        connection.sendall(response)
                    except Exception as exc:  # surfaced in the test thread after executor completion
                        server_errors.append(repr(exc))

        server_thread = threading.Thread(target=serve_synthetic_docker, daemon=True)
        server_thread.start()
        fake_cli_path = tmp_path / "synthetic-compose-child"
        expected_socket_stat = socket_path.stat()
        expected_compose_sha256 = hashlib.sha256(compose).hexdigest()
        child_source = f'''#!/usr/bin/env python3
import fcntl, hashlib, json, os, socket, stat, sys

args = sys.argv[1:]
config_path = args[args.index("--file") + 1]
assert config_path.startswith("/proc/self/fd/")
config_fd = int(config_path.rsplit("/", 1)[1])
cli_fd = int(sys.argv[0].rsplit("/", 1)[1])
docker_host = os.environ["DOCKER_HOST"]
assert docker_host.startswith("unix:///proc/self/fd/")
docker_path = docker_host[len("unix://"):]
docker_fd = int(docker_path.rsplit("/", 1)[1])
assert docker_host == "unix:///proc/self/fd/" + str(docker_fd)
assert set(os.environ) == {{"HOME", "PATH", "LC_ALL", "DOCKER_HOST"}}
expected_seals = (fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW |
                  fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL)
assert fcntl.fcntl(cli_fd, fcntl.F_GET_SEALS) & expected_seals == expected_seals
assert fcntl.fcntl(config_fd, fcntl.F_GET_SEALS) & expected_seals == expected_seals
assert hashlib.sha256(open(config_path, "rb").read()).hexdigest() == {expected_compose_sha256!r}
socket_stat = os.fstat(docker_fd)
assert stat.S_ISSOCK(socket_stat.st_mode)
assert (socket_stat.st_dev, socket_stat.st_ino) == ({expected_socket_stat.st_dev}, {expected_socket_stat.st_ino})
assert args[args.index("--env-file") + 1] == "/dev/null"
assert args[args.index("--project-name") + 1] == {project!r}
assert args[args.index("--project-directory") + 1] == {str(tmp_path)!r}
assert args[args.index("--file") + 2:] == ["create", "--pull", "never", "--no-build", "news-prepare"]
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
    connection.settimeout(5)
    connection.connect(docker_path)
    connection.sendall(b"GET /__a22n_fd_handoff HTTP/1.1\\r\\nHost: local\\r\\nConnection: close\\r\\n\\r\\n")
    response = connection.recv(4096)
    assert b"200 OK" in response and b'"synthetic":true' in response
sys.stdout.write("SYNTHETIC_HELD_FD_HANDOFF_OK")
sys.stdout.flush()
'''
        assert "/var/run/docker.sock" not in child_source
        fake_cli_path.write_text(child_source, encoding="utf-8", newline="\n")
        fake_cli_path.chmod(0o700)
        fake_cli = fake_cli_path.read_bytes()
        if shutil.which("python3", path="/usr/bin:/bin") is None:
            stopped.set()
            listener.close()
            server_thread.join(timeout=2)
            pytest.skip("synthetic Compose child requires python3 in sanitized PATH")
        monkeypatch.setattr(executor, "require_news_russian_executable_plan", lambda plan: plan == {
            "plan_status": "synthetic-held-fd-test-only",
        } or pytest.fail("unexpected plan passed to test gate"))
        original_path = RealPath

        def path_with_test_socket(value):
            if os.fspath(value) == "/var/run/docker.sock":
                return socket_path
            return original_path(value)

        monkeypatch.setattr(executor, "Path", path_with_test_socket)
        fake_cli_sha256 = hashlib.sha256(fake_cli).hexdigest()
        monkeypatch.setattr(compose_fd_probe, "COMPOSE_SHA256", fake_cli_sha256)
        reserve_calls = []
        monkeypatch.setattr(
            executor, "_reserve_intent",
            lambda *args: (reserve_calls.append(args), events.append("intent-marker")),
        )
        raw_authorization = json.dumps({
            "payload": {
                "authorization_id": "synthetic-authorization-no-signature",
                "target": {"project": project, "volume_uuid": "synthetic-volume"},
                "allowlist": {"services": ["news-prepare"]},
                "create_command": {
                    "argv": ["/usr/bin/docker", "compose", "--project-name", project,
                             "--file", str(tmp_path / "compose.merged.json"), "create", "--pull",
                             "never", "--no-build", "news-prepare"],
                    "docker_cli_path": "/usr/bin/docker",
                    "merged_compose_path": str(tmp_path / "compose.merged.json"),
                    "compose_plugin_path": str(fake_cli_path),
                    "compose_plugin_sha256": hashlib.sha256(fake_cli).hexdigest(),
                    "cwd": str(tmp_path),
                    "env": {"PATH": "/usr/bin:/bin"},
                },
            },
        }, separators=(",", ":")).encode()
        raw_binding = b"synthetic-unsigned-runtime-binding"
        target_artifacts = {"owner_compose": b"synthetic-owner-compose"}
        actual = {"artifacts": {"merged_compose": compose}}
        events = []
        verified_identity = []

        def verify_stub(raw, binding, evidence, *, runtime_identity, target_artifacts):
            assert raw == raw_authorization and binding == raw_binding
            assert evidence["artifacts"]["merged_compose"] == compose
            assert evidence["artifacts"]["compose_plugin"] == fake_cli
            assert runtime_identity["vmid"] == 113
            assert runtime_identity["daemon_id"] == daemon_id
            assert runtime_identity["socket_device"] == expected_socket_stat.st_dev
            assert runtime_identity["socket_inode"] == expected_socket_stat.st_ino
            assert target_artifacts == {"owner_compose": b"synthetic-owner-compose"}
            verified_identity.append(runtime_identity)
            events.append("preflight-signature-stub")
            return {"authorization_id": "synthetic-authorization-no-signature"}

        def consume_stub(raw, binding, evidence, *, observe_identity, target_artifacts):
            assert raw == raw_authorization and binding == raw_binding
            assert evidence["artifacts"]["merged_compose"] == compose
            assert target_artifacts == {"owner_compose": b"synthetic-owner-compose"}
            assert observe_identity() == verified_identity[0]
            events.append("consume-signature-stub")
            return {
                "authorization_id": "synthetic-authorization-no-signature",
                "status": "consumed_before_effect_no_executor",
            }

        monkeypatch.setattr(executor.authorization, "verify_vm113_create_preflight", verify_stub)
        monkeypatch.setattr(executor.authorization, "consume_vm113_authorization", consume_stub)
        try:
            result = executor.execute_vm113_create_only(
                raw_authorization, raw_binding, actual,
                plan={"plan_status": "synthetic-held-fd-test-only"},
                target_artifacts=target_artifacts,
            )
        finally:
            stopped.set()
            listener.close()
            server_thread.join(timeout=2)

    assert not server_thread.is_alive()
    assert server_errors == []
    assert result["status"] == "unknown_read_only_reconciliation_required"
    assert result["authorization_id"] == "synthetic-authorization-no-signature"
    assert result["returncode"] == 0
    assert result["stdout_sha256"] == hashlib.sha256(
        str(b"SYNTHETIC_HELD_FD_HANDOFF_OK").encode()
    ).hexdigest()
    assert events == ["preflight-signature-stub", "intent-marker", "consume-signature-stub"]
    assert len(reserve_calls) == 1
    assert all(method == "GET" for method, _endpoint in daemon_requests)
    assert all(
        endpoint == "/info" or endpoint.startswith("/containers/json?")
        or endpoint == "/__a22n_fd_handoff"
        for _method, endpoint in daemon_requests
    )
    assert any(endpoint == "/__a22n_fd_handoff" for _method, endpoint in daemon_requests)
    assert not any(endpoint.startswith("/containers/create") for _method, endpoint in daemon_requests)


def test_exact_command_binds_only_create_never_lifecycle_commands():
    payload, _ = _payload()
    argv, cwd, env = executor._exact_command(payload)
    assert argv == payload["create_command"]["argv"]
    assert cwd == payload["create_command"]["cwd"]
    assert env == payload["create_command"]["env"]
    payload["create_command"]["argv"][6] = "up"
    with pytest.raises(
        executor.CreateExecutionError, match="A22N_EXECUTOR_COMMAND_NOT_EXACT_CREATE"
    ):
        executor._exact_command(payload)


def _test_only_execute(monkeypatch, tmp_path, runner):
    marker = tmp_path / "poison"
    _write_marker(marker, b"\0")
    monkeypatch.setattr(executor, "POISON_PATH", marker)
    monkeypatch.setattr(executor.authorization, "CONSUME_PRIVATE_DIRECTORY", tmp_path)
    monkeypatch.setattr(
        executor.authorization,
        "_mount_fields",
        lambda _uuid: (str(tmp_path), marker.stat().st_dev, marker.stat().st_dev),
    )
    raw = b"synthetic authorized bytes"
    payload, _receipt = _payload()
    argv, cwd, env = executor._exact_command(payload)
    executor._reserve_intent(
        marker,
        hashlib.sha256(raw).hexdigest(),
        payload["target"]["volume_uuid"],
    )
    return executor._invoke_create_once(
        runner,
        argv,
        cwd=cwd,
        env=env,
        authorization_id="synthetic-only",
    )


def test_fake_create_called_once_and_every_result_requires_read_only_reconciliation(
    monkeypatch, tmp_path
):
    calls = []

    def fake_runner(argv, *, cwd, env, timeout):
        calls.append((argv, cwd, env, timeout))
        return SimpleNamespace(returncode=0, stdout="created", stderr="")

    result = _test_only_execute(monkeypatch, tmp_path, fake_runner)
    assert len(calls) == 1
    assert calls[0][0][6:10] == ["create", "--pull", "never", "--no-build"]
    assert calls[0][3] == executor.CREATE_TIMEOUT_SECONDS
    assert result["status"] == "unknown_read_only_reconciliation_required"
    assert result["create_calls"] == 1
    assert (tmp_path / "poison").read_bytes() == (
        b"\0intent:" + hashlib.sha256(b"synthetic authorized bytes").hexdigest().encode() + b"\n"
    )


def test_fake_partial_create_result_is_unknown_and_poisoned(monkeypatch, tmp_path):
    calls = []

    def fake_partial_runner(argv, *, cwd, env, timeout):
        calls.append(argv)
        return SimpleNamespace(
            returncode=1, stdout="news-api Created", stderr="later service failed"
        )

    result = _test_only_execute(monkeypatch, tmp_path, fake_partial_runner)
    assert len(calls) == 1
    assert result["status"] == "unknown_read_only_reconciliation_required"
    assert result["returncode"] == 1
    assert (tmp_path / "poison").read_bytes().startswith(b"\0intent:")


def test_fake_timeout_is_poisoned_and_never_retried(monkeypatch, tmp_path):
    calls = []

    def fake_timeout(*_args, **_kwargs):
        calls.append(1)
        raise TimeoutError("synthetic timeout")

    with pytest.raises(executor.CreateExecutionError, match="A22N_EXECUTOR_OUTCOME_UNKNOWN"):
        _test_only_execute(monkeypatch, tmp_path, fake_timeout)
    assert calls == [1]
    assert (tmp_path / "poison").read_bytes().startswith(b"\0intent:")


def test_actual_evidence_verification_failure_precedes_consume_or_effect(monkeypatch, tmp_path):
    marker = tmp_path / "poison"
    _write_marker(marker, b"\0")
    monkeypatch.setattr(executor, "POISON_PATH", marker)
    monkeypatch.setattr(executor.authorization, "CONSUME_PRIVATE_DIRECTORY", tmp_path)
    monkeypatch.setattr(
        executor.authorization,
        "_mount_fields",
        lambda _uuid: (str(tmp_path), marker.stat().st_dev, marker.stat().st_dev),
    )
    raw = b"synthetic authorization"
    payload, _receipt = _payload()
    monkeypatch.setattr(executor, "require_news_russian_executable_plan", lambda _plan: None)
    monkeypatch.setattr(
        executor.authorization,
        "verify_authorization",
        lambda _raw: {
            "status": "signed_payload_validated_not_artifact_verified",
            "payload": payload,
        },
    )

    def reject_actual_evidence(_raw, _actual):
        raise executor.authorization.CreateAuthorizationError(
            "A22N_AUTH_ACTUAL_ARTIFACT_HASH_MISMATCH",
        )

    monkeypatch.setattr(executor.authorization, "verify_actual_evidence", reject_actual_evidence)
    consumed = []
    monkeypatch.setattr(
        executor.authorization, "consume_authorization", lambda *_args: consumed.append(True)
    )
    with pytest.raises(
        executor.authorization.CreateAuthorizationError,
        match="A22N_AUTH_ACTUAL_ARTIFACT_HASH_MISMATCH",
    ):
        executor.execute_create_only(
            raw,
            {},
            plan={"plan_status": "test-only"},
            effect_runner=lambda *_a, **_k: pytest.fail("must not run"),
        )
    assert consumed == []
    assert marker.read_bytes() == b"\0"


def test_prior_intent_blocks_a_different_retry_before_consume_or_effect(monkeypatch, tmp_path):
    marker = tmp_path / "poison"
    _write_marker(marker, b"\0intent:previous-authorization\n")
    monkeypatch.setattr(executor, "POISON_PATH", marker)
    monkeypatch.setattr(executor.authorization, "CONSUME_PRIVATE_DIRECTORY", tmp_path)
    monkeypatch.setattr(
        executor.authorization,
        "_mount_fields",
        lambda _uuid: (str(tmp_path), marker.stat().st_dev, marker.stat().st_dev),
    )
    raw = b"different authorization"
    payload, _receipt = _payload()
    with pytest.raises(executor.CreateExecutionError, match="A22N_EXECUTOR_PRIOR_OUTCOME_UNKNOWN"):
        executor._reserve_intent(
            marker,
            hashlib.sha256(raw).hexdigest(),
            payload["target"]["volume_uuid"],
        )


@pytest.mark.parametrize("runtime_object", ["compose", "docker-socket"])
def test_compose_or_socket_replacement_after_verification_never_reaches_effect(
    monkeypatch,
    tmp_path,
    runtime_object,
):
    marker = tmp_path / "poison"
    _write_marker(marker, b"\0")
    compose_path = tmp_path / "compose.merged.yaml"
    compose_path.write_bytes(b"verified compose bytes")
    socket_path = tmp_path / "docker.sock.identity-fixture"
    socket_path.write_bytes(b"verified socket inode fixture")
    original_socket_inode = socket_path.stat().st_ino
    monkeypatch.setattr(executor, "POISON_PATH", marker)
    monkeypatch.setattr(executor, "require_news_russian_executable_plan", lambda _plan: None)
    payload, _receipt = _payload()
    raw = b"synthetic authorized bytes"
    actual = {
        "compose_files": {str(compose_path): b"verified compose bytes"},
        "daemon_id": "synthetic-runtime-daemon",
    }

    def verify_then_replace(_raw, _actual):
        if runtime_object == "compose":
            compose_path.write_bytes(b"replaced compose bytes")
        else:
            replacement = tmp_path / "replacement.sock"
            replacement.write_bytes(b"replacement socket inode fixture")
            os.replace(replacement, socket_path)
            assert socket_path.stat().st_ino != original_socket_inode
        return {
            "status": "actual_evidence_matched_not_consumed",
            "authorization_id": "synthetic-only",
        }

    monkeypatch.setattr(
        executor.authorization,
        "verify_authorization",
        lambda _raw: {
            "status": "signed_payload_validated_not_artifact_verified",
            "payload": {**payload, "authorization_id": "synthetic-only"},
        },
    )
    monkeypatch.setattr(executor.authorization, "verify_actual_evidence", verify_then_replace)
    consumed = []
    calls = []
    monkeypatch.setattr(
        executor.authorization, "consume_authorization", lambda *_args: consumed.append(True)
    )
    with pytest.raises(
        executor.CreateExecutionError,
        match="A22N_EXECUTOR_COMPOSE_AND_DOCKER_SOCKET_BINDING_UNPROVEN",
    ):
        executor.execute_create_only(
            raw,
            actual,
            plan={"plan_status": "synthetic"},
            effect_runner=lambda *args, **kwargs: calls.append((args, kwargs)),
        )
    assert calls == []
    assert consumed == []
    assert marker.read_bytes() == b"\0"
    if runtime_object == "compose":
        assert compose_path.read_bytes() == b"replaced compose bytes"
    else:
        assert socket_path.stat().st_ino != original_socket_inode


def test_two_processes_with_different_authorizations_reserve_once(tmp_path):
    marker = tmp_path / "poison"
    _write_marker(marker, b"\0")
    context = multiprocessing.get_context("spawn")
    start_event = context.Event()
    results = context.Queue()
    hashes = [
        hashlib.sha256(b"authorization-A").hexdigest(),
        hashlib.sha256(b"authorization-B").hexdigest(),
    ]
    processes = [
        context.Process(
            target=_process_reserve_then_fake_runner,
            args=(str(marker), value, start_event, results),
        )
        for value in hashes
    ]
    for process in processes:
        process.start()
    start_event.set()
    observed = [results.get(timeout=15) for _ in processes]
    for process in processes:
        process.join(timeout=15)
        assert process.exitcode == 0
    assert observed.count("fake_runner_reached") == 1
    assert observed.count("A22N_EXECUTOR_PRIOR_OUTCOME_UNKNOWN") == 1
    reservation = marker.read_bytes()
    assert reservation[:1] == b"\0"
    assert any(value.encode("ascii") in reservation for value in hashes)


def test_marker_path_replacement_during_reservation_is_detected_and_poisoned(monkeypatch, tmp_path):
    marker = tmp_path / "poison"
    _write_marker(marker, b"\0")
    monkeypatch.setattr(executor.authorization, "CONSUME_PRIVATE_DIRECTORY", tmp_path)
    monkeypatch.setattr(
        executor.authorization,
        "_mount_fields",
        lambda _uuid: (str(tmp_path), marker.stat().st_dev, marker.stat().st_dev),
    )
    original_stat = executor._named_marker_stat
    checks = 0

    def replace_named_identity(path, parent_fd):
        nonlocal checks
        checks += 1
        info = original_stat(path, parent_fd)
        if checks == 2:
            return SimpleNamespace(
                st_dev=info.st_dev,
                st_ino=info.st_ino + 1,
                st_mode=info.st_mode,
            )
        return info

    monkeypatch.setattr(executor, "_named_marker_stat", replace_named_identity)
    with pytest.raises(executor.CreateExecutionError, match="A22N_EXECUTOR_MARKER_PATH_CHANGED"):
        executor._reserve_intent(
            marker,
            hashlib.sha256(b"synthetic race auth").hexdigest(),
            "00000000-0000-0000-0000-000000000002",
        )
    monkeypatch.setattr(executor, "_named_marker_stat", original_stat)
    assert b"unknown-path-replacement\n" in marker.read_bytes()
    with pytest.raises(executor.CreateExecutionError, match="A22N_EXECUTOR_PRIOR_OUTCOME_UNKNOWN"):
        executor._reserve_intent(
            marker,
            hashlib.sha256(b"different retry").hexdigest(),
            "00000000-0000-0000-0000-000000000002",
        )
