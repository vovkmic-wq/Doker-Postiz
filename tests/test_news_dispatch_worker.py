"""NEWS dispatch stays inside one pinned target and the common worker fence."""

from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest
from max_postiz_agent.adapters import Delivery
from max_postiz_agent.config import AgentError
from max_postiz_agent.db import Audit
from max_postiz_agent.hub_models import Dispatch, Target
from max_postiz_agent.server_models import EditorialControl
from max_postiz_agent.news_dispatch_worker import run_worker, target_scope
from test_four_platform_hub import four_hub as four_hub
from test_hub import approve, variants

pytest_plugins = ["test_four_platform_hub"]
MAX_DISPATCH_ID = "00000000-0000-4000-8000-000000000001"


def test_happ_wait_fails_before_dispatch_when_listener_is_unavailable(monkeypatch):
    from max_postiz_agent import news_dispatch_worker

    def unavailable(*_args, **_kwargs):
        raise ConnectionRefusedError

    monkeypatch.setattr(news_dispatch_worker.socket, "create_connection", unavailable)
    stop = threading.Event()
    with pytest.raises(AgentError, match="NEWS_TELEGRAM_RELAY_NOT_READY"):
        news_dispatch_worker._wait_for_happ_relay(stop, timeout=0.01)
    stop.set()
    assert news_dispatch_worker._wait_for_happ_relay(stop) is False


def _approved_hash(core, target_id="telegram"):
    target = next(row for row in core.publishing["targets"] if row["id"] == target_id)
    from max_postiz_agent.config import fingerprint
    return fingerprint({"target": target, "editorial_config": core.settings.hash})


def _approved_database_hash(core):
    return core.dispatch_database_identity_sha256()


def _ensure_running_control(core):
    with core.db.session.begin() as session:
        row = session.get(EditorialControl, "main")
        if row is None:
            row = EditorialControl(id="main", paused=False, revision=1, settings={}, runtime={})
            session.add(row)
        else:
            row.paused = False


@pytest.mark.parametrize("case", ["denied", "different", "allowed", "unknown", "sending", "changed"])
def test_telegram_exact_dispatch_requires_signed_attempt(four_hub, monkeypatch, case):
    from max_postiz_agent import news_send_admission

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "multifunctional-platform" / "profiles"))

    _ensure_running_control(four_hub)
    ident = approve(four_hub, variants(four_hub)["telegram"])
    monkeypatch.setenv("EDITORIAL_STORAGE_ADMISSION_MODE", "required")
    with pytest.raises(AgentError, match="NEWS_DISPATCH_SCOPE_INVALID"):
        target_scope(four_hub, "telegram", _approved_hash(four_hub), _approved_database_hash(four_hub))
    if case in {"unknown", "sending"}:
        with four_hub.db.session.begin() as session:
            selected = session.get(Dispatch, ident)
            session.add(Dispatch(id=MAX_DISPATCH_ID, variant_id=selected.variant_id,
                                 approval_id=selected.approval_id, revision=selected.revision,
                                 snapshot_hash="0" * 64, snapshot=selected.snapshot,
                                 due_at=selected.due_at - 10, state=case))
    scope = target_scope(four_hub, "telegram", _approved_hash(four_hub),
                         _approved_database_hash(four_hub),
                         dispatch_id=MAX_DISPATCH_ID if case == "different" else ident)
    checks = []

    @contextmanager
    def admission():
        assert case != "different"
        if case == "denied":
            raise AgentError("STORAGE_ADMISSION_SAMPLE_STALE", 429)
        checks.append(True)
        policy = "f" if case == "changed" and len(checks) > 1 else "c"
        yield {"operation": "new_send", "profile": "news", "instance_id": "news-fixture", "allowed": True,
               "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED", "policy_id": "policy",
               "policy_revision": 1, "policy_sha256": policy * 64, "snapshot_sha256": "d" * 64,
               "ready_sha256": "e" * 64}

    monkeypatch.setattr(news_send_admission, "locked_new_send_admission", admission)
    if case in {"unknown", "sending"}:
        with pytest.raises(AgentError, match="NEWS_TELEGRAM_OUTSTANDING_DELIVERY"):
            four_hub.publish_due(target_scope=scope)
    elif case == "denied":
        with pytest.raises(AgentError, match="STORAGE_ADMISSION_SAMPLE_STALE"):
            four_hub.publish_due(target_scope=scope)
    else:
        assert four_hub.publish_due(target_scope=scope) == int(case == "allowed")
    with four_hub.db.session() as session:
        row = session.get(Dispatch, ident)
        attempted = case in {"allowed", "changed"}
        assert row.attempts == int(attempted)
        assert row.state == {"allowed": "published", "changed": "failed"}.get(case, "pending")
        if case == "changed":
            assert row.error == "STORAGE_ADMISSION_ATTEMPT_POLICY_CHANGED"
        assert session.query(Audit).filter_by(action="news_telegram_send_storage_admitted").count() == int(
            attempted
        )
    assert len(four_hub.fixture_publishers["telegram"].publications) == int(case == "allowed")


