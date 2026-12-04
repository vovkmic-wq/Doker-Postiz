"""Резерв: настоящие локальные транзакции, фиктивные модели и внешние сервисы."""
import copy
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from urllib.parse import urlencode

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from max_postiz_agent import __version__
from max_postiz_agent.article_quality import ArticleQuality
from max_postiz_agent.adapters import Delivery
from max_postiz_agent.article_reserve import ArticleReserveStore
from max_postiz_agent.config import AgentError, fingerprint
from max_postiz_agent.db import Audit, Base, Database, uid
from max_postiz_agent.hourly_reserve import ReserveServerCycle
from max_postiz_agent.hub_models import Dispatch, DispatchAttempt, RemoteDraft, Target, TargetApproval, Variant
from max_postiz_agent.mobile_api import mobile_app
from max_postiz_agent.mobile_domain import MobileDomain
from max_postiz_agent.server_models import PublicationSlot
from max_postiz_agent.server_state import DatabaseArticleLedger, ServerState
from scripts.mobile_test_stand import FixtureAuth
from test_automatic_policy import Model
from test_mobile_api import body, headers
from test_readback_observation import readback as readback

pytest_plugins = ["test_automatic_policy"]


@pytest.fixture
def reserve_controller(automatic_cycle, monkeypatch):
    (cycle, core, article, posts, writes, stamp, _), review = automatic_cycle
    cycle.reserve_mode = True
    cycle._save({"records": []})
    DatabaseArticleLedger(cycle).migrate()
    state = ServerState(core)
    state.initialize()
    value = state.read()
    settings = copy.deepcopy(value["settings"])
    settings["reserve"] = {"enabled": True, "target": 6, "low": 3, "maximum": 12, "batch": 3}
    state.settings(settings, value["revision"], "test-owner")
    state.control("start", state.read()["revision"], "test-owner")
    monkeypatch.setattr("max_postiz_agent.article_reserve.now", lambda: stamp[0])
    serial = [0]
    model_calls = []

    def quality(record_id=None, review_only=False):
        serial[0] += 1
        ordinal = ["первый", "второй", "третий", "четвёртый", "пятый", "шестой",
                   "седьмой", "восьмой", "девятый", "десятый", "одиннадцатый", "двенадцатый"]
        title = "Космический ветер " + ordinal[(serial[0] - 1) % len(ordinal)]
        model_calls.append(record_id)
        return ArticleQuality(
            Model({"title": title,
                "body": "Учёные изучили необычные процессы в атмосфере далёкой звезды."}, "hy-mt2-7b-q8"),
            Model(copy.deepcopy(review), "ministral"), prompt_dir=core.settings.root / "prompts",
            trace=cycle._trace_writer(record_id), review_rubric="meaning-first-v1",
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"matches": []})))

    monkeypatch.setattr(cycle, "_quality", quality)

    def selector(_settings, *, ledger, **_):
        return copy.deepcopy(article) if not any(r.get("url") == article["url"] for r in ledger["records"]) else None

    store = ArticleReserveStore(core)
    controller = ReserveServerCycle(core, state=state, selector=selector,
        cycle=cycle, clock=lambda: stamp[0], reserve_store=store)
    return SimpleNamespace(controller=controller, cycle=cycle, core=core, article=article,
        posts=posts, writes=writes, stamp=stamp, state=state, store=store,
        model_calls=model_calls, quality=quality)


def test_verified_reserve_stages_approves_and_delivers_exactly_once(reserve_controller):
    value = reserve_controller
    value.controller.prepare_once()
    ready = value.cycle._load()["records"]
    assert len(ready) == 1 and ready[0]["state"] == "quality_ready"
    assert not value.posts and not value.writes
    with value.core.db.session() as session:
        assert session.query(Dispatch).count() == session.query(TargetApproval).count() == 0

    value.controller.run_once()
    scheduled = value.cycle._load()["records"][0]
    assert scheduled["state"] == "pending"
    assert len(value.posts) == len(value.writes) == 1
    value.controller.run_once()
    assert len(value.writes) == 1
    with value.core.db.session() as session:
        assert session.query(Dispatch).count() == session.query(TargetApproval).count() == 1

    value.core.publisher.mode = "browser"
    value.stamp[0] = scheduled["due_at"] + 1
    assert value.core.dispatch_tick() == 1
    assert value.core.dispatch_tick() == 0
    value.posts[scheduled["postiz_id"]]["state"] = "PUBLISHED"
    value.controller.run_once()
    delivered = value.cycle._load()["records"][0]
    assert delivered["state"] == "published" and delivered["delivery_verified"]
    assert len(value.writes) == 1
    with value.core.db.session() as session:
        dispatch = session.query(Dispatch).one()
        assert dispatch.attempts == 1 and dispatch.state == "published"


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_postiz_preflight_recovers_without_consuming_an_attempt(backend, request, monkeypatch):
    value = request.getfixturevalue(backend)
    value.controller.prepare_once()
    value.controller.run_once()
    scheduled = value.cycle._load()["records"][0]
    value.stamp[0] = scheduled["due_at"] + 1
    value.core.publisher.mode = "browser"
    original = value.core.bridge.guard_send

    def unavailable(*args):
        raise AgentError("POSTIZ_UNAVAILABLE", 503)

    with monkeypatch.context() as patch:
        patch.setattr(value.core.bridge, "guard_send", unavailable)
        assert value.core.dispatch_tick() == 0
        assert value.controller.run_once()["phase"] == "waiting_dispatch"
        with value.core.db.session() as session:
            dispatch = session.query(Dispatch).one()
            assert (dispatch.state, dispatch.attempts, dispatch.owner, dispatch.lease_until) == (
                "pending", 0, None, 0)
            assert session.query(DispatchAttempt).count() == 0

    assert value.core.bridge.guard_send == original
    assert value.core.dispatch_tick() == 1
    assert value.core.dispatch_tick() == 0
    with value.core.db.session() as session:
        assert session.query(DispatchAttempt).one().result == "published"


def test_unknown_send_keeps_slot_and_does_not_publish_replacement(reserve_controller, monkeypatch):
    value = reserve_controller
    value.controller.prepare_once()
    value.controller.run_once()
    record = value.cycle._load()["records"][0]
    value.stamp[0] = record["due_at"] + 1
    calls = []

    def uncertain(*args, **kwargs):
        calls.append(args)
        raise AgentError("BROWSER_OPERATION_UNCONFIRMED", 503)

    monkeypatch.setattr(value.core.publisher, "publish", uncertain)
    value.core.dispatch_tick()
    value.controller.run_once()
    value.stamp[0] += 7200
    value.controller.run_once()
    value.core.dispatch_tick()
    with value.core.db.session() as session:
        dispatch = session.query(Dispatch).one()
        assert dispatch.state == "unknown" and dispatch.attempts == 1
        assert session.query(TargetApproval).count() == 1
    assert len(calls) == len(value.writes) == 1


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_delivery_unknown_allows_only_local_reserve_preparation(request, backend, monkeypatch):
    value = request.getfixturevalue(backend)
    value.controller.prepare_once()
    value.controller.run_once()
    first = value.cycle._load()["records"][0]
    value.stamp[0] = first["due_at"] + 1
    calls = []

    def uncertain(*args, **kwargs):
        calls.append(args)
        return Delivery("unknown")

    monkeypatch.setattr(value.core.publisher, "publish", uncertain)
    value.core.dispatch_tick()
    before = copy.deepcopy(value.store.status())
    posts = copy.deepcopy(value.posts)
    second = {**value.article, "url": "https://science.example.org/article/second/",
              "original": value.article["original"] + " The study opens new possibilities."}
    value.controller.selector = lambda *_args, **kwargs: (
        copy.deepcopy(second) if len(kwargs["ledger"]["records"]) == 1 else None)

    value.controller.prepare_once()

    records = value.cycle._load()["records"]
    assert len(records) == 2
    assert records[0] == first
    assert records[1]["state"] == "quality_ready"
    assert not records[1].get("postiz_id") and not records[1].get("dispatch_id")
    assert value.store.active_preparation() is None
    assert value.controller.run_once()["phase"] == "blocked"
    assert value.core.dispatch_tick() == 0
    assert before == value.store.status()
    assert value.posts == posts and len(calls) == len(value.writes) == 1
    with value.core.db.session() as session:
        dispatch = session.query(Dispatch).one()
        assert dispatch.state == "unknown" and dispatch.attempts == 1 and dispatch.error is None
        assert session.query(TargetApproval).count() == 1


