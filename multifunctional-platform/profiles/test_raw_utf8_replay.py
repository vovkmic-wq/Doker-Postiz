"""Compatibility with finalized NEWS captures whose prefix split a UTF-8 character."""

import hashlib
import os
from datetime import datetime, timedelta, timezone

import pytest

import artifact_raw_adapter
import artifact_store
import news_staging_maintenance as maintenance


@pytest.mark.parametrize("suffix", ["я", "€", "🙂", "я\x00"])
def test_legacy_replay(tmp_path, monkeypatch, suffix):
    store = artifact_store.VolumeAssetStore(tmp_path)
    owner = {"subject": "collector", "read_scopes": ["source"], "write_scopes": ["source"]}
    adapter = artifact_raw_adapter.C05RawAssetAdapter(store, principal=owner)
    data = b"x" * 8191 + suffix.encode()
    digest = hashlib.sha256(data).hexdigest()
    with monkeypatch.context() as legacy:
        legacy.setattr(artifact_store, "_sniff", lambda _: "text/plain")
        legacy.setattr(artifact_raw_adapter, "_sniff", lambda _: "text/plain")
        receipt = adapter.put(data, expected_sha256=digest)
    if b"\x00" in data:
        with pytest.raises(artifact_store.AssetError, match="INPUT_CONFLICT"):
            adapter.put(data, expected_sha256=digest)
        return
    assert adapter.put(data, expected_sha256=digest) == receipt
    assert len(list(store.objects.iterdir())) == 1
    next(store.objects.iterdir()).write_bytes(b"x" * len(data))
    with pytest.raises(artifact_store.AssetError, match="HASH_MISMATCH"):
        adapter.put(data, expected_sha256=digest)


@pytest.mark.skipif(os.name != "posix", reason="C05 staging requires POSIX descriptors")
def test_staging_plan_age_scope_replay_and_batch(tmp_path, monkeypatch):
    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(timezone.utc) + timedelta(days=2)

    subject = "news-worker:news-ru-production-vm113"
    worker = {"subject": subject, "write_scopes": ["source"], "read_scopes": ["source"]}
    admin = {"subject": subject, "write_scopes": ["maintenance"]}
    store = artifact_store.VolumeAssetStore(tmp_path)
    adapter = artifact_raw_adapter.C05RawAssetAdapter(store, principal=worker)
    for data in (b"one", b"two"):
        adapter.put(data, expected_sha256=hashlib.sha256(data).hexdigest())
    assert maintenance.plan(store, admin) == []
    with pytest.raises(artifact_store.AssetError, match="ACCESS_DENIED"):
        maintenance.plan(store, worker)
    monkeypatch.setattr(maintenance, "datetime", Later)
    item, = maintenance.plan(store, admin, limit=1)
    with pytest.raises(artifact_store.AssetError, match="INELIGIBLE"):
        maintenance.reclaim_one(store, admin, item)
    monkeypatch.setattr(artifact_store, "datetime", Later)
    with pytest.raises(artifact_store.AssetError, match="INELIGIBLE"):
        maintenance.reclaim_one(store, admin, {**item, "receipt_sha256": "0"*64})
    with pytest.raises(artifact_store.AssetError, match="ACCESS_DENIED"):
        maintenance.reclaim_one(store, {**admin, "subject": "other"}, item)
    assert maintenance.reclaim_one(store, admin, item)["chunks_removed"] == 1
    assert maintenance.reclaim_one(store, admin, item)["chunks_removed"] == 0
    assert len(maintenance.plan(store, admin)) == 1
    assert store.verify_asset(worker, item["asset"])["asset"] == item["asset"]