def test_hub_scoped_publish_only_publishes_exact_telegram_target(four_hub):
    _ensure_running_control(four_hub)
    ids = variants(four_hub)
    dispatches = {target_id: approve(four_hub, variant_id)
                  for target_id, variant_id in ids.items()}
    scope = target_scope(four_hub, "telegram", _approved_hash(four_hub),
                         _approved_database_hash(four_hub))
    assert four_hub.publish_due(target_scope=scope) == 1
    assert four_hub.fixture_publishers["telegram"].publications
    assert all(not adapter.publications for name, adapter in four_hub.fixture_publishers.items()
               if name != "telegram")
    with four_hub.db.session() as session:
        assert session.get(Dispatch, dispatches["telegram"]).state == "published"
        for target_id in ("max", "vk", "pikabu"):
            assert session.get(Dispatch, dispatches[target_id]).state == "pending"
    assert scope["route"] == "telegram_api"


def test_news_dispatch_expiry_sweep_is_scoped_to_exact_telegram_binding(four_hub):
    _ensure_running_control(four_hub)
    ids = variants(four_hub)
    dispatches = {target_id: approve(four_hub, variant_id)
                  for target_id, variant_id in ids.items()}
    with four_hub.db.session.begin() as session:
        for dispatch_id in dispatches.values():
            row = session.get(Dispatch, dispatch_id)
            row.state, row.owner, row.lease_until = "sending", "old-worker", 0
    scope = target_scope(four_hub, "telegram", _approved_hash(four_hub),
                         _approved_database_hash(four_hub))
    assert four_hub.publish_due(target_scope=scope) == 0
    with four_hub.db.session() as session:
        assert session.get(Dispatch, dispatches["telegram"]).state == "unknown"
        for target_id in ("max", "vk", "pikabu"):
            assert session.get(Dispatch, dispatches[target_id]).state == "sending"


@pytest.mark.parametrize("field", ["target_id", "profile_id", "platform", "route", "destination",
                                    "binding_hash", "database_identity_sha256"])
def test_news_dispatch_scope_mismatch_fails_before_expiry_or_transport(four_hub, monkeypatch, field):
    _ensure_running_control(four_hub)
    scope = target_scope(four_hub, "telegram", _approved_hash(four_hub),
                         _approved_database_hash(four_hub))
    scope[field] = "wrong"
    expired, sent = [], []
    monkeypatch.setattr(four_hub, "_expire_send_leases", lambda **kwargs: expired.append(kwargs))
    monkeypatch.setattr(four_hub, "_send", lambda *args: sent.append(args))
    with pytest.raises(AgentError, match="NEWS_DISPATCH_SCOPE_(INVALID|STALE)"):
        four_hub.publish_due(target_scope=scope)
    assert not expired and not sent


def test_news_dispatch_worker_lock_contention_has_no_dispatch(four_hub, monkeypatch):
    class Settings:
        hash = "settings-hash"

        @staticmethod
        def channel(_profile_id):
            return {"enabled": True, "publication": {"mode": "review"}}

    target = {"id": "telegram", "profile_id": "news", "platform": "telegram",
              "route": "telegram_api", "destination": "-1001234567890", "enabled": True}
    from max_postiz_agent.config import fingerprint
    approved_hash = fingerprint({"target": target, "editorial_config": Settings.hash})
    core = SimpleNamespace(
        db=SimpleNamespace(engine=SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))),
        settings=Settings(), publishing={"targets": [target]}, publish_due=lambda **kwargs: pytest.fail("lock not acquired"),
    )

    class State:
        def __init__(self, _core):
            pass

        @contextmanager
        def worker_lock(self):
            yield False

        def read(self):
            return {"paused": False}

    core.dispatch_database_identity_sha256 = lambda: "a" * 64
    with pytest.raises(AgentError, match="EDITORIAL_WORKER_ALREADY_RUNNING"):
        run_worker(core, "telegram", approved_hash, "a" * 64,
                   threading.Event(), state_factory=State)


