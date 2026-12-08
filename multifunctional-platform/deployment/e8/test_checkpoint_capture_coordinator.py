"""Synthetic checks for the cooperative D10 maintenance lock wrapper."""

import os
import json
from contextlib import contextmanager
from pathlib import Path
from pathlib import PurePosixPath
import subprocess
import sys

import pytest

import checkpoint_capture_coordinator as capture_coordinator
from checkpoint_capture_coordinator import (
    capture_checkpoint_components,
    exclusive_instance_maintenance_lock,
    hold_cooperative_checkpoint_capture,
)


pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux flock and dirfd contract")


class CaptureSupervisor:
    def __init__(self):
        ident = "a" * 64
        labels = {"com.docker.compose.project": "capture", "com.docker.compose.service": "writer"}
        self.container = {
            "Id": ident, "Image": "sha256:" + "b" * 64, "Config": {"Labels": labels},
            "RestartCount": 0, "HostConfig": {"NetworkMode": "none", "RestartPolicy": {"Name": "no"}},
            "State": {"Status": "running", "Pid": 100, "Running": True, "Restarting": False,
                      "Paused": False, "Dead": False, "OOMKilled": False, "ExitCode": 0, "Error": "",
                      "StartedAt": "initial", "FinishedAt": "unset"},
        }
        self.roster = [{"Id": ident, "Labels": labels}]
        self.events = []

    def docker(self, *args):
        self.events.append(args)
        if args[0] == "inspect":
            return json.dumps([self.container])
        if args[0] == "stop":
            self.container["State"].update(
                Status="exited", Pid=0, Running=False, FinishedAt="stopped",
            )
            return ""
        if args[0] == "start":
            self.container["State"].update(
                Status="running", Pid=200, Running=True, StartedAt="restarted", FinishedAt="unset",
            )
            return ""
        raise AssertionError(args)

    def _engine(self, method, path):
        assert method == "GET"
        return 200, json.dumps(self.roster)

    def cgroup(self, _container):
        return PurePosixPath("/fixture-cgroup")

    def check_drained(self, observed, _group):
        assert observed["State"]["Status"] == "exited"


@pytest.fixture
def capture_inputs():
    supervisor = CaptureSupervisor()
    return {
        "supervisor": supervisor,
        "projects": [{
            "project": "capture",
            "writers": [{"service": "writer", "container_id": "a" * 64,
                         "image_id": "sha256:" + "b" * 64, "network_mode": "none"}],
            "expected_services": {"writer"},
        }],
        "read_boot_id": lambda: "boot-fixture",
    }


