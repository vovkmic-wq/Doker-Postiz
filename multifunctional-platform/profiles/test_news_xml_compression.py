"""Byte-exact NEWS RSS storage and legacy replay."""
import base64
import hashlib

import pytest

from artifact_raw_adapter import C05RawAssetAdapter
from artifact_store import AssetError, VolumeAssetStore


def test_rss_xml_compression_and_legacy(tmp_path, monkeypatch):
    owner = {"subject": "news-worker:news-ru-production-vm113", "read_scopes": ["source"], "write_scopes": ["source"]}
    store = VolumeAssetStore(tmp_path)
    adapter = C05RawAssetAdapter(store, principal=owner)
    xml = b'<?xml version="1.0"?><rss><channel>' + b"<item>NEWS</item>" * 2000 + b"</channel></rss>"
    digest = hashlib.sha256(xml).hexdigest()
    monkeypatch.setenv("C05_NEWS_XML_COMPRESSION", "1")
    receipt = adapter.put(xml, expected_sha256=digest)
    path, = store.objects.iterdir()
    packed = path.read_bytes()
    assert len(packed) < len(xml) // 2
    monkeypatch.delenv("C05_NEWS_XML_COMPRESSION")
    ref = {k: receipt[k] for k in ("asset_id", "revision", "sha256")}
    for payload in (packed, xml):
        path.write_bytes(payload)
        assert adapter.put(xml, expected_sha256=digest) == receipt
        out = store.read_chunk(owner, {"asset": ref, "offset": 17, "max_bytes": 100})
        assert base64.b64decode(out["data_base64"]) == xml[17:117]
    for broken in (packed[:-1], packed + b"x", packed[:-2] + b"ab"):
        path.write_bytes(broken)
        with pytest.raises(AssetError, match="HASH_MISMATCH"):
            store.verify_asset(owner, ref)


def test_rss_restored_archive_and_exact_replay(tmp_path, monkeypatch):
    subject = "news-worker:news-ru-production-vm113"
    worker = {"subject": subject, "read_scopes": ["source"], "write_scopes": ["source"]}
    admin = {"subject": "restore", "read_scopes": ["maintenance", "source"],
             "write_scopes": ["maintenance", "source"]}
    src = VolumeAssetStore(tmp_path / "source")
    dst = VolumeAssetStore(tmp_path / "restore")
    data = b"<feed>" + b"<entry>123</entry>" * 2000 + b"</feed>"
    digest = hashlib.sha256(data).hexdigest()
    monkeypatch.setenv("C05_NEWS_XML_COMPRESSION", "1")
    adapter = C05RawAssetAdapter(src, principal=worker)
    receipt = adapter.put(data, expected_sha256=digest)
    page = src.export_manifest(admin, {"checkpoint_id": "rss-restore", "limit": 1})
    entry, = page["entries"]
    ref = entry["record"]["asset"]
    keys = {key: page[key] for key in ("checkpoint_id", "manifest_sha256")}
    begin = dst.import_begin(admin, {**keys, "entry": entry, "operation_id": "rss-import"})
    upload_id = begin["upload"]["upload_id"]
    block = src.read_chunk(worker, {"asset": ref, "offset": 0, "max_bytes": len(data)})
    assert base64.b64decode(block["data_base64"]) == data
    dst.write_chunk(admin, {"upload_id": upload_id, "offset": 0, "byte_length": len(data),
                            "sha256": digest, "data_base64": block["data_base64"]})
    assert dst.finalize(admin, {"upload_id": upload_id, "operation_id": "rss-import"}) == entry["record"]
    seal = dst.import_seal(admin, {**keys, "operation_id": "rss-seal", "total_revisions": 1})
    assert dst.verify_import_checkpoint(admin, **keys, total_revisions=1) == seal
    assert dst.read_chunk(admin, {"asset": ref, "offset": 0, "max_bytes": len(data)}) == block
    assert adapter.put(data, expected_sha256=digest) == receipt
    assert len(list(src.objects.iterdir())) == len(list(dst.objects.iterdir())) == 1
    with pytest.raises(AssetError, match="INPUT_CONFLICT"):
        dst.restore_news_operations(
            admin, source=src, instance_id="other-instance", **keys, total_revisions=1
        )
    with pytest.raises(AssetError, match="ACCESS_DENIED"):
        dst.restore_news_operations(
            worker, source=src, instance_id="news-ru-production-vm113", **keys, total_revisions=1
        )
    for expected in (1, 0):
        assert (
            dst.restore_news_operations(
                admin, source=src, instance_id="news-ru-production-vm113", **keys, total_revisions=1
            )
            == expected
        )
    recovered = C05RawAssetAdapter(dst, principal=worker)
    assert recovered.put(data, expected_sha256=digest) == receipt
    assert len(list(dst.objects.iterdir())) == 1
