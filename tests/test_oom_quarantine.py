"""Real DB pair retirement, fake transports; no external publication."""

import copy
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from max_postiz_agent.config import AgentError, fingerprint
from max_postiz_agent.db import Audit
from max_postiz_agent.hub_models import BridgePost, Dispatch, DispatchAttempt, TargetApproval, Variant
from max_postiz_agent.oom_quarantine import (
    ACTION, ERROR, RECEIPT_CONTRACT, audit_id, disposition, make_plan, quarantine,
    validate_retained_journal,
)
from max_postiz_agent.server_models import EditorialControl, EditorialLedger, EditorialPreparationClaim, PublicationSlot
from max_postiz_agent.server_state import CONTROL_ID, LEDGER_ID
from test_hourly_reserve_controller import configure_hourly_telegram
from test_reserve_cancelled_slot_recovery import database_snapshot

pytest_plugins = ["test_hourly_reserve_controller"]


def unknown_pair(value, monkeypatch, *, interrupted=True, companion_pending=False, ready_reserve=False,
                 companion_rejected=False):
    """Kill the Python fixture after the real claim; do not fake a completion."""
    calls = []

    def telegram(request):
        calls.append(request)
        if companion_rejected:
            return httpx.Response(400, json={"ok": False, "error_code": 400})
        raise httpx.ReadTimeout("fixture")

    adapter = configure_hourly_telegram(value, monkeypatch, telegram)
    monkeypatch.setattr("max_postiz_agent.oom_quarantine.now", lambda: value.stamp[0])
    value.controller.prepare_once()
    value.controller.run_once()
    record = value.cycle._load()["records"][0]
    if ready_reserve:
        second = {**value.article, "url": "https://science.example.org/article/ready-before-model-oom/",
                  "original": value.article["original"] + " The study opens new possibilities."}
        value.controller.selector = lambda *_args, **kwargs: (
            copy.deepcopy(second) if len(kwargs["ledger"]["records"]) == 1 else None)
        value.controller.prepare_once()
        assert value.cycle._load()["records"][1]["state"] == "quality_ready"
    value.stamp[0] = record["due_at"] + 1

    class FixtureOom(BaseException):
        pass

    def interrupted_send(*_args, **_kwargs):
        if interrupted:
            raise FixtureOom()
        raise AgentError("BROWSER_OPERATION_UNCONFIRMED", 503)

    with monkeypatch.context() as patch:
        patch.setattr(value.core.publisher, "publish", interrupted_send)
        if interrupted:
            with pytest.raises(FixtureOom):
                value.core.dispatch_tick()
        else:
            assert value.core.dispatch_tick() == 0
    if not companion_pending:
        assert value.core.publish_due(platform_routes_only=True) == 0
    value.stamp[0] += 601
    value.core._expire_send_leases()
    with value.core.db.session() as session:
        primary = session.get(Dispatch, record["dispatch_id"])
        companion = session.query(Dispatch).filter(Dispatch.id != primary.id).one()
        assert primary.state == "unknown" and primary.attempts == 1
        assert companion.state == ("pending" if companion_pending else "failed" if companion_rejected else "unknown")
        assert companion.attempts == (0 if companion_pending else 1)
        assert len(calls) == (0 if companion_pending else 1)
        return adapter, calls, primary.id, companion.id


def delivered_pair(value, monkeypatch, *, primary_pending=False):
    """Telegram dies before returning; MAX may already be delivered or not yet started."""
    calls = []

    class FixtureOom(BaseException):
        pass

    def telegram(request):
        calls.append(request)
        raise FixtureOom()

    adapter = configure_hourly_telegram(value, monkeypatch, telegram)
    monkeypatch.setattr("max_postiz_agent.oom_quarantine.now", lambda: value.stamp[0])
    value.controller.prepare_once()
    value.controller.run_once()
    record = value.cycle._load()["records"][0]
    value.stamp[0] = record["due_at"] + 1
    value.core.publisher.mode = "browser"
    if not primary_pending:
        assert value.core.dispatch_tick() == 1
    with pytest.raises(FixtureOom):
        value.core.publish_due(platform_routes_only=True)
    value.stamp[0] += 601
    value.core._expire_send_leases()
    if not primary_pending:
        assert value.cycle.status(record["id"])["state"] == "awaiting_postiz"
    with value.core.db.session() as session:
        companion = session.query(Dispatch).filter(Dispatch.id != record["dispatch_id"]).one()
        assert companion.state == "unknown" and companion.attempts == 1
        assert session.query(DispatchAttempt).filter_by(dispatch_id=companion.id).count() == 0
        return adapter, calls, record["dispatch_id"], companion.id


