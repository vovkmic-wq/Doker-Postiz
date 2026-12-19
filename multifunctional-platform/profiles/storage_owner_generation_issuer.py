"""Reserve, sign and durably commit an exact owner-generation receipt pair.

This offline issuer never authorizes runtime. A reservation is durable before
the signer callback runs; a retry can only sign the same reserved payloads.
The private SQLite ledger is not rollback-resistant without an external head
pin and must remain outside VM/backup restore payloads.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from storage_governance import _ID, _PROFILES
from storage_owner_generation import _FIELDS, verify_owner_generation_pair
from storage_snapshot_producer import _unique_pairs, canonical_json


ISSUER_PRIVATE_DIRECTORY = Path("/var/lib/max-postiz/storage-owner-generation-ledger-v1")
ISSUER_DATABASE_PATH = ISSUER_PRIVATE_DIRECTORY / "ledger.sqlite3"
ISSUER_SCHEMA_VERSION = 1
ISSUER_APPLICATION_ID = 0x534F4731  # SOG1
_MAX_RECEIPT_BYTES = 256 * 1024
_MAX_KEY_BYTES = 64 * 1024
_SIGNABLE_FIELDS = frozenset(_FIELDS - {"signature"})
_GENESIS_HEAD = hashlib.sha256(canonical_json({
    "schema": "storage-owner-generation-ledger-head-v1", "pairs": [], "generations": [],
})).hexdigest()

_PAIR_SQL = (
    "CREATE TABLE issued_pairs ("
    "request_id TEXT PRIMARY KEY, authority_key_id TEXT NOT NULL, instance_id TEXT NOT NULL, "
    "profile TEXT NOT NULL, source_sequence INTEGER NOT NULL, restored_sequence INTEGER NOT NULL, "
    "input_sha256 TEXT NOT NULL, request_json BLOB NOT NULL, state TEXT NOT NULL "
    "CHECK(state IN ('reserved','issued')), reservation_head_sha256 TEXT NOT NULL, "
    "result_bytes BLOB, result_sha256 TEXT, reserved_at TEXT NOT NULL, "
    "CHECK((state='reserved' AND result_bytes IS NULL AND result_sha256 IS NULL) OR "
    "(state='issued' AND result_bytes IS NOT NULL AND result_sha256 IS NOT NULL))) STRICT"
)
_GENERATION_SQL = (
    "CREATE TABLE generation_slots ("
    "authority_key_id TEXT NOT NULL, instance_id TEXT NOT NULL, profile TEXT NOT NULL, "
    "sequence INTEGER NOT NULL CHECK(sequence > 0), request_id TEXT NOT NULL, role TEXT NOT NULL "
    "CHECK(role IN ('source','restored')), receipt_sha256 TEXT UNIQUE, "
    "PRIMARY KEY(authority_key_id,instance_id,profile,sequence), UNIQUE(request_id,role), "
    "FOREIGN KEY(request_id) REFERENCES issued_pairs(request_id)) STRICT"
)
_TABLE_INDEXES = frozenset({"sqlite_autoindex_issued_pairs_1", "sqlite_autoindex_generation_slots_1",
                            "sqlite_autoindex_generation_slots_2", "sqlite_autoindex_generation_slots_3"})
_HASH = re.compile(r"^[a-f0-9]{64}$")
_EMPTY_INDEXES = frozenset()


class OwnerGenerationIssueUnavailable(ValueError):
    """Stable fail-closed error from the local issuer ledger."""


def _fail(code: str) -> None:
    raise OwnerGenerationIssueUnavailable(code)


def _hash(value: object, code: str) -> str:
    if not isinstance(value, str) or not _HASH.fullmatch(value):
        _fail(code)
    return value


def _key_bytes(value: bytes) -> tuple[Ed25519PublicKey, str]:
    if not isinstance(value, bytes) or not value or len(value) > _MAX_KEY_BYTES:
        _fail("STORAGE_OWNER_GENERATION_ISSUER_AUTHORITY_KEY_INVALID")
    try:
        key = serialization.load_pem_public_key(value)
    except (TypeError, ValueError):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_AUTHORITY_KEY_INVALID")
    if not isinstance(key, Ed25519PublicKey):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_AUTHORITY_KEY_INVALID")
    fingerprint = hashlib.sha256(key.public_bytes_raw()).hexdigest()
    return key, fingerprint


def _scope(request: dict) -> tuple[str, str, str]:
    return request["authority_key_id"], request["expected_instance_id"], request["expected_profile"]


def _normalize_request(*, request_id: str, source_payload: dict, restored_payload_template: dict,
                       restore_receipt_bytes: bytes, authority_public_key_bytes: bytes,
                       authority_key_id: str, authority_public_key_sha256: str,
                       expected_owner_lock_sha256: str, expected_fence_id: str,
                       expected_checkpoint_id: str, expected_instance_id: str,
                       expected_profile: str, expected_deployment_sha256: str,
                       expected_source_runtime_sha256: str, expected_restored_runtime_sha256: str,
                       sequence_floor: int, expected_ledger_head_sha256: str) -> dict:
    if not isinstance(request_id, str) or not _ID.fullmatch(request_id):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_REQUEST_ID_INVALID")
    if (not isinstance(source_payload, dict) or set(source_payload) != _SIGNABLE_FIELDS
            or not isinstance(restored_payload_template, dict) or set(restored_payload_template) != _SIGNABLE_FIELDS):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_PAYLOAD_INVALID")
    if (source_payload.get("schema") != "storage-owner-generation-receipt-v1"
            or source_payload.get("role") != "source"
            or restored_payload_template.get("schema") != "storage-owner-generation-receipt-v1"
            or restored_payload_template.get("role") != "restored"):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_PAYLOAD_INVALID")
    if (source_payload.get("source_receipt_sha256") is not None
            or source_payload.get("restore_receipt_sha256") is not None
            or restored_payload_template.get("source_receipt_sha256") is not None):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_PAYLOAD_INVALID")
    if not isinstance(restore_receipt_bytes, bytes) or not restore_receipt_bytes or len(restore_receipt_bytes) > _MAX_RECEIPT_BYTES:
        _fail("STORAGE_OWNER_GENERATION_ISSUER_RESTORE_RECEIPT_INVALID")
    public_key, actual_key_sha = _key_bytes(authority_public_key_bytes)
    expected_hashes = {
        "authority_key": authority_public_key_sha256, "owner_lock": expected_owner_lock_sha256,
        "deployment": expected_deployment_sha256, "source_runtime": expected_source_runtime_sha256,
        "restored_runtime": expected_restored_runtime_sha256,
    }
    for value in expected_hashes.values():
        _hash(value, "STORAGE_OWNER_GENERATION_ISSUER_PIN_INVALID")
    if actual_key_sha != authority_public_key_sha256:
        _fail("STORAGE_OWNER_GENERATION_ISSUER_AUTHORITY_KEY_PIN_MISMATCH")
    if expected_source_runtime_sha256 == expected_restored_runtime_sha256:
        _fail("STORAGE_OWNER_GENERATION_ISSUER_RUNTIME_IDENTITIES_REPEATED")
    if (not isinstance(authority_key_id, str) or not _ID.fullmatch(authority_key_id)
            or not isinstance(expected_fence_id, str) or not _ID.fullmatch(expected_fence_id)
            or not isinstance(expected_checkpoint_id, str) or not _ID.fullmatch(expected_checkpoint_id)
            or not isinstance(expected_instance_id, str) or not _ID.fullmatch(expected_instance_id)
            or expected_profile not in _PROFILES
            or type(sequence_floor) is not int or sequence_floor < 1
            or type(source_payload.get("sequence")) is not int
            or type(restored_payload_template.get("sequence")) is not int
            or source_payload["sequence"] < sequence_floor
            or restored_payload_template["sequence"] <= source_payload["sequence"]
            or restored_payload_template["sequence"] > 2**63 - 1
            or source_payload["sequence"] > 2**63 - 1):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_SCOPE_INVALID")
    pins = {
        "owner_lock_sha256": expected_owner_lock_sha256, "fence_id": expected_fence_id,
        "checkpoint_id": expected_checkpoint_id, "instance_id": expected_instance_id,
        "profile": expected_profile, "deployment_sha256": expected_deployment_sha256,
    }
    for payload, runtime_sha in ((source_payload, expected_source_runtime_sha256),
                                 (restored_payload_template, expected_restored_runtime_sha256)):
        if any(payload.get(name) != value for name, value in pins.items()) or payload.get("runtime_sha256") != runtime_sha:
            _fail("STORAGE_OWNER_GENERATION_ISSUER_SCOPE_MISMATCH")
    restore_sha = hashlib.sha256(restore_receipt_bytes).hexdigest()
    if restored_payload_template.get("restore_receipt_sha256") != restore_sha:
        _fail("STORAGE_OWNER_GENERATION_ISSUER_RESTORE_RECEIPT_PIN_MISMATCH")
    if any(not isinstance(payload.get(name), str) or not _HASH.fullmatch(payload[name])
           for payload in (source_payload, restored_payload_template)
           for name in ("owner_lock_sha256", "deployment_sha256", "runtime_sha256")):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_PAYLOAD_INVALID")
    if (not isinstance(expected_ledger_head_sha256, str) or not _HASH.fullmatch(expected_ledger_head_sha256)):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_HEAD_PIN_INVALID")
    request = {
        "schema": "storage-owner-generation-issue-request-v1", "request_id": request_id,
        "authority_key_id": authority_key_id, "authority_public_key_sha256": authority_public_key_sha256,
        "authority_public_key_pem_b64": base64.b64encode(authority_public_key_bytes).decode("ascii"),
        "source_payload": source_payload, "restored_payload_template": restored_payload_template,
        "restore_receipt_b64": base64.b64encode(restore_receipt_bytes).decode("ascii"),
        "expected_owner_lock_sha256": expected_owner_lock_sha256,
        "expected_fence_id": expected_fence_id, "expected_checkpoint_id": expected_checkpoint_id,
        "expected_instance_id": expected_instance_id, "expected_profile": expected_profile,
        "expected_deployment_sha256": expected_deployment_sha256,
        "expected_source_runtime_sha256": expected_source_runtime_sha256,
        "expected_restored_runtime_sha256": expected_restored_runtime_sha256,
        "sequence_floor": sequence_floor,
        "expected_ledger_head_sha256": expected_ledger_head_sha256,
    }
    # Ensure the pinned key parses before any reservation is written.
    if not isinstance(public_key, Ed25519PublicKey):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_AUTHORITY_KEY_INVALID")
    return request


def _expected_objects() -> set[tuple]:
    return {
        ("table", "issued_pairs", "issued_pairs", _PAIR_SQL),
        ("table", "generation_slots", "generation_slots", _GENERATION_SQL),
        *(("index", name, "issued_pairs" if name == "sqlite_autoindex_issued_pairs_1" else "generation_slots", None)
          for name in _TABLE_INDEXES),
    }


def _validate_database(connection: sqlite3.Connection) -> None:
    try:
        if (connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                or connection.execute("PRAGMA application_id").fetchone() != (ISSUER_APPLICATION_ID,)
                or connection.execute("PRAGMA user_version").fetchone() != (ISSUER_SCHEMA_VERSION,)):
            _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
        objects = connection.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()
        if set(objects) != _expected_objects() or len(objects) != len(_expected_objects()):
            _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
        if tuple(row[1] for row in connection.execute("PRAGMA table_info(issued_pairs)")) != (
                "request_id", "authority_key_id", "instance_id", "profile", "source_sequence",
                "restored_sequence", "input_sha256", "request_json", "state",
                "reservation_head_sha256", "result_bytes", "result_sha256", "reserved_at"):
            _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
        if tuple(row[1] for row in connection.execute("PRAGMA table_info(generation_slots)")) != (
                "authority_key_id", "instance_id", "profile", "sequence", "request_id", "role", "receipt_sha256"):
            _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
        if {row[1] for row in connection.execute("PRAGMA index_list(issued_pairs)")} != _EMPTY_INDEXES | {"sqlite_autoindex_issued_pairs_1"}:
            _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
        if {row[1] for row in connection.execute("PRAGMA index_list(generation_slots)")} != {
                "sqlite_autoindex_generation_slots_1", "sqlite_autoindex_generation_slots_2", "sqlite_autoindex_generation_slots_3"}:
            _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
        reservations = connection.execute(
            "SELECT request_id,authority_key_id,instance_id,profile,source_sequence,restored_sequence,state,"
            "input_sha256,request_json,result_bytes,result_sha256,reservation_head_sha256 "
            "FROM issued_pairs ORDER BY request_id",
        ).fetchall()
        for request_id, authority_key_id, instance_id, profile, source_seq, restored_seq, state, input_sha, request_raw, result, result_sha, reservation_head in reservations:
            request = json.loads(request_raw.decode("utf-8"), object_pairs_hook=_unique_pairs)
            if (request.get("request_id") != request_id or _scope(request) != (authority_key_id, instance_id, profile)
                    or request["source_payload"].get("sequence") != source_seq
                    or request["restored_payload_template"].get("sequence") != restored_seq
                    or hashlib.sha256(canonical_json(request)).hexdigest() != input_sha
                    or not isinstance(reservation_head, str) or not _HASH.fullmatch(reservation_head)):
                _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
            if state == "reserved":
                if result is not None or result_sha is not None:
                    _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
            elif (state != "issued" or not isinstance(result, bytes) or not isinstance(result_sha, str)
                    or hashlib.sha256(result).hexdigest() != result_sha):
                _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
            slots = connection.execute(
                "SELECT role,sequence,receipt_sha256 FROM generation_slots WHERE request_id=? ORDER BY role",
                (request_id,),
            ).fetchall()
            expected_slots = [("restored", restored_seq, None), ("source", source_seq, None)]
            if state == "issued":
                try:
                    artifact = json.loads(result.decode("utf-8"), object_pairs_hook=_unique_pairs)
                    source_raw = base64.b64decode(artifact["source_receipt_b64"], validate=True)
                    restored_raw = base64.b64decode(artifact["restored_receipt_b64"], validate=True)
                    source_document = json.loads(source_raw.decode("utf-8"), object_pairs_hook=_unique_pairs)
                    restored_document = json.loads(restored_raw.decode("utf-8"), object_pairs_hook=_unique_pairs)
                    source_template = request["source_payload"]
                    restored_template = dict(request["restored_payload_template"])
                    restored_template["source_receipt_sha256"] = hashlib.sha256(source_raw).hexdigest()
                    if ({key: value for key, value in source_document.items() if key != "signature"} != source_template
                            or {key: value for key, value in restored_document.items() if key != "signature"}
                            != restored_template):
                        _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
                    verified = _verified_pair(request, source_raw, restored_raw)
                    if _pair_artifact(request, source_raw, restored_raw, verified) != result:
                        _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
                    expected_slots = [("restored", restored_seq, verified["restored_receipt_sha256"]),
                                      ("source", source_seq, verified["source_receipt_sha256"])]
                except (UnicodeError, json.JSONDecodeError, KeyError, TypeError, ValueError):
                    _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
            if slots != expected_slots:
                _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
        if connection.execute("SELECT count(*) FROM generation_slots").fetchone()[0] != 2 * len(reservations):
            _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
    except OwnerGenerationIssueUnavailable:
        raise
    except (sqlite3.DatabaseError, UnicodeError, json.JSONDecodeError, TypeError, KeyError, ValueError, RecursionError):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")


def _ledger_head(connection: sqlite3.Connection) -> str:
    pairs = connection.execute(
        "SELECT request_id,input_sha256,state,result_sha256 FROM issued_pairs ORDER BY request_id",
    ).fetchall()
    slots = connection.execute(
        "SELECT authority_key_id,instance_id,profile,sequence,request_id,role,receipt_sha256 "
        "FROM generation_slots ORDER BY authority_key_id,instance_id,profile,sequence",
    ).fetchall()
    return hashlib.sha256(canonical_json({"schema": "storage-owner-generation-ledger-head-v1",
                                          "pairs": pairs, "generations": slots})).hexdigest()


def _read_ledger_head_snapshot(connection: sqlite3.Connection) -> str:
    """Compute the public head from one SQLite read snapshot."""
    if connection.in_transaction:
        _fail("STORAGE_OWNER_GENERATION_ISSUER_TRANSACTION_STATE_INVALID")
    try:
        connection.execute("BEGIN")
        head = _ledger_head(connection)
        connection.commit()
        return head
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise


def _private_path(path: Path, *, test_mode: bool) -> tuple[int, int, int, int]:
    try:
        if not path.is_absolute() or path.is_symlink() or ".." in path.parts:
            _fail("STORAGE_OWNER_GENERATION_ISSUER_PATH_INVALID")
        parent = path.parent
        parent_info = parent.lstat()
        file_info = path.lstat()
        if (not stat.S_ISDIR(parent_info.st_mode) or not stat.S_ISREG(file_info.st_mode)
                or parent.resolve(strict=True) != parent
                or (not test_mode and (
                    parent_info.st_uid != 0 or stat.S_IMODE(parent_info.st_mode) & 0o077
                    or file_info.st_uid != 0 or stat.S_IMODE(file_info.st_mode) & 0o077
                    or file_info.st_nlink != 1 or parent_info.st_dev != file_info.st_dev
                ))):
            _fail("STORAGE_OWNER_GENERATION_ISSUER_PATH_INVALID")
        return parent_info.st_dev, parent_info.st_ino, file_info.st_dev, file_info.st_ino
    except OwnerGenerationIssueUnavailable:
        raise
    except (OSError, ValueError):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_PATH_INVALID")


def _require_identity(path: Path, identity: tuple[int, int, int, int], *, test_mode: bool) -> None:
    if _private_path(path, test_mode=test_mode) != identity:
        _fail("STORAGE_OWNER_GENERATION_ISSUER_PATH_REPLACED")


def _open(path: Path, *, test_mode: bool) -> tuple[sqlite3.Connection, tuple[int, int, int, int]]:
    identity = _private_path(path, test_mode=test_mode)
    try:
        connection = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=rw", uri=True,
                                     timeout=5.0, isolation_level=None)
        connection.execute("PRAGMA trusted_schema=OFF")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        connection.execute("PRAGMA journal_mode=DELETE")
        connection.execute("PRAGMA synchronous=EXTRA")
        if connection.execute("PRAGMA synchronous").fetchone() != (3,):
            connection.close()
            _fail("STORAGE_OWNER_GENERATION_ISSUER_DURABILITY_UNAVAILABLE")
        _require_identity(path, identity, test_mode=test_mode)
        connection.execute("BEGIN")
        try:
            _validate_database(connection)
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise
        connection.commit()
        return connection, identity
    except OwnerGenerationIssueUnavailable:
        raise
    except sqlite3.DatabaseError:
        _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
    except (OSError, ValueError):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_UNAVAILABLE")


def _empty_ledger(path: Path, *, test_mode: bool) -> sqlite3.Connection:
    """Initialize an explicitly provisioned private ledger (no implicit production bootstrap)."""
    if path.exists() or path.is_symlink():
        _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_EXISTS")
    if not path.parent.is_dir() or path.parent.is_symlink():
        _fail("STORAGE_OWNER_GENERATION_ISSUER_PATH_INVALID")
    if not test_mode:
        parent = path.parent.lstat()
        if (parent.st_uid != 0 or stat.S_IMODE(parent.st_mode) & 0o077):
            _fail("STORAGE_OWNER_GENERATION_ISSUER_PATH_INVALID")
    flags = os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(path, flags, 0o600)
        os.close(fd)
        connection = sqlite3.connect(path, timeout=5.0, isolation_level=None)
        connection.execute("PRAGMA journal_mode=DELETE")
        connection.execute("PRAGMA synchronous=EXTRA")
        connection.execute(f"PRAGMA application_id={ISSUER_APPLICATION_ID}")
        connection.execute(f"PRAGMA user_version={ISSUER_SCHEMA_VERSION}")
        connection.execute(_PAIR_SQL)
        connection.execute(_GENERATION_SQL)
        connection.commit()
        _validate_database(connection)
        return connection
    except FileExistsError:
        _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_EXISTS")
    except (OSError, sqlite3.DatabaseError):
        try:
            path.unlink()
        except OSError:
            pass
        _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_INIT_FAILED")


def _request_from_args(**kwargs) -> dict:
    return _normalize_request(**kwargs)


def _insert_reservation(connection: sqlite3.Connection, request: dict, now: str) -> None:
    authority_key_id, instance_id, profile = _scope(request)
    source_sequence = request["source_payload"]["sequence"]
    restored_sequence = request["restored_payload_template"]["sequence"]
    input_sha = hashlib.sha256(canonical_json(request)).hexdigest()
    try:
        connection.execute(
            "INSERT INTO issued_pairs(request_id,authority_key_id,instance_id,profile,source_sequence,"
            "restored_sequence,input_sha256,request_json,state,reservation_head_sha256,result_bytes,result_sha256,reserved_at) "
            "VALUES(?,?,?,?,?,?,?,?, 'reserved', ?,NULL,NULL,?)",
            (request["request_id"], authority_key_id, instance_id, profile, source_sequence, restored_sequence,
             input_sha, canonical_json(request), request["expected_ledger_head_sha256"], now),
        )
        connection.executemany(
            "INSERT INTO generation_slots(authority_key_id,instance_id,profile,sequence,request_id,role,receipt_sha256) "
            "VALUES(?,?,?,?,?,?,NULL)",
            ((authority_key_id, instance_id, profile, source_sequence, request["request_id"], "source"),
             (authority_key_id, instance_id, profile, restored_sequence, request["request_id"], "restored")),
        )
    except sqlite3.IntegrityError:
        _fail("STORAGE_OWNER_GENERATION_ISSUER_SEQUENCE_OR_ID_CONFLICT")


def _reservation_artifact(request: dict, head: str) -> bytes:
    value = {
        "schema": "storage-owner-generation-reservation-v1", "request_id": request["request_id"],
        "input_sha256": hashlib.sha256(canonical_json(request)).hexdigest(),
        "scope": {"authority_key_id": request["authority_key_id"],
                  "instance_id": request["expected_instance_id"], "profile": request["expected_profile"],
                  "owner_lock_sha256": request["expected_owner_lock_sha256"],
                  "fence_id": request["expected_fence_id"], "checkpoint_id": request["expected_checkpoint_id"]},
        "source_sequence": request["source_payload"]["sequence"],
        "restored_sequence": request["restored_payload_template"]["sequence"],
        "ledger_head_sha256": head, "signing": "not_performed",
        "runtime_admission": "not_performed", "rollback_protection": "not_provided",
    }
    return canonical_json(value)


def reserve_owner_generation_pair(*, request_id: str, source_payload: dict, restored_payload_template: dict,
                                  restore_receipt_bytes: bytes, authority_public_key_bytes: bytes,
                                  authority_key_id: str, authority_public_key_sha256: str,
                                  expected_owner_lock_sha256: str, expected_fence_id: str,
                                  expected_checkpoint_id: str, expected_instance_id: str,
                                  expected_profile: str, expected_deployment_sha256: str,
                                  expected_source_runtime_sha256: str, expected_restored_runtime_sha256: str,
                                  sequence_floor: int, expected_ledger_head_sha256: str) -> dict:
    """Durably reserve an exact request and two monotonic sequences before signing."""
    return _reserve(
        ISSUER_DATABASE_PATH, test_mode=False, request_id=request_id, source_payload=source_payload,
        restored_payload_template=restored_payload_template, restore_receipt_bytes=restore_receipt_bytes,
        authority_public_key_bytes=authority_public_key_bytes, authority_key_id=authority_key_id,
        authority_public_key_sha256=authority_public_key_sha256,
        expected_owner_lock_sha256=expected_owner_lock_sha256, expected_fence_id=expected_fence_id,
        expected_checkpoint_id=expected_checkpoint_id, expected_instance_id=expected_instance_id,
        expected_profile=expected_profile, expected_deployment_sha256=expected_deployment_sha256,
        expected_source_runtime_sha256=expected_source_runtime_sha256,
        expected_restored_runtime_sha256=expected_restored_runtime_sha256, sequence_floor=sequence_floor,
        expected_ledger_head_sha256=expected_ledger_head_sha256,
    )


def _sign_payload(payload: dict, *, signer: Ed25519PrivateKey, key_id: str) -> bytes:
    unsigned = canonical_json(payload)
    signature = base64.b64encode(signer.sign(unsigned)).decode("ascii")
    return canonical_json({**payload, "signature": {"algorithm": "Ed25519", "key_id": key_id, "value": signature}})


def _verified_pair(request: dict, source_raw: bytes, restored_raw: bytes) -> dict:
    restore_raw = base64.b64decode(request["restore_receipt_b64"], validate=True)
    return verify_owner_generation_pair(
        source_receipt_bytes=source_raw, restored_receipt_bytes=restored_raw,
        restore_receipt_bytes=restore_raw,
        expected_restore_receipt_sha256=hashlib.sha256(restore_raw).hexdigest(),
        authority_public_key_bytes=base64.b64decode(request["authority_public_key_pem_b64"], validate=True),
        authority_key_id=request["authority_key_id"],
        authority_public_key_sha256=request["authority_public_key_sha256"],
        expected_owner_lock_sha256=request["expected_owner_lock_sha256"],
        expected_fence_id=request["expected_fence_id"], expected_checkpoint_id=request["expected_checkpoint_id"],
        expected_instance_id=request["expected_instance_id"], expected_profile=request["expected_profile"],
        expected_deployment_sha256=request["expected_deployment_sha256"],
        expected_source_runtime_sha256=request["expected_source_runtime_sha256"],
        expected_restored_runtime_sha256=request["expected_restored_runtime_sha256"],
        sequence_floor=request["sequence_floor"],
    )


def _pair_artifact(request: dict, source_raw: bytes, restored_raw: bytes, verified: dict) -> bytes:
    return canonical_json({
        "schema": "storage-owner-generation-pair-v1", "request_id": request["request_id"],
        "authority_key_id": request["authority_key_id"], "instance_id": request["expected_instance_id"],
        "profile": request["expected_profile"], "owner_lock_sha256": request["expected_owner_lock_sha256"],
        "fence_id": request["expected_fence_id"], "checkpoint_id": request["expected_checkpoint_id"],
        "deployment_sha256": request["expected_deployment_sha256"],
        "source_runtime_sha256": request["expected_source_runtime_sha256"],
        "restored_runtime_sha256": request["expected_restored_runtime_sha256"],
        "source_receipt_b64": base64.b64encode(source_raw).decode("ascii"),
        "restored_receipt_b64": base64.b64encode(restored_raw).decode("ascii"),
        "restore_receipt_sha256": verified["restore_receipt_sha256"],
        "source_receipt_sha256": verified["source_receipt_sha256"],
        "restored_receipt_sha256": verified["restored_receipt_sha256"],
        "source_sequence": verified["source_sequence"], "restored_sequence": verified["restored_sequence"],
        "sequence_floor": verified["sequence_floor"], "status": verified["status"],
        "runtime_admission": "not_performed", "rollback_protection": "not_provided",
    })


def commit_reserved_owner_generation_pair(*, request_id: str, expected_ledger_head_sha256: str,
                                          signer: Ed25519PrivateKey) -> dict:
    """Sign only an existing exact reservation, verify it, and commit its pair once."""
    return _commit(ISSUER_DATABASE_PATH, test_mode=False, request_id=request_id,
                   expected_ledger_head_sha256=expected_ledger_head_sha256, signer=signer)


def _initialize_test_ledger(path: Path) -> None:
    """Create an isolated synthetic ledger for regression tests only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, isolation_level=None)
    try:
        connection.execute("PRAGMA journal_mode=DELETE")
        connection.execute("PRAGMA synchronous=EXTRA")
        connection.execute(f"PRAGMA application_id={ISSUER_APPLICATION_ID}")
        connection.execute(f"PRAGMA user_version={ISSUER_SCHEMA_VERSION}")
        connection.execute(_PAIR_SQL)
        connection.execute(_GENERATION_SQL)
        connection.close()
        connection = None
        if os.name == "posix":
            path.chmod(0o600)
    finally:
        if connection is not None:
            connection.close()


