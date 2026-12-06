"""NEWS dispatch role stays inside one Telegram target and the common worker fence."""

from contextlib import contextmanager
import threading
from types import SimpleNamespace

import pytest
from max_postiz_agent.config import AgentError
from max_postiz_agent.hub_models import Dispatch
from max_postiz_agent.server_models import EditorialControl
from max_postiz_agent.news_dispatch_worker import run_worker, target_scope
from test_four_platform_hub import four_hub as four_hub
from test_hub import approve, variants

pytest_plugins = ["test_four_platform_hub"]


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
