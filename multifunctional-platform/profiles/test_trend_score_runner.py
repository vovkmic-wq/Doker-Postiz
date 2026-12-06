"""pytest adapter for the shared E7 trend-selection integration assertions."""

from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from psycopg.conninfo import conninfo_to_dict

import trend_score_integration as integration
from trend_score_integration import AcceptanceSkip, run_registered_score_command_and_replay


def test_clone_uses_fresh_fixture_database_and_copies_database_acl(monkeypatch):
    calls = []

    class Cursor:
        def __init__(self, role):
            self.role = role
            self.row = None

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, query, params=None):
            calls.append((self.role, query, params))
            if "has_database_privilege" in str(query):
                self.row = (True, True, True)

        def fetchone(self):
            return self.row

    class Connection:
        def __init__(self, dsn, autocommit=False):
            self.dsn = dsn
            self.autocommit = autocommit

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def cursor(self):
            return Cursor(conninfo_to_dict(self.dsn).get("dbname"))

    def connect(dsn, **kwargs):
        return Connection(dsn, **kwargs)

    monkeypatch.setattr(integration.psycopg, "connect", connect)
    target, admin_clone, runtime_clone = integration._clone_database_pair(
        "dbname=seed_fixture host=localhost user=seed_admin password=hidden",
        "dbname=seed_fixture host=localhost user=score_writer password=hidden",
        role="trend", run_id="0123456789ab",
        disposable_marker="1",
    )

    assert target == "e7_trend_0123456789ab_fixture"
    assert conninfo_to_dict(admin_clone)["dbname"] == target
    assert conninfo_to_dict(runtime_clone)["dbname"] == target
    assert conninfo_to_dict(runtime_clone)["user"] == "score_writer"
    assert len(calls) == 4  # source ACL read, CREATE DATABASE, GRANT, clone ACL read
    assert calls[1][0] == calls[2][0] == "postgres"
    assert calls[3][0] == target
    assert calls[0][2] == ("score_writer", "score_writer", "score_writer")
    assert calls[-1][2] == calls[0][2]


def test_clone_refuses_admin_role_as_runtime_before_connect(monkeypatch):
    def forbidden_connect(*args, **kwargs):
        raise AssertionError("database access must not begin")

    monkeypatch.setattr(integration.psycopg, "connect", forbidden_connect)
    with pytest.raises(AssertionError, match="restricted role"):
        integration._clone_database_pair(
            "dbname=seed_fixture host=localhost user=seed_admin",
            "dbname=seed_fixture host=localhost user=seed_admin",
            role="control", run_id="0123456789ab",
            disposable_marker="1",
        )


def test_registered_score_command_and_replay(tmp_path):
    try:
        run_registered_score_command_and_replay(tmp_path)
    except AcceptanceSkip as error:
        pytest.skip(str(error))


@pytest.mark.parametrize(("fixture", "instance", "reason"), [
    (integration.GLASS_GARDENS_FIXTURE, "trend-synthetic-0123456789ab", "requires the G2 fixture"),
    (integration.G2_FIXTURE, "trend-production-0123456789ab", "exact synthetic instance ID"),
    (integration.G2_FIXTURE, "trend-synthetic-0123456789ab", "explicit file-based fixture DSN pairs"),
])
def test_standby_gate_rejects_invalid_scope_before_database_access(monkeypatch, tmp_path, fixture, instance, reason):
    monkeypatch.delenv("EDITORIAL_CONTROL_TEST_DSN_FILE", raising=False)

    def forbidden(*args, **kwargs):
        pytest.fail("database access must not begin")

    monkeypatch.setattr(integration.psycopg, "connect", forbidden)
    with pytest.raises(AssertionError, match=reason):
        run_registered_score_command_and_replay(tmp_path, fixture=fixture, standby_instance=instance)


def test_standby_rejects_existing_clone_with_readonly_query(monkeypatch):
    queries = []

    def execute(query, params=None):
        queries.append((query, params))
        return SimpleNamespace(fetchone=lambda: (True,))

    @contextmanager
    def connect(dsn):
        assert conninfo_to_dict(dsn)["dbname"] == "trend_seed_fixture"
        yield SimpleNamespace(execute=execute)

    monkeypatch.setattr(integration.psycopg, "connect", connect)
    with pytest.raises(AssertionError, match="clone name already exists"):
        integration._verify_standby_seed(
            "dbname=trend_seed_fixture host=localhost port=5432 user=admin",
            "dbname=trend_seed_fixture host=localhost port=5432 user=reader",
            role="trend", run_id="0123456789ab", disposable_marker="1")
    assert len(queries) == 2
    assert queries[0] == ("SET TRANSACTION READ ONLY", None)
    assert queries[1][1] == ("e7_trend_0123456789ab_fixture",)


def test_standby_dsn_does_not_inherit_missing_endpoint(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("incomplete endpoint must not begin database access")

    monkeypatch.setattr(integration.psycopg, "connect", forbidden)
    with pytest.raises(AssertionError, match="explicit host, port, database and user"):
        integration._verify_standby_seed(
            "dbname=trend_seed_fixture user=admin",
            "dbname=trend_seed_fixture host=localhost port=5432 user=reader",
            role="trend", run_id="0123456789ab", disposable_marker="1")


def test_standby_checks_both_seed_pairs_before_first_clone(monkeypatch, tmp_path):
    for role in ("control", "trend"):
        for suffix, user in (("_TEST", "admin"), ("", "reader")):
            path = tmp_path / (role + suffix)
            path.write_text(f"dbname={role}_seed_fixture user={user}", encoding="utf-8")
            monkeypatch.setenv(f"EDITORIAL_{role.upper()}{suffix}_DSN_FILE", str(path))
    monkeypatch.setenv("EDITORIAL_CONTROL_TEST_DISPOSABLE", "1")
    checked = []

    def verify(*args, role, **kwargs):
        checked.append(role)
        if role == "trend":
            raise AssertionError("fixture trend seed rejected")

    def forbidden(*args, **kwargs):
        pytest.fail("a rejected second seed must not begin cloning the first")

    monkeypatch.setattr(integration, "_verify_standby_seed", verify)
    monkeypatch.setattr(integration, "_clone_database_pair", forbidden)
    with pytest.raises(AssertionError, match="fixture trend seed rejected"):
        run_registered_score_command_and_replay(
            tmp_path, fixture=integration.G2_FIXTURE, standby_instance="trend-synthetic-0123456789ab")
    assert checked == ["control", "trend"]