def test_process_death_releases_lock_without_unlink(tmp_path):
    lock_path = tmp_path / "instance-maintenance.lock"
    module_dir = Path(__file__).parent
    code = (
        "import time; from pathlib import Path; "
        "from checkpoint_capture_coordinator import exclusive_instance_maintenance_lock; "
        f"lock = exclusive_instance_maintenance_lock(Path({str(lock_path)!r})); "
        "lock.__enter__(); print('LOCKED', flush=True); time.sleep(30)"
    )
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(module_dir) + os.pathsep + environment.get("PYTHONPATH", "")
    child = subprocess.Popen(
        [sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, env=environment,
    )
    try:
        assert child.stdout is not None
        assert child.stdout.readline().strip() == "LOCKED"
        with pytest.raises(ValueError, match="STORAGE_CAPTURE_LOCK_BUSY"):
            with exclusive_instance_maintenance_lock(lock_path):
                pytest.fail("another process acquired the held maintenance lock")
        child.kill()
        child.wait(timeout=5)
        with exclusive_instance_maintenance_lock(lock_path) as check:
            check()
        assert lock_path.exists(), "lock inode is persistent and must not be unlinked"
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
        if child.stdout is not None:
            child.stdout.close()
        if child.stderr is not None:
            child.stderr.close()


def test_replaced_lock_inode_invalidates_capture_check(tmp_path):
    lock_path = tmp_path / "instance-maintenance.lock"
    original_path = tmp_path / "original.lock"
    with pytest.raises(ValueError, match="STORAGE_CAPTURE_LOCK_IDENTITY_CHANGED"):
        with exclusive_instance_maintenance_lock(lock_path) as check:
            lock_path.rename(original_path)
            lock_path.touch(mode=0o600)
            check()
    assert original_path.is_file()
    assert lock_path.is_file()


def test_contending_coordinator_performs_no_fencer_actions(tmp_path, capture_inputs):
    lock_path = tmp_path / "instance-maintenance.lock"
    supervisor = capture_inputs["supervisor"]
    with exclusive_instance_maintenance_lock(lock_path):
        with pytest.raises(ValueError, match="STORAGE_CAPTURE_LOCK_BUSY"):
            with hold_cooperative_checkpoint_capture(
                maintenance_lock=lock_path,
                supervisor=supervisor,
                projects=capture_inputs["projects"],
                read_boot_id=capture_inputs["read_boot_id"],
            ):
                pytest.fail("capture entered while another cooperative owner held the lock")
    assert supervisor.events == []


def test_coordinator_holds_lock_through_synthetic_capture(tmp_path, capture_inputs):
    lock_path = tmp_path / "instance-maintenance.lock"
    supervisor = capture_inputs["supervisor"]
    with hold_cooperative_checkpoint_capture(
        maintenance_lock=lock_path,
        supervisor=supervisor,
        projects=capture_inputs["projects"],
        read_boot_id=capture_inputs["read_boot_id"],
    ) as check:
        assert check().endswith("Z")
        # A second cooperative capture cannot enter or invoke Docker.
        supervisor.events.clear()
        with pytest.raises(ValueError, match="STORAGE_CAPTURE_LOCK_BUSY"):
            with hold_cooperative_checkpoint_capture(
                maintenance_lock=lock_path,
                supervisor=supervisor,
                projects=capture_inputs["projects"],
                read_boot_id=capture_inputs["read_boot_id"],
            ):
                pytest.fail("nested capture unexpectedly entered")
        assert supervisor.events == []
    assert not any(event[0] == "stop" for event in supervisor.events)


def _capture_facts(component_id, suffix):
    return {
        "component_id": component_id,
        "artifact": f"{component_id}.tar",
        "byte_length": 3,
        "sha256": suffix * 64,
        "source_fingerprint_sha256": ("f" if suffix != "f" else "e") * 64,
    }


def test_capture_entry_returns_only_unsigned_exact_component_facts(tmp_path, capture_inputs):
    callbacks = {
        "postgres": lambda: _capture_facts("postgres", "a"),
        "uploads": lambda: _capture_facts("uploads", "b"),
    }
    evidence = capture_checkpoint_components(
        maintenance_lock=tmp_path / "instance-maintenance.lock",
        supervisor=capture_inputs["supervisor"],
        projects=capture_inputs["projects"],
        read_boot_id=capture_inputs["read_boot_id"],
        instance_id="vm113", profile="news", checkpoint_id="capture-001",
        approved_components=set(callbacks), capture_callbacks=callbacks,
    )
    assert evidence["schema"] == "storage-checkpoint-capture-evidence-v1"
    assert evidence["state"] == "captured_unsigned"
    assert evidence["capture_authorization"] == "caller_supplied_unverified"
    assert evidence["approved_component_ids"] == ["postgres", "uploads"]
    assert evidence["captures"][0]["facts"]["facts"] == _capture_facts("postgres", "a")
    assert evidence["captures"][1]["facts"]["facts"] == _capture_facts("uploads", "b")
    assert len(evidence["captures"][0]["facts"]["facts_sha256"]) == 64
    assert evidence["boundary_signature"] == "absent"
    assert evidence["owner_generation_evidence"] == "absent"
    assert "signature" not in evidence
    assert evidence["capture_interval"]["opened_at"].endswith("Z")
    assert evidence["capture_interval"]["closed_at"].endswith("Z")
    assert capture_inputs["supervisor"].container["State"]["Running"] is True


@pytest.mark.parametrize("writer_returns", [False, True])
def test_v2_capture_checks_external_quiescence_inside_fence(tmp_path, capture_inputs, writer_returns):
    supervisor = capture_inputs["supervisor"]
    checks = []

    def quiescent():
        assert supervisor.container["State"]["Running"] is False
        checks.append(True)
        return len(checks) == 1 or not writer_returns

    def capture():
        return capture_checkpoint_components(
            maintenance_lock=tmp_path / "instance-maintenance.lock",
            supervisor=supervisor, projects=capture_inputs["projects"],
            read_boot_id=capture_inputs["read_boot_id"], instance_id="vm113", profile="news",
            checkpoint_id="capture-001", fence_id="fence-001", check_quiescence=quiescent,
            approved_components={"postgres"}, capture_callbacks={
                "postgres": lambda: _capture_facts("postgres", "a"),
            },
        )

    if writer_returns:
        with pytest.raises(ValueError, match="STORAGE_CAPTURE_WRITERS_NOT_QUIESCENT"):
            capture()
    else:
        result = capture()
        assert result["schema"] == "storage-checkpoint-capture-evidence-v2"
        assert result["fence_id"] == "fence-001"
        row, = result["captures"]
        assert result["quiescence_checks"] == [
            {"component_id": "postgres", "phase": "before", "checked_at": row["started_at"]},
            {"component_id": "postgres", "phase": "after", "checked_at": row["finished_at"]},
        ]
    assert checks == [True, True]
    assert supervisor.container["State"]["Running"] is True


def test_capture_entry_rejects_nonmatching_component_plan_before_fence(tmp_path, capture_inputs):
    callbacks = {"postgres": lambda: _capture_facts("postgres", "a")}
    with pytest.raises(ValueError, match="STORAGE_CAPTURE_PLAN_INVALID"):
        capture_checkpoint_components(
            maintenance_lock=tmp_path / "instance-maintenance.lock",
            supervisor=capture_inputs["supervisor"],
            projects=capture_inputs["projects"],
            read_boot_id=capture_inputs["read_boot_id"],
            instance_id="vm113", profile="news", checkpoint_id="capture-001",
            approved_components={"postgres", "redis"}, capture_callbacks=callbacks,
        )
    assert capture_inputs["supervisor"].events == []


def test_capture_callback_failure_emits_no_evidence_and_recovers_writer(tmp_path, capture_inputs):
    def failed_capture():
        raise RuntimeError("synthetic capture failure")

    with pytest.raises(RuntimeError, match="synthetic capture failure"):
        capture_checkpoint_components(
            maintenance_lock=tmp_path / "instance-maintenance.lock",
            supervisor=capture_inputs["supervisor"],
            projects=capture_inputs["projects"],
            read_boot_id=capture_inputs["read_boot_id"],
            instance_id="vm113", profile="news", checkpoint_id="capture-001",
            approved_components={"postgres"}, capture_callbacks={"postgres": failed_capture},
        )
    assert capture_inputs["supervisor"].container["State"]["Running"] is True
    assert any(event[0] == "start" for event in capture_inputs["supervisor"].events)


def test_capture_rejects_clock_step_between_components(tmp_path, capture_inputs, monkeypatch):
    stamps = iter((
        "2026-12-07T10:00:00Z", "2026-12-07T10:00:01Z",
        "2026-12-07T09:59:59Z",
    ))

    @contextmanager
    def fake_fenced_capture(**_kwargs):
        yield lambda: next(stamps)

    monkeypatch.setattr(capture_coordinator, "hold_cooperative_checkpoint_capture", fake_fenced_capture)
    with pytest.raises(ValueError, match="STORAGE_CAPTURE_CHECK_TIME_INVALID"):
        capture_checkpoint_components(
            maintenance_lock=tmp_path / "instance-maintenance.lock",
            supervisor=capture_inputs["supervisor"],
            projects=capture_inputs["projects"],
            read_boot_id=capture_inputs["read_boot_id"],
            instance_id="vm113", profile="news", checkpoint_id="capture-001",
            approved_components={"postgres", "uploads"},
            capture_callbacks={
                "postgres": lambda: _capture_facts("postgres", "a"),
                "uploads": lambda: _capture_facts("uploads", "b"),
            },
        )
    assert capture_inputs["supervisor"].events == []


def test_capture_writer_restore_failure_returns_no_evidence(tmp_path, capture_inputs):
    supervisor = capture_inputs["supervisor"]
    original_docker = supervisor.docker

    def fail_start(*args):
        if args[0] == "start":
            supervisor.events.append(args)
            raise RuntimeError("synthetic restore failure")
        return original_docker(*args)

    supervisor.docker = fail_start
    with pytest.raises(ValueError, match="STORAGE_FENCE_WRITER_RECOVERY_FAILED"):
        capture_checkpoint_components(
            maintenance_lock=tmp_path / "instance-maintenance.lock",
            supervisor=supervisor,
            projects=capture_inputs["projects"],
            read_boot_id=capture_inputs["read_boot_id"],
            instance_id="vm113", profile="news", checkpoint_id="capture-001",
            approved_components={"postgres"},
            capture_callbacks={"postgres": lambda: _capture_facts("postgres", "a")},
        )
