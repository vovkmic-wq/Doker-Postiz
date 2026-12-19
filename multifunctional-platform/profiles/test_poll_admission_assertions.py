"""PostgreSQL regressions for the NEWS poll admission assertion boundary."""

from __future__ import annotations

import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path

import pytest

from registry import (
    DDL,
    INSTANCE_RLS_DDL,
    POLL_ADMISSION_RECEIPT_DDL_V8,
    POLL_LEASE_DDL,
    POLL_LEASE_RLS_DDL,
    POLL_METRICS_ROLE_DDL,
    SCHEMA_META_DDL,
    RegistryError,
    SCHEMA_V6_DDL_SHA256,
    _ISSUE_ASSERTION_SIGNATURE,
    _ISSUE_ASSERTION_SQL_V8,
    _schema_v8_digest,
    _schema_v9_digest,
    apply_profile_command,
    begin_source_poll_lease,
    migrate_v6_to_v8,
    migrate_v8_to_v9,
    issue_source_poll_admission_assertion,
    set_source_polling_activation,
)
import news_poll_admission_client as admission_client
import news_poll_admission_issuer as admission_issuer
from test_registry import admission_receipt, example

pytest_plugins = ("test_registry",)


def _configured(instance_id: str) -> dict:
    config = example("news.json")
    config["instance_id"] = instance_id
    config["sources"] = [{
        "source_id": "source-one", "kind": "rss", "url": "https://example.org/feed.xml",
        "enabled": False,
        "article_url_policy": {"origin": "https://example.org", "path_prefixes": ["/news"]},
        "collector": {"max_items_per_run": 20, "language_hint": "auto", "full_text": True},
        "rights": {"status": "verified", "basis": "synthetic test rights",
                   "evidence_hashes": ["a" * 64], "allowed_uses": ["summary"]},
    }]
    return config


def _activate(admin, config: dict) -> dict:
    revision = apply_profile_command(
        admin, command_id=str(uuid.uuid4()), actor="test-owner", config=config,
        expected_revision=None,
    )["revision"]
    activation = set_source_polling_activation(
        admin, command_id=str(uuid.uuid4()), actor="test-owner",
        instance_id=config["instance_id"], expected_profile_revision=revision,
        expected_activation_revision=0, state="polling", source_ids=["source-one"],
    )
    return activation


def _issue(issuer, instance_id: str, activation: dict, poll_id: str | None = None):
    poll_id = poll_id or str(uuid.uuid4())
    return issue_source_poll_admission_assertion(
        issuer, request_id=poll_id, poll_id=poll_id, source_id="source-one",
        activation=activation, admission_receipt=admission_receipt(instance_id),
    )


def test_pg_poll_admission_assertion_is_scoped_immutable_and_consumed_once(pg_connection, scoped_login):
    import psycopg

    instance_id = "news-assert-" + uuid.uuid4().hex[:10]
    config = _configured(instance_id)
    activation = _activate(pg_connection, config)
    issuer_dsn = scoped_login(instance_id, issuer=True)
    worker_dsn = scoped_login(instance_id, worker=True)
    with (psycopg.connect(issuer_dsn, autocommit=True) as issuer,
          psycopg.connect(worker_dsn, autocommit=True) as worker):
        poll_id = str(uuid.uuid4())
        issued = _issue(issuer, instance_id, activation, poll_id)
        repeated = _issue(issuer, instance_id, activation, poll_id)
        assert issued["status"] == repeated["status"] == "issued"
        assert issued["assertion_id"] == repeated["assertion_id"]

        for field, value in (("operation", "new_preparation"), ("profile", "recipes")):
            invalid_receipt = admission_receipt(instance_id)
            invalid_receipt[field] = value
            malformed_request_id = str(uuid.uuid4())
            with pytest.raises(RegistryError, match="POLL_ADMISSION_RECEIPT_INVALID"):
                issue_source_poll_admission_assertion(
                    issuer, request_id=malformed_request_id, poll_id=malformed_request_id,
                    source_id="source-one", activation=activation,
                    admission_receipt=invalid_receipt,
                )

        # A caller-supplied receipt for another instance is rejected by the
        # role-scoped SECURITY DEFINER issuer, even though its JSON shape is valid.
        foreign_request_id = str(uuid.uuid4())
        with pytest.raises(psycopg.errors.RaiseException, match="POLL_ADMISSION_ASSERTION_INVALID"):
            issue_source_poll_admission_assertion(
                issuer, request_id=foreign_request_id, poll_id=foreign_request_id,
                source_id="source-one", activation=activation,
                admission_receipt=admission_receipt("news-other-instance"),
            )
        with pytest.raises(psycopg.errors.RaiseException, match="POLL_ADMISSION_REQUEST_ID_CONFLICT"):
            issue_source_poll_admission_assertion(
                issuer, request_id=poll_id, poll_id=poll_id, source_id="source-two",
                activation=activation, admission_receipt=admission_receipt(instance_id),
            )

        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with worker.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO editorial_control.poll_admission_assertions "
                    "(assertion_id,instance_id,request_id,poll_id,source_id,activation_revision,"
                    "profile_revision,operation,profile,admission_receipt,"
                    "issued_at,expires_at) VALUES (%s,%s,%s,%s,'source-one',1,%s,'new_collection',"
                    "'news',%s::jsonb,now(),now()+interval '60 seconds')",
                    (str(uuid.uuid4()), instance_id, str(uuid.uuid4()), str(uuid.uuid4()),
                     activation["profile_revision"], json.dumps(admission_receipt(instance_id))),
                )
        for statement in (
            "UPDATE editorial_control.poll_admission_assertions SET consumed_at=now()",
            "DELETE FROM editorial_control.poll_admission_assertions",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with worker.cursor() as cursor:
                    cursor.execute(statement)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with worker.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM editorial_control.issue_source_poll_admission_assertion(%s,%s,%s,%s,%s,%s::jsonb,NULL)",
                    (str(uuid.uuid4()), str(uuid.uuid4()), "source-one", 1,
                     activation["profile_revision"], json.dumps(admission_receipt(instance_id))),
                )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with worker.cursor() as cursor:
                cursor.execute(
                    "SELECT editorial_control.create_source_poll_lease(%s,%s,%s,%s,%s,%s,%s::jsonb)",
                    (str(uuid.uuid4()), instance_id, poll_id, "source-one", 1,
                     activation["profile_revision"], json.dumps(admission_receipt(instance_id))),
                )

        for lease_args, expected_code in (
            ({"instance_id": "news-sibling-" + uuid.uuid4().hex[:8]}, "POLL_LEASE_SCOPE_DENIED"),
            ({"poll_id": str(uuid.uuid4())}, "POLL_ADMISSION_ASSERTION_INVALID"),
            ({"source_id": "source-other"}, "POLL_ADMISSION_ASSERTION_INVALID"),
            ({"activation": {**activation,
                              "activation_revision": activation["activation_revision"] + 1}},
             "POLL_ADMISSION_ASSERTION_INVALID"),
        ):
            args = {"instance_id": instance_id, "activation": activation,
                    "source_id": "source-one", "poll_id": poll_id,
                    "assertion_id": issued["assertion_id"], **lease_args}
            with pytest.raises(psycopg.errors.RaiseException, match=expected_code):
                begin_source_poll_lease(worker, **args)

        leased = begin_source_poll_lease(
            worker, instance_id=instance_id, activation=activation,
            source_id="source-one", poll_id=poll_id, assertion_id=issued["assertion_id"],
        )
        assert leased["status"] == "leased"
        receipt = admission_receipt(instance_id)
        assert leased["admission_receipt"] == receipt
        with worker.cursor() as cursor:
            cursor.execute(
                "SELECT admission_receipt FROM "
                "editorial_control.source_poll_lease_events WHERE instance_id=%s AND poll_id=%s AND state='active'",
                (instance_id, poll_id),
            )
            assert cursor.fetchone() == (receipt,)
        assert begin_source_poll_lease(
            worker, instance_id=instance_id, activation=activation,
            source_id="source-one", poll_id=poll_id, assertion_id=issued["assertion_id"],
        )["status"] == "lease_unknown"
        with pg_connection.transaction(), pg_connection.cursor() as cursor:
            cursor.execute(
                "SELECT consumed_at IS NOT NULL FROM editorial_control.poll_admission_assertions "
                "WHERE assertion_id=%s", (issued["assertion_id"],),
            )
            assert cursor.fetchone()[0] is True


