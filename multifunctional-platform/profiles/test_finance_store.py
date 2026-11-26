"""Offline persistence-boundary tests; live PostgreSQL uses a separate DSN gate."""

from contextlib import nullcontext
from datetime import datetime, timezone
import json
import os

import pytest

from finance_store import (
    DDL,
    SCHEMA_META_DDL,
    SCHEMA_VERSION,
    FinanceStoreError,
    ddl_sha256,
    initialize,
    record_fact,
)


NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def fact(fact_id="fact-a", value="10", source_id="fixture-a"):
    return {
        "fact_id": fact_id,
        "metric": "share_price",
        "instrument": "SYNTH",
        "unit": "currency_per_share",
        "currency": "USD",
        "venue": "XNAS",
        "period": "intraday",
        "value": value,
        "market_time": "2026-11-26T11:59:00Z",
        "observed_at": "2026-11-26T11:59:10Z",
        "received_at": "2026-11-26T11:59:20Z",
        "availability": "live",
        "source": {
            "publisher": "Synthetic fixture",
            "source_id": source_id,
            "url": "https://example.invalid/synthetic",
            "content_sha256": "a" * 64,
            "rights_status": "verified",
            "rights_evidence_sha256": "b" * 64,
        },
    }


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None
        self.rows = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, statement, params=None):
        self.connection.statements.append(statement)
        self.result = None
        self.rows = []
        if statement.startswith("SELECT version, ddl_sha256"):
            self.result = self.connection.meta
        elif statement.startswith("SELECT to_regclass"):
            self.result = ("editorial_finance.facts" if self.connection.initialized else None,)
        elif statement.startswith("INSERT INTO editorial_finance.schema_meta"):
            self.connection.meta = (params[0], params[1])
        elif statement == DDL:
            self.connection.initialized = True
        elif "SELECT fingerprint_sha256, freshness_state, age_seconds" in statement:
            existing = self.connection.facts.get((params[0], params[1]))
            self.result = (
                (
                    existing["fingerprint"],
                    existing["freshness"]["state"],
                    existing["freshness"]["age_seconds"],
                )
                if existing
                else None
            )
        elif "SELECT fact_id FROM editorial_finance.facts" in statement:
            existing = next(
                (
                    row
                    for row in self.connection.facts.values()
                    if (row["instance_id"], row["fingerprint"]) == params
                ),
                None,
            )
            self.result = (existing["fact_id"],) if existing else None
        elif "SELECT fact FROM editorial_finance.facts" in statement:
            self.rows = [
                (row["fact"],)
                for row in self.connection.facts.values()
                if (row["instance_id"], row["semantic_key"]) == params
            ]
        elif statement.startswith("INSERT INTO editorial_finance.facts"):
            instance, fact_id, semantic, fingerprint, fact_json, freshness, age = params
            key = (instance, fact_id)
            if key not in self.connection.facts:
                self.connection.facts[key] = {
                    "instance_id": instance,
                    "fact_id": fact_id,
                    "semantic_key": semantic,
                    "fingerprint": fingerprint,
                    "fact": json.loads(fact_json),
                    "freshness": {"state": freshness, "age_seconds": age},
                }
                self.result = (fact_id,)
        elif statement.startswith("INSERT INTO editorial_finance.conflicts"):
            self.connection.conflicts.append(params)

    def fetchone(self):
        return self.result

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self, meta=None, initialized=False):
        self.meta = meta
        self.initialized = initialized
        self.facts = {}
        self.conflicts = []
        self.statements = []

    def transaction(self):
        return nullcontext()

    def cursor(self):
        return FakeCursor(self)