def _reserve_for_test(path: Path, **kwargs) -> dict:
    """Synthetic temp-path seam; production path is fixed in the public API."""
    return _reserve(path, test_mode=True, **kwargs)


def _reserve(path: Path, *, test_mode: bool, **kwargs) -> dict:
    if not test_mode and not sys.platform.startswith("linux"):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_LINUX_REQUIRED")
    request = _request_from_args(**kwargs)
    connection, identity = _open(path, test_mode=test_mode)
    try:
        connection.execute("BEGIN IMMEDIATE")
        head = _ledger_head(connection)
        existing = connection.execute(
            "SELECT input_sha256,request_json,state,result_bytes,result_sha256,reservation_head_sha256 "
            "FROM issued_pairs WHERE request_id=?", (request["request_id"],),
        ).fetchone()
        raw_request = canonical_json(request)
        input_sha = hashlib.sha256(raw_request).hexdigest()
        if existing is not None:
            if existing[0] != input_sha or existing[1] != raw_request:
                _fail("STORAGE_OWNER_GENERATION_ISSUER_REQUEST_CONFLICT")
            if existing[2] == "reserved" and existing[5] != head:
                _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
            result = existing[3] if existing[2] == "issued" else _reservation_artifact(request, head)
            connection.rollback()
            _require_identity(path, identity, test_mode=test_mode)
            return {"status": existing[2], "request_artifact": result, "ledger_head_sha256": head,
                    "request_id": request["request_id"]}
        pending_count = connection.execute(
            "SELECT count(*) FROM issued_pairs WHERE state='reserved'",
        ).fetchone()[0]
        if pending_count:
            _fail("STORAGE_OWNER_GENERATION_ISSUER_PENDING_RESERVATION_EXISTS")
        if head != request["expected_ledger_head_sha256"]:
            _fail("STORAGE_OWNER_GENERATION_ISSUER_HEAD_MISMATCH")
        key_scope = _scope(request)
        latest = connection.execute(
            "SELECT max(sequence) FROM generation_slots WHERE authority_key_id=? AND instance_id=? AND profile=?",
            key_scope,
        ).fetchone()[0] or 0
        source_sequence = request["source_payload"]["sequence"]
        if source_sequence <= latest or source_sequence < request["sequence_floor"]:
            _fail("STORAGE_OWNER_GENERATION_ISSUER_SEQUENCE_CAS")
        _insert_reservation(connection, request, datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
        after = _ledger_head(connection)
        connection.execute("UPDATE issued_pairs SET reservation_head_sha256=? WHERE request_id=?",
                           (after, request["request_id"]))
        _require_identity(path, identity, test_mode=test_mode)
        connection.commit()
        _require_identity(path, identity, test_mode=test_mode)
        _validate_database(connection)
        after = _ledger_head(connection)
        return {"status": "reserved", "request_artifact": _reservation_artifact(request, after),
                "ledger_head_sha256": after, "request_id": request["request_id"]}
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        connection.close()


def _commit_for_test(path: Path, *, request_id: str, expected_ledger_head_sha256: str,
                     signer: Ed25519PrivateKey, commit_for_test=None) -> dict:
    """Synthetic temp-path commit seam; no test hook is accepted by production API."""
    return _commit(path, test_mode=True, request_id=request_id,
                   expected_ledger_head_sha256=expected_ledger_head_sha256, signer=signer,
                   commit_for_test=commit_for_test)


def _reconcile_commit(path: Path, *, identity: tuple[int, int, int, int], test_mode: bool,
                      request_id: str, expected_result: bytes) -> str:
    connection = None
    try:
        connection, opened_identity = _open(path, test_mode=test_mode)
        if opened_identity != identity:
            return "unknown"
        _require_identity(path, identity, test_mode=test_mode)
        row = connection.execute(
            "SELECT state,result_bytes,result_sha256 FROM issued_pairs WHERE request_id=?", (request_id,),
        ).fetchone()
        if row is not None and row == (
                "issued", expected_result, hashlib.sha256(expected_result).hexdigest()):
            _require_identity(path, identity, test_mode=test_mode)
            return "committed"
        if row is not None and row == ("reserved", None, None):
            slots = connection.execute(
                "SELECT role,receipt_sha256 FROM generation_slots WHERE request_id=? ORDER BY role",
                (request_id,),
            ).fetchall()
            if slots == [("restored", None), ("source", None)]:
                _require_identity(path, identity, test_mode=test_mode)
                return "not_committed"
        return "unknown"
    except (OwnerGenerationIssueUnavailable, sqlite3.DatabaseError, OSError):
        return "unknown"
    finally:
        if connection is not None:
            connection.close()


def _commit(path: Path, *, test_mode: bool, request_id: str,
            expected_ledger_head_sha256: str, signer: Ed25519PrivateKey,
            commit_for_test=None) -> dict:
    if not test_mode and not sys.platform.startswith("linux"):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_LINUX_REQUIRED")
    if not isinstance(request_id, str) or not _ID.fullmatch(request_id):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_REQUEST_ID_INVALID")
    _hash(expected_ledger_head_sha256, "STORAGE_OWNER_GENERATION_ISSUER_HEAD_PIN_INVALID")
    if not isinstance(signer, Ed25519PrivateKey):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_SIGNER_INVALID")
    connection, identity = _open(path, test_mode=test_mode)
    commit_attempted = False
    result = None
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT request_json,state,result_bytes,result_sha256,reservation_head_sha256 "
            "FROM issued_pairs WHERE request_id=?", (request_id,),
        ).fetchone()
        if row is None:
            _fail("STORAGE_OWNER_GENERATION_ISSUER_RESERVATION_MISSING")
        request = json.loads(row[0].decode("utf-8"), object_pairs_hook=_unique_pairs)
        current_head = _ledger_head(connection)
        if row[1] == "issued":
            if row[2] is None or hashlib.sha256(row[2]).hexdigest() != row[3]:
                _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
            connection.rollback()
            _require_identity(path, identity, test_mode=test_mode)
            return {"status": "issued", "artifact": row[2], "ledger_head_sha256": current_head,
                    "request_id": request_id}
        if row[1] != "reserved" or expected_ledger_head_sha256 != current_head:
            _fail("STORAGE_OWNER_GENERATION_ISSUER_HEAD_MISMATCH")
        if row[4] != current_head:
            _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT")
        source_payload = request["source_payload"]
        restored_payload = dict(request["restored_payload_template"])
        public_bytes = base64.b64decode(request["authority_public_key_pem_b64"], validate=True)
        public, fingerprint = _key_bytes(public_bytes)
        if fingerprint != request["authority_public_key_sha256"] or signer.public_key().public_bytes_raw() != public.public_bytes_raw():
            _fail("STORAGE_OWNER_GENERATION_ISSUER_SIGNER_BINDING_MISMATCH")
        source_raw = _sign_payload(source_payload, signer=signer, key_id=request["authority_key_id"])
        restored_payload["source_receipt_sha256"] = hashlib.sha256(source_raw).hexdigest()
        restored_raw = _sign_payload(restored_payload, signer=signer, key_id=request["authority_key_id"])
        verified = _verified_pair(request, source_raw, restored_raw)
        result = _pair_artifact(request, source_raw, restored_raw, verified)
        result_sha = hashlib.sha256(result).hexdigest()
        if connection.execute(
            "UPDATE issued_pairs SET state='issued',result_bytes=?,result_sha256=? "
            "WHERE request_id=? AND state='reserved'", (result, result_sha, request_id),
        ).rowcount != 1:
            _fail("STORAGE_OWNER_GENERATION_ISSUER_SEQUENCE_CAS")
        if connection.execute(
            "UPDATE generation_slots SET receipt_sha256=? WHERE request_id=? AND role='source' AND receipt_sha256 IS NULL",
            (verified["source_receipt_sha256"], request_id),
        ).rowcount != 1:
            _fail("STORAGE_OWNER_GENERATION_ISSUER_SEQUENCE_CAS")
        if connection.execute(
            "UPDATE generation_slots SET receipt_sha256=? WHERE request_id=? AND role='restored' AND receipt_sha256 IS NULL",
            (verified["restored_receipt_sha256"], request_id),
        ).rowcount != 1:
            _fail("STORAGE_OWNER_GENERATION_ISSUER_SEQUENCE_CAS")
        _require_identity(path, identity, test_mode=test_mode)
        if commit_for_test is not None:
            if not test_mode:
                _fail("STORAGE_OWNER_GENERATION_ISSUER_TEST_HOOK_FORBIDDEN")
            commit_attempted = True
            commit_for_test(connection)
        else:
            commit_attempted = True
            connection.commit()
        _require_identity(path, identity, test_mode=test_mode)
        _validate_database(connection)
        head = _ledger_head(connection)
        _require_identity(path, identity, test_mode=test_mode)
        return {"status": "issued", "artifact": result, "ledger_head_sha256": head, "request_id": request_id}
    except Exception as exc:
        if connection.in_transaction:
            connection.rollback()
        if commit_attempted and result is not None:
            outcome = _reconcile_commit(path, identity=identity, test_mode=test_mode,
                                        request_id=request_id, expected_result=result)
            if outcome == "committed":
                connection.close()
                fresh, _ = _open(path, test_mode=test_mode)
                try:
                    reconciled_head = _read_ledger_head_snapshot(fresh)
                finally:
                    fresh.close()
                return {"status": "issued", "artifact": result,
                        "ledger_head_sha256": reconciled_head, "request_id": request_id}
            if outcome == "not_committed":
                raise OwnerGenerationIssueUnavailable(
                    "STORAGE_OWNER_GENERATION_ISSUER_COMMIT_NOT_APPLIED",
                ) from exc
            raise OwnerGenerationIssueUnavailable(
                "STORAGE_OWNER_GENERATION_ISSUER_OUTCOME_UNKNOWN",
            ) from exc
        raise
    finally:
        connection.close()