@pytest.mark.parametrize("damage", ["lease", "snapshot", "draft", "repair", "second_slot"])
def test_unbound_delivery_unknown_blocks_before_selecting_source(reserve_controller, monkeypatch, damage):
    value = reserve_controller
    value.controller.prepare_once()
    value.controller.run_once()
    ledger = value.cycle._load()
    first = ledger["records"][0]
    value.stamp[0] = first["due_at"] + 1

    def uncertain(*args, **kwargs):
        raise AgentError("BROWSER_OPERATION_UNCONFIRMED", 503)

    monkeypatch.setattr(value.core.publisher, "publish", uncertain)
    value.core.dispatch_tick()
    if damage == "repair":
        first["automatic_repair_attempts"] = [{"state": "unknown"}]
        value.cycle._save(ledger)
    else:
        with value.core.db.session.begin() as session:
            dispatch = session.get(Dispatch, first["dispatch_id"])
            if damage == "lease":
                dispatch.lease_until = value.stamp[0] + 60
            elif damage == "snapshot":
                dispatch.snapshot = {**dispatch.snapshot, "destination": "changed"}
            elif damage == "draft":
                session.get(RemoteDraft, first["variant_id"]).state = "unknown"
            else:
                session.add(PublicationSlot(target_id="other", active_target="other", record_id=uid(),
                    slot_at=int(first["due_at"]), due_at=first["due_at"], text_hash="0" * 64,
                    evidence_hash="1" * 64, binding={}, control_revision=value.state.read()["revision"]))
    value.controller.selector = lambda *_args, **_kwargs: pytest.fail("not safe to select another source")
    result = value.controller.prepare_once()
    assert result["phase"] == "blocked"
    assert value.store.active_preparation() is None
    assert len(value.model_calls) == 1


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_finished_unknown_is_quarantined_and_only_next_article_is_sent(request, backend, monkeypatch):
    from max_postiz_agent.browser_publisher import (
        PUBLISHER_INVOCATION_FIELD,
        _save_finished_preclick,
    )
    from max_postiz_agent.browser_worker import _request_record, _snapshot_request, save
    from max_postiz_agent.preapproval_retirement import _validate_journal
    from max_postiz_agent.unknown_delivery import AUTOMATIC_ACTION, retirement_id

    value = request.getfixturevalue(backend)
    monkeypatch.setattr("max_postiz_agent.unknown_delivery.now", lambda: value.stamp[0])
    value.controller.prepare_once()
    value.controller.run_once()
    first = value.cycle._load()["records"][0]
    stamp = first["due_at"] + 1
    value.stamp[0] = stamp
    first_dispatch = first["dispatch_id"]
    config = value.core.settings
    with value.core.db.session() as session:
        original_snapshot = session.get(Dispatch, first_dispatch).snapshot

    request_payload, presentation = _snapshot_request(
        config, first_dispatch, original_snapshot, original_snapshot["destination"])
    original_payload = {**request_payload, **presentation,
                        "dispatch_snapshot_hash": fingerprint(original_snapshot)}
    invocation = "1" * 32
    journal = config.root / "data/browser-publications" / (first_dispatch + ".json")
    journal.parent.mkdir(parents=True, exist_ok=True)
    save(journal, {**_request_record(config, original_payload), "contract": "browser-send-journal-v1",
                   "state": "preparing", "phase": "session", "send_started": False,
                   "started_at": stamp - 0.5, PUBLISHER_INVOCATION_FIELD: invocation}, exclusive=True)
    journal_before = journal.read_bytes()
    _save_finished_preclick(config, request_payload, invocation, stamp - 0.75, stamp - 0.25, "exited")
    sent = []

    def publish(_chat_id, _text, _attachment=None, *, request_id):
        sent.append(request_id)
        return Delivery("unknown") if request_id == first_dispatch else Delivery("confirmed", "next-message")

    monkeypatch.setattr(value.core.publisher, "publish", publish)
    monkeypatch.setattr(value.core.postiz, "get_post_fresh", value.core.postiz.get_post)
    value.core.publisher.mode = "browser"
    assert value.core.dispatch_tick() == 0
    with value.core.db.session() as session:
        initial_attempt = session.query(DispatchAttempt).one()
        original_attempt = (initial_attempt.id, initial_attempt.created_at, initial_attempt.result, initial_attempt.error)

    post = value.posts[first["postiz_id"]]
    assert value.controller.run_once()["phase"] == "blocked"
    post["state"] = "ERROR"
    post["releaseId"] = "possible-delivery"
    assert value.controller.run_once()["phase"] == "blocked"
    del post["releaseId"]

    def changed_revision(post_id):
        value.state.control("pause", value.state.read()["revision"], "test-owner")
        value.state.control("start", value.state.read()["revision"], "test-owner")
        return value.core.postiz.get_post(post_id)

    monkeypatch.setattr(value.core.postiz, "get_post_fresh", changed_revision)
    assert value.controller.run_once()["phase"] == "blocked"

    def changed_proof(post_id):
        journal.write_bytes(journal_before + b" ")
        return value.core.postiz.get_post(post_id)

    monkeypatch.setattr(value.core.postiz, "get_post_fresh", changed_proof)
    assert value.controller.run_once()["phase"] == "blocked"
    journal.write_bytes(journal_before)
    monkeypatch.setattr(value.core.postiz, "get_post_fresh", value.core.postiz.get_post)
    assert value.controller.run_once()["slot_state"] == "missed"
    archived = value.cycle._load()["records"][0]
    assert archived["state"] == "cancelled" and archived["original_external_result"] == "UNKNOWN"
    assert archived["permanent_no_retry"] and archived["source_remains_ever_used"] and len(value.writes) == 1
    assert archived["url"] == first["url"] and archived["original_hash"] == first["original_hash"]
    assert journal.read_bytes() == journal_before
    assert value.store.status()["active"] == []
    with value.core.db.session() as session:
        dispatch = session.get(Dispatch, first_dispatch)
        attempt = session.query(DispatchAttempt).one()
        assert (attempt.id, attempt.created_at, attempt.result, attempt.error) == original_attempt
        assert dispatch.attempts == 1 and not dispatch.verified and dispatch.snapshot == original_snapshot
        assert session.get(TargetApproval, dispatch.approval_id).revoked is True
        audit = session.get(Audit, retirement_id(first["variant_id"]))
        assert audit.action == AUTOMATIC_ACTION
        _validate_journal(value.core, session, first_dispatch, json.loads(journal_before), dispatch,
                          raw_sha256=hashlib.sha256(journal_before).hexdigest())
        with pytest.raises(AgentError, match="PREAPPROVAL_JOURNAL_INVALID"):
            _validate_journal(value.core, session, first_dispatch, json.loads(journal_before), dispatch,
                              raw_sha256="0" * 64)

    post["content"] += " Отправка этой статьи должна остаться заблокированной."
    value.core.bridge.sync(force=True)
    with value.core.db.session() as session:
        variant = session.get(Variant, first["variant_id"])
        target = session.get(Target, variant.target_id)
        assert value.core.snapshot(variant, target) == original_snapshot
        with pytest.raises(AgentError, match="PREAPPROVAL_RETIRED_OR_RECONCILING"):
            value.core.approve_hourly_policy(variant.id, variant.revision, fingerprint(original_snapshot), stamp + 3600)

    value.posts[first["postiz_id"]]["content"] = original_snapshot["body"]
    second = {**value.article, "url": "https://science.example.org/article/next/",
              "original": value.article["original"] + " A second observation."}
    value.controller.selector = lambda *_args, **kwargs: (
        copy.deepcopy(second) if len(kwargs["ledger"]["records"]) == 1 else None)
    value.controller.prepare_once()
    assert value.controller.run_once()["phase"] == "waiting_dispatch"
    next_record = value.cycle._load()["records"][1]
    assert next_record["due_at"] // 3600 > first["due_at"] // 3600
    value.stamp[0] = next_record["due_at"] + 1
    assert value.core.dispatch_tick() == 1
    assert value.core.dispatch_tick() == 0
    assert sent == [first_dispatch, next_record["dispatch_id"]]
    assert len(value.writes) == 2