def test_news_dispatch_target_must_be_enabled_telegram_configuration(four_hub):
    target = next(row for row in four_hub.publishing["targets"] if row["id"] == "telegram")
    target["enabled"] = False
    with pytest.raises(AgentError, match="NEWS_DISPATCH_SCOPE_STALE"):
        target_scope(four_hub, "telegram", _approved_hash(four_hub),
                     _approved_database_hash(four_hub))


def _max_browser_binding(core):
    target = next(row for row in core.publishing["targets"] if row["id"] == "max")
    target["route"] = "max_browser"
    core.settings.app["max"].update(adapter_mode="browser", browser={
        "worker_lock_proof_required": True, "news_send_admission_required": True,
        "channels": {target["destination"]: "MAX fixture"},
    })
    for name, value in (("app", core.settings.app), ("publishing", core.publishing)):
        (core.settings.root / "config" / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
    binding = _approved_hash(core, "max")
    with core.db.session.begin() as session:
        target_row = session.get(Target, "max")
        target_row.route = target["route"]
        target_row.binding_hash = binding
    return binding


def test_max_dispatch_requires_explicit_opt_in_and_lock_proof(four_hub, monkeypatch):
    _ensure_running_control(four_hub)
    pin = _max_browser_binding(four_hub)
    database = _approved_database_hash(four_hub)
    with pytest.raises(AgentError, match="NEWS_DISPATCH_SCOPE_STALE"):
        target_scope(four_hub, "max", pin, database)
    with pytest.raises(AgentError, match="NEWS_DISPATCH_SCOPE_STALE"):
        target_scope(four_hub, "telegram", _approved_hash(four_hub), database, max_browser=True,
                     dispatch_id=MAX_DISPATCH_ID)
    with pytest.raises(AgentError, match="NEWS_DISPATCH_SCOPE_INVALID"):
        target_scope(four_hub, "max", pin, database, max_browser=True)
    scope = target_scope(four_hub, "max", pin, database, max_browser=True, dispatch_id=MAX_DISPATCH_ID)
    monkeypatch.setattr(four_hub, "_expire_send_leases",
                        lambda **_: pytest.fail("scope without proof reached lease update"))
    with pytest.raises(AgentError, match="MAX_BROWSER_AUTHORITY_REQUIRED"):
        four_hub.publish_due(target_scope=scope)
    four_hub.settings.app["max"]["browser"]["worker_lock_proof_required"] = False
    with pytest.raises(AgentError, match="MAX_BROWSER_AUTHORITY_CONFIGURATION_INVALID"):
        target_scope(four_hub, "max", _approved_hash(four_hub, "max"), database, max_browser=True,
                     dispatch_id=MAX_DISPATCH_ID)


@pytest.mark.parametrize("outstanding,denied", [
    (None, False), ("sending", False), ("unknown", False), (None, True),
])
def test_hub_max_dispatch_claims_only_exact_browser_target(four_hub, monkeypatch, outstanding, denied):
    from sqlalchemy import select
    from max_postiz_agent import news_send_admission

    _ensure_running_control(four_hub)
    pin = _max_browser_binding(four_hub)
    dispatches = {target_id: approve(four_hub, variant_id)
                  for target_id, variant_id in variants(four_hub).items()}
    with four_hub.db.session.begin() as session:
        telegram = session.get(Dispatch, dispatches["telegram"])
        telegram.state, telegram.owner, telegram.lease_until = "sending", "previous-worker", 0
        selected = session.get(Dispatch, dispatches["max"])
        session.add(Dispatch(id=MAX_DISPATCH_ID, variant_id=selected.variant_id, approval_id=selected.approval_id,
                             revision=selected.revision, snapshot_hash="0" * 64, snapshot=selected.snapshot,
                             due_at=selected.due_at - 10, state=outstanding or "pending"))
    scope = target_scope(four_hub, "max", pin, _approved_database_hash(four_hub), max_browser=True,
                         dispatch_id=dispatches["max"])
    four_hub.editorial_leader_proof, four_hub.editorial_leader_check = object(), lambda: None
    sent = []
    locked = False

    @contextmanager
    def admission():
        nonlocal locked
        if denied:
            raise AgentError("STORAGE_ADMISSION_GOVERNANCE_BLOCKED", 429)
        locked = True
        yield {"operation": "new_send"}
        locked = False

    def send(dispatch, target):
        assert not locked
        with four_hub.db.session() as session:
            row = session.scalar(select(Audit).where(Audit.action == news_send_admission.ACTION))
            assert row.details["attempt_binding"] == news_send_admission.attempt_binding(dispatch, target)
            assert row.details["storage_admission"]["operation"] == "new_send"
        sent.append((dispatch.id, target.id))
        return Delivery("confirmed", "synthetic-max")

    monkeypatch.setattr(news_send_admission, "locked_new_send_admission", admission)
    monkeypatch.setattr(four_hub, "_send", send)
    if outstanding or denied:
        reason = "NEWS_MAX_OUTSTANDING_DELIVERY" if outstanding else "STORAGE_ADMISSION_GOVERNANCE_BLOCKED"
        with pytest.raises(AgentError, match=reason):
            four_hub.publish_due(target_scope=scope)
        assert not sent
        with four_hub.db.session() as session:
            assert session.get(Dispatch, dispatches["max"]).attempts == 0
            assert session.scalar(select(Audit).where(Audit.action == news_send_admission.ACTION)) is None
        return
    assert four_hub.publish_due(target_scope=scope) == 1
    assert sent == [(dispatches["max"], "max")]
    with four_hub.db.session() as session:
        assert session.get(Dispatch, dispatches["max"]).state == "published"
        assert session.get(Dispatch, MAX_DISPATCH_ID).state == "pending"
        assert session.get(Dispatch, dispatches["telegram"]).state == "sending"
        for target in ("vk", "pikabu"):
            assert session.get(Dispatch, dispatches[target]).state == "pending"


def test_max_dispatch_worker_holds_proof_lock_for_one_pass(four_hub, monkeypatch):
    pin = _max_browser_binding(four_hub)
    monkeypatch.setattr(four_hub.db.engine.dialect, "name", "postgresql")
    monkeypatch.setattr(four_hub, "dispatch_database_identity_sha256", lambda: "a" * 64)
    actions = []

    class State:
        def __init__(self, _core):
            pass

        def read(self):
            return {"paused": False}

        @contextmanager
        def worker_lock(self, *, authority_proof):
            assert authority_proof is True
            actions.append("locked")
            yield True
            actions.append("unlocked")

    def publish(**kwargs):
        assert kwargs["target_scope"]["route"] == "max_browser"
        assert not kwargs["stop_requested"]()
        actions.append("publish")
        return 1

    monkeypatch.setattr(four_hub, "publish_due", publish)
    run_worker(four_hub, "max", pin, "a" * 64, threading.Event(),
               state_factory=State, max_browser=True, dispatch_id=MAX_DISPATCH_ID)
    assert actions == ["locked", "publish", "unlocked"]


def test_max_preclick_requires_exact_committed_receipt_and_current_policy(four_hub, monkeypatch):
    from max_postiz_agent import news_send_admission as admission

    profile_modules = Path(__file__).resolve().parents[1] / "multifunctional-platform" / "profiles"
    monkeypatch.syspath_prepend(str(profile_modules))
    dispatch = SimpleNamespace(id=MAX_DISPATCH_ID, owner="worker", attempts=1, approval_id="approval",
                               snapshot_hash="a" * 64)
    target = SimpleNamespace(id="max", binding_hash="b" * 64)
    receipt = {"operation": "new_send", "profile": "news", "instance_id": "news-fixture", "allowed": True,
               "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED", "policy_id": "policy",
               "policy_revision": 1, "policy_sha256": "c" * 64, "snapshot_sha256": "d" * 64,
               "ready_sha256": "e" * 64}
    with four_hub.db.session() as session:
        with pytest.raises(AgentError, match="STORAGE_ADMISSION_ATTEMPT_RECEIPT_INVALID"):
            admission.require_current_attempt(session, dispatch, target, receipt)
    with four_hub.db.session.begin() as session:
        four_hub.db.audit(session, admission.ACTOR, admission.ACTION, dispatch.id,
                          attempt_binding=admission.attempt_binding(dispatch, target), storage_admission=receipt)
    with four_hub.db.session() as session:
        admission.require_current_attempt(session, dispatch, target, {
            **receipt, "snapshot_sha256": "f" * 64, "ready_sha256": "0" * 64,
        })
        with pytest.raises(AgentError, match="STORAGE_ADMISSION_ATTEMPT_POLICY_CHANGED"):
            admission.require_current_attempt(session, dispatch, target, {**receipt, "policy_sha256": "f" * 64})
        dispatch.attempts = 2
        with pytest.raises(AgentError, match="STORAGE_ADMISSION_ATTEMPT_RECEIPT_INVALID"):
            admission.require_current_attempt(session, dispatch, target, receipt)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="production stop fence uses Linux pipes")
