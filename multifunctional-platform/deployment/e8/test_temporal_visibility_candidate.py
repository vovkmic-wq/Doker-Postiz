"""Local safety and contract tests for the isolated Temporal visibility runner."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess

import pytest

import temporal_visibility_candidate as candidate


@pytest.mark.parametrize("visibility_run_id", [
    "dc2321d6-7fb7-43b7-8e06-d4ac6ca158b1",
    "db2321d6-7fb7-43b7-8e06-d4ac6ca158b1",
])
def test_terminated_workflow_requires_the_same_history_and_visibility_identity(visibility_run_id):
    run_id = "dc2321d6-7fb7-43b7-8e06-d4ac6ca158b1"
    events = {"events": [
        {"eventType": "EVENT_TYPE_WORKFLOW_EXECUTION_STARTED"},
        {"eventType": "EVENT_TYPE_WORKFLOW_EXECUTION_TERMINATED"},
    ]}
    visibility = [{
        "execution": {"workflowId": "fixture", "runId": visibility_run_id},
        "status": "WORKFLOW_EXECUTION_STATUS_TERMINATED",
    }]
    calls = []

    class FakeDocker:
        def run(self, args, *, timeout):
            calls.append(args)
            return json.dumps(events if "show" in args else visibility)

    if visibility_run_id == run_id:
        proof = candidate.terminated_workflow_fingerprint(
            FakeDocker(), "isolated-node", namespace="default", workflow_id="fixture", run_id=run_id,
        )
        assert set(proof) == {"history_sha256", "visibility_sha256"}
        assert all(len(value) == 64 for value in proof.values())
    else:
        with pytest.raises(candidate.CandidateFailure, match="WORKFLOW_RECOVERY_READBACK_MISMATCH"):
            candidate.terminated_workflow_fingerprint(
                FakeDocker(), "isolated-node", namespace="default", workflow_id="fixture", run_id=run_id,
            )
    assert calls[0][calls[0].index("--run-id") + 1] == run_id
    assert f'RunId = "{run_id}"' in calls[1][calls[1].index("--query") + 1]


def test_memory_available_parser_requires_numeric_kib() -> None:
    assert candidate.memory_available_kib("MemTotal: 16000 kB\nMemAvailable: 8192 kB\n") == 8192
    with pytest.raises(candidate.CandidateFailure, match="MEMAVAILABLE_NOT_FOUND"):
        candidate.memory_available_kib("MemTotal: unknown\n")


def test_plan_pins_images_and_has_internal_network_without_published_ports() -> None:
    plan = candidate.build_plan("recipes", "a1b2c3d4", "f" * 64)
    assert plan["network_internal"] is True
    assert plan["host_ports"] == []
    assert plan["connects_to_existing_e3"] is False
    assert plan["images"] == {
        "postgres": candidate.POSTGRES_IMAGE,
        "elasticsearch": candidate.ELASTICSEARCH_IMAGE,
        "temporal": candidate.TEMPORAL_IMAGE,
    }
    assert plan["network"].startswith("e8vis-recipes-")


@pytest.mark.parametrize("profile", ["news", "trend-media", "other"])
def test_plan_refuses_non_target_profiles(profile: str) -> None:
    with pytest.raises(candidate.CandidateFailure, match="PROFILE_NOT_ALLOWED"):
        candidate.build_plan(profile, "a1b2c3d4", "f" * 64)


def test_dump_validation_requires_exact_path_hash_and_private_mode(tmp_path: Path, monkeypatch) -> None:
    payload = b"synthetic temporal archive"
    expected = hashlib.sha256(payload).hexdigest()
    dump_root = tmp_path / "e8-instance-databases.RjNCHRdM"
    dump_root.mkdir()
    dump = dump_root / "recipes-temporal.dump"
    dump.write_bytes(payload)
    os.chmod(dump, 0o600)
    monkeypatch.setattr(candidate, "DUMP_ROOT", dump_root)
    assert candidate.validate_dump("recipes", dump, expected) == (dump, expected)
    with pytest.raises(candidate.CandidateFailure, match="DUMP_SHA256_MISMATCH"):
        candidate.validate_dump("recipes", dump, "0" * 64)
    with pytest.raises(candidate.CandidateFailure, match="DUMP_PATH_NOT_PINNED"):
        candidate.validate_dump("finance", dump, expected)


def test_database_count_reader_reports_counts_without_emitting_identifiers() -> None:
    class FakeDocker:
        def __init__(self) -> None:
            self.calls = 0

        def run(self, args, *, timeout=120, check=True):
            self.calls += 1
            if self.calls == 1:
                return "default|0|0\ntemporal-system|4|2"
            return "20|0|0"

    counts = candidate.database_counts(FakeDocker(), "candidate-postgres")
    assert counts == candidate.EXPECTED_DB_COUNTS


def test_database_count_reader_rejects_different_history() -> None:
    class FakeDocker:
        def __init__(self) -> None:
            self.calls = 0

        def run(self, args, *, timeout=120, check=True):
            self.calls += 1
            if self.calls == 1:
                return "default|0|0\ntemporal-system|3|1"
            return "18|0|0"

    with pytest.raises(candidate.CandidateFailure, match="DATABASE_COUNTS_DIFFER_FROM_PINNED_BACKUP"):
        candidate.database_counts(FakeDocker(), "candidate-postgres")


def test_owned_cleanup_checks_identity_and_continues_after_remove_failure() -> None:
    plan = candidate.build_plan("recipes", "a1b2c3d4", "f" * 64)
    plan["owner_value"] = f"{plan['project']}-test-owner"

    class FakeDocker:
        def __init__(self) -> None:
            self.removals: list[list[str]] = []

        def run(self, args, *, timeout=120, check=True):
            if args[:4] == ["ps", "--all", "--quiet", "--filter"]:
                return "container-id"
            if args[0] == "inspect":
                return f"/{plan['containers']['postgres']}|{plan['images']['postgres']}|{plan['owner_value']}"
            if args[:3] == ["volume", "ls", "--quiet"]:
                return str(plan["volumes"]["postgres"])
            if args[:2] == ["volume", "inspect"]:
                return f"{plan['volumes']['postgres']}|{plan['owner_value']}"
            if args[:3] == ["network", "ls", "--quiet"]:
                return "network-id"
            if args[:2] == ["network", "inspect"]:
                return f"{plan['network']}|{plan['owner_value']}"
            raise AssertionError(args)

        def cleanup(self, args, *, timeout=30):
            self.removals.append(list(args))
            # A busy volume must not prevent cleanup attempts for the network.
            return args[:2] != ["volume", "rm"]

    docker = FakeDocker()
    failures = candidate._cleanup_owned_resources(docker, plan)
    assert failures == ["CANDIDATE_VOLUME_REMOVE_FAILED"]
    assert [call[0] for call in docker.removals] == ["rm", "volume", "network"]


def test_owned_cleanup_never_removes_mismatched_identity() -> None:
    plan = candidate.build_plan("recipes", "a1b2c3d4", "f" * 64)
    plan["owner_value"] = f"{plan['project']}-test-owner"

    class FakeDocker:
        removals = 0

        def run(self, args, *, timeout=120, check=True):
            if args[0] == "ps":
                return "container-id"
            if args[0] == "inspect":
                return f"/{plan['containers']['postgres']}|wrong-image|{plan['owner_value']}"
            if args[:3] == ["volume", "ls", "--quiet"] or args[:3] == ["network", "ls", "--quiet"]:
                return ""
            raise AssertionError(args)

        def cleanup(self, args, *, timeout=30):
            self.removals += 1
            return True

    docker = FakeDocker()
    assert candidate._cleanup_owned_resources(docker, plan) == ["CANDIDATE_CONTAINER_OWNERSHIP_MISMATCH"]
    assert docker.removals == 0


def test_docker_cleanup_reports_nonzero_and_os_failures() -> None:
    def nonzero(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 1, "", "")

    assert candidate.Docker(nonzero).cleanup(["network", "rm", "x"]) is False

    def missing(*args, **kwargs):
        raise FileNotFoundError("docker unavailable")

    assert candidate.Docker(missing).cleanup(["network", "rm", "x"]) is False


def test_lost_network_create_ack_is_discovered_and_cleanup_failure_blocks_success(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(candidate, "ROOT", tmp_path)
    monkeypatch.setattr(candidate, "DUMP_ROOT", tmp_path)
    monkeypatch.setattr(candidate.os.path, "ismount", lambda _path: True)
    dump = tmp_path / "recipes-temporal.dump"
    dump.write_bytes(b"synthetic")
    digest = hashlib.sha256(b"synthetic").hexdigest()
    monkeypatch.setattr(candidate, "validate_dump", lambda *_args: (dump, digest))

    class LostAckDocker:
        def __init__(self) -> None:
            self.plan = candidate.build_plan("recipes", "a1b2c3d4", digest)
            self.network_exists = True  # A previous run owns the fixed Docker name.
            self.run_owner = ""
            self.removal_attempted = False

        def run(self, args, *, timeout=120, check=True):
            if args[:2] == ["image", "inspect"]:
                return ""
            if args[:2] == ["network", "create"]:
                second_label = args.index("--label", args.index("--label") + 1)
                self.run_owner = args[second_label + 1].split("=", 1)[1]
                self.network_exists = True  # Docker created it but its acknowledgement was lost.
                raise candidate.CandidateFailure("DOCKER_COMMAND_FAILED")
            if args[0] == "ps":
                return ""
            if args[:3] == ["volume", "ls", "--quiet"]:
                return ""
            if args[:3] == ["network", "ls", "--quiet"]:
                assert f"label=org.maxpostiz.e8-temporal-candidate-run={self.run_owner}" in args
                return "network-id" if self.network_exists else ""
            if args[:2] == ["network", "inspect"]:
                return f"{self.plan['network']}|{self.run_owner}"
            raise AssertionError(args)

        def cleanup(self, args, *, timeout=30):
            assert args == ["network", "rm", "network-id"]
            self.removal_attempted = True
            return False

    docker = LostAckDocker()
    with pytest.raises(candidate.CandidateFailure, match="CANDIDATE_CLEANUP_INCOMPLETE"):
        candidate.run_candidate("recipes", root=tmp_path, docker=docker, available_kib=candidate.MIN_AVAILABLE_KIB,
                                run_id="a1b2c3d4")
    assert docker.removal_attempted is True
    assert list(tmp_path.iterdir()) == [dump]


def test_same_run_name_collision_does_not_remove_previous_stack(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(candidate, "ROOT", tmp_path)
    monkeypatch.setattr(candidate, "DUMP_ROOT", tmp_path)
    monkeypatch.setattr(candidate.os.path, "ismount", lambda _path: True)
    dump = tmp_path / "recipes-temporal.dump"
    dump.write_bytes(b"synthetic")
    digest = hashlib.sha256(b"synthetic").hexdigest()
    monkeypatch.setattr(candidate, "validate_dump", lambda *_args: (dump, digest))

    class CollisionDocker:
        previous_network_intact = True

        def run(self, args, *, timeout=120, check=True):
            if args[:2] == ["image", "inspect"]:
                return ""
            if args[:2] == ["network", "create"]:
                raise candidate.CandidateFailure("DOCKER_COMMAND_FAILED")
            if args[0] == "ps" or args[:3] == ["volume", "ls", "--quiet"]:
                return ""
            if args[:3] == ["network", "ls", "--quiet"]:
                # Label-filtered inventory excludes the previous run's owner token.
                return ""
            raise AssertionError(args)

        def cleanup(self, args, *, timeout=30):
            self.previous_network_intact = False
            raise AssertionError("must never remove a resource owned by an earlier run")

    docker = CollisionDocker()
    with pytest.raises(candidate.CandidateFailure, match="DOCKER_COMMAND_FAILED"):
        candidate.run_candidate("recipes", root=tmp_path, docker=docker, available_kib=candidate.MIN_AVAILABLE_KIB,
                                run_id="a1b2c3d4")
    assert docker.previous_network_intact is True
    assert list(tmp_path.iterdir()) == [dump]