def test_initializer_is_versioned_idempotent_and_rejects_implicit_upgrade():
    connection = FakeConnection()
    initialize(connection)
    assert connection.meta == (SCHEMA_VERSION, ddl_sha256())
    initialize(connection)
    assert connection.statements.count(DDL) == 2
    assert SCHEMA_META_DDL in connection.statements

    incompatible = FakeConnection((SCHEMA_VERSION, "wrong-digest"))
    with pytest.raises(FinanceStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        initialize(incompatible)
    assert DDL not in incompatible.statements

    unversioned = FakeConnection(initialized=True)
    with pytest.raises(FinanceStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        initialize(unversioned)
    assert DDL not in unversioned.statements


def test_fact_store_is_idempotent_and_keeps_conflicting_values():
    connection = FakeConnection()
    first = record_fact(connection, instance_id="finance-a", fact=fact(), now=NOW, ttl_seconds=120)
    replay = record_fact(connection, instance_id="finance-a", fact=fact(), now=NOW, ttl_seconds=120)
    assert first["persisted"] is True
    assert first["state"] == "fresh"
    assert replay["state"] == "duplicate" and replay["persisted"] is False

    conflicting = record_fact(
        connection,
        instance_id="finance-a",
        fact=fact(fact_id="fact-b", value="11", source_id="fixture-b"),
        now=NOW,
        ttl_seconds=120,
    )
    assert conflicting["state"] == "conflict"
    assert len(conflicting["conflicts"]) == 1
    assert conflicting["freshness"]["supports_current_claim"] is False
    assert len(connection.facts) == 2
    assert len(connection.conflicts) == 1
    conflict_replay = record_fact(
        connection, instance_id="finance-a", fact=fact(), now=NOW, ttl_seconds=120
    )
    assert conflict_replay["state"] == "conflict"
    assert conflict_replay["freshness"]["supports_current_claim"] is False


def test_fact_store_isolates_instances_and_rejects_fact_id_rewrite():
    connection = FakeConnection()
    record_fact(connection, instance_id="finance-a", fact=fact(), now=NOW, ttl_seconds=120)
    isolated = record_fact(
        connection, instance_id="finance-b", fact=fact(), now=NOW, ttl_seconds=120
    )
    assert isolated["persisted"] is True
    assert len(connection.facts) == 2

    with pytest.raises(FinanceStoreError, match="FINANCE_FACT_ID_CONFLICT"):
        record_fact(
            connection,
            instance_id="finance-a",
            fact=fact(value="12"),
            now=NOW,
            ttl_seconds=120,
        )


def test_postgres_fact_history_conflicts_and_immutability_on_isolated_database():
    dsn = os.environ.get("EDITORIAL_FINANCE_TEST_DSN")
    if not dsn:
        pytest.skip("EDITORIAL_FINANCE_TEST_DSN is not configured")
    psycopg = pytest.importorskip("psycopg")
    connection = psycopg.connect(dsn)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            database = cursor.fetchone()[0].lower()
        if not database.endswith(("_test", "_fixture")):
            pytest.fail(
                "EDITORIAL_FINANCE_TEST_DSN must target a database ending _test or _fixture"
            )
        try:
            with connection.transaction():
                initialize(connection)
                first = record_fact(
                    connection,
                    instance_id="finance-db-fixture",
                    fact=fact(),
                    now=NOW,
                    ttl_seconds=120,
                )
                duplicate = record_fact(
                    connection,
                    instance_id="finance-db-fixture",
                    fact=fact(),
                    now=NOW,
                    ttl_seconds=120,
                )
                conflict = record_fact(
                    connection,
                    instance_id="finance-db-fixture",
                    fact=fact("fact-b", "11", "fixture-b"),
                    now=NOW,
                    ttl_seconds=120,
                )
                assert first["persisted"] and duplicate["state"] == "duplicate"
                assert conflict["state"] == "conflict"
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT count(*) FROM editorial_finance.facts WHERE instance_id=%s",
                        ("finance-db-fixture",),
                    )
                    assert cursor.fetchone()[0] == 2
                    cursor.execute(
                        "SELECT count(*) FROM editorial_finance.conflicts WHERE instance_id=%s",
                        ("finance-db-fixture",),
                    )
                    assert cursor.fetchone()[0] == 1
                with pytest.raises(psycopg.Error, match="FINANCE_HISTORY_IMMUTABLE"):
                    with connection.transaction():
                        with connection.cursor() as cursor:
                            cursor.execute(
                                "DELETE FROM editorial_finance.facts WHERE instance_id=%s",
                                ("finance-db-fixture",),
                            )
                raise _RollbackFixture()
        except _RollbackFixture:
            pass
    finally:
        connection.close()


class _RollbackFixture(Exception):
    pass
