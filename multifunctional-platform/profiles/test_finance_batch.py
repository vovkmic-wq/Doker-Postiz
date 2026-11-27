"""Offline contract tests for staged finance batch validation."""

from contextlib import contextmanager, nullcontext
from copy import deepcopy
import json

import pytest

from finance_batch import FinanceBatchError, batch_digest, validate_batch
from finance_ingest_runner import MAX_BATCH_BYTES, run


def fact(fact_id="fx-one"):
    return {
        "fact_id": fact_id,
        "metric": "official_reference_rate",
        "instrument": "SYNTH/USD",
        "unit": "currency_per_unit",
        "currency": "SYN",
        "venue": "fixture",
        "period": "2026-11-26",
        "value": "12.50",
        "market_time": "2026-11-26T00:00:00Z",
        "observed_at": "2026-11-26T00:01:00Z",
        "received_at": "2026-11-26T00:02:00Z",
        "availability": "historical",
        "source": {
            "publisher": "Synthetic fixture",
            "source_id": "fixture-fx",
            "url": "https://example.invalid/fixture",
            "content_sha256": "a" * 64,
            "rights_status": "verified",
            "rights_evidence_sha256": "b" * 64,
        },
    }


def batch(facts=None):
    result = {
        "version": "finance-fact-batch-v1",
        "instance_id": "finance-test",
        "checked_at": "2026-11-26T12:00:00Z",
        "ttl_seconds": 3600,
        "facts": [fact()] if facts is None else facts,
    }
    result["batch_sha256"] = batch_digest(result)
    return result


def test_batch_requires_digest_and_normalizes_decimal_facts():
    checked = validate_batch(batch())
    assert checked["facts"][0]["value"] == "12.5"
    assert checked["instance_id"] == "finance-test"

    changed = batch()
    changed["facts"][0]["value"] = "12.51"
    with pytest.raises(FinanceBatchError, match="FINANCE_BATCH_DIGEST_MISMATCH"):
        validate_batch(changed)


def test_batch_rejects_unverified_rights_and_duplicate_fact_ids():
    unapproved = batch()
    unapproved["facts"][0]["source"]["rights_status"] = "unknown"
    unapproved["batch_sha256"] = batch_digest(unapproved)
    with pytest.raises(FinanceBatchError, match="FINANCE_BATCH_FACT_INVALID"):
        validate_batch(unapproved)

    duplicate = batch([fact(), fact()])
    with pytest.raises(FinanceBatchError, match="FINANCE_BATCH_DUPLICATE_FACT_ID"):
        validate_batch(duplicate)


def test_staged_import_rejects_non_historical_facts_without_provider_adapter():
    current = fact()
    current["availability"] = "live"
    package = batch([current])
    with pytest.raises(FinanceBatchError, match="FINANCE_BATCH_HISTORICAL_ONLY"):
        validate_batch(package)


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("instance_id", "../other", "FINANCE_INSTANCE_ID_INVALID"),
        ("checked_at", "2026-11-26T12:00:00", "FINANCE_BATCH_TIME_INVALID"),
        ("ttl_seconds", True, "FINANCE_BATCH_TTL_INVALID"),
        ("facts", [], "FINANCE_BATCH_FACTS_INVALID"),
    ],
)
def test_batch_rejects_invalid_scope_time_ttl_and_empty_facts(field, value, code):
    malformed = deepcopy(batch())
    malformed[field] = value
    malformed["batch_sha256"] = batch_digest(malformed)
    with pytest.raises(FinanceBatchError, match=code):
        validate_batch(malformed)


def test_runner_bounds_file_read_and_rejects_duplicate_json_keys_before_database(tmp_path):
    oversized = tmp_path / "oversized.json"
    oversized.write_bytes(b" " * (MAX_BATCH_BYTES + 1))
    with pytest.raises(FinanceBatchError, match="FINANCE_BATCH_SIZE_INVALID"):
        run(oversized, dsn="unused")

    duplicate = tmp_path / "duplicate.json"
    duplicate.write_text('{"version":"wrong","version":"wrong"}', encoding="utf-8")
    with pytest.raises(FinanceBatchError, match="FINANCE_BATCH_READ_INVALID"):
        run(duplicate, dsn="unused")

def test_newly_inserted_conflict_is_reported_on_first_import(tmp_path, monkeypatch):
    import finance_ingest_runner
    import psycopg

    second = {**fact("fx-two"), "value": "14.5"}
    package = tmp_path / "batch.json"
    package.write_text(json.dumps(batch([fact(), second])), encoding="utf-8")
    receipts = iter([{"persisted": True, "state": "historical"},
                     {"persisted": True, "state": "conflict"}])
    class Connection:
        active = False

        @contextmanager
        def transaction(self):
            self.active = True
            try:
                yield
            finally:
                self.active = False

    connection = Connection()

    def record_in_batch(conn, **kwargs):
        assert conn.active
        return next(receipts)

    monkeypatch.setattr(psycopg, "connect", lambda _: nullcontext(connection))
    monkeypatch.setattr(finance_ingest_runner, "initialize", lambda _: None)
    monkeypatch.setattr(finance_ingest_runner, "record_fact", record_in_batch)
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "finance-test")
    assert run(package, dsn="fixture")["counts"] == {"inserted": 2, "duplicate": 0, "conflict": 1}

@pytest.mark.parametrize("scope,expected", [(None,"FINANCE_INSTANCE_REQUIRED"), ("other","FINANCE_INSTANCE_MISMATCH")])
def test_rejects_foreign_self_consistent_batch_before_opening_dsn(tmp_path, monkeypatch, scope, expected):
    package = tmp_path / "batch.json"
    package.write_text(json.dumps(batch()), encoding="utf-8")
    monkeypatch.delenv("EDITORIAL_INSTANCE_ID", raising=False)
    if scope:
        monkeypatch.setenv("EDITORIAL_INSTANCE_ID", scope)
    monkeypatch.delenv("EDITORIAL_FINANCE_DSN_FILE", raising=False)
    with pytest.raises(FinanceBatchError, match=expected):
        run(package)