def test_max_stop_fence_reaches_running_browser_child(monkeypatch):
    from max_postiz_agent.news_max_stop import MaxDispatchStop, STOP_FD_ENV, require_max_dispatch_running

    stop = MaxDispatchStop()
    try:
        monkeypatch.setenv(STOP_FD_ENV, str(stop.reader_fd))
        require_max_dispatch_running()
        code = (
            "from max_postiz_agent.news_max_stop import require_max_dispatch_running; "
            "import os, select, sys; "
            'print("open", flush=True); '
            'assert select.select([int(sys.argv[1])], [], [], 5)[0]; '
            "require_max_dispatch_running()"
        )
        with subprocess.Popen(
            [sys.executable, "-c", code, str(stop.reader_fd)],
            pass_fds=(stop.reader_fd,), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        ) as child:
            assert child.stdout.readline().strip() == "open"
            stop.set()
            _, stderr = child.communicate(timeout=10)
            assert child.returncode != 0 and "NEWS_DISPATCH_STOP_REQUESTED" in stderr
    finally:
        stop.close()


def test_news_dispatch_role_holds_lock_and_calls_only_scoped_publish():
    class Settings:
        hash = "settings-hash"

        @staticmethod
        def channel(_profile_id):
            return {"enabled": True, "publication": {"mode": "review"}}

    target = {"id": "telegram", "profile_id": "news", "platform": "telegram",
              "route": "telegram_api", "destination": "-1001234567890", "enabled": True}
    from max_postiz_agent.config import fingerprint
    approved_hash = fingerprint({"target": target, "editorial_config": Settings.hash})
    stop = threading.Event()
    calls = []
    core = SimpleNamespace(
        db=SimpleNamespace(engine=SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))),
        settings=Settings(), publishing={"targets": [target]},
    )
    core.dispatch_database_identity_sha256 = lambda: "a" * 64

    def publish_due(**kwargs):
        calls.append(kwargs)
        stop.set()
        return 0

    core.publish_due = publish_due

    class State:
        def __init__(self, _core):
            self.acquired = False

        def read(self):
            return {"paused": False}

        @contextmanager
        def worker_lock(self):
            self.acquired = True
            yield True

    run_worker(core, "telegram", approved_hash, "a" * 64, stop, state_factory=State)
    assert len(calls) == 1 and calls[0]["target_scope"]["target_id"] == "telegram"
    assert calls[0]["target_scope"]["binding_hash"] == approved_hash
    assert calls[0]["target_scope"]["database_identity_sha256"] == "a" * 64
    assert calls[0]["stop_requested"]()