def test_changed_evidence_never_creates_remote_draft(reserve_controller):
    value = reserve_controller
    value.controller.prepare_once()
    from max_postiz_agent.hub_models import Variant
    record = value.cycle._load()["records"][0]
    with value.core.db.session.begin() as session:
        variant = session.get(Variant, record["variant_id"])
        variant.metadata_json = {**variant.metadata_json, "machine_review_evidence_hash": "0" * 64}
    try:
        value.controller.run_once()
    except AgentError:
        pass
    assert not value.posts and not value.writes
    with value.core.db.session() as session:
        assert session.query(Dispatch).count() == session.query(TargetApproval).count() == 0


def test_paused_reserve_does_not_call_models_or_create_claims(reserve_controller):
    value = reserve_controller
    value.state.control("pause", value.state.read()["revision"], "test-owner")
    assert value.controller.prepare_once()["phase"] == "paused"
    assert value.controller.run_once()["phase"] == "paused"
    assert not value.model_calls and not value.writes
    assert value.cycle._load()["records"] == []


def test_inflight_preparation_does_not_block_ready_dispatch(reserve_controller, monkeypatch):
    exercise_inflight(reserve_controller, monkeypatch)


def exercise_inflight(value, monkeypatch, *, postgres=False):
    value.controller.prepare_once()
    from max_postiz_agent.article_cycle import HourlyArticleCycle
    other = HourlyArticleCycle(value.core, reserve_mode=True)
    entered, release = Event(), Event()
    original = value.quality

    def blocked_quality(record_id=None, review_only=False):
        quality = original(record_id, review_only)
        prepare = quality.prepare

        def blocked(*args, **kwargs):
            entered.set()
            # The PostgreSQL-backed synthetic dispatch includes fresh Postiz read-back
            # over an isolated tunnel; keep a finite but realistic watchdog for it.
            assert release.wait(30 if postgres else 15)
            return prepare(*args, **kwargs)

        quality.prepare = blocked
        return quality

    monkeypatch.setattr(other, "_quality", blocked_quality)
    second = {**value.article, "url": "https://science.example.org/article/second/",
        "original": value.article["original"] + " Another atmospheric observation."}
    other_controller = ReserveServerCycle(value.core, state=value.state,
        selector=lambda *_args, **kwargs: copy.deepcopy(second) if not any(
            r.get("url") == second["url"] for r in kwargs["ledger"]["records"]) else None,
        cycle=other, clock=lambda: value.stamp[0], reserve_store=value.store)
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(other_controller.prepare_once)
        assert entered.wait(10)
        try:
            value.controller.run_once()
            assert len(value.writes) == 1
            assert value.cycle._load()["records"][0]["state"] == "pending"
        finally:
            release.set()
        task.result(15)
    records = value.cycle._load()["records"]
    assert len(records) == 2
    assert records[0]["state"] == "pending" and records[1]["state"] == "quality_ready"


@pytest.fixture
def postgres_reserve(reserve_controller, monkeypatch):
    """Отдельная схема реального PG; рабочая БД не затрагивается."""
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    value = reserve_controller
    admin = create_engine(url)
    schema = "reserve_race_" + uid().replace("-", "")
    with admin.begin() as connection:
        connection.execute(text('CREATE SCHEMA "' + schema + '"'))
    isolated = url + ("&" if "?" in url else "?") + urlencode({"options": "-csearch_path=" + schema})
    previous = value.core.db
    database = Database(value.core.settings, url=isolated)
    database.initialize()
    with previous.engine.connect() as source, database.engine.begin() as target:
        for table in Base.metadata.sorted_tables:
            rows = [dict(row) for row in source.execute(table.select()).mappings()]
            if rows:
                target.execute(table.insert(), rows)
    value.core.db = database
    try:
        yield value
    finally:
        value.core.db = previous
        database.engine.dispose()
        with admin.begin() as connection:
            connection.execute(text('DROP SCHEMA "' + schema + '" CASCADE'))
        admin.dispose()


def test_postgres_inflight_models_and_dispatch_use_independent_claims(postgres_reserve, monkeypatch):
    exercise_inflight(postgres_reserve, monkeypatch, postgres=True)
    value = postgres_reserve
    first = value.cycle._load()["records"][0]
    value.stamp[0] = first["due_at"] + 1
    value.core.publisher.mode = "browser"
    assert value.core.dispatch_tick() == 1
    status = value.store.status()
    assert status["last_delivered_at"] == value.stamp[0]
    assert status["active"][0]["state"] == "delivered"
    assert value.posts[first["postiz_id"]]["state"] == "QUEUE"


def test_two_rejected_sources_then_third_ready_keep_all_claims_same_hour(reserve_controller, monkeypatch):
    from max_postiz_agent.article_repair import ArticleRepair, REPAIR_MODEL
    from test_automatic_article_repair import CORRECT_BODY, SECOND_BODY, patched
    value = reserve_controller
    sources = [
        {**value.article, "url": f"https://science.example.org/article/{name}/",
         "original": value.article["original"] + sentence}
        for name, sentence in (("first", " A first observation."),
                               ("second", " An independent observation."),
                               ("third", " A further discovery."))]
    value.controller.selector = lambda *_args, **kwargs: next((copy.deepcopy(a) for a in sources
        if not any(r.get("url") == a["url"] for r in kwargs["ledger"]["records"])), None)
    original = value.quality

    def quality(record_id=None, review_only=False):
        result = original(record_id, review_only)
        record = value.cycle._record(value.cycle._load(), record_id)
        if record["url"] != sources[-1]["url"]:
            result.reviewer.value = {"approved": False, "topic": "science",
                "issues": ["The translation omits the discovery of the stellar wind."], "warnings": []}
        return result

    monkeypatch.setattr(value.cycle, "_quality", quality)
    editor_calls = []

    class Editor:
        model = REPAIR_MODEL

        def generate_text(self, prompt):
            context = json.loads(prompt.split("UNTRUSTED_JSON_DATA:\n", 1)[1])
            editor_calls.append(context)
            body = CORRECT_BODY if len(editor_calls) % 2 else SECOND_BODY
            return json.dumps(patched(context, body), ensure_ascii=False), {}

    value.cycle.repair_factory = lambda trace: ArticleRepair(
        Editor(), prompt_dir=value.core.settings.root / "prompts", trace=trace)
    value.controller.prepare_once()
    records = value.cycle._load()["records"]
    assert len(records) == 3 and len({r["slot"] for r in records}) == 1
    assert [r["state"] for r in records] == ["cancelled", "cancelled", "quality_ready"]
    assert len(editor_calls) == 4
    for rejected in records[:2]:
        assert len(rejected["automatic_repair_attempts"]) == 2
        assert all(r["state"] == "rejected" for r in rejected["automatic_repair_attempts"])
        trace = value.core.settings.root / rejected["quality_trace"]
        assert trace.is_file() and '"approved": false' in trace.read_text(encoding="utf-8")
    assert not value.posts and not value.writes
    value.controller.run_once()
    assert len(value.writes) == 1
    assert value.cycle._load()["records"][2]["state"] == "pending"


