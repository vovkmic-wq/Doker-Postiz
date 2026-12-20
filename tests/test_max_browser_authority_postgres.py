"""Opt-in PostgreSQL proof for one exact acquisition of ServerState.WORKER_LOCK."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from max_postiz_agent.config import AgentError
from max_postiz_agent.max_browser_authority import (
    capture_worker_lock_proof,
    check_worker_lock_proof,
    new_application_name,
    worker_lock_with_proof,
)
from max_postiz_agent.server_state import ServerState, WORKER_LOCK

pytest_plugins = ["test_hub_postgres"]


def test_application_markers_are_unique_and_bounded():
    first, second = new_application_name(), new_application_name()
    assert first != second
    assert len(first.encode("ascii")) <= 63
    assert first.startswith("mpa-max-fence-")


def test_proof_mode_refuses_non_postgres_without_changing_default_lock(tmp_path):
    core = SimpleNamespace(
        db=SimpleNamespace(engine=SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))),
        settings=SimpleNamespace(root=tmp_path),
    )
    state = ServerState(core)
    with state.worker_lock() as acquired:
        assert acquired is True
    with pytest.raises(AgentError, match="MAX_BROWSER_AUTHORITY_POSTGRES_REQUIRED"):
        with worker_lock_with_proof(core):
            pytest.fail("non-PostgreSQL proof mode must not yield")


@pytest.mark.parametrize("first,second", [("telegram", "max"), ("max", "telegram")])
def test_parallel_news_fence(pg_hub, first, second):
    core, _ = pg_hub
    owners = {key: SimpleNamespace(db=core.db) for key in ("telegram", "max")}
    with ServerState(owners[first]).news_dispatch_lock(first) as one:
        assert one
        with ServerState(owners[second]).news_dispatch_lock(second) as two:
            assert two
            for name, owner in owners.items():
                owner.editorial_leader_check()
                with ServerState(core).news_dispatch_lock(name) as duplicate:
                    assert not duplicate
            with ServerState(core).worker_lock() as legacy:
                assert not legacy
            proof = owners["max"].editorial_leader_proof
            assert owners["telegram"].editorial_leader_proof is None
            with core.db.engine.connect() as conn:
                check_worker_lock_proof(conn, proof)
        owners[first].editorial_leader_check()
    with ServerState(core).worker_lock() as legacy:
        assert legacy
        with ServerState(owners[first]).news_dispatch_lock(first) as one:
            assert not one
        with core.db.engine.connect() as conn, pytest.raises(AgentError, match="LEADERSHIP_LOST"):
            check_worker_lock_proof(conn, proof)


def test_opt_in_worker_lock_proof_is_current_owner_only(pg_hub):
    core, _ = pg_hub
    state = ServerState(core)
    state.initialize()
    other = SimpleNamespace(db=core.db, settings=core.settings)

    with state.worker_lock(authority_proof=True) as acquired:
        assert acquired is True
        proof = core.editorial_leader_proof
        assert proof.database_oid > 0
        assert proof.pid > 0
        assert proof.login
        assert proof.application_name.startswith("mpa-max-fence-")
        core.editorial_leader_check()

        # A same-LOGIN observer connection can verify the exact live backend.
        with core.db.engine.connect() as observer:
            check_worker_lock_proof(observer, proof)
            observer.commit()

        with ServerState(other).worker_lock(authority_proof=True) as second:
            assert second is False

    assert core.editorial_leader_proof is None
    with pytest.raises(AgentError, match="EDITORIAL_LEADERSHIP_LOST"):
        core.editorial_leader_check()


def test_terminated_owner_cannot_authorize_after_successor_acquires(pg_hub):
    core, _ = pg_hub
    state = ServerState(core)
    with state.worker_lock(authority_proof=True) as acquired:
        assert acquired
        former = core.editorial_leader_proof
        with core.db.engine.connect() as observer:
            assert observer.scalar(text("SELECT pg_terminate_backend(:pid, 5000)"),
                                   {"pid": former.pid}) is True
            observer.commit()
            with pytest.raises(AgentError, match="EDITORIAL_LEADERSHIP_LOST"):
                check_worker_lock_proof(observer, former)
        with pytest.raises(AgentError, match="EDITORIAL_LEADERSHIP_LOST"):
            core.editorial_leader_check()

    assert core.editorial_leader_proof is None
    with state.worker_lock(authority_proof=True) as acquired:
        assert acquired
        successor = core.editorial_leader_proof
        assert successor.application_name != former.application_name
        with core.db.engine.connect() as observer:
            check_worker_lock_proof(observer, successor)
            with pytest.raises(AgentError, match="EDITORIAL_LEADERSHIP_LOST"):
                check_worker_lock_proof(observer, former)


def test_reacquired_same_backend_pid_cannot_reuse_old_generation(pg_hub):
    core, _ = pg_hub
    connection = core.db.engine.connect()
    previous_name = connection.scalar(text("SELECT current_setting('application_name')"))
    first = second = None
    try:
        first_marker = new_application_name()
        connection.execute(text("SELECT set_config('application_name', :name, false)"), {"name": first_marker})
        connection.commit()
        assert connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": WORKER_LOCK}) is True
        connection.commit()
        first = capture_worker_lock_proof(connection)
        connection.commit()
        assert connection.scalar(text("SELECT pg_advisory_unlock(:key)"), {"key": WORKER_LOCK}) is True
        connection.commit()

        second_marker = new_application_name()
        assert second_marker != first_marker
        connection.execute(text("SELECT set_config('application_name', :name, false)"), {"name": second_marker})
        connection.commit()
        assert connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": WORKER_LOCK}) is True
        connection.commit()
        second = capture_worker_lock_proof(connection)
        connection.commit()

        # Same checked-out PostgreSQL connection guarantees same backend PID.
        assert second.pid == first.pid
        assert second.backend_start_epoch == first.backend_start_epoch
        assert second.application_name != first.application_name
        check_worker_lock_proof(connection, second)
        connection.commit()
        with pytest.raises(AgentError, match="EDITORIAL_LEADERSHIP_LOST"):
            check_worker_lock_proof(connection, first)
    finally:
        if not connection.invalidated:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": WORKER_LOCK})
            connection.commit()
            connection.execute(text("SELECT set_config('application_name', :name, false)"),
                               {"name": previous_name})
            connection.commit()
        connection.close()


def test_same_key_shared_advisory_lock_is_not_worker_authority(pg_hub):
    core, _ = pg_hub
    with core.db.engine.connect() as connection:
        connection.execute(text("SELECT set_config('application_name', :name, false)"),
                           {"name": new_application_name()})
        connection.commit()
        connection.execute(text("SELECT pg_advisory_lock_shared(:key)"), {"key": WORKER_LOCK})
        connection.commit()
        try:
            with pytest.raises(AgentError, match="MAX_BROWSER_AUTHORITY_LOCK_NOT_HELD"):
                capture_worker_lock_proof(connection)
        finally:
            connection.execute(text("SELECT pg_advisory_unlock_shared(:key)"), {"key": WORKER_LOCK})
            connection.commit()


@pytest.mark.parametrize("field", ["database_oid", "postmaster_epoch", "pid", "backend_start_epoch", "login", "application_name"])
def test_changed_proof_generation_fields_fail_closed(pg_hub, field):
    core, _ = pg_hub
    state = ServerState(core)
    state.initialize()
    with state.worker_lock(authority_proof=True) as acquired:
        assert acquired is True
        proof = core.editorial_leader_proof
        value = getattr(proof, field)
        changed = value + "-changed" if isinstance(value, str) else value + 1
        stale = replace(proof, **{field: changed})
        with core.db.engine.connect() as observer:
            with pytest.raises(AgentError, match="EDITORIAL_LEADERSHIP_LOST"):
                check_worker_lock_proof(observer, stale)
