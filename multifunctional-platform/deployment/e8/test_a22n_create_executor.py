"""Synthetic-only tests for the inert A22-N create executor boundary."""

from __future__ import annotations

import hashlib
import multiprocessing
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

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
        executor.execute_vm113_create_only(plan={})


def test_vm113_create_fails_closed_without_final_capacity_measurement(monkeypatch):
    monkeypatch.setattr(executor, "require_news_russian_executable_plan", lambda _plan: None)
    with pytest.raises(executor.CreateExecutionError, match="A22N_EXECUTOR_FINAL_CAPACITY_GATE_UNAVAILABLE"):
        executor.execute_vm113_create_only(plan={})


def test_vm113_capacity_preflight_failure_stops_before_readback_consume_or_effect(monkeypatch):
    calls = []
    monkeypatch.setattr(executor, "require_news_russian_executable_plan", lambda _plan: None)
    monkeypatch.setattr(executor, "_reserve_intent", lambda *_args: calls.append("reserve"))
    monkeypatch.setattr(executor.subprocess, "run", lambda *_args, **_kwargs: calls.append("create"))
    monkeypatch.setattr(
        executor.authorization, "consume_vm113_authorization", lambda *_args, **_kwargs: calls.append("consume"),
    )
    with pytest.raises(executor.CreateExecutionError, match="A22N_EXECUTOR_FINAL_CAPACITY_GATE_UNAVAILABLE"):
        executor.execute_vm113_create_only(plan={})
    assert calls == []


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