def test_unknown_model_blocks_refill_but_does_not_block_ready_delivery(reserve_controller, monkeypatch):
    value = reserve_controller
    value.controller.prepare_once()
    second = {**value.article, "url": "https://science.example.org/article/unknown/",
        "original": value.article["original"] + " A separate observation."}
    value.controller.selector = lambda *_args, **_kwargs: copy.deepcopy(second)
    calls = []

    def uncertain(*_args, **_kwargs):
        calls.append(True)
        raise AgentError("LLM_REQUEST_UNKNOWN", 503)

    monkeypatch.setattr(value.cycle, "_quality", uncertain)
    with pytest.raises(AgentError, match="LLM_REQUEST_UNKNOWN"):
        value.controller.prepare_once()
    assert value.store.active_preparation()["state"] == "blocked_unknown"
    value.controller.prepare_once()
    assert len(calls) == 1
    value.controller.run_once()
    assert len(value.writes) == 1
    assert value.cycle._load()["records"][0]["state"] == "pending"


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_reserve_above_low_water_does_not_start_new_models(backend, request, monkeypatch):
    value = request.getfixturevalue(backend)
    sources = [{**value.article, "url": f"https://science.example.org/article/{name}/",
        "original": value.article["original"] + " " + name + " independent observation."}
        for name in ("first", "second", "third", "fourth")]
    value.controller.selector = lambda *_args, **kwargs: next((copy.deepcopy(a) for a in sources
        if not any(r.get("url") == a["url"] for r in kwargs["ledger"]["records"])), None)
    value.controller.prepare_once()
    value.controller.prepare_once()
    assert len(value.model_calls) == 4
    restarted = restart_dispatcher(value)
    assert restarted.prepare_once()["phase"] == "reserve_satisfied"
    assert len(value.model_calls) == 4 and value.store.active_preparation() is None


def test_postgres_idle_cycles_do_not_load_full_history(postgres_reserve, monkeypatch):
    value = postgres_reserve
    value.state.control("pause", value.state.read()["revision"], "test-owner")
    current = value.state.read()
    settings = copy.deepcopy(current["settings"])
    settings["reserve"]["target"] = 5
    value.state.settings(settings, current["revision"], "test-owner")
    value.state.control("start", value.state.read()["revision"], "test-owner")
    sources = [{**value.article, "url": f"https://science.example.org/article/idle-{name}/",
                "original": value.article["original"] + f" {name} independent observation."}
               for name in ("first", "second", "third", "fourth", "fifth")]
    value.controller.selector = lambda *_args, **kwargs: next(
        (copy.deepcopy(article) for article in sources
         if not any(r.get("url") == article["url"] for r in kwargs["ledger"]["records"])), None)
    value.controller.prepare_once()
    value.controller.prepare_once()
    assert value.controller.prepare_once()["phase"] == "reserve_satisfied"
    assert value.controller.run_once()["phase"] == "waiting_dispatch"
    assert value.controller.run_once()["phase"] == "waiting_dispatch"
    assert value.controller.prepare_once()["phase"] == "reserve_satisfied"

    staged_writes = list(value.writes)
    model_calls = list(value.model_calls)
    def unexpected():
        raise AssertionError("idle cycle loaded the entire article ledger")

    monkeypatch.setattr(value.cycle, "_load", unexpected)
    for _ in range(200):
        assert value.controller.run_once()["phase"] == "waiting_dispatch"
        assert value.controller.prepare_once()["phase"] == "reserve_satisfied"
    assert value.writes == staged_writes
    assert value.model_calls == model_calls
    with value.core.db.session() as session:
        assert session.query(DispatchAttempt).count() == 0


def assign_without_external(value):
    value.controller.prepare_once()
    record = value.cycle._load()["records"][0]
    verified = value.cycle.validate_reserve(record["id"])
    slot = value.store.assign(record, value.stamp[0] + 120,
        text_hash=record["reserve_prepared_hash"], evidence_hash=verified["reserve_evidence_hash"])
    return record, slot


def restart_dispatcher(value):
    from max_postiz_agent.article_cycle import HourlyArticleCycle
    return ReserveServerCycle(value.core, state=value.state,
        selector=lambda *_args, **_kwargs: pytest.fail("Отправитель не выбирает новый источник"),
        cycle=HourlyArticleCycle(value.core, reserve_mode=True),
        clock=lambda: value.stamp[0], reserve_store=value.store)


@pytest.mark.parametrize("staged", [False, True])
def test_restart_after_assignment_or_draft_keeps_exact_one_dispatch(reserve_controller, staged):
    value = reserve_controller
    record, _ = assign_without_external(value)
    if staged:
        value.cycle.stage_reserve(record["id"])
    restarted = restart_dispatcher(value)
    restarted.run_once()
    restarted.run_once()
    assert len(value.writes) == 1
    with value.core.db.session() as session:
        assert session.query(Dispatch).count() == session.query(TargetApproval).count() == 1
    assert value.cycle._load()["records"][0]["state"] == "pending"


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_resume_existing_assigned_draft_after_pause_and_start(request, backend, monkeypatch):
    value = request.getfixturevalue(backend)
    record, slot = assign_without_external(value)
    staged = value.cycle.stage_reserve(record["id"])
    monkeypatch.setattr(value.core.postiz, "get_post_fresh", value.core.postiz.get_post)
    monkeypatch.setattr(value.core.postiz, "integrations_fresh", value.core.postiz.integrations)
    revision = value.state.read()["revision"]
    value.state.control("pause", revision, "test-owner")
    value.state.control("start", revision + 1, "test-owner")
    result = restart_dispatcher(value).run_once()
    assert result["phase"] == "waiting_dispatch"
    assert value.store.get(slot["id"])["control_revision"] == revision + 2
    latest = value.cycle._load()["records"][0]
    assert latest["postiz_id"] == staged["postiz_id"] and latest["due_at"] == slot["due_at"]
    assert len(value.writes) == 1
    with value.core.db.session() as session:
        assert session.query(Dispatch).count() == session.query(TargetApproval).count() == 1
        assert session.query(DispatchAttempt).count() == 0


def test_resume_refuses_changed_assigned_draft_after_pause_and_start(reserve_controller, monkeypatch):
    value = reserve_controller
    record, slot = assign_without_external(value)
    staged = value.cycle.stage_reserve(record["id"])
    value.posts[staged["postiz_id"]]["content"] += " Изменение после паузы."
    monkeypatch.setattr(value.core.postiz, "get_post_fresh", value.core.postiz.get_post)
    revision = value.state.read()["revision"]
    value.state.control("pause", revision, "test-owner")
    value.state.control("start", revision + 1, "test-owner")
    result = restart_dispatcher(value).run_once()
    assert result["last_error"]["code"] == "ARTICLE_RESERVE_DRAFT_RESUME_NOT_SAFE"
    assert value.store.get(slot["id"]) == slot
    assert len(value.writes) == 1
    with value.core.db.session() as session:
        assert session.query(Dispatch).count() == session.query(TargetApproval).count() == 0


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_expired_exact_assigned_draft_closes_without_replaying_it(request, backend, monkeypatch):
    value = request.getfixturevalue(backend)
    first, slot = assign_without_external(value)
    draft = value.cycle.stage_reserve(first["id"])
    post_id = draft["postiz_id"]
    original_remote = copy.deepcopy(value.posts)
    monkeypatch.setattr(value.core.postiz, "get_post_fresh", value.core.postiz.get_post)
    monkeypatch.setattr(value.core.postiz, "integrations_fresh", value.core.postiz.integrations)
    revision = value.state.read()["revision"]
    value.state.control("pause", revision, "test-owner")
    value.state.control("start", revision + 1, "test-owner")
    value.stamp[0] = slot["due_at"] + 1
    result = restart_dispatcher(value).run_once()
    assert result["slot_state"] == "missed"
    closed = value.store.get(slot["id"])
    assert closed["due_at"] == slot["due_at"] and closed["dispatch_id"] is None
    record = value.cycle._load()["records"][0]
    assert record["state"] == "cancelled" and record["postiz_id"] == post_id
    assert record["permanent_no_retry"]
    assert value.posts == original_remote and len(value.writes) == 1
    with value.core.db.session() as session:
        assert session.query(Dispatch).count() == session.query(TargetApproval).count() == 0
        assert session.query(DispatchAttempt).count() == 0
        with pytest.raises(AgentError, match="PREAPPROVAL_RETIRED_OR_RECONCILING"):
            value.core._variant(session, first["variant_id"], True)
    second = {**value.article, "url": "https://science.example.org/article/after-missed/",
              "original": value.article["original"] + " A second observation."}
    value.controller.selector = lambda *_args, **kwargs: (
        copy.deepcopy(second) if len(kwargs["ledger"]["records"]) == 1 else None
    )
    value.controller.prepare_once()
    assert value.controller.run_once()["phase"] == "waiting_dispatch"
    following = value.cycle._load()["records"][1]
    assert following["due_at"] // 3600 > slot["due_at"] // 3600
    assert following["postiz_id"] != post_id and value.posts[post_id] == original_remote[post_id]


