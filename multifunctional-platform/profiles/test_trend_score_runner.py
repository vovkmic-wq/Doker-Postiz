"""pytest adapter for the shared E7 trend-selection integration assertions."""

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
