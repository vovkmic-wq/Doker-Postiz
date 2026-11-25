"""Volume-backed C05 artifact store (first vertical slice, local backend)."""

from __future__ import annotations

import hashlib
import base64
import json
import os
import re
import sqlite3
import uuid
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
                    object_name TEXT NOT NULL UNIQUE, PRIMARY KEY(asset_id, revision),
                    UNIQUE(asset_id, sha256)
                );
                CREATE TABLE IF NOT EXISTS asset_pins (
                    asset_id TEXT NOT NULL, revision INTEGER NOT NULL, reference_id TEXT NOT NULL,
                    scope TEXT NOT NULL, pinned_at TEXT NOT NULL,
                    PRIMARY KEY(asset_id, revision, reference_id, scope),
                    FOREIGN KEY(asset_id, revision) REFERENCES assets(asset_id, revision)
                );
                CREATE TABLE IF NOT EXISTS export_checkpoints (
                    checkpoint_id TEXT PRIMARY KEY, manifest_sha256 TEXT NOT NULL,
                    total_revisions INTEGER NOT NULL, entries_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(uploads)")}
            if "pending_record" not in columns:
                db.execute("ALTER TABLE uploads ADD COLUMN pending_record TEXT")
            if "pending_object" not in columns:
                db.execute("ALTER TABLE uploads ADD COLUMN pending_object TEXT")

    def _db(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.db_path, timeout=10, isolation_level="IMMEDIATE")
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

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

    def begin(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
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
            self.head(principal, {"asset": parent})
        now = datetime.now(timezone.utc)
        with self._db() as db:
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
                    (now + timedelta(hours=24)).isoformat(),
                ),
            )
            return {
                "state": "staging",
                "upload": {
                    "upload_id": upload_id,
                    "byte_length": spec["byte_length"],
                    "next_offset": 0,
                    "chunk_limit": self.chunk_limit,
                    "expires_at": (now + timedelta(hours=24)).isoformat(),
                },
            }

    @staticmethod
    def _upload_view(row: sqlite3.Row) -> dict[str, Any]:
        if row["state"] == "finalized":
            return {"state": "finalized", "record": json.loads(row["record"])}
        spec = json.loads(row["spec"])
        return {
            "state": "staging",
            "upload": {
                "upload_id": row["upload_id"],
                "byte_length": spec["byte_length"],
                "next_offset": row["next_offset"],
                "chunk_limit": CHUNK_LIMIT,
                "expires_at": row["expires_at"],
            },
        }

    def write_chunk(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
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
            or offset < 0
            or not isinstance(request["byte_length"], int)
            or not 1 <= request["byte_length"] <= self.chunk_limit
        ):
            raise AssetError("INPUT_INVALID")
        try:
            chunk = base64.b64decode(request["data_base64"], validate=True)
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
                    digest = hashlib.sha256(assembled.read_bytes()).hexdigest()
                    if (
                        digest != record["asset"]["sha256"]
                        or assembled.stat().st_size != record["byte_length"]
                    ):
                        raise AssetError("HASH_MISMATCH")
                    os.replace(assembled, target)
                digest = hashlib.sha256(target.read_bytes()).hexdigest()
                if (
                    digest != record["asset"]["sha256"]
                    or target.stat().st_size != record["byte_length"]
                ):
                    raise AssetError("HASH_MISMATCH")
                db.execute(
                    "INSERT OR IGNORE INTO assets VALUES(?,?,?,?,?,?,?)",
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
            if row["mode"] == "create":
                asset_id, revision = "asset-" + uuid.uuid4().hex, 1
            else:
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
            os.replace(path, target)
            db.execute(
                "INSERT INTO assets VALUES(?,?,?,?,?,?,?)",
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
            db.execute(
                "UPDATE uploads SET state='finalized',record=? WHERE upload_id=?",
                (_canonical(record), upload_id),
            )
            return record

    @staticmethod
    def _ref(ref: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(ref, dict) or set(ref) != {"asset_id", "revision", "sha256"}:
            raise AssetError("INPUT_INVALID")
        _id(ref["asset_id"])
        _sha(ref["sha256"])
        if not isinstance(ref["revision"], int) or ref["revision"] < 1:
            raise AssetError("INPUT_INVALID")
        return ref

    def head(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(request, dict) or set(request) != {"asset"}:
            raise AssetError("INPUT_INVALID")
        ref = self._ref(request["asset"])
        with self._db() as db:
            row = db.execute(
                "SELECT * FROM assets WHERE asset_id=? AND revision=? AND sha256=?",
                (ref["asset_id"], ref["revision"], ref["sha256"]),
            ).fetchone()
            if not row:
                raise AssetError("ASSET_NOT_FOUND")
            self._principal(principal, row["scope"])
            return json.loads(row["record"])

    def read_chunk(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(request, dict) or set(request) != {"asset", "offset", "max_bytes"}:
            raise AssetError("INPUT_INVALID")
        record = self.head(principal, {"asset": request["asset"]})
        offset, limit = request["offset"], request["max_bytes"]
        if (
            not isinstance(offset, int)
            or offset < 0
            or not isinstance(limit, int)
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
            stream.seek(offset)
            data = stream.read(limit)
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

    def export_manifest(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        """Freeze a maintenance checkpoint and return one bounded manifest page."""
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
            checkpoint = db.execute(
                "SELECT * FROM export_checkpoints WHERE checkpoint_id=?", (checkpoint_id,)
            ).fetchone()
            if checkpoint is None:
                rows = db.execute(
                    "SELECT record,asset_id,revision FROM assets ORDER BY asset_id,revision"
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
