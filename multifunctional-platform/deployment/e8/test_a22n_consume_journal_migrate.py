"""Synthetic offline copy tests for consume-journal schema v1."""

from __future__ import annotations

import hashlib
import inspect
import json
import os
from pathlib import Path
import sqlite3
import threading

import pytest

import a22n_consume_journal_migrate as migration


@pytest.fixture(autouse=True)
def _inject_windows_serialization_lock(monkeypatch):
    """Exercise lock ordering on Windows without claiming POSIX flock evidence."""
    if os.name != "nt":
        return
    lock = threading.Lock()
    monkeypatch.setattr(
        migration,
        "_acquire_consume_serialization",
        lambda _fd, *, test_mode: lock.acquire(timeout=1.0) if not test_mode else None,
    )
    monkeypatch.setattr(
        migration,
        "_release_consume_serialization",
        lambda _fd, *, test_mode: lock.release() if not test_mode else None,
    )


def _source(tmp_path: Path, *, rows=(), poison=b"0", extra_object: bool = False):
    source = tmp_path / "source-v1.sqlite3"
    marker = tmp_path / "unknown-outcome.poison"
    marker.write_bytes(poison)
    marker.chmod(0o600)
    connection = sqlite3.connect(source)
    try:
        connection.execute("PRAGMA journal_mode=DELETE")
        connection.execute(f"PRAGMA application_id={migration.V1_APPLICATION_ID}")
        connection.execute(f"PRAGMA user_version={migration.V1_SCHEMA_VERSION}")
        connection.execute(migration.V1_CREATE_SQL)
        connection.executemany(
            "INSERT INTO consumed_authorizations "
            "(authorization_id,nonce,raw_sha256,bindings_sha256,volume_uuid,consumed_at) "
            "VALUES(?,?,?,?,?,?)",
            rows,
        )
        if extra_object:
            connection.execute("CREATE TABLE unexpected(value TEXT)")
        connection.commit()
    finally:
        connection.close()
    return source, marker


def _row(i: int = 1):
    return (
        f"00000000-0000-0000-0000-{i:012d}",
        f"nonce{i:027d}00000",
        hashlib.sha256(f"raw-{i}".encode()).hexdigest(),
        hashlib.sha256(f"bindings-{i}".encode()).hexdigest(),
        "53669360-37ee-4259-a109-287c190cb355",
        "2026-12-09T08:30:00Z",
    )


def _migrate(source, marker, tmp_path):
    destination = tmp_path / "new-copy.sqlite3"
    receipt = tmp_path / "migration-receipt.json"
    sync_calls = []
    result = migration._migrate_v1_consume_journal(
        source,
        marker,
        destination,
        receipt,
        _test_fsync_directory=lambda path: sync_calls.append(path),
    )
    return destination, receipt, result, sync_calls


def test_posix_directory_callback_cannot_skip_pinned_fsync(monkeypatch, tmp_path):
    calls = []
    callback_calls = []
    monkeypatch.setattr(migration, "_fsync_directory_fd", lambda fd: calls.append(fd))
    migration._sync_directory(tmp_path, 47, lambda path: callback_calls.append(path))
    assert calls == [47]
    assert callback_calls == [tmp_path]


def test_production_migration_api_exposes_no_fsync_callback():
    assert (
        "_test_fsync_directory"
        not in inspect.signature(
            migration.migrate_v1_consume_journal,
        ).parameters
    )


def test_poison_marker_must_share_source_input_directory(tmp_path):
    source, marker = _source(tmp_path, rows=[_row()])
    other_dir = tmp_path / "other"
    other_dir.mkdir()
    marker = other_dir / "unknown-outcome.poison"
    marker.write_bytes(b"0")
    marker.chmod(0o600)
    with pytest.raises(migration.JournalMigrationError, match="POISON_MARKER_DIRECTORY_INVALID"):
        migration._migrate_v1_consume_journal(
            source,
            marker,
            tmp_path / "new-copy.sqlite3",
            tmp_path / "migration-receipt.json",
            _test_fsync_directory=lambda _path: None,
        )
    assert not (tmp_path / "new-copy.sqlite3").exists()