def plan_for(value, primary, companion, *, fence=True):
    # Absence is explicit inventory, not proof that a remote request did not run.
    journal = value.core.settings.root / "data/telegram-deliveries" / companion / "journal.json"
    digest = hashlib.sha256(journal.read_bytes()).hexdigest() if journal.exists() else None
    return make_plan(value.core, primary, operation_id="fixture-drain", fence=fence, journals={
        primary: {"journal_sha256": None, "journal_absent": True},
        companion: {"journal_sha256": digest, "journal_absent": digest is None},
    })


def proof_for(value, plan):
    receipt = {
        "contract": RECEIPT_CONTRACT, "operation_id": plan["operation_id"], "plan_hash": fingerprint(plan),
        "completed_at": value.stamp[0], "boot_id": "00000000-0000-0000-0000-000000000001",
        "local_execution_ended": True, "external_outcome": "unknown", "publication_performed": False,
        "transports": [{"scope": "max_browser", "systemd": {}, "docker": {}},
                       {"scope": "telegram_api", "systemd": {}}],
        "journal_hashes": {r["dispatch_id"]: r["journal_sha256"] for r in plan["dispatches"]},
    }
    raw = (json.dumps(receipt, ensure_ascii=True, sort_keys=True) + "\n").encode()
    return {"receipt": receipt, "sha256": hashlib.sha256(raw).hexdigest()}


def apply(value, primary, plan, proof):
    return quarantine(value.core, primary, plan=plan, verify_receipt=lambda: copy.deepcopy(proof))


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
@pytest.mark.parametrize("interrupted", [True, False])
def test_unknown_pair_retains_all_attempts_and_idempotently_closes_slot(request, backend, interrupted, monkeypatch):
    value = request.getfixturevalue(backend)
    adapter, calls, primary, companion = unknown_pair(value, monkeypatch, interrupted=interrupted)
    try:
        plan = plan_for(value, primary, companion, fence=True)
        proof = proof_for(value, plan)
        before = database_snapshot(value.core)
        details = apply(value, primary, plan, proof)
        after = database_snapshot(value.core)
        assert before[Dispatch.__tablename__] == after[Dispatch.__tablename__]
        assert before[DispatchAttempt.__tablename__] == after[DispatchAttempt.__tablename__]
        assert details["plan"] == plan and details["proof"] == proof
        assert details["verified_delivery"] is False
        with value.core.db.session() as session:
            assert session.query(Audit).filter_by(action=ACTION).count() == 2
            assert session.get(PublicationSlot, plan["slot_id"]).state == "missed"
            assert session.get(PublicationSlot, plan["slot_id"]).error == ERROR
            row = session.get(EditorialLedger, LEDGER_ID).payload["records"][0]
            assert row["state"] == "cancelled" and row["permanent_no_retry"]
            assert row["source_remains_ever_used"] and row["original_external_result"] == "UNKNOWN"
            for ident in (primary, companion):
                dispatch = session.get(Dispatch, ident)
                assert dispatch.state == "unknown" and dispatch.attempts == 1
                assert not dispatch.verified and session.get(TargetApproval, dispatch.approval_id).revoked
                assert disposition(session, dispatch)["plan"] == plan
            assert session.query(DispatchAttempt).filter_by(dispatch_id=primary).count() == (0 if interrupted else 1)
        value.stamp[0] += 120
        assert apply(value, primary, plan, proof) == details
        assert database_snapshot(value.core) == after
        assert len(calls) == 1
    finally:
        adapter.close()


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
@pytest.mark.parametrize("damage", ["revision", "owner", "lease", "snapshot", "receipt", "receipt_changes", "paused",
                                  "marker", "missing_marker", "completed_marker", "future", "missing_verifier",
                                  "receipt_payload", "receipt_transport", "receipt_sha"])