def test_pg_assertion_rollback_preserves_unused_proof_and_concurrent_consume_is_single(pg_connection, scoped_login):
    import psycopg

    instance_id = "news-race-" + uuid.uuid4().hex[:10]
    config = _configured(instance_id)
    activation = _activate(pg_connection, config)
    issuer_dsn = scoped_login(instance_id, issuer=True)
    worker_dsn_a = scoped_login(instance_id, worker=True)
    worker_dsn_b = worker_dsn_a
    with (psycopg.connect(issuer_dsn, autocommit=True) as issuer,
          psycopg.connect(worker_dsn_a, autocommit=True) as worker_a,
          psycopg.connect(worker_dsn_b, autocommit=True) as worker_b):
        poll_id = str(uuid.uuid4())
        assertion = _issue(issuer, instance_id, activation, poll_id)
        with pytest.raises(RuntimeError, match="forced transaction rollback"):
            with worker_a.transaction():
                result = begin_source_poll_lease(
                    worker_a, instance_id=instance_id, activation=activation,
                    source_id="source-one", poll_id=poll_id, assertion_id=assertion["assertion_id"],
                )
                assert result["status"] == "leased"
                raise RuntimeError("forced transaction rollback")
        with pg_connection.cursor() as cursor:
            cursor.execute(
                "SELECT consumed_at FROM editorial_control.poll_admission_assertions WHERE assertion_id=%s",
                (assertion["assertion_id"],),
            )
            assert cursor.fetchone()[0] is None
            cursor.execute(
                "SELECT count(*) FROM editorial_control.source_poll_leases WHERE instance_id=%s AND poll_id=%s",
                (instance_id, poll_id),
            )
            assert cursor.fetchone()[0] == 0

        gate = Barrier(2)

        def consume(connection):
            gate.wait(timeout=5)
            return begin_source_poll_lease(
                connection, instance_id=instance_id, activation=activation,
                source_id="source-one", poll_id=poll_id, assertion_id=assertion["assertion_id"],
            )["status"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            future_a = pool.submit(consume, worker_a)
            future_b = pool.submit(consume, worker_b)
            statuses = sorted((future_a.result(timeout=10), future_b.result(timeout=10)))
        assert statuses == ["lease_unknown", "leased"]
        with pg_connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM editorial_control.source_poll_leases WHERE instance_id=%s AND poll_id=%s",
                (instance_id, poll_id),
            )
            assert cursor.fetchone()[0] == 1
            cursor.execute(
                "SELECT count(*) FROM editorial_control.source_poll_lease_events "
                "WHERE instance_id=%s AND poll_id=%s AND state='active'",
                (instance_id, poll_id),
            )
            assert cursor.fetchone()[0] == 1


def test_pg_activation_change_rejects_lease_without_consuming_assertion(pg_connection, scoped_login):
    import psycopg

    instance_id = "news-revision-" + uuid.uuid4().hex[:10]
    config = _configured(instance_id)
    activation = _activate(pg_connection, config)
    api_dsn = scoped_login(instance_id)
    issuer_dsn = scoped_login(instance_id, issuer=True)
    worker_dsn = scoped_login(instance_id, worker=True)
    with (psycopg.connect(api_dsn, autocommit=True) as api,
          psycopg.connect(issuer_dsn, autocommit=True) as issuer,
          psycopg.connect(worker_dsn, autocommit=True) as worker):
        assertion = _issue(issuer, instance_id, activation)
        paused = set_source_polling_activation(
            api, command_id=str(uuid.uuid4()), actor="test-owner",
            instance_id=instance_id, expected_profile_revision=activation["profile_revision"],
            expected_activation_revision=activation["activation_revision"],
            state="paused", source_ids=[],
        )
        assert paused["state"] == "paused"
        result = begin_source_poll_lease(
            worker, instance_id=instance_id, activation=activation,
            source_id="source-one", poll_id=assertion["poll_id"],
            assertion_id=assertion["assertion_id"],
        )
        assert result["status"] == "activation_changed"
        with pg_connection.cursor() as cursor:
            cursor.execute(
                "SELECT consumed_at FROM editorial_control.poll_admission_assertions WHERE assertion_id=%s",
                (assertion["assertion_id"],),
            )
            assert cursor.fetchone()[0] is None
            cursor.execute(
                "SELECT count(*) FROM editorial_control.source_poll_leases WHERE instance_id=%s",
                (instance_id,),
            )
            assert cursor.fetchone()[0] == 0


