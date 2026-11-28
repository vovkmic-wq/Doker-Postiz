"""Offline contract tests for staged finance batch validation."""

from contextlib import contextmanager, nullcontext
from copy import deepcopy
import json

import pytest

from finance_batch import FinanceBatchError, batch_digest, validate_batch
from finance_store import FinanceStoreError
from finance_ingest_runner import MAX_BATCH_BYTES, run


def admission_receipt():
    return {"allowed": True, "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED",
            "policy_id": "finance-fixture-policy", "policy_revision": 1,
            "policy_sha256": "a" * 64, "snapshot_sha256": "b" * 64,
            "operation": "new_collection", "profile": "finance", "instance_id": "finance-test"}


class ImportConnection:
    def __init__(self, prior=None, fail_commit=False):
        self.prior = prior
        self.records = []
        self.statements = []
        self.active = False
        self.fail_commit = fail_commit

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    @contextmanager
    def transaction(self):
        self.active = True
        try:
            yield
            if self.fail_commit:
                raise OSError("synthetic lost commit response")
        finally:
            self.active = False

    def cursor(self):
        return ImportCursor(self)


class ImportCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, statement, params=None):
        self.connection.statements.append((" ".join(statement.split()), params))
        self.result = None
        if "FROM editorial_finance.ingest_batches WHERE" in statement:
            self.result = self.connection.prior
        elif statement.startswith("INSERT INTO editorial_finance.ingest_batches"):
            instance_id, digest_value, receipt_json, fact_count, result_counts = params
            self.connection.records.append((instance_id, digest_value, json.loads(receipt_json),
                                            fact_count, json.loads(result_counts)))
            self.connection.prior = (json.loads(receipt_json), fact_count, json.loads(result_counts))

    def fetchone(self):
        return self.result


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
    connection = ImportConnection()

    def record_in_batch(conn, **kwargs):
        assert conn.active
        return next(receipts)

    monkeypatch.setattr(psycopg, "connect", lambda _: nullcontext(connection))
    monkeypatch.setattr(finance_ingest_runner, "assert_instance_access", lambda *_a, **_k: None)
    monkeypatch.setattr(finance_ingest_runner, "record_fact", record_in_batch)
    monkeypatch.setattr(finance_ingest_runner, "check_storage_admission",
                        lambda *_a, **_k: admission_receipt())
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "finance-test")
    monkeypatch.setattr(psycopg, "connect", lambda _: connection)
    result = run(package, dsn="fixture")
    assert result["counts"] == {"inserted": 2, "duplicate": 0, "conflict": 1}
    assert result["storage_admission"] == admission_receipt() and not result["replayed"]
    assert len(connection.records) == 1


def test_blocked_and_unset_admission_do_not_write_finance_facts(tmp_path, monkeypatch):
    import finance_ingest_runner
    import psycopg

    package = tmp_path / "batch.json"
    package.write_text(json.dumps(batch()), encoding="utf-8")
    connection = ImportConnection()
    records = []
    monkeypatch.setattr(psycopg, "connect", lambda _: connection)
    monkeypatch.setattr(finance_ingest_runner, "assert_instance_access", lambda *_a, **_k: None)
    monkeypatch.setattr(finance_ingest_runner, "record_fact", lambda *_a, **_k: records.append("fact"))
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "finance-test")
    monkeypatch.setattr(finance_ingest_runner, "check_storage_admission",
                        lambda *_a, **_k: {"allowed": False, "state": "blocked",
                                            "reason_code": "STORAGE_ADMISSION_HARD_FLOOR"})
    with pytest.raises(FinanceStoreError, match="STORAGE_ADMISSION_HARD_FLOOR"):
        run(package, dsn="fixture")
    assert not records and not connection.records

    monkeypatch.setattr(finance_ingest_runner, "check_storage_admission",
                        lambda *_a, **_k: {"allowed": True, "state": "disabled",
                                            "reason_code": "STORAGE_ADMISSION_MODE_UNSET"})
    with pytest.raises(FinanceStoreError, match="FINANCE_STORAGE_ADMISSION_RECEIPT_INVALID"):
        run(package, dsn="fixture")
    assert not records and not connection.records


def test_committed_finance_batch_replay_skips_gate_and_does_not_repeat_writes(tmp_path, monkeypatch):
    import finance_ingest_runner
    import psycopg

    package_data = batch()
    package = tmp_path / "batch.json"
    package.write_text(json.dumps(package_data), encoding="utf-8")
    receipt = admission_receipt()
    prior = (receipt, len(package_data["facts"]), {"inserted": 1, "duplicate": 0, "conflict": 0})
    connection = ImportConnection(prior=prior)
    fact_calls = []
    monkeypatch.setattr(psycopg, "connect", lambda _: connection)
    monkeypatch.setattr(finance_ingest_runner, "assert_instance_access", lambda *_a, **_k: None)
    monkeypatch.setattr(finance_ingest_runner, "record_fact", lambda *_a, **_k: fact_calls.append("fact"))
    monkeypatch.setattr(finance_ingest_runner, "check_storage_admission",
                        lambda *_a, **_k: pytest.fail("exact committed batch replay must bypass admission"))
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "finance-test")

    result = run(package, dsn="fixture")

    assert result == {"state": "ingested", "fact_count": 1,
                      "counts": {"inserted": 1, "duplicate": 0, "conflict": 0},
                      "replayed": True, "storage_admission": receipt}
    assert not fact_calls and not connection.records