def test_quarantine_rejects_stale_or_untrusted_state_without_mutation(request, backend, damage, monkeypatch):
    value = request.getfixturevalue(backend)
    adapter, _calls, primary, companion = unknown_pair(value, monkeypatch)
    try:
        plan = plan_for(value, primary, companion, fence=True)
        proof = proof_for(value, plan)
        with value.core.db.session.begin() as session:
            control = session.get(EditorialControl, CONTROL_ID)
            dispatch = session.get(Dispatch, companion)
            if damage == "revision":
                control.revision += 1
            elif damage == "paused":
                control.paused = True
            elif damage == "owner":
                dispatch.owner = "returned-sender"
            elif damage == "lease":
                dispatch.lease_until = value.stamp[0] - 10
            elif damage == "snapshot":
                dispatch.snapshot = {**dispatch.snapshot, "body": "changed"}
            elif damage == "marker":
                control.runtime = {**control.runtime, "oom_recovery": {
                    "operation_id": "someone-else", "plan": plan, "phase": "draining"}}
            elif damage == "missing_marker":
                control.runtime = {k: v for k, v in control.runtime.items() if k != "oom_recovery"}
            elif damage == "completed_marker":
                control.runtime = {**control.runtime, "oom_recovery": {
                    "operation_id": plan["operation_id"], "plan": plan, "phase": "completed"}}
        if damage == "receipt":
            proof["receipt"]["plan_hash"] = "f" * 64
        elif damage == "future":
            proof["receipt"]["completed_at"] += 1
        elif damage == "receipt_payload":
            proof["receipt"]["completed_at"] -= 0.1
        elif damage == "receipt_transport":
            proof["receipt"]["transports"][0]["systemd"] = {"changed": True}
        elif damage == "receipt_sha":
            proof["sha256"] = "f" * 64
        attempts = []

        def verifier():
            attempts.append(1)
            result = copy.deepcopy(proof)
            if damage == "receipt_changes" and len(attempts) > 1:
                result["sha256"] = "f" * 64
            return result

        before = database_snapshot(value.core)
        with pytest.raises(AgentError, match="ARTICLE_RECONCILIATION_REQUIRED"):
            quarantine(value.core, primary, plan=plan,
                       verify_receipt=None if damage == "missing_verifier" else verifier)
        assert database_snapshot(value.core) == before
    finally:
        adapter.close()


@pytest.mark.parametrize("damage", ["audit", "counterpart_audit", "attempt", "owner", "lease", "snapshot", "variant",
                                  "approval", "slot", "identity", "proof", "bridge"])
