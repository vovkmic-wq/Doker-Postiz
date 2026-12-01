"""Read-only C05 replay regressions for finance and NEWS fixtures."""

import base64
import hashlib
import json
import os
import sqlite3
import stat

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from artifact_store import VolumeAssetStore
from artifact_raw_adapter import C05RawAssetAdapter
from finance_batch import validate_batch
from finance_facts import validate_financial_fact
from finance_store import reader_role
from recipe_rules_asset import C05RecipeRulesAdapter
from seed_historical_bulletin import planned_batch
from soak_c05_reader import DeferredWriteVolumeAssetStore, ReadOnlyVolumeAssetStore
from soak_finance_projection import verify_source_quotes
from finance_preview import build_persisted_preview
from soak_finance_projection import verify_peer_source_quotes
from test_artifact_store import put


def _tree_hashes(root):
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _make_read_only(root):
    for path in sorted(root.rglob("*"), key=lambda item: len(item.parts), reverse=True):
        os.chmod(path, stat.S_IREAD | (stat.S_IEXEC if path.is_dir() else 0))
    os.chmod(root, stat.S_IREAD | stat.S_IEXEC)


def _make_writable(root):
    for path in root.rglob("*"):
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD | (stat.S_IEXEC if path.is_dir() else 0))
    os.chmod(root, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)


def test_finance_projection_reads_uncheckpointed_wal_without_mutation(tmp_path, monkeypatch):
    instance = "finance-fixture"
    volume = tmp_path / instance
    writable = VolumeAssetStore(volume)
    anchor = sqlite3.connect(volume / "manifest.sqlite3")
    reader = None
    try:
        assert anchor.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() == "wal"
        anchor.execute("PRAGMA wal_autocheckpoint=0")
        original, planned = planned_batch(instance, 1_800_000_000, 0)
        quote = json.loads(original)
        batch = {"instance_id": instance,
                 "facts": [validate_financial_fact({**planned["facts"][0], **quote})]}
        record = put(writable, original, "text/plain", "historical-quote")
        digest = batch["facts"][0]["source"]["content_sha256"]
        assert hashlib.sha256(original).hexdigest() == digest

        batch_dir = tmp_path / "batches"
        batch_dir.mkdir()
        batch_path = batch_dir / "00.json"
        batch_path.write_bytes(b"fixture batch path")
        receipt = {
            "asset_id": record["asset"]["asset_id"],
            "revision": record["asset"]["revision"],
            "sha256": record["asset"]["sha256"],
            "receipt_id": record["receipt_id"],
            "size_bytes": record["byte_length"],
        }
        (batch_dir / f"source-{digest}.json").write_text(json.dumps(receipt))

        wal_path = volume / "manifest.sqlite3-wal"
        assert wal_path.is_file() and wal_path.stat().st_size > 32
        before = _tree_hashes(volume)
        _make_read_only(volume)
        monkeypatch.setattr(
            "soak_c05_reader.VolumeAssetStore",
            lambda *_args, **_kwargs: pytest.fail("read-only replay constructed the writer"),
        )

        verify_source_quotes(batch_path, batch)
        reader = ReadOnlyVolumeAssetStore(volume)
        principal = {"subject": instance, "read_scopes": ["source"]}
        head = reader.head(principal, {"asset": {key: receipt[key] for key in ("asset_id", "revision", "sha256")}})
        chunk = reader.read_chunk(principal, {"asset": head["asset"], "offset": 0,
                                              "max_bytes": len(original)})
        assert base64.b64decode(chunk["data_base64"], validate=True) == original
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            with reader._db() as db:
                db.execute("UPDATE assets SET retired_at='fixture' WHERE asset_id=?", (receipt["asset_id"],))
        with pytest.raises(PermissionError, match="C05_READ_ONLY"):
            reader.begin({}, {})
        with pytest.raises(ValueError, match="SOAK_FINANCE_SOURCE_QUOTE_MISMATCH"):
            changed = {**batch["facts"][0], "value": "99.00"}
            verify_source_quotes(batch_path, {**batch, "facts": [changed]})

        changed_receipt = {**receipt, "receipt_id": "different-receipt"}
        (batch_dir / f"source-{digest}.json").write_text(json.dumps(changed_receipt))
        with pytest.raises(ValueError, match="SOAK_FINANCE_SOURCE_RECEIPT_MISMATCH"):
            verify_source_quotes(batch_path, batch)
        assert _tree_hashes(volume) == before
    finally:
        if reader is not None:
            reader.close()
        _make_writable(volume)
        anchor.close()


def test_news_c05_replay_reads_without_eagerly_constructing_writer(tmp_path, monkeypatch):
    volume = tmp_path / "news-instance"
    writer = VolumeAssetStore(volume)
    raw = b"synthetic news source"
    record = put(writer, raw, "text/plain", "news-source")
    receipt = record["asset"]
    signer = Ed25519PrivateKey.generate()
    writer_adapter = C05RecipeRulesAdapter(
        writer, principal={"subject": "news-instance", "read_scopes": ["source", "preparation"],
                           "write_scopes": ["preparation"]},
        signer=signer.sign, verifier=signer.public_key().verify, key_id="fixture-key",
    )
    quality_raw = b'{"publishable":false,"state":"rejected"}\n'
    quality_asset, _ = writer_adapter._persist_asset(
        raw=quality_raw, operation_id="news-prior-quality", trace_id="news-prior-quality-trace",
        kind="quality_evidence", media_type="text/plain", rights_evidence=[receipt],
        pin_reference_id="news-prior-quality",
    )
    before = _tree_hashes(volume)
    deferred = DeferredWriteVolumeAssetStore(volume)
    monkeypatch.setattr(
        "soak_c05_reader.VolumeAssetStore",
        lambda *_args, **_kwargs: pytest.fail("NEWS C05 replay constructed the writer"),
    )
    adapter = C05RecipeRulesAdapter(
        deferred, principal={"subject": "news-instance", "read_scopes": ["source", "preparation"]},
        signer=lambda payload: payload, verifier=lambda *_args: None, key_id="fixture-key",
    )
    from news_translation_policy import verify_c05_source_asset

    assert verify_c05_source_asset(adapter, receipt, expected_sha256=receipt["sha256"],
                                   expected_kind="source_original") == receipt
    from news_translation_policy import read_quality_evidence

    assert read_quality_evidence(adapter, {"asset": quality_asset},
                                 expected_sha256=hashlib.sha256(quality_raw).hexdigest()) == {
                                     "publishable": False, "state": "rejected"}
    assert deferred._writer_store is None
    assert _tree_hashes(volume) == before
    deferred.close()