def test_pg_registry_v9_replaces_only_exact_issuer_body(pg_connection, scoped_login):
    import psycopg

    instance_id = "news-migrate-v9-" + uuid.uuid4().hex[:10]
    original = _activate(pg_connection, _configured(instance_id))
    issuer_dsn = scoped_login(instance_id, issuer=True)
    scoped_login(instance_id, worker=True)
    function_identity = (
        "SELECT oid,proowner,proacl::text,prosecdef,proconfig FROM pg_proc WHERE oid=to_regprocedure(%s)"
    )
    with pg_connection.transaction(), pg_connection.cursor() as cursor:
        cursor.execute(_ISSUE_ASSERTION_SQL_V8)
        cursor.execute("UPDATE editorial_control.schema_meta SET version=8,ddl_sha256=%s WHERE singleton",
                       (_schema_v8_digest(),))
        cursor.execute(function_identity, (_ISSUE_ASSERTION_SIGNATURE,))
        original_function = cursor.fetchone()
        cursor.execute(_ISSUE_ASSERTION_SQL_V8.replace("DECLARE", "DECLARE\n    -- incompatible body", 1))
    with pytest.raises(RegistryError, match="SCHEMA_MIGRATION_SOURCE_MISMATCH"):
        migrate_v8_to_v9(pg_connection)
    with pg_connection.transaction(), pg_connection.cursor() as cursor:
        cursor.execute("SELECT version,ddl_sha256 FROM editorial_control.schema_meta WHERE singleton")
        assert cursor.fetchone() == (8, _schema_v8_digest())
        cursor.execute(_ISSUE_ASSERTION_SQL_V8)
    with psycopg.connect(issuer_dsn, autocommit=True) as issuer:
        existing = _issue(issuer, instance_id, original)
        assert existing["status"] == "issued"
        migrate_v8_to_v9(pg_connection)
        migrate_v8_to_v9(pg_connection)
        assert _issue(issuer, instance_id, original, existing["poll_id"]) == existing
    with pg_connection.cursor() as cursor:
        cursor.execute(function_identity, (_ISSUE_ASSERTION_SIGNATURE,))
        assert cursor.fetchone() == original_function
        cursor.execute("SELECT version,ddl_sha256 FROM editorial_control.schema_meta WHERE singleton")
        assert cursor.fetchone() == (9, _schema_v9_digest())


@pytest.mark.parametrize("old_state", ["expired", "expired_with_lease", "fresh"])
def test_pg_new_activation_retires_only_expired_orphan_poll_assertion(
    pg_connection, scoped_login, old_state,
):
    import psycopg

    instance_id = "news-orphan-" + uuid.uuid4().hex[:10]
    original = _activate(pg_connection, _configured(instance_id))
    issuer_dsn = scoped_login(instance_id, issuer=True)
    api_dsn = scoped_login(instance_id)
    with (psycopg.connect(issuer_dsn, autocommit=True) as issuer,
          psycopg.connect(api_dsn, autocommit=True) as api):
        old = _issue(issuer, instance_id, original)
        assert old["status"] == "issued"
        paused = set_source_polling_activation(
            api, command_id=str(uuid.uuid4()), actor="test-owner",
            instance_id=instance_id, expected_profile_revision=original["profile_revision"],
            expected_activation_revision=original["activation_revision"],
            state="paused", source_ids=[],
        )
        current = set_source_polling_activation(
            api, command_id=str(uuid.uuid4()), actor="test-owner",
            instance_id=instance_id, expected_profile_revision=original["profile_revision"],
            expected_activation_revision=paused["activation_revision"],
            state="polling", source_ids=["source-one"],
        )
        assert current["activation_revision"] > original["activation_revision"]
        with pg_connection.transaction(), pg_connection.cursor() as cursor:
            if old_state != "fresh":
                cursor.execute(
                    "ALTER TABLE editorial_control.poll_admission_assertions "
                    "DISABLE TRIGGER poll_admission_assertions_immutable"
                )
                cursor.execute(
                    "UPDATE editorial_control.poll_admission_assertions "
                    "SET issued_at=clock_timestamp()-interval '3 minutes', "
                    "expires_at=clock_timestamp()-interval '2 minutes' WHERE assertion_id=%s",
                    (old["assertion_id"],),
                )
                cursor.execute(
                    "ALTER TABLE editorial_control.poll_admission_assertions "
                    "ENABLE TRIGGER poll_admission_assertions_immutable"
                )
            if old_state == "expired_with_lease":
                cursor.execute(
                    "INSERT INTO editorial_control.source_poll_leases "
                    "(instance_id,poll_id,source_id,activation_revision,profile_revision,state,outcome,completed_at) "
                    "VALUES (%s,%s,'source-one',%s,%s,'committed','success',clock_timestamp())",
                    (instance_id, old["poll_id"], original["activation_revision"], original["profile_revision"]),
                )
            cursor.execute(
                "SELECT to_jsonb(a) - 'expired_at' FROM editorial_control.poll_admission_assertions a "
                "WHERE assertion_id=%s", (old["assertion_id"],),
            )
            original_evidence = cursor.fetchone()[0]

        fresh = _issue(issuer, instance_id, current)
        assert fresh["status"] == ("issued" if old_state == "expired" else "source_busy")
        with pg_connection.cursor() as cursor:
            cursor.execute(
                "SELECT expired_at,to_jsonb(a) - 'expired_at' FROM editorial_control.poll_admission_assertions a "
                "WHERE assertion_id=%s", (old["assertion_id"],),
            )
            expired_at, retained_evidence = cursor.fetchone()
            assert (expired_at is not None) == (old_state == "expired")
            assert retained_evidence == original_evidence
        if old_state == "expired_with_lease":
            result = _issue(issuer, instance_id, original, old["poll_id"])
            assert (result["status"], result["assertion_id"]) == ("lease_unknown", old["assertion_id"])