@pytest.mark.skipif(os.name != "posix", reason="Windows does not permit replacing an open file")
def test_poison_marker_path_replacement_is_detected(tmp_path):
    marker = tmp_path / "unknown-outcome.poison"
    marker.write_bytes(b"0")
    descriptor = os.open(marker, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    replacement = tmp_path / "replacement.poison"
    replacement.write_bytes(b"0")
    replacement.replace(marker)
    try:
        with pytest.raises(migration.JournalMigrationError, match="POISON_MARKER_CHANGED"):
            migration._validate_poison_marker(marker, descriptor, None)
    finally:
        os.close(descriptor)


@pytest.mark.skipif(os.name != "posix", reason="requires /proc/self/fd exact-inode SQLite open")
def test_sqlite_source_open_follows_locked_inode_not_replaced_path(tmp_path):
    source, marker = _source(tmp_path, rows=[_row(1)])
    descriptor = os.open(source, os.O_RDONLY)
    moved = tmp_path / "original-inode.sqlite3"
    try:
        source.rename(moved)
        _source(tmp_path, rows=[_row(2)])
        connection = migration._open_v1_readonly(source, descriptor)
        try:
            rows = connection.execute(
                "SELECT authorization_id FROM consumed_authorizations",
            ).fetchall()
            assert rows == [(_row(1)[0],)]
            assert connection.execute("PRAGMA query_only").fetchone() == (1,)
        finally:
            connection.close()
    finally:
        os.close(descriptor)


def test_import_preserves_source_rows_and_emits_hash_count_receipt(tmp_path):
    original_rows = [_row(1), _row(2)]
    source, marker = _source(tmp_path, rows=original_rows)
    source_bytes, marker_bytes = source.read_bytes(), marker.read_bytes()
    destination, receipt_path, result, sync_calls = _migrate(source, marker, tmp_path)

    assert source.read_bytes() == source_bytes
    assert marker.read_bytes() == marker_bytes == b"0"
    assert result["status"] == "migration_only_not_antirollback_proof"
    assert result["source_sha256"] == hashlib.sha256(source_bytes).hexdigest()
    assert result["poison_marker_sha256"] == hashlib.sha256(marker_bytes).hexdigest()
    assert result["poison_marker_file_identity"]["inode"] > 0
    output_bytes = destination.read_bytes()
    assert result["output_sha256"] == hashlib.sha256(output_bytes).hexdigest()
    assert result["row_count"] == 2
    assert json.loads(receipt_path.read_text(encoding="utf-8")) == result
    assert len(sync_calls) >= 4
    with sqlite3.connect(destination) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (
            migration.OUTPUT_SCHEMA_VERSION,
        )
        actual = connection.execute(
            "SELECT authorization_id,nonce,raw_sha256,bindings_sha256,volume_uuid,consumed_at "
            "FROM consumed_authorizations ORDER BY authorization_id",
        ).fetchall()
        assert actual == sorted(original_rows)
        assert connection.execute("PRAGMA user_version").fetchone() == (1,)
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name",
        ).fetchall() == [("consumed_authorizations",)]


def test_import_preserves_duplicate_replay_guards(tmp_path):
    source, marker = _source(tmp_path, rows=[_row()])
    destination, _, _, _ = _migrate(source, marker, tmp_path)
    with sqlite3.connect(destination) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO consumed_authorizations "
                "(authorization_id,nonce,raw_sha256,bindings_sha256,volume_uuid,consumed_at) "
                "VALUES(?,?,?,?,?,?)",
                _row(1)[:1] + _row(2)[1:],
            )
        connection.rollback()
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO consumed_authorizations "
                "(authorization_id,nonce,raw_sha256,bindings_sha256,volume_uuid,consumed_at) "
                "VALUES(?,?,?,?,?,?)",
                _row(2)[:1] + _row(1)[1:],
            )


def test_consumer_writer_waits_until_receipt_is_durable(tmp_path, monkeypatch):
    source, marker = _source(tmp_path, rows=[_row()])
    serialization_lock = threading.Lock()
    monkeypatch.setattr(
        migration,
        "_acquire_consume_serialization",
        lambda _fd, *, test_mode: serialization_lock.acquire(timeout=2),
    )
    monkeypatch.setattr(
        migration,
        "_release_consume_serialization",
        lambda _fd, *, test_mode: serialization_lock.release(),
    )
    acquired = threading.Event()
    started = threading.Event()
    writer_errors = []

    def writer():
        started.set()
        try:
            migration._acquire_consume_serialization(-1, test_mode=False)
            acquired.set()
            marker.write_bytes(b"1")
            migration._release_consume_serialization(-1, test_mode=False)
        except Exception as exc:  # captured for assertion in the parent thread
            writer_errors.append(type(exc).__name__)

    writer_thread = None

    def fsync_barrier(_directory):
        nonlocal writer_thread
        if writer_thread is None:
            writer_thread = threading.Thread(target=writer)
            writer_thread.start()
            assert started.wait(timeout=1)
            assert not acquired.wait(timeout=0.05)

    destination = tmp_path / "new-copy.sqlite3"
    receipt = tmp_path / "migration-receipt.json"
    result = migration._migrate_v1_consume_journal(
        source,
        marker,
        destination,
        receipt,
        _test_fsync_directory=fsync_barrier,
    )
    assert result["status"] == "migration_only_not_antirollback_proof"
    assert result["poison_marker_sha256"] == hashlib.sha256(b"0").hexdigest()
    assert json.loads(receipt.read_text(encoding="utf-8")) == result
    assert writer_thread is not None
    writer_thread.join(timeout=2)
    assert not writer_thread.is_alive()
    assert not writer_errors
    assert marker.read_bytes() == b"1"