def test_c05_writer_releases_connection_before_read_only_replay(tmp_path):
    store = VolumeAssetStore(tmp_path)
    with store._db() as db:
        assert db.execute("SELECT 1").fetchone()[0] == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        db.execute("SELECT 1")


def test_news_deferred_store_promotes_only_when_quality_asset_is_written(tmp_path):
    volume = tmp_path / "news-instance"
    VolumeAssetStore(volume)
    deferred = DeferredWriteVolumeAssetStore(volume)
    assert deferred._writer_store is None
    signer = Ed25519PrivateKey.generate()
    adapter = C05RecipeRulesAdapter(
        deferred, principal={"subject": "news-instance", "read_scopes": ["source", "preparation"],
                             "write_scopes": ["preparation"]},
        signer=signer.sign, verifier=signer.public_key().verify, key_id="fixture-key",
    )
    raw = b"synthetic review evidence\n"
    asset, pin = adapter._persist_asset(
        raw=raw, operation_id="news-review-evidence", trace_id="news-review-trace",
        kind="quality_evidence", media_type="text/plain", rights_evidence=[],
        pin_reference_id="news-review-evidence",
    )
    assert deferred._writer_store is not None
    from soak_c05_reader import read_asset

    _, readback = read_asset(deferred, asset, 1024,
                             principal={"subject": "news-instance", "read_scopes": ["preparation"]})
    assert readback == raw and pin["pin"]["asset"] == asset
    deferred.close()


def test_finance_projection_verifies_every_peer_in_rendered_bulletin(tmp_path):
    instance = "finance-fixture"
    original, raw_batch = planned_batch(instance, 1_800_000_000, 0)
    batch = validate_batch(raw_batch)
    peer_quote = {**json.loads(original), "value": "13.75"}
    peer_raw = json.dumps(peer_quote, ensure_ascii=False, sort_keys=True).encode()
    peer_digest = hashlib.sha256(peer_raw).hexdigest()
    peer_fact = {**batch["facts"][0], "fact_id": "historical-peer",
                 "value": "13.75", "source": {**batch["facts"][0]["source"],
                     "source_id": "feed-01", "publisher": "Synthetic peer",
                     "url": "https://example.test/peer",
                     "content_sha256": peer_digest}}
    peer_fact = validate_financial_fact(peer_fact)

    volume = tmp_path / instance
    store = VolumeAssetStore(volume)
    raw_adapter = C05RawAssetAdapter(store, principal={
        "subject": instance, "read_scopes": ["source"], "write_scopes": ["source"]})
    receipts = [raw_adapter.put(content, expected_sha256=hashlib.sha256(content).hexdigest())
                for content in (original, peer_raw)]
    batch_dir = tmp_path / "batches"
    batch_dir.mkdir()
    batch_path = batch_dir / "00.json"
    batch_path.write_text("fixture")
    (batch_dir / f"source-{receipts[0]['sha256']}.json").write_text(json.dumps(receipts[0]))
    (batch_dir / f"source-{receipts[1]['sha256']}.json").write_text(json.dumps(receipts[1]))

    class Cursor:
        def __init__(self, facts, instance):
            self.facts = facts
            self.instance = instance

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return None

        def execute(self, *_args):
            return None

        def fetchone(self):
            return (reader_role(self.instance), self.instance)

        def fetchall(self):
            return [(fact,) for fact in self.facts]

    class Connection:
        def __init__(self, facts, instance):
            self.facts = facts
            self.instance = instance

        def transaction(self):
            from contextlib import nullcontext
            return nullcontext()

        def cursor(self):
            return Cursor(self.facts, self.instance)

    connection = Connection([batch["facts"][0], peer_fact], instance)
    preview = build_persisted_preview(connection, batch, now=batch["checked_at"])
    assert {row["fact_id"] for row in preview["facts"]} == {batch["facts"][0]["fact_id"], "historical-peer"}
    assert {source["content_sha256"] for source in preview["evidence"]["source_evidence"]} == {
        batch["facts"][0]["source"]["content_sha256"], peer_digest,
    }
    assert all(source["rights_status"] == "verified" and source["rights_evidence_sha256"]
               for source in preview["evidence"]["source_evidence"])
    verify_peer_source_quotes(batch_path, batch, connection, preview)

    bad_peer_receipt = {**receipts[1], "receipt_id": "wrong-peer-receipt"}
    (batch_dir / f"source-{receipts[1]['sha256']}.json").write_text(json.dumps(bad_peer_receipt))
    with pytest.raises(ValueError, match="SOAK_FINANCE_SOURCE_RECEIPT_MISMATCH"):
        verify_peer_source_quotes(batch_path, batch, connection, preview)
