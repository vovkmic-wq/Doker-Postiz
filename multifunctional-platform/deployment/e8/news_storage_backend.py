"""Host-side coordination of one VM113 backup. No publication credentials."""

import base64
import json
import os
import stat
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from news_checkpoint_restore import RestoreReceipts, restore_news_checkpoint
from storage_news_renewal import INSTANCE, run_scheduled_cycle
from storage_recovery_evidence import verify_storage_recovery
from storage_snapshot_producer import _verify, canonical_json


def _digest(data):
    return sha256(data).hexdigest()


def _commit(path, payload):
    """Publish a complete immutable receipt. A different replay must fail."""
    import tempfile

    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
            try:
                os.link(temp, path)
            except FileExistsError:
                if path.is_symlink() or path.read_bytes() != payload:
                    raise ValueError("STORAGE_RENEWAL_RECEIPT_CONFLICT") from None
            fd = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            temp.unlink(missing_ok=True)


class NewsStorageBackend:
    """Trusted host supplies pinned clients and the sole CAS publisher."""

    def __init__(
        self,
        *,
        root,
        control_connection,
        capture_once,
        restore_options,
        read_head,
        publish,
        notify_owner,
        owner_key,
        verifier,
        rules,
        clock=lambda: datetime.now(timezone.utc),
    ):
        self.root = Path(root)
        self.control_connection = control_connection
        self.capture_once = capture_once
        self.restore_options = restore_options
        self.read_head = read_head
        self.publish = publish
        self.notify_owner = notify_owner
        self.owner_key = owner_key
        self.verifier = verifier
        self.verifier_key = verifier.public_key()
        self.rules = rules
        self.clock = clock

    @contextmanager
    def exclusive_cycle(self):
        import fcntl

        info = self.root.stat()
        if (
            self.root.resolve(strict=True) != self.root
            or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o077
        ):
            raise ValueError("STORAGE_RENEWAL_DIRECTORY_UNTRUSTED")
        fd = os.open(self.root, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("STORAGE_RENEWAL_BUSY") from None
            yield
        finally:
            os.close(fd)

    def read_verified_state(self, now):
        state = self.read_head(now)
        mandate = state["mandate"]
        _verify(mandate, self.owner_key, "news-storage-owner", "STORAGE_MANDATE_SIGNATURE")
        if (
            mandate["schema"] != "news-storage-mandate-v1"
            or mandate["instance_id"] != INSTANCE
            or mandate["rules"] != self.rules
            or self.rules["publication_authority"] is not False
            or mandate["verifier_sha256"] != _digest(self.verifier_key.public_bytes_raw())
            or self.owner_key.public_bytes_raw() == self.verifier_key.public_bytes_raw()
            or not 0
            < mandate["interval_seconds"]
            < min(self.rules["backup_max_age_seconds"], self.rules["restore_max_age_seconds"])
            or state["last_backup"] > now
        ):
            raise ValueError("STORAGE_MANDATE_SCOPE")
        self.state = dict(state, rules=self.rules)
        return self.state

    def restore_isolated_once(self, identity, captured, *, paused):
        if paused is not True:
            raise ValueError("STORAGE_RESTORE_PAUSE_REQUIRED")
        path = self.root / (identity + ".restore.json")
        if not path.exists():
            result = restore_news_checkpoint(
                archive=captured.archive,
                capture_sha256=captured.capture_sha256,
                instance_id=INSTANCE,
                paused=True,
                **self.restore_options,
            )
            if result.archive != captured.archive:
                raise ValueError("STORAGE_RESTORE_ARCHIVE_CHANGED")
            record = dict(
                identity=identity,
                capture=captured.capture_sha256,
                backup=result.backup.decode(),
                restore=result.receipt.decode(),
            )
            record["signature"] = dict(
                algorithm="Ed25519",
                key_id="news-storage-restore-cache",
                value=base64.b64encode(self.verifier.sign(canonical_json(record))).decode(),
            )
            _commit(path, canonical_json(record))
        if path.is_symlink() or not path.is_file():
            raise ValueError("STORAGE_RENEWAL_RECEIPT_CONFLICT")
        row = json.loads(path.read_bytes())
        _verify(
            row, self.verifier_key, "news-storage-restore-cache", "STORAGE_RENEWAL_RECEIPT_CONFLICT"
        )
        if row["identity"] != identity or row["capture"] != captured.capture_sha256:
            raise ValueError("STORAGE_RENEWAL_RECEIPT_CONFLICT")
        return RestoreReceipts(
            archive=captured.archive, backup=row["backup"].encode(), receipt=row["restore"].encode()
        )

    def verify_and_attest(self, identity, captured, restored):
        mandate = self.state["mandate"]
        if (
            captured.archive != restored.archive
            or json.loads(restored.backup)["checkpoint_id"] != captured.checkpoint_id
        ):
            raise ValueError("STORAGE_RESTORE_ARCHIVE_CHANGED")
        backup, restore = _digest(restored.backup), _digest(restored.receipt)
        verify_storage_recovery(
            backup_bytes=restored.backup,
            backup_pin=backup,
            restore_bytes=restored.receipt,
            restore_pin=restore,
            instance_id=INSTANCE,
            profile="news",
            archive=captured.archive,
            required_components=set(mandate["components"]),
            now=self.clock(),
        )
        doc = dict(
            schema="news-storage-renewal-v1",
            sequence=self.state["sequence"] + 1,
            previous_sha256=self.state["digest"],
            mandate_sha256=_digest(canonical_json(mandate)),
            backup_sha256=backup,
            restore_sha256=restore,
        )
        doc["signature"] = dict(
            algorithm="Ed25519",
            key_id="news-storage-verifier",
            value=base64.b64encode(self.verifier.sign(canonical_json(doc))).decode(),
        )
        _commit(self.root / (identity + ".renewal.json"), canonical_json(doc))
        self.bundle = (captured, restored)
        return doc

    def publish_if_current(self, previous, signed, proof):
        if previous != self.state["digest"] or self.read_head(self.clock())["digest"] != previous:
            raise ValueError("STORAGE_RENEWAL_HEAD_CHANGED")
        self.publish(previous, signed, proof, *self.bundle)
        head = self.read_head(self.clock())
        if head["digest"] != proof["digest"] or head["sequence"] != proof["sequence"]:
            raise ValueError("STORAGE_RENEWAL_READBACK_FAILED")

    def run(self):
        return run_scheduled_cycle(backend=self, now=self.clock())