def test_existing_destination_or_receipt_is_never_overwritten(tmp_path):
    source, marker = _source(tmp_path, rows=[_row()])
    destination, receipt = tmp_path / "new-copy.sqlite3", tmp_path / "migration-receipt.json"
    destination.write_bytes(b"keep-destination")
    receipt.write_bytes(b"keep-receipt")
    with pytest.raises(migration.JournalMigrationError, match="TARGET_ALREADY_EXISTS"):
        migration._migrate_v1_consume_journal(
            source,
            marker,
            destination,
            receipt,
            _test_fsync_directory=lambda _path: None,
        )
    assert destination.read_bytes() == b"keep-destination"
    assert receipt.read_bytes() == b"keep-receipt"


@pytest.mark.parametrize("poison", [b"1", b"", b"00", b"unknown"])
def test_poison_or_unknown_marker_fails_closed(tmp_path, poison):
    source, marker = _source(tmp_path, rows=[_row()], poison=poison)
    destination, receipt = tmp_path / "new-copy.sqlite3", tmp_path / "migration-receipt.json"
    with pytest.raises(migration.JournalMigrationError, match="POISONED_OR_UNKNOWN"):
        migration._migrate_v1_consume_journal(
            source,
            marker,
            destination,
            receipt,
            _test_fsync_directory=lambda _path: None,
        )
    assert not destination.exists() and not receipt.exists()


def test_unknown_schema_object_is_rejected_without_source_mutation(tmp_path):
    source, marker = _source(tmp_path, rows=[_row()], extra_object=True)
    source_bytes = source.read_bytes()
    with pytest.raises(migration.JournalMigrationError, match="SOURCE_SCHEMA_INVALID"):
        migration._migrate_v1_consume_journal(
            source,
            marker,
            tmp_path / "new-copy.sqlite3",
            tmp_path / "migration-receipt.json",
            _test_fsync_directory=lambda _path: None,
        )
    assert source.read_bytes() == source_bytes


def test_bad_row_hash_is_rejected_without_publishing_outputs(tmp_path):
    bad = (*_row()[:2], "not-a-hash", *_row()[3:])
    source, marker = _source(tmp_path, rows=[bad])
    with pytest.raises(migration.JournalMigrationError, match="SOURCE_ROW_INVALID"):
        migration._migrate_v1_consume_journal(
            source,
            marker,
            tmp_path / "new-copy.sqlite3",
            tmp_path / "migration-receipt.json",
            _test_fsync_directory=lambda _path: None,
        )
    assert not (tmp_path / "new-copy.sqlite3").exists()
    assert not (tmp_path / "migration-receipt.json").exists()


def test_receipt_write_failure_leaves_published_output_for_manual_reconciliation(
    tmp_path, monkeypatch
):
    source, marker = _source(tmp_path, rows=[_row()])
    source_bytes = source.read_bytes()
    destination, receipt = tmp_path / "new-copy.sqlite3", tmp_path / "migration-receipt.json"
    original_open = migration.os.open

    def fail_receipt_temp(path, flags, mode=0o777, *, dir_fd=None):
        if "migration-receipt.json.migrate-" in str(path):
            raise OSError("synthetic receipt storage failure")
        if dir_fd is None:
            return original_open(path, flags, mode)
        return original_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(migration.os, "open", fail_receipt_temp)
    with pytest.raises(migration.JournalMigrationError, match="OUTPUT_PUBLISHED_INCOMPLETE"):
        migration._migrate_v1_consume_journal(
            source,
            marker,
            destination,
            receipt,
            _test_fsync_directory=lambda _path: None,
        )
    assert destination.exists() and not receipt.exists()
    assert source.read_bytes() == source_bytes
    with pytest.raises(migration.JournalMigrationError, match="TARGET_ALREADY_EXISTS"):
        migration._migrate_v1_consume_journal(
            source,
            marker,
            destination,
            receipt,
            _test_fsync_directory=lambda _path: None,
        )


def test_v1_header_mismatch_and_source_sidecar_are_rejected(tmp_path):
    source, marker = _source(tmp_path, rows=[_row()])
    connection = sqlite3.connect(source)
    connection.execute("PRAGMA user_version=9")
    connection.commit()
    connection.close()
    with pytest.raises(migration.JournalMigrationError, match="SOURCE_HEADER_INVALID"):
        migration._migrate_v1_consume_journal(
            source,
            marker,
            tmp_path / "new-copy.sqlite3",
            tmp_path / "migration-receipt.json",
            _test_fsync_directory=lambda _path: None,
        )

    second_dir = tmp_path / "second"
    second_dir.mkdir()
    source2, marker2 = _source(second_dir, rows=[_row()])
    Path(f"{source2}-wal").write_bytes(b"pending")
    with pytest.raises(migration.JournalMigrationError, match="SOURCE_SIDECAR_PRESENT"):
        migration._migrate_v1_consume_journal(
            source2,
            marker2,
            second_dir / "new-copy.sqlite3",
            second_dir / "receipt.json",
            _test_fsync_directory=lambda _path: None,
        )