def test_pg_expired_assertion_reissues_only_after_proven_no_lease(pg_connection, scoped_login):
    import psycopg

    instance_id = "news-expire-" + uuid.uuid4().hex[:10]
    config = _configured(instance_id)
    activation = _activate(pg_connection, config)
    issuer_dsn = scoped_login(instance_id, issuer=True)
    worker_dsn = scoped_login(instance_id, worker=True)
    with (psycopg.connect(issuer_dsn, autocommit=True) as issuer,
          psycopg.connect(worker_dsn, autocommit=True) as worker):
        parent = _issue(issuer, instance_id, activation)
        # The table trigger protects assertion evidence; this controlled fixture
        # expires it through the test database owner, then restores the trigger.
        with pg_connection.transaction(), pg_connection.cursor() as cursor:
            cursor.execute("ALTER TABLE editorial_control.poll_admission_assertions DISABLE TRIGGER poll_admission_assertions_immutable")
            try:
                cursor.execute(
                    "UPDATE editorial_control.poll_admission_assertions SET issued_at=now()-interval '3 minutes', "
                    "expires_at=now()-interval '2 minutes', expired_at=NULL "
                    "WHERE assertion_id=%s", (parent["assertion_id"],),
                )
            finally:
                cursor.execute("ALTER TABLE editorial_control.poll_admission_assertions ENABLE TRIGGER poll_admission_assertions_immutable")
        child_request = str(uuid.uuid5(
            uuid.NAMESPACE_URL,
            "max-postiz-news-poll-reissue:" + parent["request_id"],
        ))
        with pytest.raises(psycopg.errors.RaiseException, match="POLL_ADMISSION_ASSERTION_INVALID"):
            begin_source_poll_lease(
                worker, instance_id=instance_id, activation=activation, source_id="source-one",
                poll_id=parent["poll_id"], assertion_id=parent["assertion_id"],
            )
        expiry = _issue(issuer, instance_id, activation, parent["poll_id"])
        assert expiry["status"] == "reissue_required"
        assert expiry["assertion_id"] == parent["assertion_id"]
        with pytest.raises(psycopg.errors.RaiseException, match="POLL_ADMISSION_ASSERTION_IMMUTABLE"):
            with pg_connection.transaction(), pg_connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE editorial_control.poll_admission_assertions SET expires_at=now()+interval '1 minute' "
                    "WHERE assertion_id=%s", (parent["assertion_id"],),
                )
        with pytest.raises(psycopg.errors.RaiseException, match="POLL_ADMISSION_ASSERTION_IMMUTABLE"):
            with pg_connection.transaction(), pg_connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM editorial_control.poll_admission_assertions WHERE assertion_id=%s",
                    (parent["assertion_id"],),
                )
        reissue = issue_source_poll_admission_assertion(
            issuer, request_id=child_request, poll_id=parent["poll_id"], source_id="source-one",
            activation=activation, admission_receipt=admission_receipt(instance_id),
            reissue_of=parent["assertion_id"],
        )
        assert reissue["status"] == "issued"
        assert reissue["assertion_id"] != parent["assertion_id"]


def test_pg_v6_to_v8_migration_preserves_historical_null_receipts(pg_connection):
    # The v6 snapshot's historical DDL cannot compile on PostgreSQL 16. Seed its
    # corrected equivalent with the pinned v6 source digest, then test direct v8.
    with pg_connection.transaction(), pg_connection.cursor() as cursor:
        cursor.execute("DROP SCHEMA editorial_control CASCADE")
        for statement in (SCHEMA_META_DDL, DDL, INSTANCE_RLS_DDL, POLL_LEASE_DDL,
                          POLL_LEASE_RLS_DDL, POLL_METRICS_ROLE_DDL,
                          POLL_ADMISSION_RECEIPT_DDL_V8):
            cursor.execute(statement)
        cursor.execute(
            "INSERT INTO editorial_control.schema_meta(singleton,version,ddl_sha256) VALUES(true,6,%s)",
            (SCHEMA_V6_DDL_SHA256,),
        )
    config = _configured("news-migration-" + uuid.uuid4().hex[:8])
    revision = apply_profile_command(
        pg_connection, command_id=str(uuid.uuid4()), actor="test-owner",
        config=config, expected_revision=None,
    )["revision"]
    poll_id, event_id = str(uuid.uuid4()), str(uuid.uuid4())
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO editorial_control.source_poll_leases "
            "(instance_id,poll_id,source_id,activation_revision,profile_revision,state) "
            "VALUES(%s,%s,'source-one',1,%s,'active')",
            (config["instance_id"], poll_id, revision),
        )
        cursor.execute(
            "INSERT INTO editorial_control.source_poll_lease_events "
            "(event_id,instance_id,poll_id,state,admission_receipt) "
            "VALUES(%s,%s,%s,'active',NULL)",
            (event_id, config["instance_id"], poll_id),
        )
        cursor.execute(
            "SELECT event_id,instance_id,poll_id,state,outcome,admission_receipt "
            "FROM editorial_control.source_poll_lease_events WHERE event_id=%s", (event_id,),
        )
        before = cursor.fetchone()
    assert before == (uuid.UUID(event_id), config["instance_id"], uuid.UUID(poll_id),
                      "active", None, None)

    migrate_v6_to_v8(pg_connection)
    with pg_connection.cursor() as cursor:
        cursor.execute(
            "SELECT event_id,instance_id,poll_id,state,outcome,admission_receipt "
            "FROM editorial_control.source_poll_lease_events "
            "WHERE event_id=%s", (event_id,),
        )
        after = cursor.fetchone()
        cursor.execute(
            "SELECT count(*) FROM editorial_control.poll_admission_assertions WHERE instance_id=%s",
            (config["instance_id"],),
        )
        assert cursor.fetchone()[0] == 0
        cursor.execute("SELECT version FROM editorial_control.schema_meta WHERE singleton=true")
        assert cursor.fetchone() == (8,)
    assert after == before


class _HTTPResponse:
    def __init__(self, value: dict):
        self.status = 200
        self._body = json.dumps(value, separators=(",", ":")).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size=-1):
        return self._body if size < 0 else self._body[:size]


