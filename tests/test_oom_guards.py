"""A retired OOM pair must not poison later readback or slot recovery."""

import copy
import hashlib
import json

import httpx
import pytest
from sqlalchemy import text

from max_postiz_agent import __version__
from max_postiz_agent.adapters import Delivery
from max_postiz_agent.config import AgentError, fingerprint
from max_postiz_agent.hub_models import Dispatch
from max_postiz_agent.oom_quarantine import make_plan
from max_postiz_agent.preapproval_retirement import _validate_journal
from max_postiz_agent.server_models import EditorialControl
from max_postiz_agent.server_state import CONTROL_ID, require_running
from test_oom_quarantine import unknown_pair, plan_for, proof_for, apply
from test_readback_observation import readback as readback
from test_reserve_cancelled_slot_recovery import database_snapshot

pytest_plugins = ["test_hourly_reserve_controller"]


def complete_fixture(value):
    # The real controller performs this only after the pinned transports start.
    with value.core.db.session.begin() as session:
        control = session.get(EditorialControl, CONTROL_ID)
        control.runtime = {**control.runtime, "oom_recovery": {
            **control.runtime["oom_recovery"], "phase": "completed"}}


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_readback_accepts_drained_pair_without_mutating_unknown(request, backend, monkeypatch, readback):
    value = request.getfixturevalue(backend)
    adapter, calls, primary, companion = unknown_pair(value, monkeypatch)
    try:
        plan = plan_for(value, primary, companion, fence=True)
        apply(value, primary, plan, proof_for(value, plan))
        complete_fixture(value)
        readback.load_verified_application(__version__)
        before = database_snapshot(value.core)
        with value.core.db.session() as session:
            if session.bind.dialect.name == "postgresql":
                session.execute(text("SET TRANSACTION READ ONLY"))
            assert readback.publication_window(session, value.cycle._load(), "another-record",
                value.core.settings, allow_known_future=False) is None
        assert database_snapshot(value.core) == before and len(calls) == 1
    finally:
        adapter.close()


@pytest.mark.parametrize("state", ["preparing", "sending", "confirmed"])
def test_journal_inventory_accepts_exact_retained_bytes_without_calling_them_published(
    reserve_controller, monkeypatch, state,
):
    value = reserve_controller
    adapter, calls, primary, companion = unknown_pair(value, monkeypatch)
    try:
        with value.core.db.session() as session:
            snapshot = session.get(Dispatch, primary).snapshot
        journal = {"contract": "browser-send-journal-v1", "request_id": primary,
                   "state": state, "snapshot_hash": fingerprint(snapshot), "send_started": True}
        raw = json.dumps(journal).encode()
        max_hash = hashlib.sha256(raw).hexdigest()
        tg_path = value.core.settings.root / "data/telegram-deliveries" / companion / "journal.json"
        plan = make_plan(value.core, primary, operation_id="journal-history", fence=True, journals={
            primary: {"journal_sha256": max_hash, "journal_absent": False},
            companion: {"journal_sha256": hashlib.sha256(tg_path.read_bytes()).hexdigest(), "journal_absent": False}})
        apply(value, primary, plan, proof_for(value, plan))
        complete_fixture(value)
        before = database_snapshot(value.core)
        with value.core.db.session() as session:
            dispatch = session.get(Dispatch, primary)
            _validate_journal(value.core, session, primary, journal, dispatch, raw_sha256=max_hash)
            assert dispatch.state == "unknown" and not dispatch.verified
            with pytest.raises(AgentError):
                _validate_journal(value.core, session, primary, journal, dispatch, raw_sha256="0" * 64)
        assert database_snapshot(value.core) == before and len(calls) == 1
    finally:
        adapter.close()


@pytest.mark.parametrize("marker", [None, {}, {"phase": "unknown"}, {"phase": "draining"},
                                    {"phase": "applying"}, {"phase": "resuming"}])
