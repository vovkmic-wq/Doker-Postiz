"""Offline persistence-boundary tests; live PostgreSQL uses a separate DSN gate."""

from contextlib import nullcontext
from datetime import datetime, timezone
import json
import os

import pytest

from finance_cbr_daily import METRIC, PUBLISHER, SOURCE_ID, SOURCE_URL
from finance_store import (
    DDL,
    _SCHEMA_V3_SHA256,
    _ROLE_ACL_AUDIT_SQL,
    SCHEMA_META_DDL,
    SCHEMA_VERSION,
    FinanceStoreError,
    assert_instance_access,
    ddl_sha256,
    find_ingest_batch,
    initialize,
    provision_runtime_roles,
    writer_role,
    record_ingest_batch,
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
        self.rowcount = 0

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
        elif statement.startswith("SELECT session_user,"):
            self.result = (self.connection.session_user, self.connection.binding)
        elif statement.startswith("SELECT instance_id FROM editorial_finance.instance_binding"):
            self.result = (self.connection.binding,) if self.connection.binding else None
        elif statement.startswith("INSERT INTO editorial_finance.instance_binding"):
            self.connection.binding = params[0]
            self.result = (params[0],)
        elif statement.startswith("SELECT to_regclass"):
            self.result = ("editorial_finance.facts" if self.connection.initialized else None,)
        elif statement.startswith("INSERT INTO editorial_finance.schema_meta"):
            self.connection.meta = (params[0], params[1])
        elif statement.startswith("UPDATE editorial_finance.schema_meta"):
            self.connection.meta = (params[0], params[1])
            self.rowcount = 1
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
    def __init__(self, meta=None, initialized=False, binding="finance-a"):
        self.meta = meta
        self.initialized = initialized
        self.binding = binding
        self.session_user = writer_role(binding) if binding else "finance_owner"
        self.facts = {}
        self.conflicts = []
        self.ingest_batches = {}
        self.statements = []

    def transaction(self):
        return nullcontext()

    def cursor(self):
        return FakeCursor(self)


def test_initializer_is_versioned_idempotent_and_rejects_implicit_upgrade():
    connection = FakeConnection(binding=None)
    initialize(connection, instance_id="finance-a")
    assert connection.meta == (SCHEMA_VERSION, ddl_sha256())
    assert connection.binding == "finance-a"
    initialize(connection, instance_id="finance-a")
    assert connection.statements.count(DDL) == 2
    assert SCHEMA_META_DDL in connection.statements

    incompatible = FakeConnection((SCHEMA_VERSION, "wrong-digest"))
    with pytest.raises(FinanceStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        initialize(incompatible, instance_id="finance-a")
    assert DDL not in incompatible.statements

    unversioned = FakeConnection(initialized=True)
    with pytest.raises(FinanceStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        initialize(unversioned, instance_id="finance-a")
    assert DDL not in unversioned.statements
    unknown_v3 = FakeConnection((3, "d" * 64), initialized=True)
    with pytest.raises(FinanceStoreError, match="SCHEMA_MIGRATION_REQUIRED"):
        initialize(unknown_v3, instance_id="finance-a")
    assert DDL not in unknown_v3.statements


def test_initializer_performs_only_the_exact_known_v3_to_v4_additive_migration():
    connection = FakeConnection((3, _SCHEMA_V3_SHA256),
                                initialized=True, binding="finance-a")
    initialize(connection, instance_id="finance-a")
    assert connection.meta == (SCHEMA_VERSION, ddl_sha256())
    assert connection.statements.count(DDL) == 1
    assert any(statement.startswith("UPDATE editorial_finance.schema_meta")
               for statement in connection.statements)


def test_batch_ledger_refuses_unbounded_or_unscoped_receipts_before_insert():
    from finance_store import record_ingest_batch

    connection = FakeConnection()
    with pytest.raises(FinanceStoreError, match="FINANCE_INGEST_ADMISSION_RECORD_INVALID"):
        record_ingest_batch(connection, instance_id="finance-a", batch_sha256="c" * 64,
                            admission_receipt={"allowed": True}, fact_count=1,
                            result_counts={"inserted": 1, "duplicate": 0, "conflict": 0})
    assert not connection.statements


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


def test_fact_store_binds_database_to_one_instance_and_rejects_cross_scope():
    connection = FakeConnection()
    record_fact(connection, instance_id="finance-a", fact=fact(), now=NOW, ttl_seconds=120)
    with pytest.raises(FinanceStoreError, match="FINANCE_INSTANCE_ACCESS_DENIED"):
        record_fact(connection, instance_id="finance-b", fact=fact(), now=NOW, ttl_seconds=120)
    assert len(connection.facts) == 1

    with pytest.raises(FinanceStoreError, match="FINANCE_FACT_ID_CONFLICT"):
        record_fact(
            connection,
            instance_id="finance-a",
            fact=fact(value="12"),
            now=NOW,
            ttl_seconds=120,
        )


def test_cbr_recapture_preserves_first_observation_and_refuses_changed_provenance():
    connection = FakeConnection()
    initial = fact(source_id=SOURCE_ID)
    initial.update(metric=METRIC, venue=SOURCE_ID, instrument="USD/RUB", availability="historical")
    initial["source"].update(publisher=PUBLISHER, url=SOURCE_URL)
    record_fact(connection, instance_id="finance-a", fact=initial, now=NOW, ttl_seconds=120)
    later = {**initial, "observed_at": "2026-11-26T11:59:30Z",
             "received_at": "2026-11-26T11:59:40Z"}
    receipt = record_fact(connection, instance_id="finance-a", fact=later, now=NOW, ttl_seconds=120)
    assert receipt["state"] == "duplicate" and not receipt["persisted"]
    stored = connection.facts[("finance-a", initial["fact_id"])]["fact"]
    assert stored["observed_at"] == initial["observed_at"]
    assert stored["received_at"] == initial["received_at"]
    changed = {**later, "source": {**later["source"], "content_sha256": "c" * 64}}
    with pytest.raises(FinanceStoreError, match="FINANCE_FACT_ID_CONFLICT"):
        record_fact(connection, instance_id="finance-a", fact=changed, now=NOW, ttl_seconds=120)
    assert len(connection.facts) == 1


def test_schema_forces_rls_and_binds_finance_tables_to_database_identity():
    assert SCHEMA_VERSION == 4
    assert "REVOKE ALL ON FUNCTION editorial_finance.bound_instance_id() FROM PUBLIC" in DDL
    assert "REVOKE ALL ON FUNCTION editorial_finance.reject_history_mutation() FROM PUBLIC" in DDL
    assert "FORCE ROW LEVEL SECURITY" in DDL
    assert "editorial_finance.bound_instance_id()" in DDL
    assert "WITH CHECK (instance_id = editorial_finance.bound_instance_id())" in DDL
    assert "finance_facts_instance_restrictive" in DDL
    assert "finance_conflicts_instance_restrictive" in DDL
    assert "finance_ingest_batches_instance_restrictive" in DDL
    assert "finance_ingest_batches_immutable" in DDL
    assert "FROM pg_shdepend" in _ROLE_ACL_AUDIT_SQL
    assert "deptype='o'" in _ROLE_ACL_AUDIT_SQL
    assert "pg_default_acl" in _ROLE_ACL_AUDIT_SQL
    assert "pg_parameter_acl" in _ROLE_ACL_AUDIT_SQL
    assert "pg_get_function_identity_arguments(p.oid)" in _ROLE_ACL_AUDIT_SQL
    assert "acldefault('f', p.proowner)" in _ROLE_ACL_AUDIT_SQL
    assert "a.object_name='bound_instance_id()'" in _ROLE_ACL_AUDIT_SQL
    assert "a.grantee=0" in _ROLE_ACL_AUDIT_SQL
    assert "a.object_name IN ('facts','conflicts','ingest_batches')" in _ROLE_ACL_AUDIT_SQL
    assert writer_role("finance-test") == "finance_ingest_finance_test"
    with pytest.raises(FinanceStoreError, match="FINANCE_INSTANCE_ID_INVALID"):
        writer_role("finance_test")


def test_access_gate_requires_expected_database_login_and_immutable_instance_binding():
    connection = FakeConnection(binding="finance-a")
    assert_instance_access(connection, instance_id="finance-a", mode="write")
    connection.session_user = writer_role("finance-b")
    with pytest.raises(FinanceStoreError, match="FINANCE_INSTANCE_ACCESS_DENIED"):
        assert_instance_access(connection, instance_id="finance-a", mode="write")
    connection.session_user = writer_role("finance-a")
    with pytest.raises(FinanceStoreError, match="FINANCE_INSTANCE_ACCESS_DENIED"):
        assert_instance_access(connection, instance_id="finance-b", mode="write")


def test_runtime_role_provisioning_rejects_privileged_or_shared_logins_before_grants():
    class Info:
        dbname = "finance_fixture_test"

    class CatalogConnection(FakeConnection):
        def __init__(
            self,
            role_risk=None,
            membership=False,
            granted_to_other=False,
            object_owner=False,
            unrelated_acl=False,
            public_acl=False,
        ):
            super().__init__(binding="finance-a")
            self.info = Info()
            self.role_risk = role_risk
            self.membership = membership
            self.granted_to_other = granted_to_other
            self.object_owner = object_owner
            self.unrelated_acl = unrelated_acl
            self.public_acl = public_acl

        def cursor(self):
            return CatalogCursor(self)

    class CatalogCursor(FakeCursor):
        def execute(self, statement, params=None):
            self.connection.statements.append(statement)
            if statement == "SELECT current_user":
                self.result = ("finance_schema_owner",)
            elif "rolcanlogin" in statement and "FROM pg_roles WHERE rolname=ANY" in statement:
                assert "m.member=pg_roles.oid" in statement
                assert "m.roleid=pg_roles.oid" in statement
                names = params[0]
                flags = [
                    True, False, False, False, False, False,
                    self.connection.membership,
                    self.connection.granted_to_other,
                    False, False, False, False,
                ]
                risk_flags = {
                    "nologin": (0, False),
                    "superuser": (1, True),
                    "createdb": (2, True),
                    "createrole": (3, True),
                    "replication": (4, True),
                    "bypassrls": (5, True),
                }
                if self.connection.role_risk:
                    index, value = risk_flags[self.connection.role_risk]
                    flags[index] = value
                self.rows = [(name, *flags) for name in names]
            elif "explicit_acl AS (" in statement:
                names = params[1]
                self.rows = [
                    (name, self.connection.object_owner, self.connection.unrelated_acl)
                    + (self.connection.public_acl,)
                    for name in names
                ]

        def fetchall(self):
            return self.rows

    valid = CatalogConnection()
    provision_runtime_roles(valid, instance_id="finance-a")
    assert len(valid.statements) >= 12

    for risk in ("nologin", "superuser", "createdb", "createrole", "replication", "bypassrls"):
        privileged = CatalogConnection(role_risk=risk)
        with pytest.raises(FinanceStoreError, match="FINANCE_RUNTIME_ROLE_NOT_ISOLATED"):
            provision_runtime_roles(privileged, instance_id="finance-a")
        assert len(privileged.statements) == 2

    for shared_membership in ("membership", "granted_to_other"):
        shared = CatalogConnection(**{shared_membership: True})
        with pytest.raises(FinanceStoreError, match="FINANCE_RUNTIME_ROLE_NOT_ISOLATED"):
            provision_runtime_roles(shared, instance_id="finance-a")
        assert len(shared.statements) == 2

    for prior_privilege in ("object_owner", "unrelated_acl", "public_acl"):
        shared = CatalogConnection(**{prior_privilege: True})
        with pytest.raises(FinanceStoreError, match="FINANCE_RUNTIME_ROLE_NOT_ISOLATED"):
            provision_runtime_roles(shared, instance_id="finance-a")
        assert len(shared.statements) == 3


def test_postgres_fact_history_conflicts_and_immutability_on_isolated_database():
    admin_dsn = os.environ.get("EDITORIAL_FINANCE_TEST_ADMIN_DSN")
    writer_dsn = os.environ.get("EDITORIAL_FINANCE_TEST_WRITER_DSN")
    reader_dsn = os.environ.get("EDITORIAL_FINANCE_TEST_READER_DSN")
    if not all((admin_dsn, writer_dsn, reader_dsn)):
        pytest.skip("isolated finance admin/writer/reader DSNs are not configured")
    psycopg = pytest.importorskip("psycopg")
    instance_id = "finance-db-fixture"
    with psycopg.connect(admin_dsn) as admin:
        with admin.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            database = cursor.fetchone()[0].lower()
        if not database.endswith(("_test", "_fixture")):
            pytest.fail(
                "finance admin DSN must target a database ending _test or _fixture"
            )
        initialize(admin, instance_id=instance_id)
        provision_runtime_roles(admin, instance_id=instance_id)
        admin.execute("CREATE TABLE public.extra_finance_acl (id integer)")
        admin.execute("GRANT SELECT ON public.extra_finance_acl TO PUBLIC")
        with pytest.raises(FinanceStoreError, match="FINANCE_RUNTIME_ROLE_NOT_ISOLATED"):
            provision_runtime_roles(admin, instance_id=instance_id)
        admin.execute("DROP TABLE public.extra_finance_acl")

    with psycopg.connect(writer_dsn, autocommit=True) as writer:
        first = record_fact(writer, instance_id=instance_id, fact=fact(), now=NOW, ttl_seconds=120)
        duplicate = record_fact(writer, instance_id=instance_id, fact=fact(), now=NOW, ttl_seconds=120)
        conflict = record_fact(
            writer, instance_id=instance_id, fact=fact("fact-b", "11", "fixture-b"),
            now=NOW, ttl_seconds=120,
        )
        assert first["persisted"] and duplicate["state"] == "duplicate"
        assert conflict["state"] == "conflict"
        admission = {"allowed": True, "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED",
                     "policy_id": "finance-fixture", "policy_revision": 1,
                     "policy_sha256": "a" * 64, "snapshot_sha256": "b" * 64,
                     "operation": "new_collection", "profile": "finance",
                     "instance_id": instance_id}
        record_ingest_batch(writer, instance_id=instance_id, batch_sha256="c" * 64,
                            admission_receipt=admission, fact_count=2,
                            result_counts={"inserted": 2, "duplicate": 0, "conflict": 1})
        saved_batch = find_ingest_batch(writer, instance_id=instance_id, batch_sha256="c" * 64)
        assert saved_batch == (admission, 2, {"inserted": 2, "duplicate": 0, "conflict": 1})
        assert find_ingest_batch(writer, instance_id="finance-other", batch_sha256="c" * 64) is None
        with pytest.raises(psycopg.Error, match="row-level security"):
            record_ingest_batch(writer, instance_id="finance-other", batch_sha256="d" * 64,
                                admission_receipt={**admission, "instance_id": "finance-other"}, fact_count=1,
                                result_counts={"inserted": 1, "duplicate": 0, "conflict": 0})
        with writer.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM editorial_finance.facts")
            assert cursor.fetchone()[0] == 2
            cursor.execute("SELECT count(*) FROM editorial_finance.facts WHERE instance_id=%s",
                           ("finance-other",))
            assert cursor.fetchone()[0] == 0
            with pytest.raises(psycopg.Error, match="permission denied"):
                cursor.execute("UPDATE editorial_finance.facts SET age_seconds=0")
            with pytest.raises(psycopg.Error, match="row-level security"):
                cursor.execute(
                    "INSERT INTO editorial_finance.facts "
                    "(instance_id,fact_id,semantic_key_sha256,fingerprint_sha256,fact,freshness_state,age_seconds) "
                    "VALUES ('finance-other','foreign','a','b','{}'::jsonb,'fresh',0)"
                )

    with psycopg.connect(reader_dsn, autocommit=True) as reader:
        from finance_store import assert_instance_access

        assert_instance_access(reader, instance_id=instance_id, mode="read")
        with reader.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM editorial_finance.facts")
            assert cursor.fetchone()[0] == 2
            with pytest.raises(psycopg.Error, match="permission denied"):
                cursor.execute(
                    "INSERT INTO editorial_finance.facts "
                    "(instance_id,fact_id,semantic_key_sha256,fingerprint_sha256,fact,freshness_state,age_seconds) "
                    "VALUES (%s,'reader-write','a','b','{}'::jsonb,'fresh',0)", (instance_id,)
                )