def test_http_client_rejects_redirect_without_following_or_forwarding_bearer(monkeypatch, tmp_path):
    from urllib.error import HTTPError
    from urllib.request import Request

    token_file = tmp_path / "issuer-token"
    token_file.write_text("a" * 64, encoding="utf-8")
    request_id = str(uuid.uuid4())
    attempts = []
    handlers = []

    class Opener:
        def open(self, request, timeout):
            attempts.append((request, timeout))
            raise HTTPError(request.full_url, 302, "Found",
                            {"Location": "http://attacker.invalid/collect"}, None)

    monkeypatch.setattr(admission_client, "build_opener",
                        lambda *items: handlers.extend(items) or Opener())
    with pytest.raises(RuntimeError, match="POLL_ADMISSION_ISSUER_REDIRECT_REJECTED"):
        admission_client.request_admission_assertion(
            "http://poll-issuer-news-test:8091/v1/assertions", token_file=str(token_file),
            instance_id="news-test", request_id=request_id, poll_id=request_id,
            source_id="source-one",
            activation={"activation_revision": 1, "profile_revision": "sha256:" + "a" * 64},
        )
    assert len(attempts) == 1
    assert attempts[0][0].get_header("Authorization") == "Bearer " + "a" * 64
    assert any(isinstance(item, admission_client._RejectHTTPRedirects) for item in handlers)
    handler = admission_client._RejectHTTPRedirects()
    original = Request("http://poll-issuer-news-test:8091/v1/assertions")
    assert handler.redirect_request(
        original, None, 302, "Found", {"Location": "http://attacker.invalid/collect"},
        "http://attacker.invalid/collect",
    ) is None


def test_poll_admission_client_token_uses_bounded_descriptor_read(monkeypatch, tmp_path):
    token_file = tmp_path / "issuer-token"
    token_file.write_text("b" * 64, encoding="utf-8")

    def forbidden(*_args, **_kwargs):
        pytest.fail("token path must be read only through its opened descriptor")

    monkeypatch.setattr(Path, "lstat", forbidden)
    monkeypatch.setattr(Path, "read_text", forbidden)
    assert admission_client._read_token_file(str(token_file)) == "b" * 64


def test_poll_admission_client_rejects_symlink_token(tmp_path):
    if not getattr(os, "O_NOFOLLOW", 0):
        pytest.skip("O_NOFOLLOW is unavailable on this platform")
    target = tmp_path / "target-token"
    target.write_text("c" * 64, encoding="utf-8")
    link = tmp_path / "token-link"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is unavailable on this platform")
    with pytest.raises(ValueError, match="POLL_ADMISSION_ISSUER_TOKEN_INVALID"):
        admission_client._read_token_file(str(link))


def test_poll_admission_client_rejects_oversized_token(tmp_path):
    token_file = tmp_path / "issuer-token"
    token_file.write_bytes(b"a" * (admission_client.MAX_TOKEN_FILE_BYTES + 1))
    with pytest.raises(ValueError, match="POLL_ADMISSION_ISSUER_TOKEN_INVALID"):
        admission_client._read_token_file(str(token_file))


def test_issuer_token_and_dsn_use_bounded_descriptor_reads(monkeypatch, tmp_path):
    token_file = tmp_path / "issuer-token"
    token_file.write_text("d" * 64, encoding="utf-8")
    dsn_file = tmp_path / "issuer-dsn"
    dsn_file.write_text("postgresql://profile:example@postgres/editorial", encoding="utf-8")
    monkeypatch.setenv("EDITORIAL_POLL_ADMISSION_ISSUER_TOKEN_FILE", str(token_file))
    monkeypatch.setenv("EDITORIAL_POLL_ADMISSION_ISSUER_DSN_FILE", str(dsn_file))

    def forbidden(*_args, **_kwargs):
        pytest.fail("issuer secret paths must be read only through opened descriptors")

    monkeypatch.setattr(Path, "lstat", forbidden)
    monkeypatch.setattr(Path, "read_text", forbidden)
    assert admission_issuer._read_issuer_token() == "d" * 64
    assert admission_issuer._read_secret("EDITORIAL_POLL_ADMISSION_ISSUER_DSN_FILE") == (
        "postgresql://profile:example@postgres/editorial"
    )


def test_issuer_secret_readers_reject_oversized_files(monkeypatch, tmp_path):
    token_file = tmp_path / "issuer-token"
    token_file.write_bytes(b"a" * (admission_issuer.MAX_TOKEN_FILE_BYTES + 1))
    dsn_file = tmp_path / "issuer-dsn"
    dsn_file.write_bytes(b"x" * (admission_issuer.MAX_SECRET_FILE_BYTES + 1))
    monkeypatch.setenv("EDITORIAL_POLL_ADMISSION_ISSUER_TOKEN_FILE", str(token_file))
    monkeypatch.setenv("EDITORIAL_POLL_ADMISSION_ISSUER_DSN_FILE", str(dsn_file))
    with pytest.raises(RuntimeError, match="POLL_ADMISSION_ISSUER_TOKEN_INVALID"):
        admission_issuer._read_issuer_token()
    with pytest.raises(RuntimeError, match="POLL_ADMISSION_ISSUER_DSN_INVALID"):
        admission_issuer._read_secret("EDITORIAL_POLL_ADMISSION_ISSUER_DSN_FILE")


def test_issuer_secret_readers_reject_symlink_paths(monkeypatch, tmp_path):
    if not getattr(os, "O_NOFOLLOW", 0):
        pytest.skip("O_NOFOLLOW is unavailable on this platform")
    target = tmp_path / "secret-target"
    target.write_text("postgresql://profile:example@postgres/editorial", encoding="utf-8")
    link = tmp_path / "secret-link"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is unavailable on this platform")
    monkeypatch.setenv("EDITORIAL_POLL_ADMISSION_ISSUER_DSN_FILE", str(link))
    with pytest.raises(RuntimeError, match="POLL_ADMISSION_ISSUER_DSN_INVALID"):
        admission_issuer._read_secret("EDITORIAL_POLL_ADMISSION_ISSUER_DSN_FILE")


