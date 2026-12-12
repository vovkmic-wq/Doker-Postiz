"""Реальный локальный PostgreSQL: один durable claim для двух обработчиков."""

import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from test_hub import approve, variants
from max_postiz_agent.adapters import Delivery
from max_postiz_agent.config import AgentError, fingerprint
from max_postiz_agent.db import Database, uid
from max_postiz_agent.hub import HubService
from max_postiz_agent.hub_models import Dispatch
from max_postiz_agent.news_dispatch_worker import target_scope
from max_postiz_agent.server_state import CONTROL_ID, ServerState
from max_postiz_agent.server_models import EditorialControl
from max_postiz_agent.telegram_publisher import TelegramPublisher
from pg_test_contract import CONTRACT_ENV, endpoint_spec, verify_identity

pytest_plugins = ["test_four_platform_hub"]


@pytest.fixture
def postgres_routes(four_hub):
    url = os.getenv("TEST_DATABASE_URL", "")
    explicit = os.getenv(CONTRACT_ENV)
    contract = endpoint_spec("routes", url, Path(__file__).resolve().parents[1]) if explicit else None
    if contract is None:
        if not url:
            pytest.skip("TEST_DATABASE_URL is not configured")
        # Portable test databases apply only outside the explicit owned contract.
        # Reject unsafe values before creating an engine, without reporting credentials.
        parsed = None
        try:
            parsed = make_url(url)
        except (ArgumentError, ValueError):
            pass
        if (parsed is None or parsed.drivername != "postgresql+psycopg"
                or not re.fullmatch(r"(?:test_[a-z0-9_]+|[a-z0-9_]+_tests)", parsed.database or "")
                or parsed.query):
            pytest.fail("Invalid TEST_DATABASE_URL; use an explicit PostgreSQL test database without query parameters (value withheld)",
                        pytrace=False)
    admin = create_engine(url)
    if contract is not None:
        try:
            with admin.connect() as connection:
                verify_identity(connection, contract)
        except Exception:
            admin.dispose()
            raise
    schema = "routes_test_" + uid().replace("-", "")
    with admin.begin() as connection:
        connection.execute(text('CREATE SCHEMA "' + schema + '"'))
    isolated_url = url + "?" + urlencode({"options": "-csearch_path=" + schema})
    original = four_hub.db
    database = Database(four_hub.settings, url=isolated_url)
    try:
        database.initialize()
        database.restore(original.export())
        four_hub.db = database
        yield four_hub
    finally:
        four_hub.db = original
        database.engine.dispose()
        with admin.begin() as connection:
            connection.execute(text('DROP SCHEMA "' + schema + '" CASCADE'))
        admin.dispose()


def test_two_workers_can_publish_one_approved_route_only_once(postgres_routes):
    core = postgres_routes
    dispatch_id = approve(core, variants(core)["telegram"])
    adapter = core.fixture_publishers["telegram"]
    entered, release = threading.Event(), threading.Event()
    calls = []

    def blocking_publish(destination, snapshot, request_id, *, authorize=None):
        authorize()
        calls.append(request_id)
        entered.set()
        assert release.wait(10)
        return Delivery("confirmed", "fixture-message", verified=False,
                        evidence={"fixture": True, "verification": "api_receipt"})

    adapter.publish = blocking_publish
    other = HubService(core.settings, core.db, editor=core.editor, publisher=core.publisher,
                       http=core.http, route_publishers=core.fixture_publishers,
                       bootstrap_targets=False)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(core.publish_due, platform_routes_only=True)
            assert entered.wait(10)
            try:
                second = pool.submit(other.publish_due, platform_routes_only=True)
                assert second.result(timeout=10) == 0
            finally:
                release.set()
            assert first.result(timeout=10) == 1
        assert calls == [dispatch_id]
        with core.db.session() as session:
            row = session.get(Dispatch, dispatch_id)
            assert row.state == "published" and row.attempts == 1 and row.verified is False
    finally:
        release.set()
        other.routes.close()
        other.postiz.close()


@pytest.mark.parametrize("exact", [False, True])
def test_news_target_claim_and_expiry_use_the_same_postgres_scope(postgres_routes, monkeypatch, exact):
    core = postgres_routes
    state = ServerState(core)
    state.initialize()
    with core.db.session.begin() as session:
        session.get(EditorialControl, CONTROL_ID).paused = False
    variant_ids = variants(core)
    telegram_id = approve(core, variant_ids["telegram"])
    outsider_id = approve(core, variant_ids["max"])
    with core.db.session.begin() as session:
        outsider = session.get(Dispatch, outsider_id)
        outsider.state, outsider.owner, outsider.lease_until = "sending", "outside", 0

    config = next(target for target in core.publishing["targets"] if target["id"] == "telegram")
    binding_hash = fingerprint({"target": config, "editorial_config": core.settings.hash})
    identity = core.dispatch_database_identity_sha256()
    if exact:
        from contextlib import contextmanager
        from max_postiz_agent import news_send_admission

        monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "multifunctional-platform" / "profiles"))

        @contextmanager
        def admission():
            yield {"operation": "new_send", "profile": "news", "instance_id": "news-fixture", "allowed": True,
                   "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED", "policy_id": "policy",
                   "policy_revision": 1, "policy_sha256": "c" * 64, "snapshot_sha256": "d" * 64,
                   "ready_sha256": "e" * 64}

        monkeypatch.setattr(news_send_admission, "locked_new_send_admission", admission)
    scope = target_scope(core, "telegram", binding_hash, identity, dispatch_id=telegram_id if exact else None)
    with state.worker_lock() as acquired:
        assert acquired
        with pytest.raises(AgentError, match="NEWS_DISPATCH_.*DATABASE"):
            target_scope(core, "telegram", binding_hash, "0" * 64)
        assert core.publish_due(target_scope=scope) == 1
        assert core.publish_due(target_scope=scope) == 0

    with core.db.session() as session:
        telegram = session.get(Dispatch, telegram_id)
        outsider = session.get(Dispatch, outsider_id)
        assert telegram.state == "published" and telegram.attempts == 1
        assert (outsider.state, outsider.owner, outsider.lease_until) == ("sending", "outside", 0)


