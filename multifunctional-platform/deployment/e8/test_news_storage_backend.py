from types import SimpleNamespace
from unittest.mock import Mock
import json
import os

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import news_storage_backend as host


@pytest.fixture
def backend(tmp_path):
    return host.NewsStorageBackend(
        root=tmp_path,
        control_connection=Mock(),
        capture_once=Mock(),
        restore_options={},
        read_head=Mock(),
        publish=Mock(),
        notify_owner=Mock(),
        owner_key=Ed25519PrivateKey.generate().public_key(),
        verifier=Ed25519PrivateKey.generate(),
        rules={},
    )


@pytest.mark.skipif(os.name != "posix", reason="Linux host directory locks")
def test_no_competing_backup(backend):
    backend.root.chmod(0o700)
    with backend.exclusive_cycle():
        with pytest.raises(ValueError, match="STORAGE_RENEWAL_BUSY"), backend.exclusive_cycle():
            pytest.fail()
    with backend.exclusive_cycle():
        pass


@pytest.mark.skipif(os.name != "posix", reason="Linux host directory fsync")
def test_restore_idempotency(backend, monkeypatch):
    cap = SimpleNamespace(archive=backend.root, capture_sha256="b" * 64)
    restore = Mock(
        return_value=host.RestoreReceipts(archive=cap.archive, backup=b"{}", receipt=b"{}")
    )
    monkeypatch.setattr(host, "restore_news_checkpoint", restore)
    identity = "a" * 64
    for _ in range(2):
        assert backend.restore_isolated_once(identity, cap, paused=True) == restore.return_value
    restore.assert_called_once()
    path = backend.root / (identity + ".restore.json")
    doc = json.loads(path.read_bytes())
    doc["restore"] = "changed"
    path.write_bytes(host.canonical_json(doc))
    with pytest.raises(ValueError, match="STORAGE_RENEWAL_RECEIPT_CONFLICT"):
        backend.restore_isolated_once(identity, cap, paused=True)


def test_no_publish_after_head_change(backend):
    backend.state = dict(digest="old")
    backend.read_head.return_value = dict(digest="other")
    with pytest.raises(ValueError, match="STORAGE_RENEWAL_HEAD_CHANGED"):
        backend.publish_if_current("old", {}, {})
    backend.publish.assert_not_called()


def test_no_success_without_readback(backend):
    backend.state = dict(digest="old")
    backend.bundle = (None, None)
    backend.read_head.return_value = dict(digest="old")
    with pytest.raises(ValueError, match="STORAGE_RENEWAL_READBACK_FAILED"):
        backend.publish_if_current("old", {}, dict(digest="new", sequence=12))
    backend.publish.assert_called_once()