def _issue_for_test(path: Path, *, request: dict, signer: Ed25519PrivateKey) -> dict:
    reservation = _reserve(path, test_mode=True, **request)
    if reservation["status"] == "issued":
        return {"status": "issued", "artifact": reservation["request_artifact"],
                "ledger_head_sha256": reservation["ledger_head_sha256"], "request_id": request["request_id"]}
    return _commit(path, test_mode=True, request_id=request["request_id"],
                   expected_ledger_head_sha256=reservation["ledger_head_sha256"], signer=signer)


def initialize_owner_generation_ledger() -> None:
    """Provision the fixed private ledger once; never auto-initialize on ingest."""
    if not sys.platform.startswith("linux"):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_LINUX_REQUIRED")
    if not ISSUER_PRIVATE_DIRECTORY.is_absolute():
        _fail("STORAGE_OWNER_GENERATION_ISSUER_PATH_INVALID")
    if ISSUER_DATABASE_PATH.exists() or ISSUER_DATABASE_PATH.is_symlink():
        _fail("STORAGE_OWNER_GENERATION_ISSUER_LEDGER_EXISTS")
    if (not ISSUER_PRIVATE_DIRECTORY.is_dir() or ISSUER_PRIVATE_DIRECTORY.is_symlink()
            or ISSUER_PRIVATE_DIRECTORY.resolve(strict=True) != ISSUER_PRIVATE_DIRECTORY):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_PATH_INVALID")
    parent = ISSUER_PRIVATE_DIRECTORY.lstat()
    if parent.st_uid != 0 or stat.S_IMODE(parent.st_mode) & 0o077:
        _fail("STORAGE_OWNER_GENERATION_ISSUER_PATH_INVALID")
    connection = _empty_ledger(ISSUER_DATABASE_PATH, test_mode=False)
    connection.close()


def read_owner_generation_ledger_head() -> dict:
    """Read the current ledger head for comparison with an independent off-host pin."""
    if not sys.platform.startswith("linux"):
        _fail("STORAGE_OWNER_GENERATION_ISSUER_LINUX_REQUIRED")
    connection, identity = _open(ISSUER_DATABASE_PATH, test_mode=False)
    try:
        head = _read_ledger_head_snapshot(connection)
        _require_identity(ISSUER_DATABASE_PATH, identity, test_mode=False)
        return {"ledger_head_sha256": head, "rollback_protection": "not_provided"}
    finally:
        connection.close()


def _issue_pair_for_test(path: Path, *, signer: Ed25519PrivateKey, **kwargs) -> dict:
    """Synthetic temp-path-only orchestration; no production path override."""
    request = _request_from_args(**kwargs)
    # The test helper models two process boundaries: durable reserve, then sign/commit.
    reserved = _reserve(path, test_mode=True, **kwargs)
    return _commit(path, test_mode=True, request_id=request["request_id"],
                   expected_ledger_head_sha256=reserved["ledger_head_sha256"], signer=signer)