def test_http_client_sends_bound_request_and_follows_only_proven_expiry_reissue(monkeypatch, tmp_path):
    request_id = str(uuid.uuid4())
    child_id = str(uuid.uuid5(
        uuid.NAMESPACE_URL, "max-postiz-news-poll-reissue:" + request_id,
    ))
    assertion_id = str(uuid.uuid4())
    bodies = [
        {"status": "reissue_required", "assertion_id": request_id,
         "request_id": request_id, "admission_state": "allowed",
         "reason_code": "STORAGE_ADMISSION_ALLOWED"},
        {"status": "issued", "assertion_id": assertion_id,
         "request_id": child_id, "admission_state": "warning",
         "reason_code": "STORAGE_ADMISSION_WARNING"},
    ]
    sent = []

    class Opener:
        def open(self, request, timeout):
            sent.append((request, timeout))
            return _HTTPResponse(bodies.pop(0))

    monkeypatch.setattr(admission_client, "build_opener", lambda *_a: Opener())
    token_file = tmp_path / "issuer-token"
    token_file.write_text("a" * 64, encoding="utf-8")
    result = admission_client.request_admission_assertion(
        "http://poll-issuer-news-test:8091/v1/assertions", token_file=str(token_file),
        instance_id="news-test",
        request_id=request_id, poll_id=request_id, source_id="source-one",
        activation={"activation_revision": 3, "profile_revision": "sha256:" + "b" * 64},
    )
    assert result["request_id"] == request_id
    assert result["assertion_id"] == assertion_id
    assert result["admission_state"] == "warning"
    request0, timeout0 = sent[0]
    request1, timeout1 = sent[1]
    body0, body1 = json.loads(request0.data), json.loads(request1.data)
    assert timeout0 == timeout1 == 8
    assert request0.get_method() == request1.get_method() == "POST"
    assert request0.get_header("Authorization") == "Bearer " + "a" * 64
    assert body0 == {
        "request_id": request_id, "poll_id": request_id, "source_id": "source-one",
        "activation_revision": 3, "profile_revision": "sha256:" + "b" * 64,
        "reissue_of": None,
    }
    assert body1 == {**body0, "request_id": child_id, "reissue_of": request_id}


@pytest.mark.parametrize("mutation,code", [
    (lambda value: value.update(extra="no"), "POLL_ADMISSION_ISSUER_RESPONSE_INVALID"),
    (lambda value: value.update(request_id=str(uuid.uuid4())), "POLL_ADMISSION_ISSUER_RESPONSE_BINDING_INVALID"),
    (lambda value: value.update(assertion_id=None), "POLL_ADMISSION_ISSUER_RESPONSE_INVALID"),
])
def test_http_client_rejects_malformed_or_unbound_response(monkeypatch, tmp_path, mutation, code):
    request_id = str(uuid.uuid4())
    response = {"status": "issued", "assertion_id": str(uuid.uuid4()),
                "request_id": request_id, "admission_state": "allowed",
                "reason_code": "STORAGE_ADMISSION_ALLOWED"}
    mutation(response)

    class Opener:
        def open(self, *_args, **_kwargs):
            return _HTTPResponse(response)

    monkeypatch.setattr(admission_client, "build_opener", lambda *_a: Opener())
    token_file = tmp_path / "issuer-token"
    token_file.write_text("c" * 64, encoding="utf-8")
    with pytest.raises(RuntimeError, match=code):
        admission_client.request_admission_assertion(
            "http://poll-issuer-news-test:8091/v1/assertions", token_file=str(token_file),
            instance_id="news-test",
            request_id=request_id, poll_id=request_id, source_id="source-one",
            activation={"activation_revision": 1, "profile_revision": "sha256:" + "d" * 64},
        )


def test_http_client_rejects_unproven_expiry_reissue(monkeypatch, tmp_path):
    request_id = str(uuid.uuid4())
    response = {"status": "reissue_required", "assertion_id": str(uuid.uuid4()),
                "request_id": request_id, "admission_state": "allowed",
                "reason_code": "STORAGE_ADMISSION_ALLOWED"}

    class Opener:
        def open(self, *_args, **_kwargs):
            return _HTTPResponse(response)

    monkeypatch.setattr(admission_client, "build_opener", lambda *_a: Opener())
    token_file = tmp_path / "issuer-token"
    token_file.write_text("e" * 64, encoding="utf-8")
    with pytest.raises(RuntimeError, match="POLL_ADMISSION_REISSUE_PROOF_INVALID"):
        admission_client.request_admission_assertion(
            "http://poll-issuer-news-test:8091/v1/assertions", token_file=str(token_file),
            instance_id="news-test",
            request_id=request_id, poll_id=request_id, source_id="source-one",
            activation={"activation_revision": 1, "profile_revision": "sha256:" + "d" * 64},
        )


@pytest.mark.parametrize("endpoint", [
    "http://news-poll-admission-issuer:8091/v1/assertions",
    "http://poll-issuer-recipes-test:8091/v1/assertions",
])
def test_http_client_rejects_shared_or_neighbor_issuer_hostname_before_sending_token(
        monkeypatch, tmp_path, endpoint):
    def forbidden_opener(*_args, **_kwargs):
        pytest.fail("issuer request must be rejected before the bearer token is sent")

    monkeypatch.setattr(admission_client, "build_opener", forbidden_opener)
    token_file = tmp_path / "issuer-token"
    token_file.write_text("a" * 64, encoding="utf-8")
    request_id = str(uuid.uuid4())
    with pytest.raises(ValueError, match="POLL_ADMISSION_ISSUER_ENDPOINT_INVALID"):
        admission_client.request_admission_assertion(
            endpoint, token_file=str(token_file), instance_id="news-test",
            request_id=request_id, poll_id=request_id, source_id="source-one",
            activation={"activation_revision": 1, "profile_revision": "sha256:" + "b" * 64},
        )


@pytest.mark.parametrize("body", [
    b"not-json", b"{}",
    (b'{"request_id":"00000000-0000-0000-0000-000000000001",'
     b'"poll_id":"00000000-0000-0000-0000-000000000001",'
     b'"source_id":"source-one","source_id":"source-two",'
     b'"activation_revision":1,"profile_revision":"sha256:' + b"e" * 64
     + b'","reissue_of":null}'),
    json.dumps({"request_id": str(uuid.uuid4()), "poll_id": str(uuid.uuid4()),
                "source_id": "source-one", "activation_revision": True,
                "profile_revision": "sha256:" + "e" * 64, "reissue_of": None}).encode(),
])
def test_issuer_rejects_malformed_request_before_admission_or_database(body):
    with pytest.raises(ValueError, match="POLL_ADMISSION_REQUEST_"):
        admission_issuer._issue(body)