def test_incomplete_persisted_recovery_fence_blocks_sends(reserve_controller, marker):
    value = reserve_controller
    with value.core.db.session.begin() as session:
        control = session.get(EditorialControl, CONTROL_ID)
        control.runtime = {**control.runtime, "oom_recovery": marker}
    with pytest.raises(AgentError, match="EDITORIAL_PAUSED"):
        require_running(value.core)


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_later_preclick_failure_can_close_its_slot_without_replaying_old_unknown(request, backend, monkeypatch):
    value = request.getfixturevalue(backend)
    monkeypatch.setattr("max_postiz_agent.unknown_delivery.now", lambda: value.stamp[0])
    adapter, calls, primary, companion = unknown_pair(value, monkeypatch)
    try:
        plan = plan_for(value, primary, companion, fence=True)
        apply(value, primary, plan, proof_for(value, plan))
        complete_fixture(value)
        article = {**value.article, "url": "https://science.example.org/article/after-oom/",
                   "original": value.article["original"] + " The study opens new possibilities."}
        value.controller.selector = lambda *_args, **kwargs: (
            copy.deepcopy(article) if len(kwargs["ledger"]["records"]) == 1 else None)
        value.controller.prepare_once()
        value.controller.run_once()
        record = value.cycle._load()["records"][1]
        value.stamp[0] = record["due_at"] + 1
        monkeypatch.setattr(value.core.publisher, "publish", lambda *a, **k: Delivery("unknown"))
        assert value.core.dispatch_tick() == 0

        def confirmed(request):
            payload = json.loads(request.content)
            return httpx.Response(200, json={"ok": True, "result": {
                "chat": {"id": -1001234567890, "type": "channel", "username": "science_test"},
                "message_id": 102, "text": payload["text"], "entities": payload["entities"]}})

        adapter.client.close()
        adapter.client = httpx.Client(transport=httpx.MockTransport(confirmed))
        assert value.core.publish_due(platform_routes_only=True) == 1

        from max_postiz_agent.browser_publisher import _save_finished_preclick, PUBLISHER_INVOCATION_FIELD
        from max_postiz_agent.browser_worker import _snapshot_request, _request_record, save

        config = value.core.settings
        with value.core.db.session() as session:
            snapshot = session.get(Dispatch, record["dispatch_id"]).snapshot
        payload, presentation = _snapshot_request(config, record["dispatch_id"], snapshot, snapshot["destination"])
        authorized = {**payload, **presentation, "dispatch_snapshot_hash": fingerprint(snapshot)}
        invocation, stamp = "2" * 32, value.stamp[0]
        path = config.root / "data/browser-publications" / (record["dispatch_id"] + ".json")
        path.parent.mkdir(parents=True, exist_ok=True)
        save(path, {**_request_record(config, authorized), "contract": "browser-send-journal-v1",
                    "state": "preparing", "phase": "session", "send_started": False,
                    "started_at": stamp - 0.5, PUBLISHER_INVOCATION_FIELD: invocation}, exclusive=True)
        _save_finished_preclick(config, payload, invocation, stamp - 0.75, stamp - 0.25, "timed_out_reaped")
        value.posts[record["postiz_id"]]["state"] = "ERROR"
        monkeypatch.setattr(value.core.postiz, "get_post_fresh", value.core.postiz.get_post)
        assert value.controller.run_once()["slot_state"] == "missed"
        assert value.store.status()["active"] == []
        with value.core.db.session() as session:
            assert session.get(Dispatch, primary).state == "unknown"
            assert session.get(Dispatch, companion).state == "unknown"
            assert session.get(Dispatch, record["dispatch_id"]).state == "cancelled"
        assert len(calls) == 1
    finally:
        adapter.close()


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_reconcile_rejects_quarantined_dispatch_before_external_readback(request, backend, monkeypatch):
    value = request.getfixturevalue(backend)
    adapter, calls, primary, companion = unknown_pair(value, monkeypatch)
    try:
        with value.core.db.session() as session:
            snapshot = session.get(Dispatch, primary).snapshot
        journal = {"contract": "browser-send-journal-v1", "request_id": primary,
                   "state": "sending", "snapshot_hash": fingerprint(snapshot), "send_started": True}
        raw = json.dumps(journal).encode()
        path = value.core.settings.root / "data/browser-publications" / (primary + ".json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        telegram = value.core.settings.root / "data/telegram-deliveries" / companion / "journal.json"
        plan = make_plan(value.core, primary, operation_id="retained-readback", fence=True, journals={
            primary: {"journal_sha256": hashlib.sha256(raw).hexdigest(), "journal_absent": False},
            companion: {"journal_sha256": hashlib.sha256(telegram.read_bytes()).hexdigest(), "journal_absent": False}})
        apply(value, primary, plan, proof_for(value, plan))
        complete_fixture(value)
        before = database_snapshot(value.core)
        readbacks = []

        def unsafe_readback(*_args):
            readbacks.append(True)
            path.write_text('{"state":"confirmed"}', encoding="utf-8")
            return Delivery("unknown")

        monkeypatch.setattr(value.core.publisher, "reconcile", unsafe_readback, raising=False)
        with pytest.raises(AgentError):
            value.core.reconcile_dispatch(primary)
        assert not readbacks
        assert path.read_bytes() == raw
        assert database_snapshot(value.core) == before and len(calls) == 1
    finally:
        adapter.close()
