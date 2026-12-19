"""Tests for the role-specific fail-closed lock adapter around 0.15.28."""

from types import SimpleNamespace

import pytest

from max_postiz_agent.config import AgentError
from role_leadership import role_leadership


class FakeConnection:
    invalidated = False

    def __init__(self, *, acquired=True, held=True, pid=451):
        self.acquired = acquired
        self.held = held
        self.pid = pid
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def scalar(self, statement, params=None):
        query = str(statement)
        self.calls.append((query, params))
        if "pg_try_advisory_lock" in query:
            return self.acquired
        if "pg_backend_pid" in query and "EXISTS" not in query:
            return self.pid
        if "pg_locks" in query:
            return self.held
        raise AssertionError("unexpected scalar query")

    def execute(self, statement, params=None):
        self.calls.append((str(statement), params))

    def commit(self):
        pass


class FakeEngine:
    dialect = SimpleNamespace(name="postgresql")

    def __init__(self, connection):
        self.connection = connection

    def connect(self):
        return self.connection


def fake_core(connection):
    return SimpleNamespace(db=SimpleNamespace(engine=FakeEngine(connection)))


def test_role_lock_fences_live_session_and_revokes_callback_after_exit():
    connection = FakeConnection()
    core = fake_core(connection)

    with role_leadership(core, "news-prepare") as acquired:
        assert acquired is True
        assert callable(core.editorial_leader_check)
        assert core.editorial_leader_backend_pid == 451
        core.editorial_leader_check()
        assert any("pg_locks" in query for query, _ in connection.calls)

    with pytest.raises(AgentError) as failure:
        core.editorial_leader_check()
    assert failure.value.code == "EDITORIAL_LEADERSHIP_LOST"
    assert core.editorial_leader_backend_pid is None
    assert any("pg_advisory_unlock" in query for query, _ in connection.calls)


def test_role_lock_reports_competing_leader_without_binding_fence():
    core = fake_core(FakeConnection(acquired=False))
    with role_leadership(core, "news-prepare") as acquired:
        assert acquired is False
        assert not hasattr(core, "editorial_leader_check")


def test_role_lock_fails_closed_when_the_advisory_lock_disappears():
    connection = FakeConnection(held=False)
    core = fake_core(connection)
    with role_leadership(core, "news-prepare") as acquired:
        assert acquired is True
        with pytest.raises(AgentError) as failure:
            core.editorial_leader_check()
        assert failure.value.code == "EDITORIAL_LEADERSHIP_LOST"


def test_role_lock_rejects_unsupported_role_and_non_postgres_database():
    core = fake_core(FakeConnection())
    with pytest.raises(AgentError, match="EDITORIAL_ROLE_LOCK_UNSUPPORTED"):
        with role_leadership(core, "publisher"):
            pass
    core.db.engine.dialect.name = "sqlite"
    with pytest.raises(AgentError, match="EDITORIAL_POSTGRES_REQUIRED"):
        with role_leadership(core, "news-prepare"):
            pass


def test_postgres_news_lock_fences_and_reports_health_with_negative_key(monkeypatch, tmp_path):
    import os

    import psycopg
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    from max_postiz_agent.config import Settings
    from news_prepare_runner import _healthcheck, _write_worker_status
    from registry import validate_disposable_test_database

    dsn = os.getenv("EDITORIAL_NEWS_TEST_DSN")
    if not dsn:
        pytest.skip("isolated NEWS claims PostgreSQL unavailable")
    scope = validate_disposable_test_database(
        dsn, disposable_marker=os.getenv("EDITORIAL_CONTROL_TEST_DISPOSABLE", ""),
    )
    if scope["dbname"] != "editorial_news_claims_test":
        pytest.skip("dedicated editorial_news_claims_test database required")
    with psycopg.connect(dsn) as connection:
        key = connection.execute(
            "SELECT hashtextextended('max-postiz:news-prepare-leader:v1', 0)",
        ).fetchone()
        assert key[0] < 0

    runtime = tmp_path / "hub.dsn"
    runtime.write_text(dsn, encoding="utf-8")
    monkeypatch.setenv("EDITORIAL_HUB_DATABASE_URL_FILE", str(runtime))
    monkeypatch.setenv("EDITORIAL_PREPARE_STATUS_FILE", str(tmp_path / "status.json"))
    monkeypatch.setattr(Settings, "load", lambda _root: SimpleNamespace(
        app={"database_url_env": "NEWS_TEST_HUB_DB"},
    ))
    engine = create_engine(make_url(dsn).set(drivername="postgresql+psycopg"))
    core = SimpleNamespace(db=SimpleNamespace(engine=engine))
    try:
        with role_leadership(core, "news-prepare") as acquired:
            assert acquired is True
            core.editorial_leader_check()
            _write_worker_status("leader_acquired", core=core)
            _write_worker_status("model_call_started")
            assert _healthcheck(tmp_path) is True
        assert _healthcheck(tmp_path) is False
    finally:
        engine.dispose()