def test_issuer_bind_requires_one_usable_ipv4_in_the_pinned_private_subnet():
    assert admission_issuer.validated_issuer_bind(
        "172.30.113.2", "172.30.113.0/28",
    ) == "172.30.113.2"
    for bind in ("0.0.0.0", "127.0.0.1", "172.30.113.0", "172.30.113.15",  # noqa: S104 - invalid bind under test
                 "172.30.113.18", "::1"):
        with pytest.raises(ValueError, match="POLL_ADMISSION_ISSUER_BIND_INVALID"):
            admission_issuer.validated_issuer_bind(bind, "172.30.113.0/28")
    with pytest.raises(ValueError, match="POLL_ADMISSION_ISSUER_BIND_INVALID"):
        admission_issuer.validated_issuer_bind("172.30.113.2", "172.30.113.1/28")
    with pytest.raises(ValueError, match="POLL_ADMISSION_ISSUER_BIND_INVALID"):
        admission_issuer.validated_issuer_bind("172.30.113.2", "0.0.0.0/0")


def test_issuer_server_factory_binds_configured_admission_ip_only(monkeypatch):
    addresses = []

    class Server:
        def __init__(self, address, handler):
            addresses.append((address, handler))

    monkeypatch.setenv("EDITORIAL_POLL_ADMISSION_ISSUER_BIND", "172.30.113.2")
    monkeypatch.setenv("EDITORIAL_ADMISSION_SUBNET", "172.30.113.0/28")
    monkeypatch.setattr(admission_issuer, "_BoundedThreadingHTTPServer", Server)
    admission_issuer.create_server()
    assert addresses == [(("172.30.113.2", 8091), admission_issuer._Handler)]


def test_issuer_http_requires_profile_token_and_returns_bounded_contract(monkeypatch, tmp_path):
    from http.server import ThreadingHTTPServer
    from threading import Thread
    from urllib.error import HTTPError
    from urllib.request import ProxyHandler, Request, build_opener

    token_file = tmp_path / "issuer-token"
    token_file.write_text("f" * 64, encoding="utf-8")
    monkeypatch.setenv("EDITORIAL_POLL_ADMISSION_ISSUER_TOKEN_FILE", str(token_file))
    expected = {"status": "issued", "assertion_id": str(uuid.uuid4()),
                "request_id": str(uuid.uuid4()), "admission_state": "allowed",
                "reason_code": "STORAGE_ADMISSION_ALLOWED"}
    seen = []
    monkeypatch.setattr(admission_issuer, "_issue", lambda body: seen.append(body) or expected)
    server = ThreadingHTTPServer(("127.0.0.1", 0), admission_issuer._Handler)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    opener = build_opener(ProxyHandler({}))
    endpoint = f"http://127.0.0.1:{server.server_port}/v1/assertions"
    body = b'{"synthetic":"request"}'
    health_endpoint = f"http://127.0.0.1:{server.server_port}/health"
    try:
        with pytest.raises(HTTPError) as health_error:
            opener.open(Request(health_endpoint, method="GET"), timeout=2)
        assert health_error.value.code == 401
        health_request = Request(health_endpoint, method="GET", headers={
            "Authorization": "Bearer " + "f" * 64,
        })
        with opener.open(health_request, timeout=2) as health_response:
            assert health_response.status == 204
            assert health_response.read(1) == b""

        unauthenticated = Request(endpoint, data=body, method="POST",
                                  headers={"Content-Type": "application/json"})
        with pytest.raises(HTTPError) as error:
            opener.open(unauthenticated, timeout=2)
        assert error.value.code == 401
        assert seen == []

        authenticated = Request(endpoint, data=body, method="POST", headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + "f" * 64,
        })
        with opener.open(authenticated, timeout=2) as response:
            assert response.status == 200
            assert response.headers["Content-Type"] == "application/json"
            assert response.headers["Cache-Control"] == "no-store"
            assert json.loads(response.read(4097)) == expected
        assert seen == [body]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_issuer_readiness_sends_the_profile_token(monkeypatch, tmp_path):
    requests = []

    class HealthResponse:
        status = 204

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, size=-1):
            return b""

    class Opener:
        def open(self, request, timeout):
            requests.append((request, timeout))
            return HealthResponse()

    monkeypatch.setattr(admission_client, "build_opener", lambda *_a: Opener())
    token_file = tmp_path / "issuer-token"
    token_file.write_text("9" * 64, encoding="utf-8")
    assert admission_client.issuer_ready(
        "http://poll-issuer-news-test:8091/v1/assertions", token_file=str(token_file),
        instance_id="news-test",
    )
    request, timeout = requests[0]
    assert request.get_method() == "GET"
    assert request.full_url == "http://poll-issuer-news-test:8091/health"
    assert request.get_header("Authorization") == "Bearer " + "9" * 64
    assert timeout == 2


def test_issuer_healthcheck_uses_scoped_client_helper(monkeypatch):
    calls = []

    def ready(endpoint, *, token_file, instance_id):
        calls.append((endpoint, token_file, instance_id))
        return True

    monkeypatch.setattr(admission_client, "issuer_ready", ready)
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "news-test")
    monkeypatch.setenv("EDITORIAL_POLL_ADMISSION_ISSUER_TOKEN_FILE", "/run/secrets/token")
    assert admission_issuer.issuer_healthcheck() == 0
    assert calls == [(
        "http://poll-issuer-news-test:8091/v1/assertions", "/run/secrets/token", "news-test",
    )]


@pytest.mark.parametrize("endpoint", [
    "http://news-poll-admission-issuer:8091/v1/assertions",
    "http://poll-issuer-recipes-test:8091/v1/assertions",
])
def test_issuer_readiness_rejects_shared_or_neighbor_hostname_before_health_request(
        monkeypatch, tmp_path, endpoint):
    monkeypatch.setattr(
        admission_client, "build_opener",
        lambda *_args, **_kwargs: pytest.fail("must not probe a non-instance endpoint"),
    )
    token_file = tmp_path / "issuer-token"
    token_file.write_text("9" * 64, encoding="utf-8")
    assert not admission_client.issuer_ready(
        endpoint, token_file=str(token_file), instance_id="news-test",
    )


