"""Unaccepted offline copy utility for the A22-N SQLite consume journal.

This module is never imported by the executor or production startup. It reads a
schema-v1 source without modifying it and publishes a separate schema-v1 copy.
It does not migrate schema or include capacity replay state. The resulting
receipt records content hashes; it is not anti-rollback evidence or production
authorization to replace the journal.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import sys
from typing import Any

from a22n_create_authorization import (
    CONSUME_APPLICATION_ID,
    CONSUME_CREATE_SQL as OUTPUT_CREATE_SQL,
    CONSUME_SCHEMA_VERSION as OUTPUT_SCHEMA_VERSION,
    CreateConsumeUnavailable,
    _acquire_consume_serialization,
    _release_consume_serialization,
    _validate_consume_database,
)


V1_SCHEMA_VERSION = 1
V1_APPLICATION_ID = CONSUME_APPLICATION_ID
V1_COLUMNS = (
    "authorization_id",
    "nonce",
    "raw_sha256",
    "bindings_sha256",
    "volume_uuid",
    "consumed_at",
)
V1_CREATE_SQL = (
    "CREATE TABLE consumed_authorizations (authorization_id TEXT NOT NULL PRIMARY KEY, "
    "nonce TEXT NOT NULL UNIQUE, raw_sha256 TEXT NOT NULL, bindings_sha256 TEXT NOT NULL, "
    "volume_uuid TEXT NOT NULL, consumed_at TEXT NOT NULL)"
)
V1_INDEX_NAMES = frozenset(
    {
        "sqlite_autoindex_consumed_authorizations_1",
        "sqlite_autoindex_consumed_authorizations_2",
    }
)
V1_OBJECTS = {
    ("table", "consumed_authorizations", "consumed_authorizations", V1_CREATE_SQL),
    *(("index", name, "consumed_authorizations", None) for name in V1_INDEX_NAMES),
}
HASH_RE = re.compile(r"^[a-f0-9]{64}$")
UUID_RE = re.compile(r"^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$")
MAX_SOURCE_BYTES = 512 * 1024 * 1024
MAX_ROWS = 1_000_000
RECEIPT_SCHEMA = "a22n-consume-journal-migration-receipt-v1"


class JournalMigrationError(ValueError):
    """Stable fail-closed error for offline journal migration."""


def _fail(code: str) -> None:
    raise JournalMigrationError(code)


def _regular_file(path: Path, code: str) -> os.stat_result:
    try:
        info = path.lstat()
    except OSError as exc:
        raise JournalMigrationError(code) from exc
    if path.is_symlink() or not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SOURCE_BYTES:
        _fail(code)
    return info


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, "rb", closefd=True) as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
    except OSError as exc:
        raise JournalMigrationError("A22N_MIGRATION_HASH_READ_FAILED") from exc
    return digest.hexdigest()


def _fsync_file(path: Path) -> None:
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    except OSError as exc:
        raise JournalMigrationError("A22N_MIGRATION_FILE_FSYNC_FAILED") from exc


def _fsync_directory(directory: Path) -> None:
    """Fsync the containing directory; unsupported filesystems fail closed."""
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        descriptor = os.open(directory, flags)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    except OSError as exc:
        raise JournalMigrationError("A22N_MIGRATION_DIRECTORY_FSYNC_UNAVAILABLE") from exc


def _fsync_directory_fd(descriptor: int) -> None:
    try:
        os.fsync(descriptor)
    except OSError as exc:
        raise JournalMigrationError("A22N_MIGRATION_DIRECTORY_FSYNC_UNAVAILABLE") from exc


def _sync_directory(path: Path, descriptor: int | None, callback: Any) -> None:
    """Always perform real pinned-dir fsync on POSIX; callback is only an extra seam."""
    if descriptor is not None:
        _fsync_directory_fd(descriptor)
        if callback is not _fsync_directory:
            callback(path)
        return
    callback(path)


def _open_output_directory(directory: Path, expected: os.stat_result) -> int | None:
    """Pin a private output directory; Windows tests use an injected path adapter."""
    if os.name != "posix":
        return None
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(directory, flags)
        info = os.fstat(descriptor)
        path_info = directory.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o022
            or (info.st_dev, info.st_ino) != (path_info.st_dev, path_info.st_ino)
            or (info.st_dev, info.st_ino) != (expected.st_dev, expected.st_ino)
        ):
            os.close(descriptor)
            _fail("A22N_MIGRATION_OUTPUT_DIRECTORY_INVALID")
        return descriptor
    except JournalMigrationError:
        raise
    except OSError as exc:
        raise JournalMigrationError("A22N_MIGRATION_OUTPUT_DIRECTORY_INVALID") from exc


def _verify_output_directory(directory: Path, descriptor: int | None) -> None:
    if descriptor is None:
        return
    try:
        pinned = os.fstat(descriptor)
        current = directory.lstat()
        if (pinned.st_dev, pinned.st_ino) != (current.st_dev, current.st_ino):
            _fail("A22N_MIGRATION_OUTPUT_DIRECTORY_CHANGED")
    except OSError as exc:
        raise JournalMigrationError("A22N_MIGRATION_OUTPUT_DIRECTORY_CHANGED") from exc


def _source_sidecars_absent(source: Path) -> None:
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(f"{source}{suffix}")
        if sidecar.exists() or sidecar.is_symlink():
            _fail("A22N_MIGRATION_SOURCE_SIDECAR_PRESENT")


def _acquire_migration_source_lock(source: Path, expected: os.stat_result) -> int:
    """Hold the consumer's flock on this exact journal inode until receipt durability."""
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor: int | None = None
    locked = False
    try:
        descriptor = os.open(source, flags)
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or (info.st_dev, info.st_ino) != (
            expected.st_dev,
            expected.st_ino,
        ):
            _fail("A22N_MIGRATION_SOURCE_CHANGED")
        _acquire_consume_serialization(descriptor, test_mode=False)
        locked = True
        current = source.lstat()
        if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
            _fail("A22N_MIGRATION_SOURCE_CHANGED")
        return descriptor
    except (JournalMigrationError, CreateConsumeUnavailable, OSError) as exc:
        if descriptor is not None:
            try:
                if locked:
                    _release_consume_serialization(descriptor, test_mode=False)
            finally:
                os.close(descriptor)
        if isinstance(exc, JournalMigrationError):
            raise
        if isinstance(exc, CreateConsumeUnavailable):
            raise JournalMigrationError("A22N_MIGRATION_SOURCE_LOCK_UNAVAILABLE") from exc
        raise JournalMigrationError("A22N_MIGRATION_SOURCE_LOCK_UNAVAILABLE") from exc


