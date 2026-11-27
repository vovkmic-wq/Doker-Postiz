"""Local safety and contract tests for the isolated Temporal visibility runner."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

import temporal_visibility_candidate as candidate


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