@pytest.mark.parametrize("reason", ["stop_requested", "missing_control"])
def test_news_stop_after_postgres_claim_refuses_telegram_effect(postgres_routes, monkeypatch, reason):
    core = postgres_routes
    state = ServerState(core)
    state.initialize()
    with core.db.session.begin() as session:
        session.get(EditorialControl, CONTROL_ID).paused = False
    dispatch_id = approve(core, variants(core)["telegram"])
    config = next(target for target in core.publishing["targets"] if target["id"] == "telegram")
    binding_hash = fingerprint({"target": config, "editorial_config": core.settings.hash})
    scope = target_scope(core, "telegram", binding_hash, core.dispatch_database_identity_sha256())
    stop = threading.Event()
    effects = []

    def transport(destination, snapshot, request_id, *, authorize):
        assert request_id == dispatch_id
        if reason == "stop_requested":
            stop.set()
        else:
            with core.db.session.begin() as session:
                session.delete(session.get(EditorialControl, CONTROL_ID))
        authorize()
        effects.append(request_id)
        return Delivery("confirmed", "fixture-message", verified=False)

    monkeypatch.setattr(core.fixture_publishers["telegram"], "publish", transport)
    with state.worker_lock() as acquired:
        assert acquired
        assert core.publish_due(target_scope=scope, stop_requested=stop.is_set) == 0
    assert effects == []
    with core.db.session() as session:
        dispatch = session.get(Dispatch, dispatch_id)
        assert dispatch.attempts == 1
        expected = ("NEWS_DISPATCH_STOP_REQUESTED" if reason == "stop_requested"
                    else "EDITORIAL_NOT_INITIALIZED")
        assert dispatch.error == expected


def test_news_telegram_lost_ack_survives_postgres_worker_takeover(postgres_routes, monkeypatch, tmp_path):
    core = postgres_routes
    state = ServerState(core)
    state.initialize()
    with core.db.session.begin() as session:
        session.get(EditorialControl, CONTROL_ID).paused = False
    dispatch_id = approve(core, variants(core)["telegram"])
    config = next(target for target in core.publishing["targets"] if target["id"] == "telegram")
    binding_hash = fingerprint({"target": config, "editorial_config": core.settings.hash})
    scope = target_scope(core, "telegram", binding_hash, core.dispatch_database_identity_sha256())
    inbox = tmp_path / "synthetic-telegram-inbox.jsonl"
    monkeypatch.setenv("NEWS_FIXTURE_TELEGRAM_TOKEN", "123456789:synthetic_fixture_token_only")

    def store_then_disconnect(request):
        assert request.method == "POST" and request.url.path.endswith("/sendMessage")
        with inbox.open("ab") as stream:
            stream.write(request.content + b"\n")
        raise httpx.ReadTimeout("synthetic response lost", request=request)

    options = {"token_env": "NEWS_FIXTURE_TELEGRAM_TOKEN", "adapter_mode": "live"}
    adapter = TelegramPublisher(core.settings.root, options,
                                transport=httpx.MockTransport(store_then_disconnect))
    with core.db.session() as session:
        snapshot = session.get(Dispatch, dispatch_id).snapshot
    prepared = adapter._prepare(config["destination"], snapshot)
    expected = {"chat_id": config["destination"], "text": prepared["text"],
                "entities": prepared["entities"], "link_preview_options": {"is_disabled": True}}
    monkeypatch.setitem(core.routes.injected, "telegram", adapter)
    try:
        with state.worker_lock() as acquired:
            assert acquired
            assert core.publish_due(target_scope=scope, stop_requested=lambda: False) == 0
    finally:
        adapter.close()

    replacement = TelegramPublisher(core.settings.root, options,
                                    transport=httpx.MockTransport(store_then_disconnect))
    successor = HubService(core.settings, core.db, editor=core.editor, publisher=core.publisher,
                           http=core.http, route_publishers={"telegram": replacement},
                           bootstrap_targets=False)
    try:
        with ServerState(successor).worker_lock() as acquired:
            assert acquired
            assert successor.publish_due(target_scope=scope, stop_requested=lambda: False) == 0
        with core.db.session() as session:
            dispatch = session.get(Dispatch, dispatch_id)
            assert dispatch.state == "unknown" and dispatch.attempts == 1
        assert [json.loads(row) for row in inbox.read_bytes().splitlines()] == [expected]
    finally:
        successor.routes.close()
        successor.postiz.close()