def _release_migration_source_lock(descriptor: int) -> None:
    _release_consume_serialization(descriptor, test_mode=False)
    os.close(descriptor)


def _open_poison_marker(path: Path, directory_fd: int | None) -> int:
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = (
            os.open(path.name, flags, dir_fd=directory_fd)
            if directory_fd is not None
            else os.open(path, flags)
        )
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            os.close(descriptor)
            _fail("A22N_MIGRATION_POISON_MARKER_INVALID")
        if info.st_size != 1:
            os.close(descriptor)
            _fail("A22N_MIGRATION_POISONED_OR_UNKNOWN")
        if os.name == "posix" and (info.st_uid != os.geteuid() or info.st_mode & 0o077):
            os.close(descriptor)
            _fail("A22N_MIGRATION_POISON_MARKER_INVALID")
        return descriptor
    except JournalMigrationError:
        raise
    except OSError as exc:
        raise JournalMigrationError("A22N_MIGRATION_POISON_MARKER_UNAVAILABLE") from exc


def _validate_poison_marker(
    path: Path,
    descriptor: int,
    directory_fd: int | None,
) -> tuple[tuple[int, ...], str]:
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode) or before.st_size != 1 or before.st_nlink != 1:
            _fail("A22N_MIGRATION_POISON_MARKER_INVALID")
        if os.name == "posix" and (before.st_uid != os.geteuid() or before.st_mode & 0o077):
            _fail("A22N_MIGRATION_POISON_MARKER_INVALID")
        os.lseek(descriptor, 0, os.SEEK_SET)
        raw = os.read(descriptor, 2)
        after = os.fstat(descriptor)
        path_info = (
            os.stat(path.name, dir_fd=directory_fd, follow_symlinks=False)
            if directory_fd is not None
            else path.lstat()
        )
        identity = (
            before.st_dev,
            before.st_ino,
            before.st_size,
            before.st_mtime_ns,
            before.st_mode,
            before.st_uid,
            before.st_nlink,
        )
        after_identity = (
            after.st_dev,
            after.st_ino,
            after.st_size,
            after.st_mtime_ns,
            after.st_mode,
            after.st_uid,
            after.st_nlink,
        )
        path_identity = (path_info.st_dev, path_info.st_ino)
        if identity != after_identity or path_identity != (before.st_dev, before.st_ino):
            _fail("A22N_MIGRATION_POISON_MARKER_CHANGED")
        if raw != b"0":
            _fail("A22N_MIGRATION_POISONED_OR_UNKNOWN")
        return identity, hashlib.sha256(raw).hexdigest()
    except JournalMigrationError:
        raise
    except OSError as exc:
        raise JournalMigrationError("A22N_MIGRATION_POISON_MARKER_UNAVAILABLE") from exc