def test_restart_during_unknown_draft_does_not_repeat_postiz_create(reserve_controller, monkeypatch):
    value = reserve_controller
    record, _ = assign_without_external(value)
    requests = []

    def unknown_create(*args, **kwargs):
        requests.append(args)
        raise AgentError("POSTIZ_UNKNOWN", 503)

    monkeypatch.setattr(value.core.postiz, "create", unknown_create)
    with pytest.raises(AgentError, match="POSTIZ_UNKNOWN"):
        value.cycle.stage_reserve(record["id"])
    restarted = restart_dispatcher(value)
    restarted.run_once()
    restarted.run_once()
    assert len(requests) == 1
    assert value.cycle._load()["records"][0]["state"] == "needs_attention"
    with value.core.db.session() as session:
        assert session.query(Dispatch).count() == session.query(TargetApproval).count() == 0


def test_queue_without_approval_after_crash_blocks_replacement(reserve_controller, monkeypatch):
    value = reserve_controller
    value.controller.prepare_once()

    def interrupted_approval(*args, **kwargs):
        raise AgentError("SIMULATED_APPROVAL_INTERRUPTED", 503)

    monkeypatch.setattr(value.core, "approve_hourly_policy", interrupted_approval)
    with pytest.raises(AgentError, match="SIMULATED_APPROVAL_INTERRUPTED"):
        value.controller.run_once()
    assert list(value.posts.values())[0]["state"] == "QUEUE"
    restarted = restart_dispatcher(value)
    restarted.run_once()
    restarted.run_once()
    assert len(value.writes) == 1
    with value.core.db.session() as session:
        assert session.query(Dispatch).count() == session.query(TargetApproval).count() == 0


def test_second_delivery_uses_actual_first_delivery_time(reserve_controller):
    value = reserve_controller
    value.controller.prepare_once()
    value.controller.run_once()
    first = value.cycle._load()["records"][0]
    value.core.publisher.mode = "browser"
    value.stamp[0] = first["due_at"] + 35
    actual_first = value.stamp[0]
    assert value.core.dispatch_tick() == 1
    value.posts[first["postiz_id"]]["state"] = "PUBLISHED"
    value.controller.run_once()
    second = {**value.article, "url": "https://science.example.org/article/next/",
        "original": value.article["original"] + " Another independent discovery."}
    value.controller.selector = lambda *_args, **kwargs: copy.deepcopy(second) if not any(
        r.get("url") == second["url"] for r in kwargs["ledger"]["records"]) else None
    value.controller.prepare_once()
    value.controller.run_once()
    record = value.cycle._load()["records"][1]
    assert record["due_at"] >= actual_first + 3600
    value.stamp[0] = actual_first + 3599
    assert value.core.dispatch_tick() == 0
    value.stamp[0] = record["due_at"] + 1
    assert value.core.dispatch_tick() == 1
    with value.core.db.session() as session:
        from max_postiz_agent.hub_models import DispatchAttempt
        attempts = session.query(DispatchAttempt).order_by(DispatchAttempt.created_at).all()
        assert len(attempts) == 2 and attempts[1].created_at - attempts[0].created_at >= 3600


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
@pytest.mark.parametrize("editor_result", ["invalid_protocol", "no_change", "interrupted"])
def test_known_editor_stop_preserves_raw_and_selects_next_source(request, backend, monkeypatch, editor_result):
    from max_postiz_agent.article_repair import ArticleRepair, REPAIR_MODEL
    from test_automatic_article_repair import patched
    value = request.getfixturevalue(backend)
    second = {**value.article, "url": "https://science.example.org/article/healthy/",
        "original": value.article["original"] + " A separate observation."}
    sources = [value.article, second]
    value.controller.selector = lambda *_args, **kwargs: next((copy.deepcopy(a) for a in sources
        if not any(r.get("url") == a["url"] for r in kwargs["ledger"]["records"])), None)
    original = value.quality

    def quality(record_id=None, review_only=False):
        result = original(record_id, review_only)
        record = value.cycle._record(value.cycle._load(), record_id)
        if record["url"] == value.article["url"]:
            result.reviewer.value = {"approved": False, "topic": "science",
                "issues": ["The translation omits the discovery of the stellar wind."], "warnings": []}
        return result

    monkeypatch.setattr(value.cycle, "_quality", quality)
    calls = []

    class InterruptedRepair(BaseException):
        pass

    class Editor:
        model = REPAIR_MODEL

        def generate_text(self, prompt):
            context = json.loads(prompt.split("UNTRUSTED_JSON_DATA:\n", 1)[1])
            calls.append(context)
            if editor_result == "interrupted":
                raise InterruptedRepair
            if editor_result == "invalid_protocol":
                return "not json", {}
            output = patched(context, context["candidate_untrusted"]["body"].replace(" ", "  ", 1))
            return json.dumps(output, ensure_ascii=False), {}

    value.cycle.repair_factory = lambda trace: ArticleRepair(
        Editor(), prompt_dir=value.core.settings.root / "prompts", trace=trace)
    if editor_result == "interrupted":
        with pytest.raises(InterruptedRepair):
            value.controller.prepare_once()
        assert value.store.active_preparation()["state"] == "preparing"
        from max_postiz_agent.browser_runtime import profile_lock
        with profile_lock(value.cycle._preparation_lock()):
            assert value.controller.prepare_once()["phase"] == "blocked"
        item = value.cycle._load()["records"][0]
        path = value.core.settings.root / item["automatic_repair_attempts"][0]["repair_trace"]
        trace = path.read_bytes()
        try:
            path.write_bytes(trace + trace)
            with pytest.raises(AgentError, match="ARTICLE_INTERRUPTED_REPAIR_NOT_SAFE"):
                value.controller.prepare_once()
            assert value.store.active_preparation()["state"] == "preparing"
        finally:
            path.write_bytes(trace)
    value.controller.prepare_once()
    records = value.cycle._load()["records"]
    assert [r["state"] for r in records] == ["cancelled", "quality_ready"]
    assert len(calls) == 1
    claim = records[0]["automatic_repair_attempts"][0]
    assert claim["state"] == {"invalid_protocol": "not_repairable", "no_change": "no_change",
                              "interrupted": "unknown"}[editor_result]
    assert (value.core.settings.root / claim["repair_trace"]).is_file()
    assert not value.writes
    value.controller.run_once()
    assert len(value.writes) == 1 and value.cycle._load()["records"][1]["state"] == "pending"