def test_disposition_rejects_damaged_archived_pair(reserve_controller, damage, monkeypatch):
    value = reserve_controller
    adapter, _calls, primary, companion = unknown_pair(value, monkeypatch)
    try:
        plan = plan_for(value, primary, companion)
        apply(value, primary, plan, proof_for(value, plan))
        with value.core.db.session.begin() as session:
            d = session.get(Dispatch, companion)
            if damage in {"audit", "counterpart_audit", "proof"}:
                audit = session.get(Audit, audit_id(primary if damage != "counterpart_audit" else companion))
                changed = copy.deepcopy(audit.details)
                if damage == "proof":
                    changed["proof"]["sha256"] = "f" * 64
                else:
                    changed["permanent_no_retry"] = False
                audit.details = changed
            elif damage == "attempt":
                session.query(DispatchAttempt).filter_by(dispatch_id=companion).one().error = "ALTERED"
            elif damage == "owner":
                d.owner = "new-owner"
            elif damage == "lease":
                d.lease_until = 1
            elif damage == "snapshot":
                d.snapshot = {**d.snapshot, "body": "changed"}
            elif damage == "variant":
                session.get(Variant, d.variant_id).body = "changed"
            elif damage == "approval":
                session.get(TargetApproval, d.approval_id).revoked = False
            elif damage == "slot":
                session.get(PublicationSlot, plan["slot_id"]).state = "pending"
            elif damage == "identity":
                ledger = session.get(EditorialLedger, LEDGER_ID)
                data = copy.deepcopy(ledger.payload)
                data["records"][0]["url"] += "changed"
                ledger.payload = data
            else:
                session.query(BridgePost).one().active = True
        before = database_snapshot(value.core)
        with value.core.db.session() as session, pytest.raises(AgentError):
            disposition(session, session.get(Dispatch, primary))
        assert database_snapshot(value.core) == before
    finally:
        adapter.close()


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
@pytest.mark.parametrize("already_delivered", [False, True])
def test_next_pair_is_automatically_prepared_and_sent_without_retry(request, backend, already_delivered, monkeypatch):
    value = request.getfixturevalue(backend)
    adapter, calls, primary, companion = (delivered_pair if already_delivered else unknown_pair)(value, monkeypatch)
    try:
        plan = plan_for(value, primary, companion)
        details = apply(value, primary, plan, proof_for(value, plan))
        # The test supervisor has completed both DB apply and transport resume.
        with value.core.db.session.begin() as session:
            control = session.get(EditorialControl, CONTROL_ID)
            control.runtime = {**control.runtime, "oom_recovery": {
                **control.runtime["oom_recovery"], "phase": "completed"}}
        first = copy.deepcopy(value.cycle._load()["records"][0])
        before_status = database_snapshot(value.core)
        assert value.cycle.status(first["id"])["state"] == "cancelled"
        assert database_snapshot(value.core) == before_status
        second = {**value.article, "url": "https://science.example.org/article/after-oom/",
                  "original": value.article["original"] + " The study opens new possibilities."}
        value.controller.selector = lambda *_args, **kwargs: (
            copy.deepcopy(second) if len(kwargs["ledger"]["records"]) == 1 else None)
        value.controller.prepare_once()
        ready = value.cycle._load()["records"][1]
        assert ready["state"] == "quality_ready"
        verified = value.cycle.validate_reserve(ready["id"])
        with pytest.raises(AgentError, match="ARTICLE_HOURLY_GAP"):
            value.store.assign(ready, details["quarantined_at"] + 3600,
                               text_hash=ready["prepared_hash"], evidence_hash=verified["reserve_evidence_hash"])
        value.controller.run_once()
        record = value.cycle._load()["records"][1]
        assert record["state"] == "pending" and record["due_at"] >= details["quarantined_at"] + 3601
        assert value.cycle.status()["id"] == record["id"]
        value.stamp[0] = record["due_at"] + 1
        value.core.publisher.mode = "browser"
        assert value.core.dispatch_tick() == 1
        value.posts[record["postiz_id"]]["state"] = "PUBLISHED"

        def confirmed(req):
            payload = json.loads(req.content)
            calls.append(req)
            return httpx.Response(200, json={"ok": True, "result": {
                "chat": {"id": -1001234567890, "type": "channel", "username": "science_test"},
                "message_id": 102, "text": payload["text"], "entities": payload["entities"]}})

        adapter.client.close()
        adapter.client = httpx.Client(transport=httpx.MockTransport(confirmed))
        assert value.core.publish_due(platform_routes_only=True) == 1
        value.controller.run_once()
        assert value.core.dispatch_tick() == value.core.publish_due(platform_routes_only=True) == 0
        with value.core.db.session() as session:
            assert session.get(Dispatch, primary).state == ("published" if already_delivered else "unknown")
            assert session.get(Dispatch, companion).state == "unknown"
            assert session.query(DispatchAttempt).filter_by(dispatch_id=primary).count() == int(already_delivered)
            assert session.query(DispatchAttempt).filter_by(dispatch_id=companion).count() == int(not already_delivered)
            assert session.query(Dispatch).filter_by(state="published").count() == 2 + int(already_delivered)
            if already_delivered:
                original_slot = session.get(PublicationSlot, plan["slot_id"])
                assert original_slot.state == "delivered" and original_slot.active_target is None
                assert original_slot.delivered_at == details["original_slot"]["delivered_at"]
                assert value.posts[first["postiz_id"]]["state"] == "QUEUE"
        assert value.cycle._load()["records"][0] == first
        assert len(calls) == len(value.writes) == 2
    finally:
        adapter.close()


def test_postgres_concurrent_quarantine_commits_one_disposition(postgres_reserve, monkeypatch):
    value = postgres_reserve
    adapter, _calls, primary, companion = unknown_pair(value, monkeypatch)
    try:
        plan = plan_for(value, primary, companion, fence=True)
        proof = proof_for(value, plan)
        with value.core.db.session() as session:
            revision = session.get(EditorialLedger, LEDGER_ID).revision
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: apply(value, primary, plan, proof), range(2)))
        assert results[0] == results[1]
        with value.core.db.session() as session:
            assert session.get(EditorialLedger, LEDGER_ID).revision == revision + 1
            assert session.query(Audit).filter_by(action=ACTION).count() == 2
    finally:
        adapter.close()