def _validate_v1_database(connection: sqlite3.Connection) -> list[tuple[str, ...]]:
    try:
        if (
            connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
            or connection.execute("PRAGMA application_id").fetchone() != (V1_APPLICATION_ID,)
            or connection.execute("PRAGMA user_version").fetchone() != (V1_SCHEMA_VERSION,)
            or connection.execute("PRAGMA journal_mode").fetchone() != ("delete",)
        ):
            _fail("A22N_MIGRATION_SOURCE_HEADER_INVALID")
        objects = set(
            connection.execute(
                "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name",
            ).fetchall()
        )
        if objects != V1_OBJECTS:
            _fail("A22N_MIGRATION_SOURCE_SCHEMA_INVALID")
        columns = tuple(
            row[1] for row in connection.execute("PRAGMA table_info(consumed_authorizations)")
        )
        if columns != V1_COLUMNS:
            _fail("A22N_MIGRATION_SOURCE_SCHEMA_INVALID")
        indexes = {
            row[1] for row in connection.execute("PRAGMA index_list(consumed_authorizations)")
        }
        if indexes != V1_INDEX_NAMES:
            _fail("A22N_MIGRATION_SOURCE_SCHEMA_INVALID")
        count = connection.execute("SELECT COUNT(*) FROM consumed_authorizations").fetchone()[0]
        if count > MAX_ROWS:
            _fail("A22N_MIGRATION_ROW_LIMIT")
        rows = connection.execute(
            "SELECT authorization_id,nonce,raw_sha256,bindings_sha256,volume_uuid,consumed_at "
            "FROM consumed_authorizations ORDER BY authorization_id",
        ).fetchall()
        if len(rows) != count:
            _fail("A22N_MIGRATION_SOURCE_ROWS_INCOMPLETE")
        ids: set[str] = set()
        nonces: set[str] = set()
        for row in rows:
            if len(row) != 6 or any(not isinstance(value, str) or not value for value in row):
                _fail("A22N_MIGRATION_SOURCE_ROW_INVALID")
            authorization_id, nonce, raw_hash, binding_hash, volume_uuid, consumed_at = row
            try:
                from uuid import UUID

                UUID(authorization_id)
            except (ValueError, TypeError, AttributeError) as exc:
                raise JournalMigrationError("A22N_MIGRATION_SOURCE_ROW_INVALID") from exc
            if (
                len(authorization_id) > 128
                or re.fullmatch(r"[A-Za-z0-9_-]{32,128}", nonce) is None
                or authorization_id in ids
                or nonce in nonces
                or not HASH_RE.fullmatch(raw_hash)
                or not HASH_RE.fullmatch(binding_hash)
                or not UUID_RE.fullmatch(volume_uuid)
            ):
                _fail("A22N_MIGRATION_SOURCE_ROW_INVALID")
            try:
                timestamp = datetime.fromisoformat(consumed_at.removesuffix("Z") + "+00:00")
            except ValueError as exc:
                raise JournalMigrationError("A22N_MIGRATION_SOURCE_ROW_INVALID") from exc
            if (
                not consumed_at.endswith("Z")
                or timestamp.tzinfo != timezone.utc
                or timestamp.isoformat().replace("+00:00", "Z") != consumed_at
            ):
                _fail("A22N_MIGRATION_SOURCE_ROW_INVALID")
            ids.add(authorization_id)
            nonces.add(nonce)
        return [tuple(row) for row in rows]
    except JournalMigrationError:
        raise
    except sqlite3.DatabaseError as exc:
        raise JournalMigrationError("A22N_MIGRATION_SOURCE_INVALID") from exc


