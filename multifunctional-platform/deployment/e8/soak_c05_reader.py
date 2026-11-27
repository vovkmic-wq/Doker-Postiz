"""Read exact C05 records and independently hash every bounded chunk."""

import base64
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import hashlib
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from artifact_store import VolumeAssetStore
from recept_asset_store import ReceptAssetStore
from recept_http import ReceptHTTPClient


class ReadOnlyVolumeAssetStore(VolumeAssetStore):
    """Expose C05 reads from a private DB/WAL copy, leaving the mounted volume untouched."""

    def __init__(self, root, *, max_upload_bytes=1_073_741_824, chunk_limit=262_144):
        self.root = Path(root).resolve()
        self.max_upload_bytes = min(max_upload_bytes, 1_073_741_824)
        self.chunk_limit = min(chunk_limit, 262_144)
        if self.chunk_limit < 1 or self.max_upload_bytes < 0:
            raise ValueError("invalid store limits")
        self.stage = self.root / "staging"
        self.objects = self.root / "objects"
        self.db_path = self.root / "manifest.sqlite3"
        if (not self.root.is_dir() or not self.stage.is_dir() or not self.objects.is_dir()
                or not self.db_path.is_file() or self.stage.is_symlink() or self.objects.is_symlink()
                or self.db_path.is_symlink() or self.stage.resolve().parent != self.root
                or self.objects.resolve().parent != self.root):
            raise ValueError("ARTIFACT_STORE_PATH_INVALID")
        self._scratch = None
        self.refresh_snapshot()

    @staticmethod
    def _snapshot_digest(path):
        if not path.exists():
            return None
        if path.is_symlink() or not path.is_file():
            raise ValueError("ARTIFACT_STORE_PATH_INVALID")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return (path.stat().st_size, digest.hexdigest())

    def refresh_snapshot(self):
        """Copy durable DB and WAL bytes; omit transient SHM locks and fail on concurrent change."""
        db_path = self.root / "manifest.sqlite3"
        wal_path = self.root / "manifest.sqlite3-wal"
        before = (self._snapshot_digest(db_path), self._snapshot_digest(wal_path))
        scratch = TemporaryDirectory(prefix="c05-readonly-")
        scratch_root = Path(scratch.name)
        try:
            shutil.copyfile(db_path, scratch_root / db_path.name)
            if before[1] is not None:
                shutil.copyfile(wal_path, scratch_root / wal_path.name)
            after = (self._snapshot_digest(db_path), self._snapshot_digest(wal_path))
            if before != after:
                raise ValueError("C05_READ_SNAPSHOT_CHANGED")
        except BaseException:
            scratch.cleanup()
            raise
        if self._scratch is not None:
            self._scratch.cleanup()
        self._scratch = scratch
        self.db_path = scratch_root / db_path.name

    def close(self):
        if self._scratch is not None:
            self._scratch.cleanup()
            self._scratch = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    @contextmanager
    def _db(self):
        """Read through SQLite's WAL-aware read-only URI; never use immutable=1."""
        db = sqlite3.connect(self.db_path.as_uri() + "?mode=ro", uri=True, timeout=10,
                             isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            yield db
        finally:
            if db.in_transaction:
                db.rollback()
            db.close()

    @staticmethod
    def _write_forbidden(*_args, **_kwargs):
        raise PermissionError("C05_READ_ONLY")

    begin = _write_forbidden
    write_chunk = _write_forbidden
    finalize = _write_forbidden
    pin = _write_forbidden
    import_begin = _write_forbidden
    import_seal = _write_forbidden
    purge = _write_forbidden
    export_manifest = _write_forbidden


class DeferredWriteVolumeAssetStore:
    """Read C05 without side effects; open the writer only for an actual new effect."""

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.reader = ReadOnlyVolumeAssetStore(self.root)
        self._writer_store = None

    def close(self):
        self.reader.close()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def head(self, principal, request):
        return self.reader.head(principal, request)

    def read_chunk(self, principal, request):
        return self.reader.read_chunk(principal, request)

    def _writer(self):
        if self._writer_store is None:
            self._writer_store = VolumeAssetStore(self.root)
        return self._writer_store

    def begin(self, *args, **kwargs):
        return self._writer().begin(*args, **kwargs)

    def write_chunk(self, *args, **kwargs):
        return self._writer().write_chunk(*args, **kwargs)

    def finalize(self, *args, **kwargs):
        result = self._writer().finalize(*args, **kwargs)
        self.reader.refresh_snapshot()
        return result

    def pin(self, *args, **kwargs):
        result = self._writer().pin(*args, **kwargs)
        self.reader.refresh_snapshot()
        return result


@contextmanager
def open_store(token_file):
    client = ReceptHTTPClient(role="S19", services={"artifact-store": "http://artifact-store:8000"},
                              tokens={"reserve-worker": token_file.read_text().strip()})
    try:
        yield ReceptAssetStore(client)
    finally:
        client.close()


def read_asset(store, ref, limit, *, principal=None):
    principal = {} if principal is None else principal
    head = store.head(principal, {"asset": ref})
    size = head["byte_length"]
    if head["asset"] != ref or head["integrity"] != "verified" or type(size) is not int or not 0 < size <= limit:
        raise ValueError("SOAK_C05_HEAD_INVALID")
    content = bytearray()
    while len(content) < size:
        length = min(size - len(content), 262144)
        chunk = store.read_chunk(principal, {"asset": ref, "offset": len(content), "max_bytes": length})
        raw = base64.b64decode(chunk["data_base64"], validate=True)
        if chunk["asset"] != ref or chunk["offset"] != len(content) or not 0 < len(raw) <= length:
            raise ValueError("SOAK_C05_RANGE_MISMATCH")
        content.extend(raw)
    if sha256(content).hexdigest() != ref["sha256"]:
        raise ValueError("SOAK_C05_DIGEST_MISMATCH")
    return head, bytes(content)