def test_journal_replan_keeps_same_fence_and_archives_original(reserve_controller, monkeypatch):
    value = reserve_controller
    adapter, _calls, primary, companion = unknown_pair(value, monkeypatch)
    try:
        old = plan_for(value, primary, companion, fence=True)
        journals = {row["dispatch_id"]: {k: row[k] for k in ("journal_sha256", "journal_absent")}
                    for row in old["dispatches"]}
        journals[primary] = {"journal_absent": False, "journal_sha256": "a" * 64}
        new = make_plan(value.core, primary, operation_id="fresh-drain", journals=journals,
                        fence=True, replace_operation_id=old["operation_id"])
        with value.core.db.session() as session:
            marker = session.get(EditorialControl, CONTROL_ID).runtime["oom_recovery"]
            assert marker == {"plan": new, "operation_id": "fresh-drain", "phase": "draining"}
            audit = session.query(Audit).filter_by(action="publication_pair_recovery_replanned").one()
            assert audit.details == {"old_plan": old, "new_plan": new, "reason": "journal_changed"}
        before = database_snapshot(value.core)
        with pytest.raises(AgentError):
            apply(value, primary, old, proof_for(value, old))
        assert database_snapshot(value.core) == before
        apply(value, primary, new, proof_for(value, new))
        with value.core.db.session() as session:
            d = session.get(Dispatch, primary)
            journal = {"contract": "browser-send-journal-v1", "request_id": d.id,
                       "snapshot_hash": fingerprint(d.snapshot), "state": "preparing"}
            assert validate_retained_journal(session, d, "a" * 64, journal)
            with pytest.raises(AgentError):
                validate_retained_journal(session, d, "b" * 64, journal)
    finally:
        adapter.close()


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
@pytest.mark.parametrize("pending_platform", ["max", "telegram"])
def test_never_started_companion_is_retired_without_an_attempt(request, backend, pending_platform, monkeypatch):
    value = request.getfixturevalue(backend)
    if pending_platform == "max":
        adapter, _calls, primary, companion = delivered_pair(value, monkeypatch, primary_pending=True)
        pending, uncertain = primary, companion
    else:
        adapter, _calls, primary, companion = unknown_pair(value, monkeypatch, companion_pending=True)
        pending, uncertain = companion, primary
    try:
        plan = plan_for(value, primary, companion)
        before = database_snapshot(value.core)
        details = apply(value, primary, plan, proof_for(value, plan))
        after = database_snapshot(value.core)
        assert before[DispatchAttempt.__tablename__] == after[DispatchAttempt.__tablename__]
        with value.core.db.session() as session:
            never_started = session.get(Dispatch, pending)
            assert never_started.state == "cancelled" and never_started.attempts == 0
            assert never_started.error == ERROR and never_started.external_id is None and not never_started.verified
            assert session.query(DispatchAttempt).filter_by(dispatch_id=pending).count() == 0
            assert session.get(Dispatch, uncertain).state == "unknown"
            assert disposition(session, never_started)["plan"] == plan
            assert disposition(session, session.get(Dispatch, uncertain))["plan"] == plan
        original = next(row for row in details["originals"] if row["dispatch_id"] == pending)
        assert original["state"] == "pending" and original["attempts"] == 0 and original["attempt_rows"] == []
    finally:
        adapter.close()


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_unrelated_model_unknown_keeps_its_claim_while_ready_pair_can_continue(request, backend, monkeypatch):
    value = request.getfixturevalue(backend)
    adapter, calls, primary, companion = unknown_pair(value, monkeypatch, ready_reserve=True)
    try:
        assert value.cycle._load()["records"][1]["state"] == "quality_ready"
        claim = value.store.begin_preparation()
        value.store.finish_preparation(claim, "blocked_unknown", "MODEL_RESULT_UNKNOWN")
        before = database_snapshot(value.core)[EditorialPreparationClaim.__tablename__]
        model_calls = len(value.model_calls)
        plan = plan_for(value, primary, companion)
        details = apply(value, primary, plan, proof_for(value, plan))
        with value.core.db.session.begin() as session:
            control = session.get(EditorialControl, CONTROL_ID)
            control.runtime = {**control.runtime, "oom_recovery": {
                **control.runtime["oom_recovery"], "phase": "completed"}}
        value.controller.prepare_once()
        assert len(value.model_calls) == model_calls
        value.controller.run_once()
        next_record = value.cycle._load()["records"][1]
        assert next_record["state"] == "pending" and next_record["due_at"] >= details["quarantined_at"] + 3601
        value.stamp[0] = next_record["due_at"] + 1
        value.core.publisher.mode = "browser"
        assert value.core.dispatch_tick() == 1

        def confirmed(req):
            payload = json.loads(req.content)
            calls.append(req)
            return httpx.Response(200, json={"ok": True, "result": {
                "chat": {"id": -1001234567890, "type": "channel", "username": "science_test"},
                "message_id": 103, "text": payload["text"], "entities": payload["entities"]}})

        adapter.client.close()
        adapter.client = httpx.Client(transport=httpx.MockTransport(confirmed))
        assert value.core.publish_due(platform_routes_only=True) == 1
        assert value.store.active_preparation()["id"] == claim["id"]
        assert value.store.active_preparation()["state"] == "blocked_unknown"
        assert database_snapshot(value.core)[EditorialPreparationClaim.__tablename__] == before
        assert len(calls) == 2 and len(value.model_calls) == model_calls
    finally:
        adapter.close()