def _open_v1_readonly(source: Path, source_fd: int | None = None) -> sqlite3.Connection:
    if source_fd is not None and os.name == "posix":
        pinned = Path(f"/proc/self/fd/{source_fd}")
        try:
            opened = os.stat(pinned)
            locked = os.fstat(source_fd)
        except OSError as exc:
            raise JournalMigrationError("A22N_MIGRATION_SOURCE_OPEN_FAILED") from exc
        if (opened.st_dev, opened.st_ino) != (locked.st_dev, locked.st_ino):
            _fail("A22N_MIGRATION_SOURCE_CHANGED")
        uri = pinned.as_uri() + "?mode=ro"
    else:
        uri = source.resolve(strict=True).as_uri() + "?mode=ro"
    try:
        connection = sqlite3.connect(uri, uri=True, timeout=1.0, isolation_level=None)
        connection.execute("PRAGMA query_only=ON")
        connection.execute("BEGIN")
        return connection
    except (OSError, sqlite3.DatabaseError) as exc:
        raise JournalMigrationError("A22N_MIGRATION_SOURCE_OPEN_FAILED") from exc


def _init_output_copy(path: Path, rows: list[tuple[str, ...]]) -> None:
    connection = None
    try:
        connection = sqlite3.connect(path, timeout=1.0, isolation_level=None)
        mode = connection.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
        connection.execute("PRAGMA synchronous=EXTRA")
        connection.execute("PRAGMA trusted_schema=OFF")
        if mode != "delete" or connection.execute("PRAGMA synchronous").fetchone() != (3,):
            _fail("A22N_MIGRATION_TARGET_DURABILITY_UNAVAILABLE")
        connection.execute(f"PRAGMA application_id={CONSUME_APPLICATION_ID}")
        connection.execute(f"PRAGMA user_version={OUTPUT_SCHEMA_VERSION}")
        connection.execute(OUTPUT_CREATE_SQL)
        connection.execute("BEGIN IMMEDIATE")
        connection.executemany(
            "INSERT INTO consumed_authorizations "
            "(authorization_id,nonce,raw_sha256,bindings_sha256,volume_uuid,consumed_at) "
            "VALUES(?,?,?,?,?,?)",
            rows,
        )
        connection.commit()
        _validate_consume_database(connection)
    except JournalMigrationError:
        if connection is not None and connection.in_transaction:
            connection.rollback()
        raise
    except (sqlite3.DatabaseError, OSError) as exc:
        if connection is not None and connection.in_transaction:
            connection.rollback()
        raise JournalMigrationError("A22N_MIGRATION_TARGET_WRITE_FAILED") from exc
    finally:
        if connection is not None:
            connection.close()


def _read_output_rows(path: Path) -> list[tuple[str, ...]]:
    try:
        connection = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True)
        try:
            _validate_consume_database(connection)
            return [
                tuple(row)
                for row in connection.execute(
                    "SELECT authorization_id,nonce,raw_sha256,bindings_sha256,volume_uuid,consumed_at "
                    "FROM consumed_authorizations ORDER BY authorization_id",
                )
            ]
        finally:
            connection.close()
    except (OSError, sqlite3.DatabaseError) as exc:
        raise JournalMigrationError("A22N_MIGRATION_TARGET_READBACK_FAILED") from exc


