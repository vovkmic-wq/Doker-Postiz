"""Candidate persistent and synthetic models of an external receipt anchor.

The SQLite backend is an uninstalled candidate, and the in-memory backend is a
test double. Neither is connected to an E8 executor or authorization gate.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import sqlite3
from pathlib import Path
import re
from threading import RLock
from typing import Any

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class AnchorProtocolError(ValueError):
    """Stable fail-closed protocol error."""


@dataclass(frozen=True)
class AnchorSnapshot:
    sequence: int
    request_id: str | None
    chain_sha256: str | None
    pending_sequence: int | None
    pending_request_id: str | None
    pending_chain_sha256: str | None
    pending_event_sha256: str | None = None
    pending_previous_chain_sha256: str | None = None


@dataclass(frozen=True)
class ReconcileResult:
    status: str
    local_sequence: int
    external_sequence: int
    request_id: str | None


class SyntheticMonotonicAnchor:
    """Thread-safe, process-local fake. Never use as an external trust anchor."""

    synthetic_only = True

    def __init__(self) -> None:
        self._lock = RLock()
        self._head: tuple[int, str | None, str | None] = (0, None, None)
        self._pending: tuple[int, int, str, str] | None = None
        self.fail_next_finalize_ack = False

    def read(self) -> AnchorSnapshot:
        with self._lock:
            seq, request_id, digest = self._head
            pending = self._pending
            return AnchorSnapshot(
                seq, request_id, digest,
                pending[1] if pending else None,
                pending[2] if pending else None,
                pending[3] if pending else None,
            )

    def reserve(self, expected_sequence: int, expected_chain_sha256: str | None,
                request_id: str, chain_sha256: str) -> int:
        with self._lock:
            if type(expected_sequence) is not int or expected_sequence < 0:
                raise AnchorProtocolError("E8_ANCHOR_CAS_CONFLICT")
            if expected_sequence == 0:
                if expected_chain_sha256 is not None:
                    raise AnchorProtocolError("E8_ANCHOR_CAS_CONFLICT")
            elif (not isinstance(expected_chain_sha256, str)
                  or not _SHA256_RE.fullmatch(expected_chain_sha256)):
                raise AnchorProtocolError("E8_ANCHOR_CAS_CONFLICT")
            if not isinstance(chain_sha256, str) or not _SHA256_RE.fullmatch(chain_sha256):
                raise AnchorProtocolError("E8_ANCHOR_CORRUPT")
            if self._pending is not None:
                token, seq, pending_id, pending_chain = self._pending
                if (pending_id, pending_chain) == (request_id, chain_sha256):
                    return seq
                raise AnchorProtocolError("E8_ANCHOR_CAS_CONFLICT")
            head, prior_id, prior_digest = self._head
            if (request_id, chain_sha256) == (prior_id, prior_digest):
                return head
            if head != expected_sequence or prior_digest != expected_chain_sha256:
                raise AnchorProtocolError("E8_ANCHOR_CAS_CONFLICT")
            token = head + 1
            self._pending = (token, token, request_id, chain_sha256)
            return token

    def finalize(self, sequence: int, request_id: str, chain_sha256: str) -> None:
        with self._lock:
            if type(sequence) is not int or sequence < 1:
                raise AnchorProtocolError("E8_ANCHOR_PENDING_MISMATCH")
            pending = self._pending
            if pending is None:
                if self._head == (sequence, request_id, chain_sha256):
                    return
                raise AnchorProtocolError("E8_ANCHOR_PENDING_MISMATCH")
            _, reserved_sequence, pending_id, pending_chain = pending
            if (reserved_sequence, pending_id, pending_chain) != (
                sequence, request_id, chain_sha256
            ):
                raise AnchorProtocolError("E8_ANCHOR_PENDING_MISMATCH")
            if self._head[0] + 1 != sequence:
                raise AnchorProtocolError("E8_ANCHOR_CAS_CONFLICT")
            self._head = (sequence, request_id, pending_chain)
            self._pending = None
            if self.fail_next_finalize_ack:
                self.fail_next_finalize_ack = False
                raise TimeoutError("synthetic lost finalize acknowledgement")


class SyntheticAnchorLedger:
    """Local SQLite receipt ledger for synthetic/candidate protocol tests only."""

    synthetic_only = True

    def __init__(self, path: Path, anchor: SyntheticMonotonicAnchor | PersistentSQLiteAnchor) -> None:
        if not isinstance(anchor, (SyntheticMonotonicAnchor, PersistentSQLiteAnchor)):
            raise AnchorProtocolError("E8_ANCHOR_BACKEND_NOT_APPROVED")
        self.path = Path(path)
        if not self.path.is_absolute():
            raise AnchorProtocolError("E8_ANCHOR_PATH_INVALID")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.anchor = anchor
        self._lock = RLock()
        with self._database() as db:
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA synchronous=EXTRA")
            db.execute(
                "CREATE TABLE IF NOT EXISTS receipt_events ("
                "sequence INTEGER PRIMARY KEY CHECK(sequence > 0), "
                "request_id TEXT NOT NULL UNIQUE, event_sha256 TEXT NOT NULL, "
                "previous_chain_sha256 TEXT NOT NULL, chain_sha256 TEXT NOT NULL UNIQUE)"
            )

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=3.0, isolation_level=None)
        db.execute("PRAGMA synchronous=EXTRA")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA busy_timeout=3000")
        return db

    @contextmanager
    def _database(self):
        db = self._connect()
        try:
            yield db
        finally:
            db.close()

    @staticmethod
    def _digest(payload: Any) -> str:
        try:
            encoded = json.dumps(
                payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise AnchorProtocolError("E8_ANCHOR_EVENT_INVALID") from exc
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def _chain_digest(sequence: int, request_id: str, event_sha256: str,
                      previous_chain_sha256: str) -> str:
        body = json.dumps(
            [sequence, request_id, event_sha256, previous_chain_sha256],
            separators=(",", ":"), ensure_ascii=False,
        ).encode("utf-8")
        return hashlib.sha256(body).hexdigest()

    def _local_events(self) -> list[tuple[int, str, str, str, str]]:
        try:
            with self._database() as db:
                if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise AnchorProtocolError("E8_ANCHOR_LOCAL_CORRUPT")
                events = db.execute(
                    "SELECT sequence,request_id,event_sha256,previous_chain_sha256,chain_sha256 "
                    "FROM receipt_events ORDER BY sequence"
                ).fetchall()
        except AnchorProtocolError:
            raise
        except sqlite3.DatabaseError as exc:
            raise AnchorProtocolError("E8_ANCHOR_LOCAL_CORRUPT") from exc
        previous = "0" * 64
        for index, row in enumerate(events, 1):
            sequence, request_id, event_digest, previous_digest, chain_digest = row
            if type(sequence) is not int or sequence != index:
                raise AnchorProtocolError("E8_ANCHOR_LOCAL_GAP")
            if (not isinstance(request_id, str) or not request_id
                    or not isinstance(event_digest, str) or not _SHA256_RE.fullmatch(event_digest)
                    or previous_digest != previous
                    or not isinstance(chain_digest, str) or not _SHA256_RE.fullmatch(chain_digest)
                    or chain_digest != self._chain_digest(
                        sequence, request_id, event_digest, previous_digest
                    )):
                raise AnchorProtocolError("E8_ANCHOR_LOCAL_CHAIN_INVALID")
            previous = chain_digest
        return events

    def _anchor_snapshot(self) -> AnchorSnapshot:
        try:
            state = self.anchor.read()
        except AnchorProtocolError:
            raise
        except Exception as exc:
            raise AnchorProtocolError("E8_ANCHOR_UNAVAILABLE") from exc
        if (not isinstance(state, AnchorSnapshot) or type(state.sequence) is not int
                or state.sequence < 0):
            raise AnchorProtocolError("E8_ANCHOR_CORRUPT")
        if state.sequence == 0:
            if state.request_id is not None or state.chain_sha256 is not None:
                raise AnchorProtocolError("E8_ANCHOR_CORRUPT")
        elif (not state.request_id or not isinstance(state.request_id, str)
              or not isinstance(state.chain_sha256, str)
              or not _SHA256_RE.fullmatch(state.chain_sha256)):
            raise AnchorProtocolError("E8_ANCHOR_CORRUPT")
        pending_values = (state.pending_sequence, state.pending_request_id,
                          state.pending_event_sha256, state.pending_previous_chain_sha256,
                          state.pending_chain_sha256)
        if any(value is not None for value in pending_values):
            if (type(state.pending_sequence) is not int
                    or state.pending_sequence != state.sequence + 1
                    or not isinstance(state.pending_request_id, str) or not state.pending_request_id
                    or not isinstance(state.pending_chain_sha256, str)
                    or not _SHA256_RE.fullmatch(state.pending_chain_sha256)):
                raise AnchorProtocolError("E8_ANCHOR_CORRUPT")
            if isinstance(self.anchor, PersistentSQLiteAnchor) and (
                not isinstance(state.pending_event_sha256, str)
                or not _SHA256_RE.fullmatch(state.pending_event_sha256)
                or state.pending_previous_chain_sha256 != (state.chain_sha256 or ("0" * 64))
                or state.pending_chain_sha256 != self._chain_digest(
                    state.pending_sequence, state.pending_request_id,
                    state.pending_event_sha256, state.pending_previous_chain_sha256,
                )
            ):
                raise AnchorProtocolError("E8_ANCHOR_CORRUPT")
            if not isinstance(self.anchor, PersistentSQLiteAnchor) and (
                state.pending_event_sha256 is not None
                or state.pending_previous_chain_sha256 is not None
            ):
                raise AnchorProtocolError("E8_ANCHOR_CORRUPT")
        return state

    def reconcile(self, request_id: str | None = None) -> ReconcileResult:
        """Read-only comparison; it never reserves, finalizes, or repairs state."""
        events = self._local_events()
        snapshot = self._anchor_snapshot()
        local_head = events[-1] if events else None
        if len(events) < snapshot.sequence:
            raise AnchorProtocolError("E8_ANCHOR_LOCAL_BELOW_EXTERNAL_HEAD")
        reserved_local_head = (
            snapshot.pending_sequence == len(events) == snapshot.sequence + 1
            and local_head is not None
            and (local_head[1], local_head[4]) == (
                snapshot.pending_request_id, snapshot.pending_chain_sha256
            )
        )
        if len(events) > snapshot.sequence and not reserved_local_head:
            raise AnchorProtocolError("E8_ANCHOR_LOCAL_AHEAD_OF_EXTERNAL_HEAD")
        if snapshot.sequence and not reserved_local_head and local_head != (
            snapshot.sequence, snapshot.request_id, local_head[2], local_head[3],
            snapshot.chain_sha256,
        ):
            raise AnchorProtocolError("E8_ANCHOR_HEAD_MISMATCH")
        if snapshot.pending_sequence is not None:
            pending_local = next(
                (row for row in events if row[0] == snapshot.pending_sequence), None
            )
            expected_pending = (
                (snapshot.pending_request_id, snapshot.pending_event_sha256,
                 snapshot.pending_previous_chain_sha256, snapshot.pending_chain_sha256)
                if isinstance(self.anchor, PersistentSQLiteAnchor)
                else (snapshot.pending_request_id, snapshot.pending_chain_sha256)
            )
            local_pending = (
                (pending_local[1], pending_local[2], pending_local[3], pending_local[4])
                if isinstance(self.anchor, PersistentSQLiteAnchor)
                else (pending_local[1], pending_local[4])
            ) if pending_local is not None else None
            if pending_local is not None and local_pending != expected_pending:
                raise AnchorProtocolError("E8_ANCHOR_PENDING_MISMATCH")
            if (pending_local is not None
                    and pending_local[3] != (snapshot.chain_sha256 or ("0" * 64))):
                raise AnchorProtocolError("E8_ANCHOR_PENDING_MISMATCH")
            if request_id and request_id != snapshot.pending_request_id:
                return ReconcileResult("other_request_pending", len(events), snapshot.sequence, request_id)
            return ReconcileResult(
                "pending_finalize" if pending_local else "pending_without_local_event",
                len(events), snapshot.sequence, snapshot.pending_request_id,
            )
        if request_id:
            match = next((row for row in events if row[1] == request_id), None)
            if match is None:
                return ReconcileResult("request_not_found", len(events), snapshot.sequence, request_id)
            if match[0] == snapshot.sequence and (
                request_id, match[4]
            ) == (snapshot.request_id, snapshot.chain_sha256):
                return ReconcileResult("finalized", len(events), snapshot.sequence, request_id)
            return ReconcileResult("historical_local_event", len(events), snapshot.sequence, request_id)
        return ReconcileResult("consistent", len(events), snapshot.sequence,
                               snapshot.request_id)

    def append(self, request_id: str, payload: Any, *, fault: str | None = None) -> int:
        """Run reserve -> durable local receipt -> finalize; fault hooks are synthetic."""
        if not isinstance(request_id, str) or not request_id or len(request_id) > 200:
            raise AnchorProtocolError("E8_ANCHOR_REQUEST_ID_INVALID")
        if fault not in (None, "after_reserve", "after_local_commit"):
            raise AnchorProtocolError("E8_ANCHOR_FAULT_INVALID")
        digest = self._digest(payload)
        with self._lock:
            state = self.reconcile(request_id)
            if state.status == "finalized":
                row = next(row for row in self._local_events() if row[1] == request_id)
                if row[2] != digest:
                    raise AnchorProtocolError("E8_ANCHOR_REQUEST_REUSED")
                return row[0]
            if state.status == "other_request_pending":
                raise AnchorProtocolError("E8_ANCHOR_CAS_CONFLICT")
            if state.status not in (
                "request_not_found", "pending_finalize", "pending_without_local_event",
            ):
                raise AnchorProtocolError("E8_ANCHOR_STATE_NOT_APPENDABLE")
            snapshot = self._anchor_snapshot()
            if state.status in ("pending_finalize", "pending_without_local_event"):
                if snapshot.pending_request_id != request_id:
                    raise AnchorProtocolError("E8_ANCHOR_REQUEST_REUSED")
                sequence = snapshot.pending_sequence
                events = self._local_events()
                if state.status == "pending_finalize":
                    pending_event = events[-1]
                    previous = pending_event[3]
                else:
                    previous = events[-1][4] if events else "0" * 64
                chain_digest = self._chain_digest(sequence, request_id, digest, previous)
                if chain_digest != snapshot.pending_chain_sha256 or (
                    isinstance(self.anchor, PersistentSQLiteAnchor)
                    and (digest, previous) != (
                        snapshot.pending_event_sha256, snapshot.pending_previous_chain_sha256,
                    )
                ):
                    raise AnchorProtocolError("E8_ANCHOR_REQUEST_REUSED")
            else:
                events = self._local_events()
                sequence = len(events) + 1
                previous = events[-1][4] if events else "0" * 64
                chain_digest = self._chain_digest(sequence, request_id, digest, previous)
                if isinstance(self.anchor, PersistentSQLiteAnchor):
                    reserved = self.anchor.reserve(
                        state.external_sequence, snapshot.chain_sha256, request_id,
                        digest, previous, chain_digest,
                    )
                else:
                    reserved = self.anchor.reserve(
                        state.external_sequence, snapshot.chain_sha256, request_id, chain_digest
                    )
                if reserved != sequence:
                    raise AnchorProtocolError("E8_ANCHOR_CAS_CONFLICT")
            if fault == "after_reserve":
                raise TimeoutError("synthetic interruption after reservation")
            existing = next((row for row in events if row[1] == request_id), None)
            if existing is None:
                if sequence != len(events) + 1:
                    raise AnchorProtocolError("E8_ANCHOR_LOCAL_GAP")
                try:
                    with self._database() as db:
                        db.execute("BEGIN IMMEDIATE")
                        db.execute(
                            "INSERT INTO receipt_events(sequence,request_id,event_sha256,"
                            "previous_chain_sha256,chain_sha256) VALUES(?,?,?,?,?)",
                            (sequence, request_id, digest, previous, chain_digest),
                        )
                        db.execute("COMMIT")
                except sqlite3.IntegrityError as exc:
                    raise AnchorProtocolError("E8_ANCHOR_LOCAL_CONFLICT") from exc
            elif existing != (sequence, request_id, digest, previous, chain_digest):
                raise AnchorProtocolError("E8_ANCHOR_REQUEST_REUSED")
            if fault == "after_local_commit":
                raise TimeoutError("synthetic interruption after local receipt commit")
            self.anchor.finalize(sequence, request_id, chain_digest)
            return sequence


ANCHOR_APPLICATION_ID = 0x4538414E  # E8AN
ANCHOR_SCHEMA_VERSION = 1
ANCHOR_HEAD_SQL = (
    "CREATE TABLE anchor_head (singleton INTEGER PRIMARY KEY CHECK(singleton=1), "
    "sequence INTEGER NOT NULL CHECK(sequence>=0), request_id TEXT, chain_sha256 TEXT) STRICT"
)
ANCHOR_EVENTS_SQL = (
    "CREATE TABLE anchor_events (sequence INTEGER PRIMARY KEY CHECK(sequence>0), "
    "request_id TEXT NOT NULL UNIQUE, event_sha256 TEXT NOT NULL, "
    "previous_chain_sha256 TEXT NOT NULL, chain_sha256 TEXT NOT NULL UNIQUE) STRICT"
)
ANCHOR_PENDING_SQL = (
    "CREATE TABLE anchor_pending (singleton INTEGER PRIMARY KEY CHECK(singleton=1), "
    "sequence INTEGER NOT NULL UNIQUE CHECK(sequence>0), request_id TEXT NOT NULL UNIQUE, "
    "event_sha256 TEXT NOT NULL, previous_chain_sha256 TEXT NOT NULL, "
    "chain_sha256 TEXT NOT NULL UNIQUE) STRICT"
)


class PersistentSQLiteAnchor:
    """Uninstalled persistent anchor candidate; no production wiring is provided."""

    candidate_only = True

    def __init__(self, path: Path, *, local_database_path: Path | None = None,
                 test_mode: bool = False) -> None:
        self.path = Path(path)
        self.fail_next_finalize_ack = False  # deterministic lost-ACK test hook
        if (not self.path.is_absolute() or self.path.is_symlink()
                or not self.path.parent.is_dir()
                or self.path.parent.resolve(strict=True) != self.path.parent):
            raise AnchorProtocolError("E8_ANCHOR_PATH_INVALID")
        if self.path.exists() and not self.path.is_file():
            raise AnchorProtocolError("E8_ANCHOR_PATH_INVALID")
        if not test_mode:
            if (local_database_path is None or not Path(local_database_path).is_absolute()
                    or not Path(local_database_path).parent.is_dir()):
                raise AnchorProtocolError("E8_ANCHOR_EXTERNAL_FILESYSTEM_REQUIRED")
            try:
                if self.path.parent.stat().st_dev == Path(local_database_path).parent.stat().st_dev:
                    raise AnchorProtocolError("E8_ANCHOR_EXTERNAL_FILESYSTEM_REQUIRED")
            except OSError as exc:
                raise AnchorProtocolError("E8_ANCHOR_EXTERNAL_FILESYSTEM_UNAVAILABLE") from exc
        self._initialize_or_validate()

    def _connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        try:
            if read_only:
                db = sqlite3.connect(self.path.resolve(strict=True).as_uri() + "?mode=ro", uri=True,
                                     timeout=3.0, isolation_level=None)
            else:
                db = sqlite3.connect(self.path, timeout=3.0, isolation_level=None)
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA busy_timeout=3000")
            db.execute("PRAGMA synchronous=EXTRA")
            mode = str(db.execute("PRAGMA journal_mode").fetchone()[0]).lower()
            if mode != "delete" or db.execute("PRAGMA synchronous").fetchone() != (3,):
                db.close()
                raise AnchorProtocolError("E8_ANCHOR_DURABILITY_UNAVAILABLE")
            return db
        except AnchorProtocolError:
            raise
        except sqlite3.DatabaseError as exc:
            raise AnchorProtocolError("E8_ANCHOR_UNAVAILABLE") from exc

    @contextmanager
    def _transaction(self, *, write: bool):
        db = self._connect(read_only=not write)
        try:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            self._validate(db)
            yield db
            db.execute("COMMIT")
        except Exception:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    def _initialize_or_validate(self) -> None:
        try:
            db = self._connect()
            try:
                mode = db.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
                db.execute("BEGIN IMMEDIATE")
                if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                    db.execute(ANCHOR_HEAD_SQL)
                    db.execute(ANCHOR_EVENTS_SQL)
                    db.execute(ANCHOR_PENDING_SQL)
                    db.execute(
                        "INSERT INTO anchor_head(singleton,sequence,request_id,chain_sha256) "
                        "VALUES(1,0,NULL,NULL)"
                    )
                    db.execute(f"PRAGMA application_id={ANCHOR_APPLICATION_ID}")
                    db.execute(f"PRAGMA user_version={ANCHOR_SCHEMA_VERSION}")
                db.execute("COMMIT")
                if str(mode).lower() != "delete":
                    raise AnchorProtocolError("E8_ANCHOR_DURABILITY_UNAVAILABLE")
            except Exception:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise
            finally:
                db.close()
            with self._transaction(write=False):
                pass
        except AnchorProtocolError:
            raise
        except (OSError, sqlite3.DatabaseError) as exc:
            raise AnchorProtocolError("E8_ANCHOR_CORRUPT") from exc

    @staticmethod
    def _require_hash(value: object) -> bool:
        return isinstance(value, str) and _SHA256_RE.fullmatch(value) is not None

    def _validate(self, db: sqlite3.Connection) -> None:
        try:
            if (db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                    or db.execute("PRAGMA application_id").fetchone() != (ANCHOR_APPLICATION_ID,)
                    or db.execute("PRAGMA user_version").fetchone() != (ANCHOR_SCHEMA_VERSION,)):
                raise AnchorProtocolError("E8_ANCHOR_CORRUPT")
            objects = db.execute(
                "SELECT type,name,tbl_name,sql FROM sqlite_master "
                "WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"
            ).fetchall()
            expected_objects = {
                ("table", "anchor_head", "anchor_head", ANCHOR_HEAD_SQL),
                ("table", "anchor_events", "anchor_events", ANCHOR_EVENTS_SQL),
                ("table", "anchor_pending", "anchor_pending", ANCHOR_PENDING_SQL),
            }
            if set(objects) != expected_objects or len(objects) != 3:
                raise AnchorProtocolError("E8_ANCHOR_CORRUPT")
            rows = db.execute(
                "SELECT sequence,request_id,event_sha256,previous_chain_sha256,chain_sha256 "
                "FROM anchor_events ORDER BY sequence"
            ).fetchall()
            previous = "0" * 64
            for index, row in enumerate(rows, 1):
                sequence, request_id, event_digest, previous_digest, chain_digest = row
                if (type(sequence) is not int or sequence != index
                        or not isinstance(request_id, str) or not request_id
                        or not self._require_hash(event_digest)
                        or previous_digest != previous
                        or not self._require_hash(chain_digest)
                        or chain_digest != SyntheticAnchorLedger._chain_digest(
                            sequence, request_id, event_digest, previous_digest
                        )):
                    raise AnchorProtocolError("E8_ANCHOR_CHAIN_CORRUPT")
                previous = chain_digest
            heads = db.execute(
                "SELECT singleton,sequence,request_id,chain_sha256 FROM anchor_head"
            ).fetchall()
            expected_head = [(1, len(rows), rows[-1][1], rows[-1][4])] if rows else [(1, 0, None, None)]
            if heads != expected_head:
                raise AnchorProtocolError("E8_ANCHOR_HEAD_CORRUPT")
            pending_rows = db.execute(
                "SELECT singleton,sequence,request_id,event_sha256,previous_chain_sha256,chain_sha256 "
                "FROM anchor_pending"
            ).fetchall()
            if len(pending_rows) > 1:
                raise AnchorProtocolError("E8_ANCHOR_PENDING_CORRUPT")
            if pending_rows:
                singleton, sequence, request_id, event_digest, prev_digest, chain_digest = pending_rows[0]
                if (singleton != 1 or type(sequence) is not int or sequence != len(rows) + 1
                        or not isinstance(request_id, str) or not request_id
                        or not self._require_hash(event_digest)
                        or prev_digest != previous
                        or not self._require_hash(chain_digest)
                        or chain_digest != SyntheticAnchorLedger._chain_digest(
                            sequence, request_id, event_digest, prev_digest
                        )
                        or db.execute(
                            "SELECT 1 FROM anchor_events WHERE request_id=?", (request_id,)
                        ).fetchone()):
                    raise AnchorProtocolError("E8_ANCHOR_PENDING_CORRUPT")
        except AnchorProtocolError:
            raise
        except sqlite3.DatabaseError as exc:
            raise AnchorProtocolError("E8_ANCHOR_CORRUPT") from exc

    def read(self) -> AnchorSnapshot:
        with self._transaction(write=False) as db:
            head = db.execute(
                "SELECT sequence,request_id,chain_sha256 FROM anchor_head WHERE singleton=1"
            ).fetchone()
            pending = db.execute(
                "SELECT sequence,request_id,event_sha256,previous_chain_sha256,chain_sha256 "
                "FROM anchor_pending WHERE singleton=1"
            ).fetchone()
            return AnchorSnapshot(
                head[0], head[1], head[2],
                pending[0] if pending else None,
                pending[1] if pending else None,
                pending[4] if pending else None,
                pending[2] if pending else None,
                pending[3] if pending else None,
            )

    def status(self) -> AnchorSnapshot:
        """Read-only operational status; does not mutate or reconcile local state."""
        return self.read()

    def reserve(self, expected_sequence: int, expected_chain_sha256: str | None,
                request_id: str, event_sha256: str, previous_chain_sha256: str,
                chain_sha256: str) -> int:
        if type(expected_sequence) is not int or expected_sequence < 0:
            raise AnchorProtocolError("E8_ANCHOR_CAS_CONFLICT")
        if (not isinstance(request_id, str) or not request_id
                or not self._require_hash(event_sha256)
                or not self._require_hash(chain_sha256)):
            raise AnchorProtocolError("E8_ANCHOR_EVENT_INVALID")
        with self._transaction(write=True) as db:
            finalized = db.execute(
                "SELECT sequence,event_sha256,previous_chain_sha256,chain_sha256 "
                "FROM anchor_events WHERE request_id=?", (request_id,)
            ).fetchone()
            if finalized:
                if finalized[1:] != (event_sha256, previous_chain_sha256, chain_sha256):
                    raise AnchorProtocolError("E8_ANCHOR_REQUEST_REUSED")
                return finalized[0]
            pending = db.execute("SELECT sequence,request_id,event_sha256,previous_chain_sha256,"
                                 "chain_sha256 FROM anchor_pending WHERE singleton=1").fetchone()
            if pending:
                if pending[1:] != (request_id, event_sha256, previous_chain_sha256, chain_sha256):
                    raise AnchorProtocolError("E8_ANCHOR_CAS_CONFLICT")
                return pending[0]
            head = db.execute(
                "SELECT sequence,chain_sha256 FROM anchor_head WHERE singleton=1"
            ).fetchone()
            if (head != (expected_sequence, expected_chain_sha256)
                    or previous_chain_sha256 != (expected_chain_sha256 or ("0" * 64))
                    or chain_sha256 != SyntheticAnchorLedger._chain_digest(
                        expected_sequence + 1, request_id, event_sha256, previous_chain_sha256
                    )
                    or expected_sequence + 1 != len(db.execute(
                        "SELECT sequence FROM anchor_events"
                    ).fetchall()) + 1):
                raise AnchorProtocolError("E8_ANCHOR_CAS_CONFLICT")
            sequence = expected_sequence + 1
            db.execute(
                "INSERT INTO anchor_pending(singleton,sequence,request_id,event_sha256,"
                "previous_chain_sha256,chain_sha256) VALUES(1,?,?,?,?,?)",
                (sequence, request_id, event_sha256, previous_chain_sha256, chain_sha256),
            )
            return sequence

    def finalize(self, sequence: int, request_id: str, chain_sha256: str) -> None:
        if type(sequence) is not int or sequence < 1:
            raise AnchorProtocolError("E8_ANCHOR_PENDING_MISMATCH")
        try:
            with self._transaction(write=True) as db:
                pending = db.execute(
                    "SELECT sequence,request_id,event_sha256,previous_chain_sha256,chain_sha256 "
                    "FROM anchor_pending WHERE singleton=1"
                ).fetchone()
                if pending is None:
                    finalized = db.execute(
                        "SELECT sequence,chain_sha256 FROM anchor_events WHERE request_id=?",
                        (request_id,),
                    ).fetchone()
                    if finalized is not None:
                        if finalized == (sequence, chain_sha256):
                            return
                        raise AnchorProtocolError("E8_ANCHOR_REQUEST_REUSED")
                    head = db.execute(
                        "SELECT sequence,request_id,chain_sha256 FROM anchor_head WHERE singleton=1"
                    ).fetchone()
                    if head == (sequence, request_id, chain_sha256):
                        return
                    raise AnchorProtocolError("E8_ANCHOR_PENDING_MISMATCH")
                if (pending[0], pending[1], pending[4]) != (sequence, request_id, chain_sha256):
                    raise AnchorProtocolError("E8_ANCHOR_PENDING_MISMATCH")
                db.execute(
                    "INSERT INTO anchor_events(sequence,request_id,event_sha256,"
                    "previous_chain_sha256,chain_sha256) VALUES(?,?,?,?,?)",
                    pending,
                )
                db.execute(
                    "UPDATE anchor_head SET sequence=?,request_id=?,chain_sha256=? WHERE singleton=1",
                    (sequence, request_id, chain_sha256),
                )
                db.execute("DELETE FROM anchor_pending WHERE singleton=1")
        except sqlite3.IntegrityError as exc:
            raise AnchorProtocolError("E8_ANCHOR_PENDING_MISMATCH") from exc
        if self.fail_next_finalize_ack:
            self.fail_next_finalize_ack = False
            raise TimeoutError("synthetic lost finalize acknowledgement")
