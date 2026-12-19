"""Atomic durable replay-state consume for verified A22-N capacity receipts.

This separate versioned ledger is not the create-authorization consume ledger.
It stores evidence replay state only and always returns the verifier's
``verified_not_authorized`` result. It has no observer, network, Docker, or
executor integration.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
import sqlite3
import stat
from typing import Any, Mapping

from a22n_capacity_challenge import (
    _validate_schema,
    verify_capacity_challenge_receipt,
)
from a22n_capacity_receipt_v3 import (
    RECEIPT_SCHEMA_V3,
    verify_capacity_challenge_receipt_v3,
)
from a22n_create_authorization import canonical_bytes, parse_authorization_json


REPLAY_SCHEMA_VERSION = 1
REPLAY_APPLICATION_ID = 0x41324352  # A2CR
MAX_REPLAY_RECEIPTS = 100_000
MAX_REPLAY_SCOPES = 256
REPLAY_PRIVATE_DIRECTORY = Path("/srv/max-postiz-e1/a22n-capacity-replay-v1")
REPLAY_DATABASE_PATH = REPLAY_PRIVATE_DIRECTORY / "replay.sqlite3"
REPLAY_COLUMNS = (
    "nonce", "semantic_receipt_sha256", "canonical_envelope_sha256",
    "raw_envelope_sha256", "request_id", "observer_id", "key_id",
    "sequence", "consumed_at",
)
REPLAY_CREATE_SQL = (
    "CREATE TABLE consumed_capacity_receipts ("
    "nonce TEXT NOT NULL PRIMARY KEY, "
    "semantic_receipt_sha256 TEXT NOT NULL UNIQUE, "
    "canonical_envelope_sha256 TEXT NOT NULL UNIQUE, "
    "raw_envelope_sha256 TEXT NOT NULL, "
    "request_id TEXT NOT NULL UNIQUE, "
    "observer_id TEXT NOT NULL, key_id TEXT NOT NULL, "
    "sequence INTEGER NOT NULL CHECK(sequence > 0), "
    "consumed_at TEXT NOT NULL, UNIQUE(observer_id,key_id,sequence)) STRICT"
)
REPLAY_SEQUENCE_CREATE_SQL = (
    "CREATE TABLE observer_key_sequences ("
    "observer_id TEXT NOT NULL, key_id TEXT NOT NULL, "
    "last_sequence INTEGER NOT NULL CHECK(last_sequence > 0), "
    "request_id TEXT NOT NULL, PRIMARY KEY(observer_id, key_id)) STRICT"
)
REPLAY_INDEX_NAMES = frozenset({
    "sqlite_autoindex_consumed_capacity_receipts_1",
    "sqlite_autoindex_consumed_capacity_receipts_2",
    "sqlite_autoindex_consumed_capacity_receipts_3",
    "sqlite_autoindex_consumed_capacity_receipts_4",
    "sqlite_autoindex_consumed_capacity_receipts_5",
})
REPLAY_SEQUENCE_INDEX_NAMES = frozenset({"sqlite_autoindex_observer_key_sequences_1"})
_HASH_RE = re.compile(r"^[a-f0-9]{64}$")


class CapacityReplayUnavailable(ValueError):
    """Stable fail-closed rejection of replay-state persistence."""


def _fail(code: str) -> None:
    raise CapacityReplayUnavailable(code)


def _validate_database(connection: sqlite3.Connection) -> None:
    try:
        if (connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                or connection.execute("PRAGMA application_id").fetchone() != (REPLAY_APPLICATION_ID,)
                or connection.execute("PRAGMA user_version").fetchone() != (REPLAY_SCHEMA_VERSION,)):
            _fail("A22N_CAPACITY_REPLAY_CORRUPT")
        objects = connection.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name",
        ).fetchall()
        expected_objects = {
            ("table", "consumed_capacity_receipts", "consumed_capacity_receipts", REPLAY_CREATE_SQL),
            ("table", "observer_key_sequences", "observer_key_sequences", REPLAY_SEQUENCE_CREATE_SQL),
            *(("index", name, "consumed_capacity_receipts", None)
              for name in REPLAY_INDEX_NAMES),
            *(("index", name, "observer_key_sequences", None)
              for name in REPLAY_SEQUENCE_INDEX_NAMES),
        }
        if set(objects) != expected_objects or len(objects) != len(expected_objects):
            _fail("A22N_CAPACITY_REPLAY_CORRUPT")
        columns = tuple(row[1] for row in connection.execute(
            "PRAGMA table_info(consumed_capacity_receipts)",
        ))
        seq_columns = tuple(row[1] for row in connection.execute(
            "PRAGMA table_info(observer_key_sequences)",
        ))
        if columns != REPLAY_COLUMNS or seq_columns != (
            "observer_id", "key_id", "last_sequence", "request_id",
        ):
            _fail("A22N_CAPACITY_REPLAY_CORRUPT")
        indexes = {row[1] for row in connection.execute(
            "PRAGMA index_list(consumed_capacity_receipts)",
        )}
        sequence_indexes = {row[1] for row in connection.execute(
            "PRAGMA index_list(observer_key_sequences)",
        )}
        if indexes != REPLAY_INDEX_NAMES or sequence_indexes != REPLAY_SEQUENCE_INDEX_NAMES:
            _fail("A22N_CAPACITY_REPLAY_CORRUPT")
        receipt_count = connection.execute(
            "SELECT count(*) FROM consumed_capacity_receipts",
        ).fetchone()[0]
        scope_count = connection.execute(
            "SELECT count(*) FROM observer_key_sequences",
        ).fetchone()[0]
        if receipt_count > MAX_REPLAY_RECEIPTS or scope_count > MAX_REPLAY_SCOPES:
            _fail("A22N_CAPACITY_REPLAY_LEDGER_CAPACITY")
        latest = connection.execute(
            "SELECT receipt.observer_id,receipt.key_id,receipt.sequence,receipt.request_id "
            "FROM consumed_capacity_receipts AS receipt "
            "JOIN (SELECT observer_id,key_id,MAX(sequence) AS sequence "
            "FROM consumed_capacity_receipts GROUP BY observer_id,key_id) AS latest "
            "ON receipt.observer_id=latest.observer_id AND receipt.key_id=latest.key_id "
            "AND receipt.sequence=latest.sequence "
            "ORDER BY receipt.observer_id,receipt.key_id",
        ).fetchall()
        stored_latest = connection.execute(
            "SELECT observer_id,key_id,last_sequence,request_id "
            "FROM observer_key_sequences ORDER BY observer_id,key_id",
        ).fetchall()
        if latest != stored_latest:
            _fail("A22N_CAPACITY_REPLAY_CORRUPT")
    except CapacityReplayUnavailable:
        raise
    except sqlite3.DatabaseError as exc:
        raise CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_CORRUPT") from exc


def _open_database(path: Path, *, test_mode: bool) -> tuple[sqlite3.Connection, tuple[int, int, int, int]]:
    connection = None
    try:
        if not path.is_absolute() or path.is_symlink():
            _fail("A22N_CAPACITY_REPLAY_PATH_INVALID")
        parent = path.parent
        parent_info = parent.lstat()
        file_info = path.lstat()
        if (not stat.S_ISDIR(parent_info.st_mode) or not stat.S_ISREG(file_info.st_mode)
                or parent.resolve(strict=True) != parent
                or (not test_mode and (
                    parent_info.st_uid != 0 or parent_info.st_mode & 0o077
                    or file_info.st_uid != 0 or file_info.st_mode & 0o077
                    or file_info.st_nlink != 1 or parent_info.st_dev != file_info.st_dev
                ))):
            _fail("A22N_CAPACITY_REPLAY_PATH_INVALID")
        opened_identity = (parent_info.st_dev, parent_info.st_ino, file_info.st_dev, file_info.st_ino)
        connection = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=rw", uri=True,
                                     timeout=2.0, isolation_level=None)
        current_parent = parent.lstat()
        current_file = path.lstat()
        current_identity = (
            current_parent.st_dev, current_parent.st_ino,
            current_file.st_dev, current_file.st_ino,
        )
        if current_identity != opened_identity or not stat.S_ISREG(current_file.st_mode):
            _fail("A22N_CAPACITY_REPLAY_PATH_REPLACED")
        journal_mode = connection.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
        connection.execute("PRAGMA synchronous=EXTRA")
        synchronous = connection.execute("PRAGMA synchronous").fetchone()[0]
        connection.execute("PRAGMA trusted_schema=OFF")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=2000")
        if str(journal_mode).lower() != "delete" or synchronous != 3:
            connection.close()
            _fail("A22N_CAPACITY_REPLAY_DURABILITY_UNAVAILABLE")
        return connection, opened_identity
    except CapacityReplayUnavailable:
        if connection is not None:
            connection.close()
        raise
    except sqlite3.DatabaseError as exc:
        if connection is not None:
            connection.close()
        raise CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_CORRUPT") from exc
    except (OSError, ValueError) as exc:
        if connection is not None:
            connection.close()
        raise CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_UNAVAILABLE") from exc


def _require_path_identity(path: Path, expected: tuple[int, int, int, int]) -> None:
    """Reject path replacement during one consume attempt."""
    try:
        parent_info = path.parent.lstat()
        file_info = path.lstat()
        actual = (parent_info.st_dev, parent_info.st_ino, file_info.st_dev, file_info.st_ino)
        if (actual != expected or not stat.S_ISDIR(parent_info.st_mode)
                or not stat.S_ISREG(file_info.st_mode)):
            _fail("A22N_CAPACITY_REPLAY_PATH_REPLACED")
    except CapacityReplayUnavailable:
        raise
    except OSError as exc:
        raise CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_PATH_REPLACED") from exc


def _replay_snapshots(connection: sqlite3.Connection, observer_id: str, key_id: str,
                      nonce: str, envelope_sha256: str
                      ) -> tuple[int, frozenset[str], frozenset[str]]:
    """Return sequence and membership snapshots for this one candidate only.

    The verifier checks only the supplied challenge nonce and canonical receipt
    digest. Query their existing UNIQUE indexes directly instead of loading the
    full replay ledger into Python sets on every consume.
    """
    row = connection.execute(
        "SELECT last_sequence FROM observer_key_sequences WHERE observer_id=? AND key_id=?",
        (observer_id, key_id),
    ).fetchone()
    sequence = row[0] if row else 0
    nonce_used = connection.execute(
        "SELECT 1 FROM consumed_capacity_receipts WHERE nonce=?",
        (nonce,),
    ).fetchone() is not None
    envelope_hash_used = connection.execute(
        "SELECT 1 FROM consumed_capacity_receipts WHERE canonical_envelope_sha256=?",
        (envelope_sha256,),
    ).fetchone() is not None
    nonces = frozenset({nonce}) if nonce_used else frozenset()
    envelope_hashes = frozenset({envelope_sha256}) if envelope_hash_used else frozenset()
    return sequence, nonces, envelope_hashes


def _reconcile_commit(path: Path, *, expected_row: tuple[Any, ...], observer_id: str,
                      key_id: str, sequence: int, test_mode: bool,
                      path_identity: tuple[int, int, int, int]) -> str:
    """Resolve a lost commit acknowledgement from a fresh SQLite connection."""
    connection = None
    try:
        connection, opened_identity = _open_database(path, test_mode=test_mode)
        if opened_identity != path_identity:
            return "unknown"
        _require_path_identity(path, path_identity)
        _validate_database(connection)
        nonce = expected_row[0]
        row = connection.execute(
            "SELECT nonce, semantic_receipt_sha256, canonical_envelope_sha256, raw_envelope_sha256, "
            "request_id, observer_id, key_id, sequence FROM consumed_capacity_receipts WHERE nonce=?",
            (nonce,),
        ).fetchone()
        current = connection.execute(
            "SELECT last_sequence FROM observer_key_sequences WHERE observer_id=? AND key_id=?",
            (observer_id, key_id),
        ).fetchone()
        if row == expected_row and current is not None and current[0] >= sequence:
            _require_path_identity(path, path_identity)
            return "committed"
        if row is None and (current is None or current[0] < sequence):
            _require_path_identity(path, path_identity)
            return "not_committed"
        return "unknown"
    except (CapacityReplayUnavailable, sqlite3.DatabaseError, OSError):
        return "unknown"
    finally:
        if connection is not None:
            connection.close()


def _consume(raw_challenge: bytes, raw_receipt: bytes, *, replay_path: Path,
             verifier_args: Mapping[str, Any], test_mode: bool = False,
             before_commit_for_test: Any = None, commit_for_test: Any = None) -> dict[str, Any]:
    if not isinstance(raw_receipt, bytes) or not isinstance(raw_challenge, bytes):
        _fail("A22N_CAPACITY_REPLAY_BYTES_REQUIRED")
    connection, path_identity = _open_database(replay_path, test_mode=test_mode)
    commit_attempted = False
    committed_result = None
    expected_row = None
    observer_id = key_id = None
    sequence = None
    try:
        _validate_database(connection)
        connection.execute("BEGIN IMMEDIATE")
        try:
            parsed_envelope = parse_authorization_json(raw_receipt, max_bytes=256 * 1024)
        except ValueError as exc:
            raise CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_RECEIPT_INVALID") from exc
        parsed_payload = parsed_envelope.get("payload") if isinstance(parsed_envelope, dict) else None
        receipt_schema = parsed_payload.get("schema") if isinstance(parsed_payload, dict) else None
        if receipt_schema == RECEIPT_SCHEMA_V3:
            envelope = _validate_schema(raw_receipt, "a22n-capacity-receipt-v3.schema.json")
            verifier = verify_capacity_challenge_receipt_v3
        elif receipt_schema == "a22n-capacity-receipt-v2":
            envelope = _validate_schema(raw_receipt, "a22n-capacity-receipt-v2.schema.json")
            verifier = verify_capacity_challenge_receipt
        else:
            _fail("A22N_CAPACITY_REPLAY_RECEIPT_INVALID")
        payload = envelope["payload"]
        observer_id = verifier_args.get("expected_observer_id")
        key_id = verifier_args.get("expected_observer_key_id")
        if payload.get("observer_id") != observer_id or envelope["signature"].get("key_id") != key_id:
            _fail("A22N_CAPACITY_REPLAY_SCOPE_MISMATCH")
        candidate_challenge = _validate_schema(
            raw_challenge, "a22n-capacity-challenge-v1.schema.json", max_bytes=16 * 1024,
        )
        candidate_nonce = candidate_challenge["nonce"]
        canonical_envelope_digest = hashlib.sha256(canonical_bytes(envelope)).hexdigest()
        last_sequence, used_nonces, used_envelope_hashes = _replay_snapshots(
            connection, observer_id, key_id, candidate_nonce, canonical_envelope_digest,
        )
        trusted_verifier_args = {key: value for key, value in verifier_args.items()
                                 if key not in {"last_sequence", "used_nonces", "used_receipt_sha256"}}
        result = verifier(
            raw_challenge, raw_receipt, **trusted_verifier_args,
            last_sequence=last_sequence, used_nonces=used_nonces,
            used_receipt_sha256=used_envelope_hashes,
        )
        nonce = payload["nonce"]
        semantic_digest = hashlib.sha256(canonical_bytes(payload)).hexdigest()
        raw_envelope_digest = hashlib.sha256(raw_receipt).hexdigest()
        request_id = payload["request_id"]
        sequence = payload["sequence"]
        current = connection.execute(
            "SELECT last_sequence FROM observer_key_sequences WHERE observer_id=? AND key_id=?",
            (observer_id, key_id),
        ).fetchone()
        current_sequence = current[0] if current else 0
        if sequence <= current_sequence:
            _fail("A22N_CAPACITY_REPLAY_SEQUENCE_CAS")
        receipt_count = connection.execute(
            "SELECT count(*) FROM consumed_capacity_receipts",
        ).fetchone()[0]
        scope_count = connection.execute(
            "SELECT count(*) FROM observer_key_sequences",
        ).fetchone()[0]
        if (receipt_count >= MAX_REPLAY_RECEIPTS
                or (current is None and scope_count >= MAX_REPLAY_SCOPES)):
            _fail("A22N_CAPACITY_REPLAY_LEDGER_CAPACITY")
        consumed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        connection.execute(
            "INSERT INTO consumed_capacity_receipts "
            "(nonce, semantic_receipt_sha256, canonical_envelope_sha256, raw_envelope_sha256, "
            "request_id, observer_id, key_id, sequence, consumed_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (nonce, semantic_digest, canonical_envelope_digest, raw_envelope_digest,
             request_id, observer_id, key_id, sequence, consumed_at),
        )
        sequence_update = connection.execute(
            "INSERT INTO observer_key_sequences(observer_id,key_id,last_sequence,request_id) "
            "VALUES(?,?,?,?) ON CONFLICT(observer_id,key_id) DO UPDATE SET "
            "last_sequence=excluded.last_sequence, request_id=excluded.request_id "
            "WHERE observer_key_sequences.last_sequence < excluded.last_sequence",
            (observer_id, key_id, sequence, request_id),
        )
        if sequence_update.rowcount != 1:
            _fail("A22N_CAPACITY_REPLAY_SEQUENCE_CAS")
        if before_commit_for_test is not None:
            if not test_mode:
                _fail("A22N_CAPACITY_REPLAY_TEST_HOOK_FORBIDDEN")
            before_commit_for_test()
        expected_row = (nonce, semantic_digest, canonical_envelope_digest, raw_envelope_digest,
                        request_id, observer_id, key_id, sequence)
        committed_result = result
        if commit_for_test is not None and not test_mode:
            _fail("A22N_CAPACITY_REPLAY_TEST_HOOK_FORBIDDEN")
        _require_path_identity(replay_path, path_identity)
        commit_attempted = True
        if commit_for_test is None:
            connection.commit()
        else:
            commit_for_test(connection)
        _require_path_identity(replay_path, path_identity)
        _validate_database(connection)
        stored = connection.execute(
            "SELECT nonce, semantic_receipt_sha256, canonical_envelope_sha256, raw_envelope_sha256, "
            "request_id, observer_id, key_id, sequence FROM consumed_capacity_receipts WHERE nonce=?",
            (nonce,),
        ).fetchone()
        if stored != expected_row:
            _fail("A22N_CAPACITY_REPLAY_OUTCOME_UNKNOWN")
        _require_path_identity(replay_path, path_identity)
        return result
    except Exception as exc:
        if connection.in_transaction:
            connection.rollback()
        if commit_attempted and expected_row is not None:
            outcome = _reconcile_commit(
                replay_path, expected_row=expected_row, observer_id=observer_id,
                key_id=key_id, sequence=sequence, test_mode=test_mode,
                path_identity=path_identity,
            )
            if outcome == "committed" and committed_result is not None:
                return committed_result
            if outcome == "not_committed":
                raise CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_COMMIT_NOT_APPLIED") from exc
            raise CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_OUTCOME_UNKNOWN") from exc
        if isinstance(exc, CapacityReplayUnavailable):
            raise
        if isinstance(exc, sqlite3.IntegrityError):
            raise CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_DUPLICATE_OR_CAS") from exc
        if isinstance(exc, (sqlite3.DatabaseError, OSError)):
            raise CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_UNAVAILABLE") from exc
        raise
    finally:
        connection.close()


def consume_capacity_receipt(raw_challenge: bytes, raw_receipt: bytes, **verifier_args: Any) -> dict[str, Any]:
    """Verify and atomically persist receipt replay state; never authorizes effects."""
    if REPLAY_DATABASE_PATH.parent != REPLAY_PRIVATE_DIRECTORY:
        _fail("A22N_CAPACITY_REPLAY_PATH_INVALID")
    return _consume(raw_challenge, raw_receipt, replay_path=REPLAY_DATABASE_PATH,
                    verifier_args=verifier_args)


def consume_vm113_capacity_receipt_v3(
    raw_challenge: bytes, raw_receipt: bytes, **verifier_args: Any,
) -> dict[str, Any]:
    """VM113 create-path adapter that rejects historical receipts without network IDs.

    The general ledger API retains v2 verification for historical evidence.
    Any VM113 create coordinator must call this v3-only adapter and must still
    bind its verifier arguments to a trusted owner authorization; this function
    itself returns no authority to execute Docker.
    """
    if not isinstance(raw_receipt, bytes):
        _fail("A22N_CAPACITY_REPLAY_BYTES_REQUIRED")
    try:
        envelope = parse_authorization_json(raw_receipt, max_bytes=256 * 1024)
    except ValueError as exc:
        raise CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_RECEIPT_INVALID") from exc
    if (
        not isinstance(envelope, dict)
        or not isinstance(envelope.get("payload"), dict)
        or envelope["payload"].get("schema") != RECEIPT_SCHEMA_V3
    ):
        _fail("A22N_CAPACITY_REPLAY_VM113_V3_REQUIRED")
    return consume_capacity_receipt(raw_challenge, raw_receipt, **verifier_args)


def _initialize_test_ledger(path: Path) -> None:
    """Create a fresh ledger for synthetic regression tests only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA journal_mode=DELETE")
        connection.execute("PRAGMA synchronous=EXTRA")
        connection.execute(f"PRAGMA application_id={REPLAY_APPLICATION_ID}")
        connection.execute(f"PRAGMA user_version={REPLAY_SCHEMA_VERSION}")
        connection.execute(REPLAY_CREATE_SQL)
        connection.execute(REPLAY_SEQUENCE_CREATE_SQL)
        connection.commit()
    finally:
        connection.close()


def _consume_for_test(raw_challenge: bytes, raw_receipt: bytes, *, replay_path: Path,
                      verifier_args: Mapping[str, Any], before_commit: Any = None,
                      commit: Any = None) -> dict[str, Any]:
    """Synthetic SQLite semantics seam; does not accept live authorization."""
    return _consume(raw_challenge, raw_receipt, replay_path=replay_path,
                    verifier_args=verifier_args, test_mode=True,
                    before_commit_for_test=before_commit, commit_for_test=commit)