def test_corrupt_committed_admission_receipt_blocks_batch_replay(tmp_path, monkeypatch):
    import finance_ingest_runner
    import psycopg

    package = tmp_path / "batch.json"
    package.write_text(json.dumps(batch()), encoding="utf-8")
    connection = ImportConnection(prior=({"allowed": True, "state": "disabled"}, 1,
                                         {"inserted": 1, "duplicate": 0, "conflict": 0}))
    monkeypatch.setattr(psycopg, "connect", lambda _: connection)
    monkeypatch.setattr(finance_ingest_runner, "assert_instance_access", lambda *_a, **_k: None)
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "finance-test")

    with pytest.raises(FinanceStoreError, match="FINANCE_INGEST_ADMISSION_RECORD_INVALID"):
        run(package, dsn="fixture")


def test_corrupt_committed_batch_summary_blocks_replay(tmp_path, monkeypatch):
    import finance_ingest_runner
    import psycopg

    package = tmp_path / "batch.json"
    package.write_text(json.dumps(batch()), encoding="utf-8")
    connection = ImportConnection(prior=(admission_receipt(), 2,
                                         {"inserted": 1, "duplicate": 0, "conflict": 0}))
    monkeypatch.setattr(psycopg, "connect", lambda _: connection)
    monkeypatch.setattr(finance_ingest_runner, "assert_instance_access", lambda *_a, **_k: None)
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "finance-test")

    with pytest.raises(FinanceStoreError, match="FINANCE_INGEST_ADMISSION_RECORD_INVALID"):
        run(package, dsn="fixture")


def test_lost_commit_ack_is_unknown_then_exact_batch_lookup_reconciles(tmp_path, monkeypatch):
    import finance_ingest_runner
    import psycopg

    package = tmp_path / "batch.json"
    package.write_text(json.dumps(batch()), encoding="utf-8")
    connection = ImportConnection(fail_commit=True)
    fact_calls = []
    monkeypatch.setattr(psycopg, "connect", lambda _: connection)
    monkeypatch.setattr(finance_ingest_runner, "assert_instance_access", lambda *_a, **_k: None)
    monkeypatch.setattr(finance_ingest_runner, "record_fact",
                        lambda *_a, **_k: fact_calls.append("fact") or {"persisted": True, "state": "historical"})
    monkeypatch.setattr(finance_ingest_runner, "check_storage_admission",
                        lambda *_a, **_k: admission_receipt())
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "finance-test")

    with pytest.raises(FinanceStoreError, match="FINANCE_COMMIT_UNKNOWN"):
        run(package, dsn="fixture")
    assert len(fact_calls) == 1 and len(connection.records) == 1

    connection.fail_commit = False
    replay = run(package, dsn="fixture")
    assert replay["replayed"] is True
    assert len(fact_calls) == 1

@pytest.mark.parametrize("scope,expected", [(None,"FINANCE_INSTANCE_REQUIRED"), ("other","FINANCE_INSTANCE_MISMATCH")])
def test_rejects_foreign_self_consistent_batch_before_opening_dsn(tmp_path, monkeypatch, scope, expected):
    package = tmp_path / "batch.json"
    package.write_text(json.dumps(batch()), encoding="utf-8")
    monkeypatch.delenv("EDITORIAL_INSTANCE_ID", raising=False)
    if scope:
        monkeypatch.setenv("EDITORIAL_INSTANCE_ID", scope)
    monkeypatch.delenv("EDITORIAL_FINANCE_WRITE_DSN_FILE", raising=False)
    with pytest.raises(FinanceBatchError, match=expected):
        run(package)


def test_ingest_and_review_select_separate_runtime_dsns(tmp_path, monkeypatch):
    import finance_ingest_runner

    package = tmp_path / "batch.json"
    package.write_text(json.dumps(batch()), encoding="utf-8")
    selected = []
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "finance-test")
    monkeypatch.setenv("EDITORIAL_FINANCE_WRITE_DSN_FILE", "ignored-write-secret")
    monkeypatch.setenv("EDITORIAL_FINANCE_READ_DSN_FILE", "ignored-read-secret")
    monkeypatch.setattr(finance_ingest_runner, "_read_dsn", lambda key: selected.append(key) or key)
    monkeypatch.setattr(finance_ingest_runner, "assert_instance_access", lambda *_a, **_k: None)
    monkeypatch.setattr(finance_ingest_runner, "record_fact",
                        lambda *_a, **_k: {"persisted": True, "state": "historical"})
    monkeypatch.setattr(finance_ingest_runner, "check_storage_admission",
                        lambda *_a, **_k: admission_receipt())
    monkeypatch.setattr(finance_ingest_runner, "build_persisted_preview", lambda *_a, **_k: {
        "state": "historical_review", "publishable": False,
    })

    class Connection:
        def __init__(self):
            self.connection = ImportConnection()

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def transaction(self):
            return nullcontext()

        def cursor(self):
            return self.connection.cursor()

    import psycopg
    monkeypatch.setattr(psycopg, "connect", lambda _dsn: Connection())
    assert run(package)["state"] == "ingested"
    assert run(package, review=True)["state"] == "historical_review"
    assert selected == ["EDITORIAL_FINANCE_WRITE_DSN_FILE", "EDITORIAL_FINANCE_READ_DSN_FILE"]