def test_published_legacy_journal_keeps_native_strict_validation(reserve_controller, monkeypatch):
    from max_postiz_agent.browser_worker import _snapshot_request
    from max_postiz_agent.preapproval_retirement import _validate_journal

    value = reserve_controller
    adapter, _calls, primary, companion = delivered_pair(value, monkeypatch)
    try:
        with value.core.db.session() as session:
            d = session.get(Dispatch, primary)
            expected, presentation = _snapshot_request(value.core.settings, d.id, d.snapshot,
                                                       d.snapshot["destination"])
            journal = {"state": "confirmed", "request_id": d.id, "chat_id": expected["chat_id"],
                       "text": expected["text"], "attachment": bool(expected["attachment"]),
                       "attachment_type": expected["attachment"]["type"] if expected["attachment"] else None,
                       "before_count": 0, "started_at": d.due_at + 1,
                       "content_hash": fingerprint({**expected, **presentation}), **presentation,
                       "delivery": {"state": "confirmed", "external_id": d.external_id}}
        digest = hashlib.sha256(json.dumps(journal, sort_keys=True).encode()).hexdigest()
        telegram_journal = value.core.settings.root / "data/telegram-deliveries" / companion / "journal.json"
        plan = make_plan(value.core, primary, operation_id="legacy-fixture", fence=True, journals={
            primary: {"journal_sha256": digest, "journal_absent": False},
            companion: {"journal_sha256": hashlib.sha256(telegram_journal.read_bytes()).hexdigest(),
                        "journal_absent": False},
        })
        apply(value, primary, plan, proof_for(value, plan))
        with value.core.db.session() as session:
            d = session.get(Dispatch, primary)
            assert not validate_retained_journal(session, d, digest, journal)
            assert _validate_journal(value.core, session, primary, journal, d, raw_sha256=digest) is None
            with pytest.raises(AgentError):
                _validate_journal(value.core, session, primary, {**journal, "text": "altered"}, d, raw_sha256=digest)
            with pytest.raises(AgentError):
                validate_retained_journal(session, d, "f" * 64, journal)
    finally:
        adapter.close()

@pytest.mark.parametrize("offset,allowed", [
    (-0.000777, True), (-60, True), (60, True), (-60.001, False), (60.001, False),
])
def test_quarantine_postiz_date_precision(reserve_controller, monkeypatch, offset, allowed):
    value = reserve_controller
    adapter, _calls, primary, companion = unknown_pair(value, monkeypatch)
    try:
        with value.core.db.session.begin() as session:
            bridge = session.query(BridgePost).one()
            bridge.due_at = session.get(Dispatch, primary).due_at + offset
            bridge.error = "REMOTE_EDIT_DURING_SEND"
        if allowed:
            plan = plan_for(value, primary, companion)
            apply(value, primary, plan, proof_for(value, plan))
        else:
            before = database_snapshot(value.core)
            with pytest.raises(AgentError, match="ARTICLE_RECONCILIATION_REQUIRED"):
                plan_for(value, primary, companion)
            assert database_snapshot(value.core) == before
    finally:
        adapter.close()