def test_news_dispatch_requires_explicit_binding_pin_and_postgres():
    class Settings:
        hash = "settings-hash"

        @staticmethod
        def channel(_profile_id):
            return {"enabled": True, "publication": {"mode": "review"}}

    target = {"id": "telegram", "profile_id": "news", "platform": "telegram",
              "route": "telegram_api", "destination": "-1001234567890", "enabled": True}
    core = SimpleNamespace(
        db=SimpleNamespace(engine=SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))),
        settings=Settings(), publishing={"targets": [target]},
    )
    core.dispatch_database_identity_sha256 = lambda: "a" * 64
    with pytest.raises(AgentError, match="NEWS_DISPATCH_POSTGRES_REQUIRED"):
        run_worker(core, "telegram", "a" * 64, "a" * 64, threading.Event())
    core.db.engine.dialect.name = "postgresql"
    with pytest.raises(AgentError, match="NEWS_DISPATCH_SCOPE_PIN_MISMATCH"):
        run_worker(core, "telegram", "b" * 64, "a" * 64, threading.Event())


def test_news_dispatch_requires_matching_database_identity_pin():
    class Settings:
        hash = "settings-hash"

        @staticmethod
        def channel(_profile_id):
            return {"enabled": True, "publication": {"mode": "review"}}

    target = {"id": "telegram", "profile_id": "news", "platform": "telegram",
              "route": "telegram_api", "destination": "-1001234567890", "enabled": True}
    core = SimpleNamespace(
        db=SimpleNamespace(engine=SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))),
        settings=Settings(), publishing={"targets": [target]},
        dispatch_database_identity_sha256=lambda: "a" * 64,
    )
    with pytest.raises(AgentError, match="NEWS_DISPATCH_DATABASE_IDENTITY_MISMATCH"):
        target_scope(core, "telegram", _approved_hash(core), "b" * 64)