def _publish_no_replace(
    temp_path: Path,
    destination: Path,
    *,
    sync_directory=_fsync_directory,
    directory_fd: int | None = None,
    temp_name: str | None = None,
    destination_name: str | None = None,
) -> None:
    if destination.exists() or destination.is_symlink():
        _fail("A22N_MIGRATION_TARGET_ALREADY_EXISTS")
    try:
        if directory_fd is not None and temp_name is not None and destination_name is not None:
            os.link(
                temp_name,
                destination_name,
                src_dir_fd=directory_fd,
                dst_dir_fd=directory_fd,
                follow_symlinks=False,
            )
        else:
            os.link(temp_path, destination, follow_symlinks=False)
    except FileExistsError as exc:
        raise JournalMigrationError("A22N_MIGRATION_TARGET_ALREADY_EXISTS") from exc
    except OSError as exc:
        raise JournalMigrationError("A22N_MIGRATION_ATOMIC_PUBLISH_FAILED") from exc
    try:
        _sync_directory(destination.parent, directory_fd, sync_directory)
    except JournalMigrationError as exc:
        raise JournalMigrationError("A22N_MIGRATION_OUTPUT_PUBLISHED_DURABILITY_UNKNOWN") from exc
    try:
        if directory_fd is not None and temp_name is not None:
            os.unlink(temp_name, dir_fd=directory_fd)
        else:
            temp_path.unlink()
    except OSError as exc:
        raise JournalMigrationError("A22N_MIGRATION_TEMP_CLEANUP_FAILED") from exc
    try:
        _sync_directory(destination.parent, directory_fd, sync_directory)
    except JournalMigrationError as exc:
        raise JournalMigrationError("A22N_MIGRATION_OUTPUT_PUBLISHED_DURABILITY_UNKNOWN") from exc