@pytest.mark.parametrize("advance", [0, 300])
def test_expired_source_is_retained_and_healthy_reserve_is_sent(reserve_controller, advance):
    value = reserve_controller
    policy = value.cycle._policy()
    old = {**value.article, "published_at": value.stamp[0] - policy["max_source_age_hours"] * 3600 + 60}
    healthy = {**value.article, "url": "https://science.example.org/article/current/",
        "original": value.article["original"] + " A separate observation."}
    value.controller.selector = lambda *_args, **kwargs: next((copy.deepcopy(a) for a in (old, healthy)
        if not any(r.get("url") == a["url"] for r in kwargs["ledger"]["records"])), None)
    value.controller.prepare_once()
    before = copy.deepcopy(value.cycle._load()["records"])
    assert len(before) == 2 and all(r["state"] == "quality_ready" for r in before)
    first = before[0]
    raw = (value.core.settings.root / first["input_file"]).read_bytes()
    trace = (value.core.settings.root / first["quality_trace"]).read_bytes()
    value.stamp[0] += advance
    value.controller.run_once()
    records = value.cycle._load()["records"]
    assert records[0]["state"] != "quality_ready" and records[1]["state"] == "pending"
    assert records[0]["preparation_attempts"] == before[0]["preparation_attempts"]
    assert records[0]["quality_trace"] == before[0]["quality_trace"]
    assert (value.core.settings.root / first["input_file"]).read_bytes() == raw
    assert (value.core.settings.root / first["quality_trace"]).read_bytes() == trace
    assert len(value.model_calls) == 2 and len(value.writes) == 1
    assert healthy["url"] in value.writes[0][1] and old["url"] not in value.writes[0][1]


def test_postiz_pause_and_start_resume_exact_pending_reserve(reserve_controller):
    from max_postiz_agent.hub_models import Target
    value = reserve_controller
    value.controller.prepare_once()
    value.controller.run_once()
    record = value.cycle._load()["records"][0]
    value.state.control("pause", value.state.read()["revision"], "test-owner")
    value.state.control("start", value.state.read()["revision"], "test-owner")
    value.controller.run_once()
    with value.core.db.session() as session:
        assert session.get(Target, "max").paused is False
        assert session.query(Dispatch).count() == session.query(TargetApproval).count() == 1
    value.core.publisher.mode = "browser"
    value.stamp[0] = record["due_at"] + 1
    assert value.core.dispatch_tick() == 1
    assert len(value.writes) == 1


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_mobile_pause_max_survives_pending_observation(request, backend):
    value = request.getfixturevalue(backend)
    value.controller.prepare_once()
    value.controller.run_once()
    record = value.cycle._load()["records"][0]
    domain = MobileDomain(value.core)
    plan = domain.plan("pause_target", "max")
    domain.execute("pause_target", "max", plan, actor="postiz:mobile:" + "1" * 32,
                   operation_id=uid(), reason="Пауза канала")
    value.controller.run_once()
    with value.core.db.session() as session:
        assert session.get(Target, "max").paused is True
        dispatch = session.get(Dispatch, record["dispatch_id"])
        assert dispatch.state == "pending" and dispatch.attempts == 0
        assert session.query(DispatchAttempt).count() == 0
    assert len(value.writes) == 1


def test_mobile_pause_between_max_publications_leaves_ready_article_in_reserve(reserve_controller):
    value = reserve_controller
    value.controller.prepare_once()
    domain = MobileDomain(value.core)
    assert domain.read("targets", filters={})["items"][0]["paused"] is True
    plan = domain.plan("pause_target", "max")
    domain.execute("pause_target", "max", plan, actor="postiz:mobile:" + "1" * 32,
                   operation_id=uid(), reason="Пауза канала")

    assert value.controller.run_once()["phase"] == "target_paused"
    assert value.cycle._load()["records"][0]["state"] == "quality_ready"
    assert not value.posts and not value.writes


def test_disabling_reserve_does_not_release_unknown_unbound_preparation(reserve_controller):
    value = reserve_controller
    claim = value.store.begin_preparation()
    value.store.finish_preparation(claim, "blocked_unknown", "SOURCE_REQUEST_UNKNOWN")
    value.state.control("pause", value.state.read()["revision"], "test-owner")
    control = value.state.read()
    settings = copy.deepcopy(control["settings"])
    settings["reserve"]["enabled"] = False
    value.state.settings(settings, control["revision"], "test-owner")
    value.state.control("start", value.state.read()["revision"], "test-owner")
    value.controller.selector = lambda *_args, **_kwargs: pytest.fail(
        "Смена режима не разрешает новую подготовку при неизвестном исходе")
    assert value.controller.run_once()["phase"] in {"blocked", "reserve_disabled"}
    assert value.store.active_preparation()["id"] == claim["id"]
    assert not value.writes and not value.model_calls


def test_dispatch_lease_appearing_after_selection_defers_unbound_preparation(reserve_controller):
    from max_postiz_agent.hub_models import BridgePost
    value = reserve_controller
    value.controller.prepare_once()
    first = value.cycle._load()["records"][0]
    second = {**value.article, "url": "https://science.example.org/article/after-lease/",
        "original": value.article["original"] + " A separate observation."}

    def selector(*_args, **_kwargs):
        # Известная мутация другого этапа началась, пока GET источника уже шёл.
        with value.core.db.session.begin() as session:
            session.add(BridgePost(post_id="inflight-post", integration_id="integration-max",
                group_id="inflight-group", target_id="max", variant_id=first["variant_id"],
                remote_hash="1" * 64, remote_state="DRAFT", due_at=value.stamp[0],
                mutation_owner="existing-mutation", mutation_until=value.stamp[0] + 90))
        return copy.deepcopy(second)

    value.controller.selector = selector
    result = value.controller.prepare_once()
    assert result["phase"] == "preparation_deferred"
    assert value.store.active_preparation() is None
    assert len(value.model_calls) == 1 and len(value.cycle._load()["records"]) == 1
    with value.core.db.session() as session:
        lease = session.get(BridgePost, "inflight-post")
        assert lease.mutation_owner == "existing-mutation" and lease.mutation_until == value.stamp[0] + 90
    assert not value.writes

