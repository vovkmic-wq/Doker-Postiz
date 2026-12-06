"""Negative cases for the A22-N runtime lock and external observer."""

import hashlib
import json
import os
from pathlib import Path
import threading

import pytest

import a22n_external_observer as observer
import a22n_runtime_image_pin as image_pin


HERE = Path(__file__).parent


def _lock_bytes():
    return (HERE / "a22n-runtime-image.lock.json").read_bytes()


def _write_lock(path, mutate=None):
    payload = json.loads(_lock_bytes())
    if mutate:
        mutate(payload)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_lock_duplicate_json_key_rejected(tmp_path):
    path = tmp_path / "lock.json"
    valid = json.loads(_lock_bytes())
    encoded = json.dumps(valid, separators=(",", ":"))
    # Keep both values equal so only duplicate-key handling can reject this file.
    path.write_text(f'{{"schema_version":{valid["schema_version"]},' + encoded[1:], encoding="utf-8")
    with pytest.raises(ValueError, match="A22N_RUNTIME_IMAGE_LOCK_INVALID"):
        image_pin.load_pins(path)


@pytest.mark.parametrize("field,value", [
    (("test_volume_uuid",), "00000000-0000-0000-0000-000000000000"),
    (("image_archive_sha256",), "0" * 64),
])
def test_lock_rejects_changed_volume_or_archive_digest(tmp_path, field, value):
    path = tmp_path / "lock.json"
    _write_lock(path, lambda payload: payload.__setitem__(field[0], value))
    with pytest.raises(ValueError, match="A22N_RUNTIME_IMAGE_LOCK_INVALID"):
        image_pin.load_pins(path)


def test_lock_rejects_symlink_and_oversized_file(tmp_path):
    target = _write_lock(tmp_path / "target.json")
    link = tmp_path / "link.json"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is unavailable on this host")
    with pytest.raises(ValueError, match="A22N_RUNTIME_IMAGE_LOCK_INVALID"):
        image_pin.load_pins(link)
    oversized = tmp_path / "oversized.json"
    oversized.write_bytes(b" " * 16_385)
    with pytest.raises(ValueError, match="A22N_RUNTIME_IMAGE_LOCK_INVALID"):
        image_pin.load_pins(oversized)


def _private_inputs(tmp_path):
    identity = tmp_path / "identity"
    known_hosts = tmp_path / "known_hosts"
    identity.write_bytes(b"test-only-private-key-material")
    known_hosts.write_text("10.20.30.142 ssh-ed25519 YWJj\n", encoding="ascii")
    if os.name != "nt":
        identity.chmod(0o600)
        known_hosts.chmod(0o600)
    return identity, known_hosts


def _sample():
    return {"schema": "linux-capacity-v1",
            "boot_id": "00000000-0000-0000-0000-000000000001",
            "device": "8:16", "uptime_seconds": 300.0,
            "oom_kills": 0, "volume_read_bytes": 100, "volume_written_bytes": 200,
            "memory_available_bytes": 4096, "memory_total_bytes": 8192,
            "volume_available_bytes": 10_000, "volume_available_inodes": 1000}


def test_host_identity_pin_mismatch_fails_closed(tmp_path, monkeypatch):
    identity, known_hosts = _private_inputs(tmp_path)
    monkeypatch.setattr(observer, "PINNED_IDENTITY_FILE_SHA256",
                        hashlib.sha256(identity.read_bytes()).hexdigest())
    monkeypatch.setattr(observer, "PINNED_PVE_HOSTKEY_SHA256", "SHA256:wrong-pin")
    assert observer._trust_inputs(identity, known_hosts) is False


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits are not enforced on Windows")
def test_private_input_mode_failure_rejected(tmp_path):
    identity, known_hosts = _private_inputs(tmp_path)
    known_hosts.chmod(0o644)
    assert not observer._safe_file(known_hosts, private=True)
    assert not observer._trust_inputs(identity, known_hosts)


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits are not enforced on Windows")
def test_output_directory_mode_failure_rejected(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir()
    directory.chmod(0o755)
    assert not observer._validate_private_directory(directory)
    with pytest.raises(ValueError, match="A22N_LOCK_PATH_INVALID"):
        with observer._exclusive_lock(directory / "observer.lock"):
            pytest.fail("must not acquire lock in a public directory")


def test_existing_corrupt_journal_fails_closed_and_is_preserved(tmp_path):
    journal = tmp_path / "observations.jsonl"
    journal.write_text('{"sequence":0}\nnot-json\n', encoding="utf-8")
    before = journal.read_bytes()
    with pytest.raises(json.JSONDecodeError):
        observer.append_observation(journal, {"state": "observed"}, 2)
    assert journal.read_bytes() == before


def test_existing_journal_restart_requires_next_sequence(tmp_path):
    journal = tmp_path / "observations.jsonl"
    row = {"state": "probe_unavailable", "probe_failure_code": "ssh_timeout",
           "probe_stage_durations_ms": {}}
    observer.append_observation(journal, row, 0)
    with pytest.raises(ValueError, match="A22N_SEQUENCE_MISMATCH"):
        observer.append_observation(journal, row, 2)
    observer.append_observation(journal, row, 1)
    assert [json.loads(line)["sequence"] for line in journal.read_text().splitlines()] == [0, 1]


def test_parent_symlink_rejected(tmp_path):
    actual = tmp_path / "actual"
    actual.mkdir()
    if os.name != "nt":
        actual.chmod(0o700)
    parent_link = tmp_path / "parent-link"
    try:
        parent_link.symlink_to(actual, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is unavailable on this host")
    with pytest.raises(ValueError, match="A22N_LOCK_PATH_INVALID"):
        with observer._exclusive_lock(parent_link / "observer.lock"):
            pytest.fail("must not follow a parent symlink")


def test_concurrent_same_sequence_has_one_winner(tmp_path):
    journal = tmp_path / "observations.jsonl"
    row = {"state": "observed", "sample": _sample(), "probe_failure_code": None,
           "probe_stage_durations_ms": {}}
    observer.append_observation(journal, row, 0)
    barrier = threading.Barrier(3)
    outcomes = []

    def append_same_sequence():
        barrier.wait()
        try:
            observer.append_observation(journal, row, 1)
            outcomes.append("ok")
        except ValueError as exc:
            outcomes.append(str(exc))

    workers = [threading.Thread(target=append_same_sequence) for _ in range(2)]
    for worker in workers:
        worker.start()
    barrier.wait()
    for worker in workers:
        worker.join(timeout=5)
    assert all(not worker.is_alive() for worker in workers)
    assert outcomes.count("ok") == 1
    assert outcomes.count("A22N_SEQUENCE_MISMATCH") == 1
    assert [json.loads(line)["sequence"] for line in journal.read_text().splitlines()] == [0, 1]