def test_worker_issuer_timeout_reuses_request_and_never_fetches_without_confirmed_lease(monkeypatch):
    from contextlib import nullcontext
    import test_news_poll_worker as fixtures
    import news_poll_worker as worker

    record = fixtures.profile_record()
    activation = fixtures.activation_for(record)
    monkeypatch.setattr(worker, "snapshot_admission_lock", nullcontext)
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *_a, **_kw: fixtures.snapshot())
    commits = []
    monkeypatch.setattr(worker, "commit_source_poll_outcome",
                        lambda _connection, **kwargs: commits.append(kwargs) or {"revision": 1})
    fixture, http = fixtures.make_http(status=304, body=b"")
    request_ids = []
    receipt = admission_receipt(record["config"]["instance_id"])
    lease_results = iter((
        {"status": "lease_unknown", "error_code": "POLL_LEASE_RESULT_UNKNOWN"},
        {"status": "leased"},
        {"status": "leased", "admission_receipt": receipt},
    ))

    def request_admission(**kwargs):
        request_ids.append((kwargs["request_id"], kwargs["poll_id"], kwargs["source_id"]))
        if len(request_ids) == 1:
            raise TimeoutError("synthetic lost issuer response")
        return {"status": "issued", "assertion_id": str(uuid.uuid4()),
                "request_id": kwargs["request_id"], "admission_state": "allowed",
                "reason_code": "STORAGE_ADMISSION_ALLOWED"}

    def begin_lease(**_kwargs):
        return next(lease_results)

    common = dict(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation, poll_lease_begin=begin_lease,
        poll_admission_request=request_admission,
        activation_fence=lambda: nullcontext(activation), connection=fixtures.LockConnection(),
        http=http, raw_store=object(), root=fixtures.ROOT,
        collector=fixtures.collectors.collect_web, now=lambda: fixtures.NOW,
    )
    first = worker.poll_activated_source(**common)
    assert first["status"] == "storage_admission_unknown"
    assert first["error_code"] == "POLL_ADMISSION_ISSUER_UNKNOWN"
    assert fixture.requests == []

    second = worker.poll_activated_source(**common)
    assert second["status"] == "lease_unknown"
    assert fixture.requests == []

    third = worker.poll_activated_source(**common)
    assert third["status"] == "lease_unknown"
    assert third["error_code"] == "POLL_ADMISSION_RECEIPT_READBACK_INVALID"
    assert fixture.requests == []

    fourth = worker.poll_activated_source(**common)
    http.close()
    assert fourth["status"] == "not_modified"
    assert len(set(request_ids)) == 1
    assert len(fixture.requests) == 1
    assert len(commits) == 1


def test_snapshot_admission_lock_covers_issuer_to_durable_lease_race(monkeypatch):
    from contextlib import contextmanager, nullcontext
    import test_news_poll_worker as fixtures
    import news_poll_worker as worker
    import httpx

    record = fixtures.profile_record()
    activation = fixtures.activation_for(record)
    receipt = admission_receipt(record["config"]["instance_id"])
    lock_state = {"held": False, "blocked": False, "lease_committed": False}

    @contextmanager
    def shared_snapshot_lock():
        assert not lock_state["held"]
        lock_state["held"] = True
        try:
            yield
        finally:
            lock_state["held"] = False

    def publisher_try_block():
        if lock_state["held"]:
            return False
        lock_state["blocked"] = True
        return True

    monkeypatch.setattr(worker, "snapshot_admission_lock", shared_snapshot_lock)
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *_a, **_kw: fixtures.snapshot())
    monkeypatch.setattr(worker, "commit_source_poll_outcome", lambda *_a, **_kw: {"revision": 1})

    def request_admission(**kwargs):
        assert kwargs["request_id"] == kwargs["poll_id"]
        assert not publisher_try_block(), "snapshot publisher must wait before the lease commits"
        return {"status": "issued", "assertion_id": str(uuid.uuid4()),
                "request_id": kwargs["request_id"], "admission_state": "allowed",
                "reason_code": "STORAGE_ADMISSION_ALLOWED"}

    def begin_lease(**_kwargs):
        assert lock_state["held"]
        assert not lock_state["blocked"]
        lock_state["lease_committed"] = True
        return {"status": "leased", "admission_receipt": receipt}

    http = fixtures.network.SafeHTTP(
        transport=httpx.MockTransport(lambda request: httpx.Response(304, request=request)),
        resolver=lambda _host, port, **_kwargs: [(None, None, None, None, ("93.184.216.34", port))],
    )
    result = worker.poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation, poll_lease_begin=begin_lease,
        poll_admission_request=request_admission,
        activation_fence=lambda: nullcontext(activation), connection=fixtures.LockConnection(),
        http=http, raw_store=object(), root=fixtures.ROOT,
        collector=fixtures.collectors.collect_web, now=lambda: fixtures.NOW,
    )
    http.close()
    assert result["status"] == "not_modified"
    assert lock_state == {"held": False, "blocked": False, "lease_committed": True}
    assert publisher_try_block() is True
    assert lock_state["blocked"] is True


@pytest.mark.parametrize("receipt", [
    None,
    {"allowed": True, "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED",
     "policy_id": "test-policy", "policy_revision": 1,
     "policy_sha256": "a" * 64, "snapshot_sha256": "b" * 64,
     "operation": "new_preparation", "profile": "news", "instance_id": "news-invalid"},
])
def test_worker_missing_or_invalid_receipt_readback_keeps_lease_unknown_without_fetch(
        monkeypatch, receipt):
    from contextlib import nullcontext
    import test_news_poll_worker as fixtures
    import news_poll_worker as worker

    record = fixtures.profile_record()
    activation = fixtures.activation_for(record)
    monkeypatch.setattr(worker, "snapshot_admission_lock", nullcontext)
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *_a, **_kw: fixtures.snapshot())
    fixture, http = fixtures.make_http()
    result = worker.poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        poll_lease_begin=lambda **_kwargs: {"status": "leased", "admission_receipt": receipt},
        poll_admission_request=lambda **kwargs: {
            "status": "issued", "assertion_id": str(uuid.uuid4()),
            "request_id": kwargs["request_id"], "admission_state": "allowed",
            "reason_code": "STORAGE_ADMISSION_ALLOWED",
        },
        activation_fence=lambda: nullcontext(activation), connection=fixtures.LockConnection(),
        http=http, raw_store=object(), root=fixtures.ROOT,
        collector=fixtures.collectors.collect_web, now=lambda: fixtures.NOW,
    )
    http.close()
    assert result["status"] == "lease_unknown"
    assert result["error_code"] == "POLL_ADMISSION_RECEIPT_READBACK_INVALID"
    assert fixture.requests == []