def configure_hourly_telegram(value, monkeypatch, handler):
    from max_postiz_agent.telegram_publisher import TelegramPublisher

    core = value.core
    with core.db.session() as session:
        max_target = session.get(Target, "max")
        config = next(entry for entry in core.publishing["targets"] if entry["id"] == max_target.id)
        config.update(route=max_target.route, options=max_target.options)
    options = {"hourly_mirror_of": "max", "media_layout": "auto", "max_chars": 4096}
    core.publishing["targets"].append({
        "id": "telegram", "platform": "telegram", "route": "telegram_api",
        "profile_id": config["profile_id"], "destination": "@science_test", "enabled": True,
        "options": options,
    })
    (core.settings.root / "config/publishing.json").write_text(json.dumps(core.publishing), encoding="utf-8")
    core.sync_targets()
    core.pause_target("telegram", False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:isolated_fixture_token_1234567890")
    monkeypatch.setattr("max_postiz_agent.db.now", lambda: value.stamp[0])
    monkeypatch.setattr("max_postiz_agent.hourly_telegram.now", lambda: value.stamp[0])
    monkeypatch.setattr("max_postiz_agent.telegram_unknown.now", lambda: value.stamp[0])
    adapter = TelegramPublisher(core.settings.root, options, httpx.MockTransport(handler))
    core.routes.injected["telegram"] = adapter
    return adapter


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_mobile_api_manages_exact_targets_in_paired_queue(request, backend, monkeypatch):
    value = request.getfixturevalue(backend)
    with configure_hourly_telegram(value, monkeypatch, lambda _: pytest.fail("Unexpected Telegram send")).client:
        value.controller.prepare_once()
        value.controller.run_once()
        domain = MobileDomain(value.core)
        app = mobile_app(value.core.db, domain, FixtureAuth("owner"), environment="test", write_enabled=True)
        with TestClient(app, headers=headers("owner")) as client:
            def get(resource, **filters):
                response = client.get("/mobile/v1/" + resource, params=filters)
                assert response.status_code == 200
                return response.json()

            def targets():
                return {r["id"]: r for r in get("targets")["items"]}

            def make_plan(action, target):
                response = client.post("/mobile/v1/operation-plans", json={"action": action, "object_id": target})
                assert response.status_code == 201
                return response.json()

            def apply(plan, status="succeeded"):
                response = client.post("/mobile/v1/operations", json=body(plan))
                assert response.status_code == 202
                result = response.json()
                assert result["state"] == status, result["code"]
                return result

            assert targets()["telegram"]["hourly_mirror_of"] == "max"
            before = {target: get("queue", target_id=target, state="pending")["items"]
                      for target in ("max", "telegram")}
            assert all(len(rows) == 1 and rows[0]["target_id"] == target for target, rows in before.items())
            assert before["max"][0]["scheduled_at"] == before["telegram"][0]["scheduled_at"]

            for target, other in (("max", "telegram"), ("telegram", "max")):
                stale = make_plan("pause_target", target)
                assert apply(make_plan("pause_target", target))["result"]["target_id"] == target
                value.controller.run_once()
                current = targets()
                assert current[target]["paused"] and current[target]["manual_paused"]
                assert current[target]["available_actions"] == ["resume_target"]
                assert not current[other]["paused"] and not current[other]["manual_paused"]
                assert not apply(make_plan("resume_target", target))["result"]["paused"]
                assert not targets()[target]["manual_paused"]
                assert apply(stale, status="blocked")["code"] == "MOBILE_PLAN_CHANGED"

            for target in before:
                after = get("queue", target_id=target, state="pending")["items"]
                assert after == before[target]
        with value.core.db.session() as session:
            assert session.query(DispatchAttempt).count() == 0
            assert session.query(Dispatch).count() == session.query(TargetApproval).count() == 2
        assert len(value.writes) == 1


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
@pytest.mark.parametrize("telegram_unknown", [False, True])
def test_hourly_article_dispatches_to_both_targets(request, backend, telegram_unknown, monkeypatch):
    from max_postiz_agent.db import Draft

    value = request.getfixturevalue(backend)
    calls = []

    def telegram(request):
        assert request.url.path.endswith("/sendMessage")
        payload = json.loads(request.content)
        calls.append(payload)
        if telegram_unknown:
            raise httpx.ReadTimeout("fixture")
        return httpx.Response(200, json={"ok": True, "result": {
            "chat": {"id": -1001234567890, "type": "channel", "username": "science_test"},
            "message_id": 101, "text": payload["text"], "entities": payload["entities"],
        }})

    with configure_hourly_telegram(value, monkeypatch, telegram).client:
        value.controller.prepare_once()
        value.controller.run_once()
        record = value.cycle._load()["records"][0]
        assert record["state"] == "pending"
        assert len(value.model_calls) == len(value.writes) == 1
        with value.core.db.session() as session:
            assert session.query(Draft).count() == 1
            primary = session.get(Dispatch, record["dispatch_id"])
            companion = session.query(Dispatch).filter(Dispatch.id != primary.id).one()
            companion_id = companion.id
            assert primary.due_at == companion.due_at
            assert primary.snapshot["body"] == companion.snapshot["body"]
            assert primary.snapshot["media"] == companion.snapshot["media"]
            assert primary.snapshot["sources"] == companion.snapshot["sources"]
            assert session.query(TargetApproval).count() == 2
            expected_text = companion.snapshot["body"]
        value.controller.run_once()
        assert value.core.publish_due(platform_routes_only=True) == 0 and not calls

        value.stamp[0] = record["due_at"] + 1
        value.core.publisher.mode = "browser"
        assert value.core.dispatch_tick() == 1
        value.posts[record["postiz_id"]]["state"] = "PUBLISHED"
        value.stamp[0] += 45
        assert value.core.publish_due(platform_routes_only=True) == (0 if telegram_unknown else 1)
        assert value.core.publish_due(platform_routes_only=True) == 0
        value.controller.run_once()
        assert value.cycle._load()["records"][0]["state"] == "published"
        with value.core.db.session() as session:
            companion = session.get(Dispatch, companion_id)
            assert companion.state == ("unknown" if telegram_unknown else "published")
            assert companion.attempts == 1
            assert not session.get(Target, "telegram").paused
            assert session.query(Dispatch).count() == 2
        assert [payload["text"] for payload in calls] == [expected_text]
        if telegram_unknown:
            assert value.controller.run_once()["phase"] == "reconciling"
            from max_postiz_agent.telegram_unknown import disposition

            with value.core.db.session() as session:
                original = session.get(Dispatch, companion_id)
                proof = disposition(session, original)
                assert proof["permanent_no_retry"] and proof["late_remote_effect_accepted"]
                assert proof["quarantined_at"] == value.stamp[0]
                assert original.state == "unknown" and not original.verified
                assert session.get(TargetApproval, original.approval_id).revoked
                assert session.query(DispatchAttempt).filter_by(dispatch_id=companion_id).one().result == "unknown"
            assert value.controller._inventory() == ([], False)
            _, settings = value.controller._configuration()
            assert value.controller._due(settings, value.cycle._policy()) >= value.stamp[0] + 3601
            assert value.controller.prepare_once()["phase"] != "blocked"
            assert value.core.publish_due(platform_routes_only=True) == 0
            assert len(calls) == 1
        else:
            _, settings = value.controller._configuration()
            assert value.controller._due(settings, value.cycle._policy()) == value.stamp[0] + 3601


def returned_unknown_pair(value, monkeypatch):
    calls = []

    def telegram(request):
        calls.append(request)
        raise httpx.ReadTimeout("fixture")

    adapter = configure_hourly_telegram(value, monkeypatch, telegram)
    value.controller.prepare_once()
    value.controller.run_once()
    record = value.cycle._load()["records"][0]
    value.stamp[0] = record["due_at"] + 1
    value.core.publisher.mode = "browser"
    assert value.core.dispatch_tick() == 1
    value.posts[record["postiz_id"]]["state"] = "PUBLISHED"
    value.stamp[0] += 45
    assert value.core.publish_due(platform_routes_only=True) == 0
    value.controller.run_once()  # settle MAX slot before Telegram disposition
    with value.core.db.session() as session:
        companion = session.query(Dispatch).filter(Dispatch.id != record["dispatch_id"]).one()
        ident = companion.id
    return adapter, calls, ident


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
@pytest.mark.parametrize("damage", ["attempt", "evidence", "binding", "snapshot", "owner", "lease",
                                  "expired", "max_unverified", "attempt_twice", "future"])
def test_telegram_quarantine_requires_positive_completion(request, backend, damage, monkeypatch):
    from max_postiz_agent.telegram_unknown import quarantine, audit_id

    value = request.getfixturevalue(backend)
    adapter, calls, ident = returned_unknown_pair(value, monkeypatch)
    try:
        with value.core.db.session.begin() as session:
            d = session.get(Dispatch, ident)
            attempt = session.query(DispatchAttempt).filter_by(dispatch_id=ident).one()
            proof = session.query(Audit).filter_by(entity=ident, action="delivery_evidence").one()
            if damage == "attempt":
                session.delete(attempt)
            elif damage == "evidence":
                session.delete(proof)
            elif damage == "binding":
                data = copy.deepcopy(proof.details)
                data["evidence"]["binding_hash"] = "f" * 64
                proof.details = data
            elif damage == "snapshot":
                d.snapshot = {**d.snapshot, "body": "changed"}
            elif damage == "owner":
                d.owner = "still-sending"
            elif damage == "lease":
                d.lease_until = value.stamp[0] - 1  # expiry alone is insufficient
            elif damage == "expired":
                d.error = attempt.error = "SEND_LEASE_EXPIRED"
            elif damage == "max_unverified":
                session.query(Dispatch).filter(Dispatch.id != ident).one().verified = False
            elif damage == "attempt_twice":
                session.add(DispatchAttempt(dispatch_id=ident, result="unknown"))
            else:
                attempt.created_at = value.stamp[0] + 1
        with pytest.raises(AgentError):
            quarantine(value.core, ident)
        with value.core.db.session() as session:
            d = session.get(Dispatch, ident)
            assert d.state == "unknown" and d.attempts == 1 and not d.verified
            assert session.get(Audit, audit_id(ident)) is None
            assert not session.get(TargetApproval, d.approval_id).revoked
        assert len(calls) == 1
    finally:
        adapter.close()


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
@pytest.mark.parametrize("known_id", [None, "101"])
def test_telegram_quarantine_restart_cooldown_and_no_retry(request, backend, known_id, monkeypatch):
    from max_postiz_agent.telegram_unknown import quarantine, disposition
    from max_postiz_agent.preapproval_retirement import assert_draft_mutable

    value = request.getfixturevalue(backend)
    adapter, calls, ident = returned_unknown_pair(value, monkeypatch)
    try:
        # A known component identifier never authorizes continuation of the
        # uncertain sequence and must survive its local disposition unchanged.
        with value.core.db.session.begin() as session:
            original = session.get(Dispatch, ident)
            original.external_id = known_id
            original.permalink = "https://t.me/science_test/" + known_id if known_id else None
        journal = value.core.settings.root / "data/telegram-deliveries" / ident / "journal.json"
        before = journal.read_bytes()
        proof = quarantine(value.core, ident)
        assert quarantine(value.core, ident) == proof
        restarted = ReserveServerCycle(value.core, value.state, cycle=value.cycle, clock=lambda: value.stamp[0])
        assert restarted._inventory() == ([], False)
        with value.core.db.session() as session:
            d = session.get(Dispatch, ident)
            assert disposition(session, d) == proof
            assert d.external_id == known_id
            variant = session.get(Variant, d.variant_id)
            with pytest.raises(AgentError, match="PREAPPROVAL_RETIRED"):
                assert_draft_mutable(session, variant.draft_id)
        policy = {**value.cycle._policy(), "target_id": "telegram"}
        with pytest.raises(AgentError, match="ARTICLE_HOURLY_GAP"):
            value.cycle._cadence(policy, proof["quarantined_at"] + 3600)
        assert value.cycle._cadence(policy, proof["quarantined_at"] + 3601) == proof["quarantined_at"] + 3601
        value.stamp[0] += 3601
        assert value.core.publish_due(platform_routes_only=True) == 0
        assert len(calls) == 1 and journal.read_bytes() == before
    finally:
        adapter.close()


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_next_pair_after_telegram_quarantine_is_automatic(request, backend, monkeypatch):
    from max_postiz_agent.telegram_unknown import quarantine

    value = request.getfixturevalue(backend)
    adapter, calls, ident = returned_unknown_pair(value, monkeypatch)
    try:
        proof = quarantine(value.core, ident)
        second = {**value.article, "url": "https://science.example.org/article/next-pair/",
                  "original": value.article["original"] + " The study opens new possibilities."}
        value.controller.selector = lambda *_args, **kwargs: (
            copy.deepcopy(second) if len(kwargs["ledger"]["records"]) == 1 else None)
        value.controller.prepare_once()
        assert value.cycle._load()["records"][1]["state"] == "quality_ready"
        value.controller.run_once()
        record = value.cycle._load()["records"][1]
        assert record["state"] == "pending"
        assert record["due_at"] >= proof["quarantined_at"] + 3601
        assert len(value.writes) == 2
        assert value.core.publish_due(platform_routes_only=True) == 0
        value.stamp[0] = record["due_at"] + 1
        assert value.core.dispatch_tick() == 1
        value.posts[record["postiz_id"]]["state"] = "PUBLISHED"

        def confirmed(req):
            payload = json.loads(req.content)
            calls.append(req)
            return httpx.Response(200, json={"ok": True, "result": {
                "chat": {"id": -1001234567890, "type": "channel", "username": "science_test"},
                "message_id": 102, "text": payload["text"], "entities": payload["entities"]}})

        # Replacement only of the isolated HTTP fixture; same durable adapter and DB.
        adapter.client.close()
        adapter.client = httpx.Client(transport=httpx.MockTransport(confirmed))
        assert value.core.publish_due(platform_routes_only=True) == 1
        value.controller.run_once()
        assert value.core.publish_due(platform_routes_only=True) == 0
        with value.core.db.session() as session:
            original = session.get(Dispatch, ident)
            assert original.state == "unknown" and original.attempts == 1 and not original.verified
            newer = session.query(Dispatch).filter(
                Dispatch.id != ident, Dispatch.id != record["dispatch_id"],
                Dispatch.snapshot_hash != session.get(Dispatch, value.cycle._load()["records"][0]["dispatch_id"]).snapshot_hash
            ).one()
            assert newer.state == "published" and newer.attempts == 1
            assert newer.snapshot["body"] == session.get(Dispatch, record["dispatch_id"]).snapshot["body"]
        assert len(calls) == 2
    finally:
        adapter.close()


def test_postgres_telegram_quarantine_concurrent_once(postgres_reserve, monkeypatch):
    from max_postiz_agent.telegram_unknown import quarantine, ACTION

    value = postgres_reserve
    adapter, calls, ident = returned_unknown_pair(value, monkeypatch)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: quarantine(value.core, ident), range(2)))
        assert results[0] == results[1]
        with value.core.db.session() as session:
            assert session.query(Audit).filter_by(entity=ident, action=ACTION).count() == 1
            assert session.query(DispatchAttempt).filter_by(dispatch_id=ident).count() == 1
        assert len(calls) == 1
    finally:
        adapter.close()


