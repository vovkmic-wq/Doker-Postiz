"""Volume-backed C05 artifact store (first vertical slice, local backend)."""

from __future__ import annotations

import hashlib
import base64
import json
import os
import re
import sqlite3
import stat
import uuid
import zlib
from collections.abc import Iterator
from contextlib import ExitStack, closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


MAX_BYTES = 1_073_741_824
CHUNK_LIMIT = 262_144
SCOPES = {
    "source",
    "preparation",
    "editorial",
    "publishing",
    "feedback",
    "advertising",
    "maintenance",
}
KINDS = {
    "source_original",
    "source_terms",
    "license_evidence",
    "model_raw",
    "language_raw",
    "photo",
    "video",
    "conversion_map",
    "quality_evidence",
    "publication_snapshot",
    "delivery_evidence",
    "reader_evidence",
    "campaign_creative",
    "policy_definition",
    "maintenance_bundle",
}
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SHA = re.compile(r"^[0-9a-f]{64}$")


class AssetError(ValueError):
    """A stable C05 error code, safe to return to a caller."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _utc_iso(value: datetime) -> str:
    if value.tzinfo is None:
        raise AssetError("STORAGE_INVALID")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _id(value: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise AssetError("INPUT_INVALID")
    return value


def _sha(value: str) -> str:
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise AssetError("INPUT_INVALID")
    return value


def _sniff(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "video/mp4"
    if b"\x00" not in data:
        try:
            data.decode("utf-8")
            return "text/plain"
        except UnicodeDecodeError:
            pass
    return "application/octet-stream"


_RSS_MAGIC = b"\x00C05-RSS-Z1\x00"
_MAX_XML = 16 * 1024 * 1024


def _unpack_xml(stream, size, digest):
    """Decode only a smaller stored frame. Original bytes always win at equal size."""
    physical = os.fstat(stream.fileno()).st_size
    if physical == size:
        return None
    if not 0 < physical < size <= _MAX_XML or stream.read(len(_RSS_MAGIC)) != _RSS_MAGIC:
        raise AssetError("HASH_MISMATCH")
    decoder = zlib.decompressobj()
    try:
        data = decoder.decompress(stream.read(physical), size + 1)
    except zlib.error as exc:
        raise AssetError("HASH_MISMATCH") from exc
    if (len(data) != size or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
            or hashlib.sha256(data).hexdigest() != digest):
        raise AssetError("HASH_MISMATCH")
    return data


def _object_hash(path, record):
    size, digest = record["byte_length"], record["asset"]["sha256"]
    with path.open("rb") as stream:
        if _unpack_xml(stream, size, digest) is not None:
            return size, digest
        return size, hashlib.file_digest(stream, "sha256").hexdigest()


def _pack_news_xml(path, upload, record):
    """Keep the original C05 identity and verify the compressed file before replacement."""
    size, digest = record["byte_length"], record["asset"]["sha256"]
    if (os.environ.get("C05_NEWS_XML_COMPRESSION") != "1" or not 512 <= size <= _MAX_XML
            or upload["owner"] != "news-worker:news-ru-production-vm113"
            or upload["scope"] != "source" or upload["mode"] != "create"
            or upload["operation_id"] != "raw-" + digest[:48]
            or upload["trace_id"] != "source-raw-" + digest[:32]):
        return
    data = path.read_bytes()
    if not re.match(rb"(?:\xef\xbb\xbf)?\s*<(?:\?xml\b|rss\b|feed\b|rdf:RDF\b)", data):
        return
    packed = _RSS_MAGIC + zlib.compress(data, level=3)
    if len(packed) >= size:
        return
    temp = path.with_name("assembled.packed")
    with temp.open("xb") as out:
        try:
            out.write(packed)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            out.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        if _object_hash(temp, record) != (size, digest):
            raise AssetError("HASH_MISMATCH")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _validate_spec(spec: dict[str, Any]) -> None:
    if not isinstance(spec, dict) or set(spec) != {
        "byte_length",
        "media_type",
        "sha256",
        "metadata",
    }:
        raise AssetError("INPUT_INVALID")
    length = spec["byte_length"]
    if not isinstance(length, int) or isinstance(length, bool) or not 0 <= length <= MAX_BYTES:
        raise AssetError(
            "CONTENT_TOO_LARGE"
            if isinstance(length, int) and length > MAX_BYTES
            else "INPUT_INVALID"
        )
    if _sha(spec["sha256"]) != spec["sha256"]:
        raise AssetError("INPUT_INVALID")
    metadata = spec["metadata"]
    required = {"kind", "scope", "privacy", "rights_evidence"}
    if (
        not isinstance(metadata, dict)
        or not required <= set(metadata)
        or set(metadata) - (required | {"source_url", "credit", "retention_until"})
    ):
        raise AssetError("INPUT_INVALID")
    if (
        metadata["kind"] not in KINDS
        or metadata["scope"] not in SCOPES
        or metadata["privacy"] not in {"public_source", "internal", "restricted"}
    ):
        raise AssetError("INPUT_INVALID")
    evidence = metadata["rights_evidence"]
    if not isinstance(evidence, list) or len(evidence) > 64:
        raise AssetError("INPUT_INVALID")
    for ref in evidence:
        if not isinstance(ref, dict) or set(ref) != {"asset_id", "revision", "sha256"}:
            raise AssetError("INPUT_INVALID")
        _id(ref["asset_id"])
        _sha(ref["sha256"])
        if not isinstance(ref["revision"], int) or ref["revision"] < 1:
            raise AssetError("INPUT_INVALID")
    media = spec["media_type"]
    if not isinstance(media, str) or not re.fullmatch(
        r"[a-z0-9][a-z0-9.+-]{0,47}/[a-z0-9][a-z0-9.+-]{0,63}", media
    ):
        raise AssetError("INPUT_INVALID")
    if "source_url" in metadata and (
        not isinstance(metadata["source_url"], str)
        or not metadata["source_url"].startswith(("https://", "http://"))
    ):
        raise AssetError("INPUT_INVALID")


class VolumeAssetStore:
    """SQLite manifest plus opaque content-addressed files under a mounted volume."""

    def __init__(
        self, root: str | Path, *, max_upload_bytes: int = MAX_BYTES, chunk_limit: int = CHUNK_LIMIT
    ):
        self.root = Path(root).resolve()
        self.max_upload_bytes = min(max_upload_bytes, MAX_BYTES)
        self.chunk_limit = min(chunk_limit, CHUNK_LIMIT)
        if self.chunk_limit < 1 or self.max_upload_bytes < 0:
            raise ValueError("invalid store limits")
        self.stage = self.root / "staging"
        self.objects = self.root / "objects"
        self.stage.mkdir(parents=True, exist_ok=True)
        self.objects.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "manifest.sqlite3"
        if (
            self.stage.is_symlink()
            or self.objects.is_symlink()
            or self.stage.resolve().parent != self.root
            or self.objects.resolve().parent != self.root
            or self.db_path.is_symlink()
        ):
            raise ValueError("ARTIFACT_STORE_PATH_INVALID")
        with self._db() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS uploads (
                    upload_id TEXT PRIMARY KEY, owner TEXT NOT NULL, scope TEXT NOT NULL,
                    operation_id TEXT NOT NULL, trace_id TEXT NOT NULL, spec TEXT NOT NULL,
                    mode TEXT NOT NULL, parent TEXT, next_offset INTEGER NOT NULL DEFAULT 0,
                    expires_at TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'staging', record TEXT,
                    pending_record TEXT, pending_object TEXT,
                    UNIQUE(owner, operation_id)
                );
                CREATE TABLE IF NOT EXISTS chunks (
                    upload_id TEXT NOT NULL, offset INTEGER NOT NULL, byte_length INTEGER NOT NULL,
                    sha256 TEXT NOT NULL, PRIMARY KEY(upload_id, offset),
                    FOREIGN KEY(upload_id) REFERENCES uploads(upload_id)
                );
                CREATE TABLE IF NOT EXISTS assets (
                    asset_id TEXT NOT NULL, revision INTEGER NOT NULL, sha256 TEXT NOT NULL,
                    record TEXT NOT NULL, owner TEXT NOT NULL, scope TEXT NOT NULL,
                    object_name TEXT NOT NULL UNIQUE, retired_at TEXT, purging_operation_id TEXT,
                    PRIMARY KEY(asset_id, revision),
                    UNIQUE(asset_id, sha256)
                );
                CREATE TABLE IF NOT EXISTS asset_pins (
                    asset_id TEXT NOT NULL, revision INTEGER NOT NULL, reference_id TEXT NOT NULL,
                    scope TEXT NOT NULL, pinned_at TEXT NOT NULL, key_id TEXT, signature TEXT,
                    PRIMARY KEY(asset_id, revision, reference_id, scope),
                    FOREIGN KEY(asset_id, revision) REFERENCES assets(asset_id, revision)
                );
                CREATE TABLE IF NOT EXISTS export_checkpoints (
                    checkpoint_id TEXT PRIMARY KEY, manifest_sha256 TEXT NOT NULL,
                    total_revisions INTEGER NOT NULL, entries_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS import_sessions (
                    checkpoint_id TEXT PRIMARY KEY, manifest_sha256 TEXT NOT NULL,
                    sealed_total INTEGER, seal_operation_id TEXT, sealed_at TEXT
                );
                CREATE TABLE IF NOT EXISTS import_entries (
                    checkpoint_id TEXT NOT NULL, asset_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    upload_id TEXT NOT NULL UNIQUE, entry_json TEXT NOT NULL,
                    PRIMARY KEY(checkpoint_id, asset_id, revision),
                    FOREIGN KEY(checkpoint_id) REFERENCES import_sessions(checkpoint_id),
                    FOREIGN KEY(upload_id) REFERENCES uploads(upload_id)
                );
                CREATE TABLE IF NOT EXISTS purge_audit (
                    operation_id TEXT PRIMARY KEY, request_json TEXT NOT NULL,
                    authorization_id TEXT NOT NULL, decision_sha256 TEXT NOT NULL,
                    audit_id TEXT NOT NULL UNIQUE, asset_id TEXT NOT NULL,
                    revision INTEGER NOT NULL, object_name TEXT NOT NULL,
                    state TEXT NOT NULL, retired_at TEXT
                );
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(uploads)")}
            if "pending_record" not in columns:
                db.execute("ALTER TABLE uploads ADD COLUMN pending_record TEXT")
            if "pending_object" not in columns:
                db.execute("ALTER TABLE uploads ADD COLUMN pending_object TEXT")
            pin_columns = {row[1] for row in db.execute("PRAGMA table_info(asset_pins)")}
            if "key_id" not in pin_columns:
                db.execute("ALTER TABLE asset_pins ADD COLUMN key_id TEXT")
            if "signature" not in pin_columns:
                db.execute("ALTER TABLE asset_pins ADD COLUMN signature TEXT")
            asset_columns = {row[1] for row in db.execute("PRAGMA table_info(assets)")}
            if "retired_at" not in asset_columns:
                db.execute("ALTER TABLE assets ADD COLUMN retired_at TEXT")
            if "purging_operation_id" not in asset_columns:
                db.execute("ALTER TABLE assets ADD COLUMN purging_operation_id TEXT")

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.db_path, timeout=10, isolation_level="IMMEDIATE")) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            with db:
                yield db

    @staticmethod
    def _current_manifest_entries(db: sqlite3.Connection) -> list[dict[str, Any]]:
        rows = db.execute(
            "SELECT record,asset_id,revision FROM assets "
            "WHERE retired_at IS NULL AND purging_operation_id IS NULL ORDER BY asset_id,revision"
        ).fetchall()
        entries = []
        for row in rows:
            record = json.loads(row["record"])
            pins = db.execute(
                "SELECT reference_id,scope FROM asset_pins "
                "WHERE asset_id=? AND revision=? ORDER BY reference_id,scope",
                (row["asset_id"], row["revision"]),
            ).fetchall()
            entries.append(
                {
                    "record": record,
                    "pins": [
                        {
                            "asset": record["asset"],
                            "reference_id": pin["reference_id"],
                            "scope": pin["scope"],
                        }
                        for pin in pins
                    ],
                }
            )
        return entries

    @staticmethod
    def _principal(
        principal: dict[str, Any], scope: str, *, write: bool = False
    ) -> tuple[str, str]:
        if (
            not isinstance(principal, dict)
            or not isinstance(principal.get("subject"), str)
            or not principal["subject"]
        ):
            raise AssetError("ACCESS_DENIED")
        allowed = principal.get("write_scopes" if write else "read_scopes", [])
        if scope not in allowed and "*" not in allowed:
            raise AssetError("ACCESS_DENIED")
        return principal["subject"], scope

    def restore_news_operations(
        self, principal, *, source, instance_id, checkpoint_id, manifest_sha256, total_revisions
    ):
        """Rebind content-addressed uploads from the original C05 journal after a sealed import."""
        self._principal(principal, "maintenance", write=True)
        self._principal(principal, "source", write=True)
        source._principal(principal, "maintenance")
        source._principal(principal, "source")
        if not isinstance(instance_id, str) or not re.fullmatch(
            r"[a-z][a-z0-9-]{1,63}", instance_id
        ):
            raise AssetError("INPUT_INVALID")
        owner = "news-worker:" + instance_id
        if source.db_path.samefile(self.db_path):
            raise AssetError("INPUT_INVALID")
        self.verify_import_checkpoint(
            principal,
            checkpoint_id=checkpoint_id,
            manifest_sha256=manifest_sha256,
            total_revisions=total_revisions,
        )
        restored = 0
        with (
            closing(
                sqlite3.connect(source.db_path.resolve().as_uri() + "?mode=ro", uri=True)
            ) as origin,
            self._db() as db,
        ):
            origin.row_factory = sqlite3.Row
            origin.execute("BEGIN")
            session = db.execute(
                "SELECT * FROM import_sessions WHERE checkpoint_id=?", (checkpoint_id,)
            ).fetchone()
            if (
                not session
                or session["sealed_at"] is None
                or session["manifest_sha256"] != manifest_sha256
                or session["sealed_total"] != total_revisions
            ):
                raise AssetError("INPUT_CONFLICT")
            for entry in self._verify_import_contents(
                db, checkpoint_id, manifest_sha256, total_revisions
            ):
                record = entry["record"]
                if (
                    record["metadata"].get("kind") != "source_original"
                    or record["metadata"]["scope"] != "source"
                ):
                    continue
                digest = record["asset"]["sha256"]
                original = source._live_asset_row(origin, principal, record["asset"])
                if original["record"] != _canonical(record):
                    raise AssetError("INPUT_CONFLICT")
                op = "raw-" + digest[:48]
                row = origin.execute(
                    "SELECT * FROM uploads WHERE owner=? AND operation_id=?", (owner, op)
                ).fetchone()
                spec = {key: record[key] for key in ("byte_length", "media_type", "metadata")}
                spec["sha256"] = digest
                if (
                    not row
                    or row["mode"] != "create"
                    or row["state"] != "finalized"
                    or row["trace_id"] != "source-raw-" + digest[:32]
                    or row["scope"] != "source"
                    or row["record"] != _canonical(record)
                    or row["spec"] != _canonical(spec)
                    or row["parent"] is not None
                    or row["next_offset"] != record["byte_length"]
                ):
                    raise AssetError("INPUT_CONFLICT")
                prior = db.execute(
                    "SELECT * FROM uploads WHERE owner=? AND operation_id=?", (owner, op)
                ).fetchone()
                if prior:
                    # Finalization scratch paths belong to the origin volume only.
                    if any(
                        prior[k] != row[k]
                        for k in row.keys()
                        if k not in ("pending_record", "pending_object")
                    ):
                        raise AssetError("INPUT_CONFLICT")
                    continue
                if db.execute(
                    "SELECT 1 FROM uploads WHERE upload_id=?", (row["upload_id"],)
                ).fetchone():
                    raise AssetError("INPUT_CONFLICT")
                db.execute(
                    "INSERT INTO uploads(upload_id,owner,scope,operation_id,trace_id,spec,mode,parent,next_offset,"
                    "expires_at,state,record) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    tuple(
                        row[k]
                        for k in (
                            "upload_id",
                            "owner",
                            "scope",
                            "operation_id",
                            "trace_id",
                            "spec",
                            "mode",
                            "parent",
                            "next_offset",
                            "expires_at",
                            "state",
                            "record",
                        )
                    ),
                )
                restored += 1
        return restored

    def begin(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        """Create or inspect an immutable-asset upload owned by the principal.

        Reusing an operation ID with the same specification returns its upload;
        changed inputs raise ``AssetError``. The returned staging state is
        durable metadata, not proof that bytes were finalized.
        """
        if not isinstance(request, dict) or request.get("mode") not in {"create", "revise"}:
            raise AssetError("INPUT_INVALID")
        mode = request["mode"]
        required = {"mode", "operation_id", "trace_id", "spec"} | (
            {"parent"} if mode == "revise" else set()
        )
        if set(request) != required:
            raise AssetError("INPUT_INVALID")
        _id(request["operation_id"])
        _id(request["trace_id"])
        _validate_spec(request["spec"])
        spec = request["spec"]
        if spec["byte_length"] > self.max_upload_bytes:
            raise AssetError("CONTENT_TOO_LARGE")
        owner, scope = self._principal(principal, spec["metadata"]["scope"], write=True)
        parent = request.get("parent")
        if mode == "revise":
            parent = self._ref(parent)
            if parent["sha256"] == spec["sha256"]:
                raise AssetError("ASSET_IMMUTABLE")
        now = datetime.now(timezone.utc)
        with self._db() as db:
            if parent:
                self._live_asset_row(db, principal, parent)
            for evidence_ref in spec["metadata"]["rights_evidence"]:
                self._live_asset_row(db, principal, evidence_ref)
            prior = db.execute(
                "SELECT * FROM uploads WHERE owner=? AND operation_id=?",
                (owner, request["operation_id"]),
            ).fetchone()
            if prior:
                if (
                    prior["spec"] != _canonical(spec)
                    or prior["mode"] != mode
                    or prior["parent"] != (_canonical(parent) if parent else None)
                    or prior["trace_id"] != request["trace_id"]
                ):
                    raise AssetError("INPUT_CONFLICT")
                return self._upload_view(prior)
            upload_id = "upl-" + uuid.uuid4().hex
            db.execute(
                "INSERT INTO uploads(upload_id,owner,scope,operation_id,trace_id,spec,mode,parent,expires_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    upload_id,
                    owner,
                    scope,
                    request["operation_id"],
                    request["trace_id"],
                    _canonical(spec),
                    mode,
                    _canonical(parent) if parent else None,
                    _utc_iso(now + timedelta(hours=24)),
                ),
            )
            return {
                "state": "staging",
                "upload": {
                    "upload_id": upload_id,
                    "byte_length": spec["byte_length"],
                    "next_offset": 0,
                    "chunk_limit": self.chunk_limit,
                    "expires_at": _utc_iso(now + timedelta(hours=24)),
                },
            }

    @staticmethod
    def _upload_view(row: sqlite3.Row) -> dict[str, Any]:
        if row["state"] == "finalized":
            return {"state": "finalized", "record": json.loads(row["record"])}
        spec = json.loads(row["spec"])
        expires_at = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
        return {
            "state": "staging",
            "upload": {
                "upload_id": row["upload_id"],
                "byte_length": spec["byte_length"],
                "next_offset": row["next_offset"],
                "chunk_limit": CHUNK_LIMIT,
                "expires_at": _utc_iso(expires_at),
            },
        }

    def write_chunk(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        """Persist the next hash-checked chunk for the caller's staging upload.

        An exact offset/hash replay is idempotent; conflicting or out-of-order
        chunks raise ``AssetError``. Success returns the next byte offset.
        """
        if not isinstance(request, dict) or set(request) != {
            "upload_id",
            "offset",
            "byte_length",
            "sha256",
            "data_base64",
        }:
            raise AssetError("INPUT_INVALID")
        import base64
        import binascii

        upload_id = _id(request["upload_id"])
        offset = request["offset"]
        if (
            not isinstance(offset, int)
            or isinstance(offset, bool)
            or offset < 0
            or not isinstance(request["byte_length"], int)
            or isinstance(request["byte_length"], bool)
            or not 1 <= request["byte_length"] <= self.chunk_limit
        ):
            raise AssetError("INPUT_INVALID")
        try:
            encoded = request["data_base64"]
            if not isinstance(encoded, str) or len(encoded) > 349_528:
                raise ValueError
            chunk = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError, TypeError):
            raise AssetError("INPUT_INVALID") from None
        digest = hashlib.sha256(chunk).hexdigest()
        if len(chunk) != request["byte_length"] or digest != _sha(request["sha256"]):
            raise AssetError("HASH_MISMATCH")
        with self._db() as db:
            row = db.execute("SELECT * FROM uploads WHERE upload_id=?", (upload_id,)).fetchone()
            if not row:
                raise AssetError("ASSET_NOT_FOUND")
            self._principal(principal, row["scope"], write=True)
            if row["owner"] != principal["subject"] or row["state"] != "staging":
                raise AssetError("ACCESS_DENIED")
            old = db.execute(
                "SELECT * FROM chunks WHERE upload_id=? AND offset=?", (upload_id, offset)
            ).fetchone()
            if old:
                if old["sha256"] != digest or old["byte_length"] != len(chunk):
                    raise AssetError("INPUT_CONFLICT")
                return {
                    "upload_id": upload_id,
                    "offset": offset,
                    "byte_length": len(chunk),
                    "next_offset": row["next_offset"],
                }
            spec = json.loads(row["spec"])
            if offset != row["next_offset"] or offset + len(chunk) > spec["byte_length"]:
                raise AssetError("INPUT_CONFLICT")
            upload_dir = self.stage / upload_id
            upload_dir.mkdir(mode=0o700, exist_ok=True)
            if upload_dir.is_symlink():
                raise AssetError("STORAGE_INVALID")
            path = upload_dir / f"{offset:010d}.chunk"
            temp = upload_dir / (f"{offset:010d}.tmp-" + uuid.uuid4().hex)
            with temp.open("xb") as stream:
                stream.write(chunk)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, path)
            next_offset = offset + len(chunk)
            db.execute(
                "INSERT INTO chunks VALUES(?,?,?,?)", (upload_id, offset, len(chunk), digest)
            )
            db.execute(
                "UPDATE uploads SET next_offset=? WHERE upload_id=?", (next_offset, upload_id)
            )
            return {
                "upload_id": upload_id,
                "offset": offset,
                "byte_length": len(chunk),
                "next_offset": next_offset,
            }

    def finalize(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        """Verify staged bytes and durably finalize the immutable asset record.

        Repeating the same upload/operation resolves the stored finalization
        state; validation, ownership, storage, or digest failures raise
        ``AssetError`` and do not authorize a different operation ID.
        """
        if not isinstance(request, dict) or set(request) != {"upload_id", "operation_id"}:
            raise AssetError("INPUT_INVALID")
        upload_id = _id(request["upload_id"])
        operation_id = _id(request["operation_id"])
        with self._db() as db:
            row = db.execute("SELECT * FROM uploads WHERE upload_id=?", (upload_id,)).fetchone()
            if not row:
                raise AssetError("ASSET_NOT_FOUND")
            self._principal(principal, row["scope"], write=True)
            if row["owner"] != principal["subject"] or row["operation_id"] != operation_id:
                raise AssetError("ACCESS_DENIED")
            if row["state"] == "finalized":
                return json.loads(row["record"])
            if row["state"] == "finalizing":
                record = json.loads(row["pending_record"])
                object_name = row["pending_object"]
                target = self.objects / object_name
                assembled = self.stage / upload_id / "assembled.bin"
                if target.is_symlink() or (assembled.exists() and assembled.is_symlink()):
                    raise AssetError("STORAGE_INVALID")
                if not target.exists():
                    if not assembled.is_file():
                        raise AssetError("ASSET_INCOMPLETE")
                    assembled_size, digest = _object_hash(assembled, record)
                    if (
                        digest != record["asset"]["sha256"]
                        or assembled_size != record["byte_length"]
                    ):
                        raise AssetError("HASH_MISMATCH")
                    os.replace(assembled, target)
                object_size, digest = _object_hash(target, record)
                if digest != record["asset"]["sha256"] or object_size != record["byte_length"]:
                    raise AssetError("HASH_MISMATCH")
                db.execute(
                    "INSERT OR IGNORE INTO assets(asset_id,revision,sha256,record,owner,scope,object_name) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (
                        record["asset"]["asset_id"],
                        record["asset"]["revision"],
                        record["asset"]["sha256"],
                        _canonical(record),
                        row["owner"],
                        row["scope"],
                        object_name,
                    ),
                )
                existing = db.execute(
                    "SELECT record FROM assets WHERE asset_id=? AND revision=?",
                    (record["asset"]["asset_id"], record["asset"]["revision"]),
                ).fetchone()
                if not existing or existing["record"] != _canonical(record):
                    raise AssetError("INPUT_CONFLICT")
                self._persist_import_pins(db, upload_id, record)
                db.execute(
                    "UPDATE uploads SET state='finalized',record=? WHERE upload_id=?",
                    (_canonical(record), upload_id),
                )
                return record
            spec = json.loads(row["spec"])
            upload_dir = self.stage / upload_id
            if upload_dir.is_symlink() or not upload_dir.is_dir():
                raise AssetError("ASSET_INCOMPLETE")
            path = upload_dir / "assembled.bin"
            path.unlink(missing_ok=True)
            data_hash = hashlib.sha256()
            assembled_size = 0
            with path.open("xb") as output:
                for chunk_row in db.execute(
                    "SELECT offset,byte_length,sha256 FROM chunks WHERE upload_id=? ORDER BY offset",
                    (upload_id,),
                ):
                    chunk_path = upload_dir / f"{chunk_row['offset']:010d}.chunk"
                    if (
                        chunk_path.is_symlink()
                        or not chunk_path.is_file()
                        or chunk_row["offset"] != assembled_size
                    ):
                        path.unlink(missing_ok=True)
                        raise AssetError("ASSET_INCOMPLETE")
                    chunk_bytes = chunk_path.read_bytes()
                    if (
                        len(chunk_bytes) != chunk_row["byte_length"]
                        or hashlib.sha256(chunk_bytes).hexdigest() != chunk_row["sha256"]
                    ):
                        path.unlink(missing_ok=True)
                        raise AssetError("HASH_MISMATCH")
                    output.write(chunk_bytes)
                    data_hash.update(chunk_bytes)
                    assembled_size += len(chunk_bytes)
                output.flush()
                os.fsync(output.fileno())
            if row["next_offset"] != spec["byte_length"] or assembled_size != spec["byte_length"]:
                path.unlink(missing_ok=True)
                raise AssetError("ASSET_INCOMPLETE")
            if data_hash.hexdigest() != spec["sha256"]:
                path.unlink(missing_ok=True)
                raise AssetError("HASH_MISMATCH")
            with path.open("rb") as stream:
                detected = _sniff(stream.read(8192))
            if detected != spec["media_type"]:
                path.unlink(missing_ok=True)
                raise AssetError("MEDIA_TYPE_REJECTED")
            imported_entry = None
            if row["mode"] == "import":
                imported_entry = db.execute(
                    "SELECT entry_json FROM import_entries WHERE upload_id=?", (upload_id,)
                ).fetchone()
                if not imported_entry:
                    path.unlink(missing_ok=True)
                    raise AssetError("INPUT_CONFLICT")
                imported_entry = json.loads(imported_entry["entry_json"])
                record = imported_entry["record"]
                asset_id = record["asset"]["asset_id"]
                revision = record["asset"]["revision"]
                if (
                    record["asset"]["sha256"] != spec["sha256"]
                    or record["byte_length"] != spec["byte_length"]
                    or record["media_type"] != spec["media_type"]
                    or record["metadata"] != spec["metadata"]
                ):
                    path.unlink(missing_ok=True)
                    raise AssetError("HASH_MISMATCH")
                existing = db.execute(
                    "SELECT record FROM assets WHERE asset_id=? AND revision=?",
                    (asset_id, revision),
                ).fetchone()
                if existing:
                    path.unlink(missing_ok=True)
                    raise AssetError("ASSET_IMMUTABLE")
            elif row["mode"] == "create":
                asset_id, revision = "asset-" + uuid.uuid4().hex, 1
            elif row["mode"] == "revise":
                parent = json.loads(row["parent"])
                asset_id, revision = parent["asset_id"], parent["revision"] + 1
                latest = db.execute(
                    "SELECT revision,sha256 FROM assets WHERE asset_id=? ORDER BY revision DESC LIMIT 1",
                    (asset_id,),
                ).fetchone()
                if (
                    not latest
                    or latest["revision"] != parent["revision"]
                    or latest["sha256"] != parent["sha256"]
                ):
                    raise AssetError("INPUT_CONFLICT")
            else:
                path.unlink(missing_ok=True)
                raise AssetError("INPUT_CONFLICT")
            if imported_entry is None:
                now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                asset_ref = {"asset_id": asset_id, "revision": revision, "sha256": spec["sha256"]}
                record = {
                    "asset": asset_ref,
                    "byte_length": spec["byte_length"],
                    "media_type": spec["media_type"],
                    "metadata": spec["metadata"],
                    "metadata_revision": 1,
                    "integrity": "verified",
                    "receipt_id": "rcpt-" + uuid.uuid4().hex,
                    "finalized_at": now,
                }
            object_name = f"{asset_id}-{revision}-{spec['sha256']}"
            target = self.objects / object_name
            if target.exists():
                raise AssetError("INPUT_CONFLICT")
            db.execute(
                "UPDATE uploads SET state='finalizing',pending_record=?,pending_object=? WHERE upload_id=?",
                (_canonical(record), object_name, upload_id),
            )
            db.commit()
            _pack_news_xml(path, row, record)
            os.replace(path, target)
            db.execute(
                "INSERT INTO assets(asset_id,revision,sha256,record,owner,scope,object_name) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    asset_id,
                    revision,
                    spec["sha256"],
                    _canonical(record),
                    row["owner"],
                    row["scope"],
                    object_name,
                ),
            )
            if imported_entry is not None:
                self._persist_import_pins(db, upload_id, record)
            db.execute(
                "UPDATE uploads SET state='finalized',record=? WHERE upload_id=?",
                (_canonical(record), upload_id),
            )
            return record

    @staticmethod
    def _persist_import_pins(
        db: sqlite3.Connection, upload_id: str, record: dict[str, Any]
    ) -> None:
        imported = db.execute(
            "SELECT entry_json FROM import_entries WHERE upload_id=?", (upload_id,)
        ).fetchone()
        if not imported:
            return
        pinned_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        entry = json.loads(imported["entry_json"])
        for pin in entry["pins"]:
            db.execute(
                "INSERT OR IGNORE INTO asset_pins(asset_id,revision,reference_id,scope,pinned_at) "
                "VALUES(?,?,?,?,?)",
                (
                    record["asset"]["asset_id"],
                    record["asset"]["revision"],
                    pin["reference_id"],
                    pin["scope"],
                    pinned_at,
                ),
            )

    def pin(
        self,
        principal: dict[str, Any],
        request: dict[str, Any],
        *,
        signer,
        key_id: str,
    ) -> dict[str, Any]:
        """Persist and Ed25519-sign an immutable asset reference pin.

        An exact reference replay returns its receipt; conflicting reuse or
        signing/authorization failures raise ``AssetError``.
        """
        if not isinstance(request, dict) or set(request) != {"asset", "reference_id", "scope"}:
            raise AssetError("INPUT_INVALID")
        asset = self._ref(request["asset"])
        reference_id = _id(request["reference_id"])
        scope = request["scope"]
        if scope not in SCOPES or not callable(signer):
            raise AssetError("INPUT_INVALID")
        self._principal(principal, scope, write=True)
        _id(key_id)
        with self._db() as db:
            self._live_asset_row(db, principal, asset)
            existing = db.execute(
                "SELECT pinned_at,key_id,signature FROM asset_pins "
                "WHERE asset_id=? AND revision=? AND reference_id=? AND scope=?",
                (asset["asset_id"], asset["revision"], reference_id, scope),
            ).fetchone()
            if existing and existing["key_id"] and existing["signature"]:
                return {
                    "pin": {"asset": asset, "reference_id": reference_id, "scope": scope},
                    "pinned_at": existing["pinned_at"],
                    "issuer": "artifact-store",
                    "key_id": existing["key_id"],
                    "signature": existing["signature"],
                }
            pinned_at = (
                existing["pinned_at"]
                if existing
                else datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            )
            signed = {
                "pin": {"asset": asset, "reference_id": reference_id, "scope": scope},
                "pinned_at": pinned_at,
                "issuer": "artifact-store",
                "key_id": key_id,
            }
            try:
                signature_bytes = signer(_canonical(signed).encode("utf-8"))
            except Exception:
                raise AssetError("PIN_SIGNING_FAILED") from None
            if not isinstance(signature_bytes, bytes) or len(signature_bytes) != 64:
                raise AssetError("PIN_SIGNING_FAILED")
            signature = base64.urlsafe_b64encode(signature_bytes).decode("ascii").rstrip("=")
            if existing:
                db.execute(
                    "UPDATE asset_pins SET key_id=?,signature=? WHERE asset_id=? AND revision=? "
                    "AND reference_id=? AND scope=?",
                    (key_id, signature, asset["asset_id"], asset["revision"], reference_id, scope),
                )
            else:
                db.execute(
                    "INSERT INTO asset_pins(asset_id,revision,reference_id,scope,pinned_at,key_id,signature) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (
                        asset["asset_id"],
                        asset["revision"],
                        reference_id,
                        scope,
                        pinned_at,
                        key_id,
                        signature,
                    ),
                )
            return {**signed, "signature": signature}

    @staticmethod
    def _ref(ref: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(ref, dict) or set(ref) != {"asset_id", "revision", "sha256"}:
            raise AssetError("INPUT_INVALID")
        _id(ref["asset_id"])
        _sha(ref["sha256"])
        if (
            not isinstance(ref["revision"], int)
            or isinstance(ref["revision"], bool)
            or ref["revision"] < 1
        ):
            raise AssetError("INPUT_INVALID")
        return ref

    def head(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        """Return metadata for an authorized immutable asset reference."""
        if not isinstance(request, dict) or set(request) != {"asset"}:
            raise AssetError("INPUT_INVALID")
        ref = self._ref(request["asset"])
        with self._db() as db:
            row = self._live_asset_row(db, principal, ref)
            return json.loads(row["record"])

    def _live_asset_row(self, db: sqlite3.Connection, principal, ref: dict[str, Any]) -> sqlite3.Row:
        row = db.execute(
            "SELECT * FROM assets WHERE asset_id=? AND revision=? AND sha256=?",
            (ref["asset_id"], ref["revision"], ref["sha256"]),
        ).fetchone()
        if not row:
            raise AssetError("ASSET_NOT_FOUND")
        if row["retired_at"] is not None or row["purging_operation_id"] is not None:
            raise AssetError("ASSET_RETIRED")
        self._principal(principal, row["scope"])
        return row

    def verify_asset(self, principal: dict[str, Any], ref: dict[str, Any]) -> dict[str, Any]:
        """Check that the exact asset is currently live and its bytes are intact."""
        ref = self._ref(ref)
        with self._db() as db:
            row = self._live_asset_row(db, principal, ref)
            record = json.loads(row["record"])
            if record["asset"] != ref:
                raise AssetError("STORAGE_INVALID")
            self._verify_object(row["object_name"], record)
            return record

    def read_chunk(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        """Read one bounded, authorized asset byte range with integrity metadata."""
        if not isinstance(request, dict) or set(request) != {"asset", "offset", "max_bytes"}:
            raise AssetError("INPUT_INVALID")
        record = self.head(principal, {"asset": request["asset"]})
        offset, limit = request["offset"], request["max_bytes"]
        if (
            not isinstance(offset, int)
            or isinstance(offset, bool)
            or offset < 0
            or not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= self.chunk_limit
        ):
            raise AssetError("INPUT_INVALID")
        with self._db() as db:
            row = db.execute(
                "SELECT object_name FROM assets WHERE asset_id=? AND revision=? AND sha256=?",
                (
                    record["asset"]["asset_id"],
                    record["asset"]["revision"],
                    record["asset"]["sha256"],
                ),
            ).fetchone()
        path = self.objects / row["object_name"]
        if path.is_symlink() or not path.is_file():
            raise AssetError("ASSET_INCOMPLETE")
        with path.open("rb") as stream:
            decoded = _unpack_xml(stream, record["byte_length"], record["asset"]["sha256"])
            if decoded is None:
                stream.seek(offset)
                data = stream.read(limit)
            else:
                data = decoded[offset:offset + limit]
        import base64

        return {
            "asset": record["asset"],
            "offset": offset,
            "byte_length": len(data),
            "total_bytes": record["byte_length"],
            "sha256": hashlib.sha256(data).hexdigest(),
            "data_base64": base64.b64encode(data).decode("ascii"),
            "eof": offset + len(data) >= record["byte_length"],
        }

    def inspect_upload(self, principal: dict[str, Any], operation_id: str) -> dict[str, Any]:
        """Inspect this principal's upload by operation ID without advancing it."""
        _id(operation_id)
        owner = principal.get("subject") if isinstance(principal, dict) else None
        with self._db() as db:
            row = db.execute(
                "SELECT * FROM uploads WHERE owner=? AND operation_id=?", (owner, operation_id)
            ).fetchone()
            if not row:
                return {"state": "missing"}
            self._principal(principal, row["scope"], write=True)
            if (
                datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc)
                and row["state"] != "finalized"
            ):
                return {"state": "expired", "upload_id": row["upload_id"]}
            return self._upload_view(row)

    def import_begin(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        """Stage one exact immutable manifest entry while preserving its ref.

        The returned session is incomplete until sealed; malformed or conflicting
        checkpoint data raises ``AssetError``.
        """
        if not isinstance(request, dict) or set(request) != {
            "checkpoint_id",
            "manifest_sha256",
            "operation_id",
            "entry",
        }:
            raise AssetError("INPUT_INVALID")
        checkpoint_id = _id(request["checkpoint_id"])
        manifest_sha = _sha(request["manifest_sha256"])
        operation_id = _id(request["operation_id"])
        entry = request["entry"]
        if not isinstance(entry, dict) or set(entry) != {"record", "pins"}:
            raise AssetError("INPUT_INVALID")
        record = entry["record"]
        if not isinstance(record, dict) or set(record) != {
            "asset",
            "byte_length",
            "media_type",
            "metadata",
            "metadata_revision",
            "integrity",
            "receipt_id",
            "finalized_at",
        }:
            raise AssetError("INPUT_INVALID")
        asset = self._ref(record["asset"])
        spec = {key: record[key] for key in ("byte_length", "media_type", "metadata")}
        spec["sha256"] = asset["sha256"]
        _validate_spec(spec)
        if (
            record["integrity"] != "verified"
            or record["metadata_revision"] != 1
            or not isinstance(record["receipt_id"], str)
            or not _ID.fullmatch(record["receipt_id"])
        ):
            raise AssetError("INPUT_INVALID")
        try:
            finalized_at = datetime.fromisoformat(record["finalized_at"].replace("Z", "+00:00"))
            if finalized_at.tzinfo is None:
                raise ValueError
        except (AttributeError, TypeError, ValueError):
            raise AssetError("INPUT_INVALID") from None
        pins = entry["pins"]
        if not isinstance(pins, list) or len(pins) > 1000:
            raise AssetError("INPUT_INVALID")
        normalized_pins = []
        for pin in pins:
            if not isinstance(pin, dict) or set(pin) != {"asset", "reference_id", "scope"}:
                raise AssetError("INPUT_INVALID")
            if self._ref(pin["asset"]) != asset or pin["scope"] not in SCOPES:
                raise AssetError("INPUT_INVALID")
            _id(pin["reference_id"])
            normalized_pins.append(pin)
        if len({_canonical(pin) for pin in normalized_pins}) != len(normalized_pins):
            raise AssetError("INPUT_INVALID")

        owner, scope = self._principal(principal, record["metadata"]["scope"], write=True)
        self._principal(principal, "maintenance", write=True)
        if spec["byte_length"] > self.max_upload_bytes:
            raise AssetError("CONTENT_TOO_LARGE")
        entry_json = _canonical({"record": record, "pins": normalized_pins})
        with self._db() as db:
            session = db.execute(
                "SELECT * FROM import_sessions WHERE checkpoint_id=?", (checkpoint_id,)
            ).fetchone()
            if session is None:
                db.execute(
                    "INSERT INTO import_sessions(checkpoint_id,manifest_sha256) VALUES(?,?)",
                    (checkpoint_id, manifest_sha),
                )
            elif session["manifest_sha256"] != manifest_sha or session["sealed_at"] is not None:
                raise AssetError("INPUT_CONFLICT")

            prior = db.execute(
                "SELECT * FROM uploads WHERE owner=? AND operation_id=?", (owner, operation_id)
            ).fetchone()
            if prior:
                imported = db.execute(
                    "SELECT entry_json,checkpoint_id FROM import_entries WHERE upload_id=?",
                    (prior["upload_id"],),
                ).fetchone()
                if (
                    prior["mode"] != "import"
                    or prior["spec"] != _canonical(spec)
                    or not imported
                    or imported["entry_json"] != entry_json
                    or imported["checkpoint_id"] != checkpoint_id
                ):
                    raise AssetError("INPUT_CONFLICT")
                if prior["state"] == "finalized":
                    return {"state": "finalized", "record": json.loads(prior["record"])}
                return {"state": "staging", "upload": self._upload_view(prior)["upload"]}

            existing = db.execute(
                "SELECT record FROM assets WHERE asset_id=? AND revision=?",
                (asset["asset_id"], asset["revision"]),
            ).fetchone()
            if existing:
                if existing["record"] == _canonical(record):
                    raise AssetError("INPUT_CONFLICT")
                raise AssetError("ASSET_IMMUTABLE")
            existing_entry = db.execute(
                "SELECT entry_json FROM import_entries WHERE checkpoint_id=? AND asset_id=? AND revision=?",
                (checkpoint_id, asset["asset_id"], asset["revision"]),
            ).fetchone()
            if existing_entry:
                raise AssetError("INPUT_CONFLICT")
            upload_id = "upl-" + uuid.uuid4().hex
            expires_at = _utc_iso(datetime.now(timezone.utc) + timedelta(hours=24))
            trace_id = "import-" + hashlib.sha256(checkpoint_id.encode()).hexdigest()[:32]
            db.execute(
                "INSERT INTO uploads(upload_id,owner,scope,operation_id,trace_id,spec,mode,parent,expires_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    upload_id,
                    owner,
                    scope,
                    operation_id,
                    trace_id,
                    _canonical(spec),
                    "import",
                    _canonical({"checkpoint_id": checkpoint_id}),
                    expires_at,
                ),
            )
            db.execute(
                "INSERT INTO import_entries(checkpoint_id,asset_id,revision,upload_id,entry_json) "
                "VALUES(?,?,?,?,?)",
                (checkpoint_id, asset["asset_id"], asset["revision"], upload_id, entry_json),
            )
            return {
                "state": "staging",
                "upload": {
                    "upload_id": upload_id,
                    "byte_length": spec["byte_length"],
                    "next_offset": 0,
                    "chunk_limit": self.chunk_limit,
                    "expires_at": expires_at,
                },
            }

    def import_seal(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        """Verify a complete imported checkpoint and every referenced byte object.

        An exact sealed checkpoint replays its receipt; a different operation
        or manifest conflicts with the durable session and raises ``AssetError``.
        """
        if not isinstance(request, dict) or set(request) != {
            "checkpoint_id",
            "manifest_sha256",
            "total_revisions",
            "operation_id",
        }:
            raise AssetError("INPUT_INVALID")
        checkpoint_id = _id(request["checkpoint_id"])
        manifest_sha = _sha(request["manifest_sha256"])
        operation_id = _id(request["operation_id"])
        total = request["total_revisions"]
        if not isinstance(total, int) or isinstance(total, bool) or total < 0:
            raise AssetError("INPUT_INVALID")
        self._principal(principal, "maintenance", write=True)
        with self._db() as db:
            session = db.execute(
                "SELECT * FROM import_sessions WHERE checkpoint_id=?", (checkpoint_id,)
            ).fetchone()
            if session is None and total == 0 and manifest_sha == hashlib.sha256(b"[]").hexdigest():
                sealed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                db.execute(
                    "INSERT INTO import_sessions(checkpoint_id,manifest_sha256,sealed_total,seal_operation_id,sealed_at) "
                    "VALUES(?,?,?,?,?)",
                    (checkpoint_id, manifest_sha, 0, operation_id, sealed_at),
                )
                return {
                    "state": "verified",
                    "checkpoint_id": checkpoint_id,
                    "manifest_sha256": manifest_sha,
                    "total_revisions": 0,
                    "sealed_at": sealed_at,
                }
            if not session or session["manifest_sha256"] != manifest_sha:
                raise AssetError("INPUT_CONFLICT")
            if session["sealed_at"] is not None:
                if session["seal_operation_id"] != operation_id or session["sealed_total"] != total:
                    raise AssetError("INPUT_CONFLICT")
                return {
                    "state": "verified",
                    "checkpoint_id": checkpoint_id,
                    "manifest_sha256": manifest_sha,
                    "total_revisions": total,
                    "sealed_at": session["sealed_at"],
                }
            self._verify_import_contents(db, checkpoint_id, manifest_sha, total)
            sealed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            db.execute(
                "UPDATE import_sessions SET sealed_total=?,seal_operation_id=?,sealed_at=? WHERE checkpoint_id=?",
                (total, operation_id, sealed_at, checkpoint_id),
            )
            return {
                "state": "verified",
                "checkpoint_id": checkpoint_id,
                "manifest_sha256": manifest_sha,
                "total_revisions": total,
                "sealed_at": sealed_at,
            }

    def verify_import_checkpoint(
        self, principal: dict[str, Any], *, checkpoint_id: str, manifest_sha256: str,
        total_revisions: int, expected_asset: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Check the current bytes of a sealed checkpoint with maintenance read access."""
        self._principal(principal, "maintenance")
        checkpoint_id, manifest_sha256 = _id(checkpoint_id), _sha(manifest_sha256)
        if type(total_revisions) is not int or total_revisions < 0:
            raise AssetError("INPUT_INVALID")
        if expected_asset is not None:
            expected_asset = self._ref(expected_asset)
            if total_revisions != 1:
                raise AssetError("INPUT_INVALID")
        with closing(sqlite3.connect(self.db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            session = db.execute(
                "SELECT manifest_sha256,sealed_total,sealed_at FROM import_sessions WHERE checkpoint_id=?",
                (checkpoint_id,),
            ).fetchone()
            if not session:
                raise AssetError("CHECKPOINT_NOT_FOUND")
            if (session["sealed_at"] is None or session["manifest_sha256"] != manifest_sha256
                    or session["sealed_total"] != total_revisions):
                raise AssetError("INPUT_CONFLICT")
            entries = self._verify_import_contents(db, checkpoint_id, manifest_sha256, total_revisions)
            result = {
                "state": "verified",
                "checkpoint_id": checkpoint_id,
                "manifest_sha256": manifest_sha256,
                "total_revisions": total_revisions,
                "sealed_at": session["sealed_at"],
            }
            if expected_asset is not None:
                record = entries[0]["record"]
                if record["asset"] != expected_asset:
                    raise AssetError("INPUT_CONFLICT")
                result["asset_record"] = record
            return result

    def _verify_import_contents(
        self, db: sqlite3.Connection, checkpoint_id: str, manifest_sha256: str, total: int,
    ) -> list[dict[str, Any]]:
        rows = db.execute(
            "SELECT i.entry_json,u.state,a.object_name,a.record,a.retired_at,a.purging_operation_id "
            "FROM import_entries i JOIN uploads u ON u.upload_id=i.upload_id "
            "LEFT JOIN assets a ON a.asset_id=i.asset_id AND a.revision=i.revision "
            "WHERE i.checkpoint_id=? ORDER BY i.asset_id,i.revision",
            (checkpoint_id,),
        ).fetchall()
        if len(rows) != total or any(
            row["state"] != "finalized" or not row["object_name"]
            or row["retired_at"] is not None or row["purging_operation_id"] is not None
            for row in rows
        ):
            raise AssetError("ASSET_INCOMPLETE")
        entries = [json.loads(row["entry_json"]) for row in rows]
        if hashlib.sha256(_canonical(entries).encode("utf-8")).hexdigest() != manifest_sha256:
            raise AssetError("HASH_MISMATCH")
        for row, entry in zip(rows, entries, strict=True):
            record = entry["record"]
            if row["record"] != _canonical(record):
                raise AssetError("INPUT_CONFLICT")
            self._verify_object(row["object_name"], record)
        return entries

    def _verify_object(self, object_name: str, record: dict[str, Any]) -> None:
        ref = record["asset"]
        expected_name = f"{ref['asset_id']}-{ref['revision']}-{ref['sha256']}"
        if object_name != expected_name:
            raise AssetError("STORAGE_INVALID")
        object_path = self.objects / expected_name
        if object_path.is_symlink() or not object_path.is_file():
            raise AssetError("ASSET_INCOMPLETE")
        if _object_hash(object_path, record) != (record["byte_length"], ref["sha256"]):
            raise AssetError("HASH_MISMATCH")

    def purge(
        self,
        principal: dict[str, Any],
        request: dict[str, Any],
        *,
        retention_authorizer,
    ) -> dict[str, Any]:
        """Retire one asset only after I11 proof and an exact current checkpoint.

        The operation ID is bound to its request; conflicts and unmet retention
        gates raise ``AssetError``. The receipt records the durable retirement.
        """
        if not isinstance(request, dict) or set(request) != {
            "asset",
            "operation_id",
            "checkpoint_id",
            "authorization_id",
            "unreferenced_evidence",
        }:
            raise AssetError("INPUT_INVALID")
        self._principal(principal, "maintenance", write=True)
        asset = self._ref(request["asset"])
        operation_id = _id(request["operation_id"])
        checkpoint_id = _id(request["checkpoint_id"])
        authorization_id = _id(request["authorization_id"])
        evidence = request["unreferenced_evidence"]
        if not isinstance(evidence, list) or not 1 <= len(evidence) <= 64:
            raise AssetError("INPUT_INVALID")
        evidence = [self._ref(ref) for ref in evidence]
        refs = [asset, *evidence]
        if len({_canonical(ref) for ref in refs}) != len(refs):
            raise AssetError("INPUT_INVALID")
        request_json = _canonical(
            {
                "asset": asset,
                "operation_id": operation_id,
                "checkpoint_id": checkpoint_id,
                "authorization_id": authorization_id,
                "unreferenced_evidence": evidence,
            }
        )

        with self._db() as db:
            prior = db.execute(
                "SELECT * FROM purge_audit WHERE operation_id=?", (operation_id,)
            ).fetchone()
            if prior:
                if prior["request_json"] != request_json:
                    raise AssetError("INPUT_CONFLICT")
                if prior["state"] == "retired":
                    return {
                        "state": "retired",
                        "asset": asset,
                        "audit_id": prior["audit_id"],
                        "retired_at": prior["retired_at"],
                    }
                row = db.execute(
                    "SELECT object_name,retired_at FROM assets WHERE asset_id=? AND revision=? AND sha256=?",
                    (asset["asset_id"], asset["revision"], asset["sha256"]),
                ).fetchone()
                if not row:
                    raise AssetError("ASSET_NOT_FOUND")
                object_name = row["object_name"]
                audit_id = prior["audit_id"]
            else:
                checkpoint = db.execute(
                    "SELECT entries_json,manifest_sha256 FROM export_checkpoints WHERE checkpoint_id=?",
                    (checkpoint_id,),
                ).fetchone()
                if not checkpoint:
                    raise AssetError("CHECKPOINT_NOT_FOUND")
                current_entries = self._current_manifest_entries(db)
                if (
                    checkpoint["entries_json"] != _canonical(current_entries)
                    or checkpoint["manifest_sha256"]
                    != hashlib.sha256(_canonical(current_entries).encode("utf-8")).hexdigest()
                ):
                    raise AssetError("CHECKPOINT_STALE")
                entry_refs = {
                    _canonical(entry["record"]["asset"]): entry["record"]
                    for entry in current_entries
                }
                for ref in refs:
                    if _canonical(ref) not in entry_refs:
                        raise AssetError("ASSET_NOT_FOUND")
                target_row = db.execute(
                    "SELECT * FROM assets WHERE asset_id=? AND revision=? AND sha256=?",
                    (asset["asset_id"], asset["revision"], asset["sha256"]),
                ).fetchone()
                if not target_row or target_row["retired_at"] or target_row["purging_operation_id"]:
                    raise AssetError("ASSET_RETIRED" if target_row else "ASSET_NOT_FOUND")

                now = datetime.now(timezone.utc)
                for ref in refs:
                    target_meta = entry_refs[_canonical(ref)]["metadata"]
                    retention_until = target_meta.get("retention_until")
                    if retention_until:
                        try:
                            deadline = datetime.fromisoformat(
                                retention_until.replace("Z", "+00:00")
                            )
                        except (AttributeError, TypeError, ValueError):
                            raise AssetError("RETENTION_BLOCKED") from None
                        if deadline.tzinfo is None or deadline > now:
                            raise AssetError("RETENTION_BLOCKED")
                    pins = db.execute(
                        "SELECT 1 FROM asset_pins WHERE asset_id=? AND revision=? LIMIT 1",
                        (ref["asset_id"], ref["revision"]),
                    ).fetchone()
                    if pins:
                        raise AssetError("RETENTION_BLOCKED")

                retiring = {(ref["asset_id"], ref["revision"]) for ref in refs}
                for row in db.execute(
                    "SELECT asset_id,revision,record FROM assets WHERE retired_at IS NULL"
                ):
                    record = json.loads(row["record"])
                    for evidence_ref in record.get("metadata", {}).get("rights_evidence", []):
                        if (evidence_ref["asset_id"], evidence_ref["revision"]) in retiring:
                            raise AssetError("RETENTION_BLOCKED")
                for upload in db.execute(
                    "SELECT spec,parent FROM uploads WHERE state IN ('staging','finalizing')"
                ):
                    if upload["parent"] is not None:
                        parent = json.loads(upload["parent"])
                        if (parent["asset_id"], parent["revision"]) in retiring:
                            raise AssetError("RETENTION_BLOCKED")
                    spec = json.loads(upload["spec"])
                    for evidence_ref in spec["metadata"].get("rights_evidence", []):
                        if (evidence_ref["asset_id"], evidence_ref["revision"]) in retiring:
                            raise AssetError("RETENTION_BLOCKED")

                auth_request = {
                    "authorization_id": authorization_id,
                    "asset": asset,
                    "checkpoint_id": checkpoint_id,
                    "unreferenced_evidence": evidence,
                }
                if not callable(retention_authorizer):
                    raise AssetError("RETENTION_AUTHORIZER_UNAVAILABLE")
                try:
                    proof = retention_authorizer(authorization_id, auth_request)
                except Exception:
                    raise AssetError("RETENTION_AUTHORIZATION_UNAVAILABLE") from None
                if (
                    not isinstance(proof, dict)
                    or proof.get("verified") is not True
                    or proof.get("decision") != "approved"
                    or proof.get("authorization_id") != authorization_id
                    or proof.get("asset") != asset
                    or proof.get("checkpoint_id") != checkpoint_id
                    or proof.get("unreferenced_evidence") != evidence
                    or not isinstance(proof.get("decision_sha256"), str)
                    or not _SHA.fullmatch(proof["decision_sha256"])
                    or proof.get("writer_barrier") is not True
                    or proof.get("references_clear") is not True
                    or proof.get("holds_clear") is not True
                    or proof.get("historical_refs_clear") is not True
                    or proof.get("unknown_refs_clear") is not True
                ):
                    raise AssetError("RETENTION_NOT_AUTHORIZED")
                object_name = target_row["object_name"]
                object_path = self.objects / object_name
                if object_path.is_symlink() or not object_path.is_file():
                    raise AssetError("ASSET_INCOMPLETE")
                record = json.loads(target_row["record"])
                if _object_hash(object_path, record) != (record["byte_length"], asset["sha256"]):
                    raise AssetError("HASH_MISMATCH")
                audit_id = "audit-" + uuid.uuid4().hex
                proof_hash = hashlib.sha256(_canonical(proof).encode("utf-8")).hexdigest()
                db.execute(
                    "INSERT INTO purge_audit VALUES(?,?,?,?,?,?,?,?,?,NULL)",
                    (
                        operation_id,
                        request_json,
                        authorization_id,
                        proof_hash,
                        audit_id,
                        asset["asset_id"],
                        asset["revision"],
                        object_name,
                        "purging",
                    ),
                )
                db.execute(
                    "UPDATE assets SET purging_operation_id=? WHERE asset_id=? AND revision=? AND retired_at IS NULL",
                    (operation_id, asset["asset_id"], asset["revision"]),
                )
                db.commit()

        # Serialize unlink and receipt across retries after the durable intent commit.
        with self._db() as db:
            receipt = db.execute(
                "SELECT retired_at FROM purge_audit WHERE operation_id=?", (operation_id,)
            ).fetchone()
            if receipt["retired_at"] is not None:
                return {
                    "state": "retired",
                    "asset": asset,
                    "audit_id": audit_id,
                    "retired_at": receipt["retired_at"],
                }
            object_path = self.objects / object_name
            if object_path.is_symlink():
                raise AssetError("STORAGE_INVALID")
            if object_path.exists():
                row = db.execute(
                    "SELECT record FROM assets WHERE asset_id=? AND revision=?",
                    (asset["asset_id"], asset["revision"]),
                ).fetchone()
                record = json.loads(row["record"])
                if _object_hash(object_path, record) != (record["byte_length"], asset["sha256"]):
                    raise AssetError("HASH_MISMATCH")
                object_path.unlink()
            if os.name == "posix":
                # Recovery must also sync a deletion that happened before a crash.
                try:
                    directory_fd = os.open(self.objects, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                    try:
                        os.fsync(directory_fd)
                    finally:
                        os.close(directory_fd)
                except OSError:
                    raise AssetError("STORAGE_INVALID") from None
            retired_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            db.execute(
                "UPDATE assets SET retired_at=?,purging_operation_id=NULL "
                "WHERE asset_id=? AND revision=? AND purging_operation_id=?",
                (retired_at, asset["asset_id"], asset["revision"], operation_id),
            )
            db.execute(
                "UPDATE purge_audit SET state='retired',retired_at=? WHERE operation_id=?",
                (retired_at, operation_id),
            )
            return {
                "state": "retired",
                "asset": asset,
                "audit_id": audit_id,
                "retired_at": retired_at,
            }

    def reclaim_finalized_staging(
        self, principal: dict[str, Any], request: dict[str, Any], *,
        rss_receipt_sha256: str | None = None,
    ) -> dict[str, Any]:
        """Remove temporary chunks for one finalized upload with a verified object."""
        if not isinstance(request, dict) or set(request) != {"upload_id", "asset"}:
            raise AssetError("INPUT_INVALID")
        upload_id, asset = _id(request["upload_id"]), self._ref(request["asset"])
        owner, _ = self._principal(principal, "maintenance", write=True)
        if os.name != "posix":
            raise AssetError("STAGING_RECLAIM_PLATFORM_UNSUPPORTED")

        with self._db() as db, ExitStack() as descriptors:
            upload = db.execute("SELECT * FROM uploads WHERE upload_id=?", (upload_id,)).fetchone()
            if not upload or upload["owner"] != owner:
                raise AssetError("ACCESS_DENIED")
            if upload["state"] != "finalized":
                raise AssetError("STAGING_RECLAIM_NOT_FINALIZED")
            record = json.loads(upload["record"])
            if rss_receipt_sha256 is not None:
                if db.execute(
                    "SELECT 1 FROM asset_pins WHERE asset_id=? AND revision=? LIMIT 1",
                    (asset["asset_id"], asset["revision"]),
                ).fetchone():
                    raise AssetError("STAGING_RECLAIM_PINNED")
                # РџРѕРІС‚РѕСЂРЅР°СЏ СЃРІРµСЂРєР° РїРѕРґ Р±Р»РѕРєРёСЂРѕРІРєРѕР№ SQLite РЅРµРїРѕСЃСЂРµРґСЃС‚РІРµРЅРЅРѕ РїРµСЂРµРґ РѕС‡РёСЃС‚РєРѕР№.
                finalized = datetime.fromisoformat(record["finalized_at"].replace("Z", "+00:00"))
                if (
                    upload["scope"] != "source" or upload["mode"] != "create"
                    or upload["operation_id"] != "raw-" + asset["sha256"][:48]
                    or upload["trace_id"] != "source-raw-" + asset["sha256"][:32]
                    or finalized.tzinfo is None
                    or finalized > datetime.now(timezone.utc) - timedelta(days=1)
                    or hashlib.sha256(upload["record"].encode()).hexdigest() != rss_receipt_sha256
                ):
                    raise AssetError("STAGING_RECLAIM_RSS_INELIGIBLE")
            if record["asset"] != asset:
                raise AssetError("INPUT_CONFLICT")
            object_name = f"{asset['asset_id']}-{asset['revision']}-{asset['sha256']}"
            current = db.execute(
                "SELECT record,object_name,retired_at,purging_operation_id FROM assets "
                "WHERE asset_id=? AND revision=? AND sha256=?",
                (asset["asset_id"], asset["revision"], asset["sha256"]),
            ).fetchone()
            if (not current or current["record"] != upload["record"] or current["object_name"] != object_name
                    or current["retired_at"] or current["purging_operation_id"]):
                raise AssetError("STAGING_RECLAIM_OBJECT_UNAVAILABLE")

            def open_directory(path, parent=None):
                fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                descriptors.callback(os.close, fd)
                return fd

            def verify_file(parent, name, size, digest):
                with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent), "rb") as stream:
                    info = os.fstat(stream.fileno())
                    if (parent == objects and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                            and _unpack_xml(stream, size, digest) is not None):
                        return info.st_blocks * 512
                    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != size
                            or hashlib.file_digest(stream, "sha256").hexdigest() != digest):
                        raise AssetError("STAGING_RECLAIM_CONTENT_MISMATCH")
                    return info.st_blocks * 512

            root = open_directory(self.root)
            objects = open_directory("objects", root)
            verify_file(objects, object_name, record["byte_length"], asset["sha256"])
            staging = open_directory("staging", root)
            try:
                directory = open_directory(upload_id, staging)
            except FileNotFoundError:
                return {"upload_id": upload_id, "asset": asset, "chunks_removed": 0, "allocated_bytes": 0}
            chunks = {
                f"{row['offset']:010d}.chunk": (row["byte_length"], row["sha256"])
                for row in db.execute(
                    "SELECT offset,byte_length,sha256 FROM chunks WHERE upload_id=?", (upload_id,)
                )
            }
            names = sorted(os.listdir(directory))
            if any(name not in chunks for name in names):
                raise AssetError("STAGING_RECLAIM_UNEXPECTED_FILE")
            allocated = sum(verify_file(directory, name, *chunks[name]) for name in names)
            for name in names:
                os.unlink(name, dir_fd=directory)
            os.fsync(directory)
            os.rmdir(upload_id, dir_fd=staging)
            os.fsync(staging)
            return {"upload_id": upload_id, "asset": asset, "chunks_removed": len(names), "allocated_bytes": allocated}

    def export_manifest(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        """Freeze a maintenance checkpoint and return one bounded manifest page.

        Subsequent pages use the checkpoint cursor; invalid cursors or an active
        retention operation raise ``AssetError``.
        """
        if (
            not isinstance(request, dict)
            or set(request) - {"checkpoint_id", "limit", "cursor"}
            or not {"checkpoint_id", "limit"} <= set(request)
        ):
            raise AssetError("INPUT_INVALID")
        self._principal(principal, "maintenance")
        checkpoint_id = _id(request["checkpoint_id"])
        limit = request["limit"]
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 20:
            raise AssetError("INPUT_INVALID")

        offset = 0
        with self._db() as db:
            if db.execute("SELECT 1 FROM purge_audit WHERE state='purging' LIMIT 1").fetchone():
                raise AssetError("RETENTION_OPERATION_IN_PROGRESS")
            checkpoint = db.execute(
                "SELECT * FROM export_checkpoints WHERE checkpoint_id=?", (checkpoint_id,)
            ).fetchone()
            if checkpoint is None:
                entries = self._current_manifest_entries(db)
                entries_json = _canonical(entries)
                digest = hashlib.sha256(entries_json.encode("utf-8")).hexdigest()
                created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                db.execute(
                    "INSERT INTO export_checkpoints VALUES(?,?,?,?,?)",
                    (checkpoint_id, digest, len(entries), entries_json, created_at),
                )
                checkpoint = db.execute(
                    "SELECT * FROM export_checkpoints WHERE checkpoint_id=?", (checkpoint_id,)
                ).fetchone()

            if request.get("cursor") is not None:
                token = request["cursor"]
                if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,512}", token):
                    raise AssetError("INPUT_INVALID")
                try:
                    padded = token + "=" * (-len(token) % 4)
                    cursor_data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
                except (ValueError, UnicodeError):
                    raise AssetError("INPUT_INVALID") from None
                if (
                    not isinstance(cursor_data, dict)
                    or set(cursor_data) != {"checkpoint_id", "offset", "manifest_sha256"}
                    or cursor_data["checkpoint_id"] != checkpoint_id
                    or cursor_data["manifest_sha256"] != checkpoint["manifest_sha256"]
                    or not isinstance(cursor_data["offset"], int)
                    or isinstance(cursor_data["offset"], bool)
                    or cursor_data["offset"] < 0
                ):
                    raise AssetError("INPUT_INVALID")
                offset = cursor_data["offset"]

            total = checkpoint["total_revisions"]
            if offset > total:
                raise AssetError("INPUT_INVALID")
            entries = json.loads(checkpoint["entries_json"])
            page = entries[offset : offset + limit]
            reply = {
                "checkpoint_id": checkpoint_id,
                "manifest_sha256": checkpoint["manifest_sha256"],
                "total_revisions": total,
                "entries": page,
            }
            next_offset = offset + len(page)
            if next_offset < total:
                cursor_data = _canonical(
                    {
                        "checkpoint_id": checkpoint_id,
                        "offset": next_offset,
                        "manifest_sha256": checkpoint["manifest_sha256"],
                    }
                ).encode("utf-8")
                reply["next_cursor"] = (
                    base64.urlsafe_b64encode(cursor_data).decode("ascii").rstrip("=")
                )
            return reply