@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_quarantine_preserves_rejected_telegram_companion(request, backend, monkeypatch):
    value = request.getfixturevalue(backend)
    adapter, calls, primary, companion = unknown_pair(value, monkeypatch, companion_rejected=True)
    try:
        assert len(calls) == 1
        plan = plan_for(value, primary, companion)
        details = apply(value, primary, plan, proof_for(value, plan))
        assert details["originals"] == details["retained_outcomes"]
        assert len(calls) == 1
        with value.core.db.session() as session:
            dispatch = session.get(Dispatch, companion)
            assert (dispatch.state, dispatch.error) == ("failed", "TELEGRAM_REJECTED")
            assert disposition(session, session.get(Dispatch, primary))
    finally:
        adapter.close()


@pytest.mark.parametrize("bridge_error", [False, True])
@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_quarantine_retires_old_postiz_failure_with_published_telegram(request, backend, monkeypatch, bridge_error):
    from max_postiz_agent.oom_recovery import _candidate

    value = request.getfixturevalue(backend)
    calls = []

    def telegram(request):
        calls.append(request)
        payload = json.loads(request.content)
        return httpx.Response(200, json={"ok": True, "result": {
            "chat": {"id": -1001234567890, "type": "channel", "username": "science_test"},
            "message_id": 101, "text": payload["text"], "entities": payload["entities"]}})

    def old_preflight_failure(*args):
        raise AgentError("POSTIZ_UNAVAILABLE", 503)

    adapter = configure_hourly_telegram(value, monkeypatch, telegram)
    monkeypatch.setattr("max_postiz_agent.oom_quarantine.now", lambda: value.stamp[0])
    with adapter.client:
        value.controller.prepare_once()
        value.controller.run_once()
        record = value.cycle._load()["records"][0]
        value.stamp[0] = record["due_at"] + 1
        with monkeypatch.context() as patch:
            patch.setattr(value.core, "_send", old_preflight_failure)
            assert value.core.dispatch_tick() == 0
        assert value.core.publish_due(platform_routes_only=True) == 1
        if bridge_error:
            value.posts[record["postiz_id"]]["state"] = "ERROR"
            value.core.bridge.sync(force=True)
        assert value.controller.run_once()["phase"] == "blocked"
        primary, members = _candidate(value.core)
        assert primary == record["dispatch_id"]
        companion = members[1][0]
        if bridge_error:
            post = value.posts[record["postiz_id"]]
            for key, changed in (("content", "Other article"), ("publishDate", "2030-01-01T00:00:00Z"),
                                 ("image", [{"path": "other.jpg"}]), ("group", "another-group")):
                with monkeypatch.context() as patch:
                    patch.setitem(post, key, changed)
                    with pytest.raises(AgentError, match="ARTICLE_RECONCILIATION_REQUIRED"):
                        plan_for(value, primary, companion)
        plan = plan_for(value, primary, companion)
        details = apply(value, primary, plan, proof_for(value, plan))
        assert details["originals"] == details["retained_outcomes"]
        assert details["permanent_no_retry"]
        assert _candidate(value.core) is None
        assert len(calls) == 1
        with value.core.db.session() as session:
            assert session.get(PublicationSlot, plan["slot_id"]).state == "missed"
        assert apply(value, primary, plan, proof_for(value, plan)) == details
        with value.core.db.session.begin() as session:
            control = session.get(EditorialControl, CONTROL_ID)
            control.runtime = {**control.runtime, "oom_recovery": {
                **control.runtime["oom_recovery"], "phase": "completed"}}
        second = {**value.article, "url": "https://science.example.org/article/after-postiz-error/",
                  "original": value.article["original"] + " The study opens new possibilities."}
        value.controller.selector = lambda *_args, **kwargs: (
            copy.deepcopy(second) if len(kwargs["ledger"]["records"]) == 1 else None)
        value.controller.prepare_once()
        value.controller.run_once()
        following = value.cycle._load()["records"][1]
        assert following["due_at"] >= details["quarantined_at"] + 3600
        value.stamp[0] = following["due_at"] + 1
        value.core.publisher.mode = "browser"
        assert value.core.dispatch_tick() == 1
        assert value.core.publish_due(platform_routes_only=True) == 1
        with value.core.db.session() as session:
            assert session.get(Dispatch, primary).attempts == session.get(Dispatch, companion).attempts == 1
            assert session.query(Dispatch).filter_by(state="published").count() == 3