def _migrate_v1_consume_journal(
    source_path: Path,
    poison_marker_path: Path,
    destination_path: Path,
    receipt_path: Path,
    *,
    _test_fsync_directory: Any = None,
) -> dict[str, Any]:
    """Copy validated v1 history to a new schema-v1 path; never modify source."""
    source = Path(source_path)
    poison = Path(poison_marker_path)
    destination = Path(destination_path)
    receipt_file = Path(receipt_path)
    if not all(path.is_absolute() for path in (source, poison, destination, receipt_file)):
        _fail("A22N_MIGRATION_PATH_MUST_BE_ABSOLUTE")
    source_info = _regular_file(source, "A22N_MIGRATION_SOURCE_INVALID")
    try:
        source_resolved = source.resolve(strict=True)
        destination_resolved = destination.resolve(strict=False)
        receipt_resolved = receipt_file.resolve(strict=False)
        parent_info = destination.parent.lstat()
        parent_resolved = destination.parent.resolve(strict=True)
        input_parent_info = source.parent.lstat()
        input_parent_resolved = source.parent.resolve(strict=True)
    except OSError as exc:
        raise JournalMigrationError("A22N_MIGRATION_PATH_UNAVAILABLE") from exc
    if source_resolved in {destination_resolved, receipt_resolved}:
        _fail("A22N_MIGRATION_SOURCE_MUST_REMAIN_UNCHANGED")
    if poison.parent != source.parent or input_parent_resolved != source.parent:
        _fail("A22N_MIGRATION_POISON_MARKER_DIRECTORY_INVALID")
    if destination == receipt_file or destination.parent != receipt_file.parent:
        _fail("A22N_MIGRATION_OUTPUT_PATHS_INVALID")
    if (
        not stat.S_ISDIR(parent_info.st_mode)
        or destination.parent.is_symlink()
        or parent_resolved != destination.parent
        or (
            os.name == "posix"
            and (parent_info.st_uid != os.geteuid() or parent_info.st_mode & 0o022)
        )
    ):
        _fail("A22N_MIGRATION_OUTPUT_DIRECTORY_INVALID")
    if (
        destination.exists()
        or destination.is_symlink()
        or receipt_file.exists()
        or receipt_file.is_symlink()
    ):
        _fail("A22N_MIGRATION_TARGET_ALREADY_EXISTS")
    _source_sidecars_absent(source)
    sync_directory = _test_fsync_directory or _fsync_directory
    temp_path = destination.parent / f".{destination.name}.migrate-{secrets.token_hex(16)}.tmp"
    receipt_temp: Path | None = None
    created_temp = False
    published = False
    receipt_complete = False
    connection = None
    source_lock_fd: int | None = None
    input_dir_fd: int | None = None
    poison_fd: int | None = None
    output_dir_fd: int | None = None
    temp_name = f".{destination.name}.migrate-{secrets.token_hex(16)}.tmp"
    receipt_temp_name = f".{receipt_file.name}.migrate-{secrets.token_hex(16)}.tmp"
    try:
        source_lock_fd = _acquire_migration_source_lock(source, source_info)
        input_dir_fd = _open_output_directory(source.parent, input_parent_info)
        _verify_output_directory(source.parent, input_dir_fd)
        poison_fd = _open_poison_marker(poison, input_dir_fd)
        poison_identity, poison_sha256 = _validate_poison_marker(
            poison,
            poison_fd,
            input_dir_fd,
        )
        source_sha256 = _hash_file(source)
        output_dir_fd = _open_output_directory(destination.parent, parent_info)
        _verify_output_directory(destination.parent, output_dir_fd)
        pinned_destination = (
            Path(f"/proc/self/fd/{output_dir_fd}/{destination.name}")
            if output_dir_fd is not None
            else destination
        )
        # Pin the source snapshot and hold the same flock as consume through receipt fsync.
        connection = _open_v1_readonly(source, source_lock_fd)
        rows = _validate_v1_database(connection)
        _source_sidecars_absent(source)
        if _hash_file(source) != source_sha256:
            _fail("A22N_MIGRATION_SOURCE_CHANGED")
        current_source = source.lstat()
        if (
            current_source.st_dev,
            current_source.st_ino,
            current_source.st_size,
            current_source.st_mtime_ns,
        ) != (
            source_info.st_dev,
            source_info.st_ino,
            source_info.st_size,
            source_info.st_mtime_ns,
        ):
            _fail("A22N_MIGRATION_SOURCE_CHANGED")
        if _validate_poison_marker(poison, poison_fd, input_dir_fd) != (
            poison_identity,
            poison_sha256,
        ):
            _fail("A22N_MIGRATION_POISON_MARKER_CHANGED")
        flags = (
            os.O_CREAT
            | os.O_EXCL
            | os.O_RDWR
            | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
        )
        if output_dir_fd is not None:
            temp_path = Path(f"/proc/self/fd/{output_dir_fd}/{temp_name}")
            descriptor = os.open(temp_name, flags, 0o600, dir_fd=output_dir_fd)
        else:
            descriptor = os.open(temp_path, flags, 0o600)
        os.close(descriptor)
        created_temp = True
        _init_output_copy(temp_path, rows)
        _fsync_file(temp_path)
        output_sha256 = _hash_file(temp_path)
        output_rows = _read_output_rows(temp_path)
        if output_rows != rows or _hash_file(temp_path) != output_sha256:
            _fail("A22N_MIGRATION_TARGET_READBACK_MISMATCH")
        _verify_output_directory(destination.parent, output_dir_fd)
        _publish_no_replace(
            temp_path,
            destination,
            sync_directory=sync_directory,
            directory_fd=output_dir_fd,
            temp_name=temp_name,
            destination_name=destination.name,
        )
        created_temp = False
        published = True
        if (
            _hash_file(pinned_destination) != output_sha256
            or _read_output_rows(pinned_destination) != rows
        ):
            _fail("A22N_MIGRATION_PUBLISHED_READBACK_MISMATCH")
        if _hash_file(source) != source_sha256:
            _fail("A22N_MIGRATION_SOURCE_CHANGED")
        if _validate_poison_marker(poison, poison_fd, input_dir_fd) != (
            poison_identity,
            poison_sha256,
        ):
            _fail("A22N_MIGRATION_POISON_MARKER_CHANGED")
        _verify_output_directory(destination.parent, output_dir_fd)
        current_source = source.lstat()
        lock_identity = os.fstat(source_lock_fd)
        if (current_source.st_dev, current_source.st_ino) != (
            lock_identity.st_dev,
            lock_identity.st_ino,
        ) or (current_source.st_dev, current_source.st_ino) != (
            source_info.st_dev,
            source_info.st_ino,
        ):
            _fail("A22N_MIGRATION_SOURCE_CHANGED")
        receipt = {
            "schema": RECEIPT_SCHEMA,
            "status": "migration_only_not_antirollback_proof",
            "source_sha256": source_sha256,
            "poison_marker_sha256": poison_sha256,
            "poison_marker_file_identity": {
                "device": poison_identity[0],
                "inode": poison_identity[1],
            },
            "output_sha256": output_sha256,
            "row_count": len(rows),
            "source_schema_version": V1_SCHEMA_VERSION,
            "output_schema_version": OUTPUT_SCHEMA_VERSION,
            "created_at": datetime.now(timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z"),
        }
        raw_receipt = (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n").encode(
            "utf-8"
        )
        receipt_temp = (
            Path(f"/proc/self/fd/{output_dir_fd}/{receipt_temp_name}")
            if output_dir_fd is not None
            else receipt_file.parent / receipt_temp_name
        )
        receipt_fd = (
            os.open(receipt_temp_name, flags, 0o600, dir_fd=output_dir_fd)
            if output_dir_fd is not None
            else os.open(receipt_temp, flags, 0o600)
        )
        with os.fdopen(receipt_fd, "wb") as stream:
            stream.write(raw_receipt)
            stream.flush()
            os.fsync(stream.fileno())
        if receipt_file.exists() or receipt_file.is_symlink():
            _fail("A22N_MIGRATION_RECEIPT_ALREADY_EXISTS")
        try:
            _verify_output_directory(destination.parent, output_dir_fd)
            if output_dir_fd is not None:
                os.link(
                    receipt_temp_name,
                    receipt_file.name,
                    src_dir_fd=output_dir_fd,
                    dst_dir_fd=output_dir_fd,
                    follow_symlinks=False,
                )
            else:
                os.link(receipt_temp, receipt_file, follow_symlinks=False)
        except FileExistsError as exc:
            raise JournalMigrationError(
                "A22N_MIGRATION_OUTPUT_PUBLISHED_RECEIPT_ALREADY_EXISTS"
            ) from exc
        except OSError as exc:
            raise JournalMigrationError(
                "A22N_MIGRATION_OUTPUT_PUBLISHED_RECEIPT_PUBLISH_FAILED"
            ) from exc
        try:
            _sync_directory(receipt_file.parent, output_dir_fd, sync_directory)
        except JournalMigrationError as exc:
            raise JournalMigrationError(
                "A22N_MIGRATION_OUTPUT_PUBLISHED_RECEIPT_DURABILITY_UNKNOWN"
            ) from exc
        if output_dir_fd is not None:
            os.unlink(receipt_temp_name, dir_fd=output_dir_fd)
        else:
            receipt_temp.unlink()
        try:
            _sync_directory(receipt_file.parent, output_dir_fd, sync_directory)
        except JournalMigrationError as exc:
            raise JournalMigrationError(
                "A22N_MIGRATION_OUTPUT_PUBLISHED_RECEIPT_DURABILITY_UNKNOWN"
            ) from exc
        receipt_complete = True
        return receipt
    except JournalMigrationError as exc:
        if (
            published
            and not receipt_complete
            and not str(exc).startswith("A22N_MIGRATION_OUTPUT_PUBLISHED")
        ):
            raise JournalMigrationError("A22N_MIGRATION_OUTPUT_PUBLISHED_INCOMPLETE") from exc
        raise
    except (OSError, sqlite3.DatabaseError) as exc:
        code = (
            "A22N_MIGRATION_OUTPUT_PUBLISHED_INCOMPLETE" if published else "A22N_MIGRATION_FAILED"
        )
        raise JournalMigrationError(code) from exc
    finally:
        try:
            if connection is not None:
                connection.close()
        finally:
            try:
                if poison_fd is not None:
                    os.close(poison_fd)
                if input_dir_fd is not None:
                    os.close(input_dir_fd)
            finally:
                if source_lock_fd is not None:
                    _release_migration_source_lock(source_lock_fd)
        if created_temp and not published:
            try:
                if output_dir_fd is not None:
                    os.unlink(temp_name, dir_fd=output_dir_fd)
                else:
                    temp_path.unlink(missing_ok=True)
            except OSError:
                pass
        if receipt_temp is not None:
            try:
                if output_dir_fd is not None:
                    os.unlink(receipt_temp_name, dir_fd=output_dir_fd)
                else:
                    receipt_temp.unlink(missing_ok=True)
            except OSError:
                pass
        if output_dir_fd is not None:
            os.close(output_dir_fd)


def migrate_v1_consume_journal(
    source_path: Path,
    poison_marker_path: Path,
    destination_path: Path,
    receipt_path: Path,
) -> dict[str, Any]:
    """Production entry point: only real durability operations, no test seams."""
    return _migrate_v1_consume_journal(
        source_path,
        poison_marker_path,
        destination_path,
        receipt_path,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--poison-marker", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        result = migrate_v1_consume_journal(
            args.source,
            args.poison_marker,
            args.destination,
            args.receipt,
        )
    except JournalMigrationError as exc:
        print(json.dumps({"status": "rejected", "reason": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