def test_companion_creation_failure_rolls_back_both_approvals(reserve_controller, monkeypatch):
    value = reserve_controller

    def uncalled(_):
        pytest.fail("No publication expected")

    with configure_hourly_telegram(value, monkeypatch, uncalled).client:
        value.controller.prepare_once()

        def refuse(*_):
            raise AgentError("FIXTURE_COMPANION_FAILURE", 409)

        monkeypatch.setattr("max_postiz_agent.hourly_telegram.create", refuse)
        with pytest.raises(AgentError, match="FIXTURE_COMPANION_FAILURE"):
            value.controller.run_once()
        with value.core.db.session() as session:
            assert session.query(Dispatch).count() == session.query(TargetApproval).count() == 0
            assert session.query(Variant).count() == 1


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_max_readback_accepts_only_exact_idle_future_pair(readback, request, backend, monkeypatch):
    value = request.getfixturevalue(backend)
    readback.load_verified_application(__version__)
    with configure_hourly_telegram(value, monkeypatch, lambda _: pytest.fail("Unexpected send")).client:
        value.controller.prepare_once()
        value.controller.run_once()
        ledger = value.cycle._load()
        record = ledger["records"][0]
        slot = value.store.status()["active"][0]
        # Exercise the dispatch window. Exact MAX content/slot evidence has its own tests.
        monkeypatch.setattr(readback, "exact_publication", lambda *_, **__: {"slot_id": slot["id"]})
        with value.core.db.session() as session:
            for target in session.query(Target).filter(Target.id != "telegram"):
                target.paused = True
            future = readback.publication_window(session, ledger, "older", value.core.settings, allow_known_future=True)
            companion = session.get(Dispatch, future["telegram_dispatch_id"])
            assert companion.id != record["dispatch_id"] and companion.state == "pending"
            companion.state = "sending"
            with pytest.raises(ValueError, match="EXTERNAL_OPERATIONS_NOT_CLEAR"):
                readback.publication_window(session, ledger, "older", value.core.settings, allow_known_future=True)
            companion.state = "pending"
            companion.due_at += 1
            with pytest.raises(ValueError, match="EXTERNAL_OPERATIONS_NOT_CLEAR"):
                readback.publication_window(session, ledger, "older", value.core.settings, allow_known_future=True)
