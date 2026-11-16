"""A durable no-retry disposition is shared by preparation and read-only checks."""
import copy

import pytest
from sqlalchemy import text

from max_postiz_agent import __version__
from max_postiz_agent.config import AgentError
from max_postiz_agent.db import Audit
from max_postiz_agent.hub_models import Dispatch, DispatchAttempt, Target
from max_postiz_agent.server_models import EditorialPreparationClaim
from max_postiz_agent.telegram_unknown import quarantine, disposition, audit_id
from test_completed_review_quarantine import configure, raw_files, complete as complete, close
from test_hourly_reserve_controller import (
    reserve_controller as reserve_controller,
    postgres_reserve as postgres_reserve,
    returned_unknown_pair,
)
from test_readback_observation import readback as readback
from test_reserve_cancelled_slot_recovery import database_snapshot

pytest_plugins = ["test_automatic_policy"]


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
@pytest.mark.parametrize("previous_error", [None, "ARTICLE_COMPLETED_REVIEW_NOT_SAFE"])
def test_completed_refusal_after_quarantined_telegram_resumes_without_model_replay(
    request, backend, previous_error, monkeypatch,
):
    value = request.getfixturevalue(backend)
    adapter, sends, ident = returned_unknown_pair(value, monkeypatch)
    try:
        quarantine(value.core, ident)
        configure(value, monkeypatch)
        claim = value.store.begin_preparation()
        article = {**value.article, "url": "https://science.example.org/article/refused-next/",
                   "original": value.article["original"] + " The study opens new possibilities."}
        with pytest.raises(AgentError, match="ARTICLE_QUALITY_REJECTED"):
            value.cycle.prepare(article, reserve_claim=claim)
        record = copy.deepcopy(value.cycle._load()["records"][-1])
        if previous_error:
            with value.core.db.session.begin() as session:
                row = session.get(EditorialPreparationClaim, claim["id"])
                row.state, row.error = "blocked_unknown", previous_error
        before, files, calls = database_snapshot(value.core), raw_files(value), list(value.reviewer_calls)
        result = value.store.quarantine_completed_review(claim, record["id"], cycle=value.cycle)
        assert result["state"] == "cancelled" and value.store.active_preparation() is None
        after = database_snapshot(value.core)
        assert {table for table in before if before[table] != after[table]} == {
            "editorial_article_ledger", "editorial_preparation_claims", "audit_events"}
        assert raw_files(value) == files and value.reviewer_calls == calls and len(sends) == 1
        with value.core.db.session() as session:
            old = session.get(Dispatch, ident)
            assert old.state == "unknown" and old.attempts == 1 and disposition(session, old)
    finally:
        adapter.close()


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
@pytest.mark.parametrize("damage", ["missing_audit", "tampered_audit", "owner", "lease", "missing_attempt"])
def test_readback_rejects_incomplete_quarantine_and_active_sender(
    request, backend, damage, monkeypatch, readback,
):
    value = request.getfixturevalue(backend)
    adapter, sends, ident = returned_unknown_pair(value, monkeypatch)
    try:
        quarantine(value.core, ident)
        with value.core.db.session.begin() as session:
            old = session.get(Dispatch, ident)
            audit = session.get(Audit, audit_id(ident))
            if damage == "missing_audit":
                session.delete(audit)
            elif damage == "tampered_audit":
                audit.details = {**audit.details, "proof_hash": "0" * 64}
            elif damage == "owner":
                old.owner = "active-sender"
            elif damage == "lease":
                old.lease_until = value.stamp[0] - 1
            else:
                session.delete(session.query(DispatchAttempt).filter_by(dispatch_id=ident).one())
        readback.load_verified_application(__version__)
        before = database_snapshot(value.core)
        with value.core.db.session() as session:
            with pytest.raises(ValueError, match="EXTERNAL_OPERATIONS_NOT_CLEAR"):
                readback.publication_window(session, value.cycle._load(), "another-record",
                                            value.core.settings, allow_known_future=False)
        assert database_snapshot(value.core) == before and len(sends) == 1
    finally:
        adapter.close()


def test_retry_marker_alone_cannot_release_unproven_model_result(complete):
    value = complete
    with value.core.db.session.begin() as session:
        row = session.get(EditorialPreparationClaim, value.claim["id"])
        row.state, row.error = "blocked_unknown", "ARTICLE_COMPLETED_REVIEW_NOT_SAFE"
    path = value.core.settings.root / value.record["quality_trace"]
    path.write_text("{}\n", encoding="utf-8")
    before = database_snapshot(value.core)
    calls = list(value.reviewer_calls)
    with pytest.raises(AgentError, match="ARTICLE_COMPLETED_REVIEW_NOT_SAFE"):
        close(value)
    assert database_snapshot(value.core) == before and value.reviewer_calls == calls


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_quarantine_does_not_hide_a_future_pair_or_relax_its_send_guard(
    request, backend, monkeypatch, readback,
):
    value = request.getfixturevalue(backend)
    adapter, sends, ident = returned_unknown_pair(value, monkeypatch)
    try:
        quarantine(value.core, ident)
        article = {**value.article, "url": "https://science.example.org/article/after-quarantine/",
                   "original": value.article["original"] + " The study opens new possibilities."}
        value.controller.selector = lambda *_args, **kwargs: (
            copy.deepcopy(article) if len(kwargs["ledger"]["records"]) == 1 else None)
        value.controller.prepare_once()
        value.controller.run_once()
        ledger = value.cycle._load()
        slot = value.store.status()["active"][0]
        readback.load_verified_application(__version__)
        # Exact MAX evidence has separate tests; this exercises only the dispatch window.
        monkeypatch.setattr(readback, "exact_publication", lambda *_, **__: {"slot_id": slot["id"]})
        with value.core.db.session() as session:
            for target in session.query(Target).filter(Target.id != "telegram"):
                target.paused = True
            future = readback.publication_window(session, ledger, "older", value.core.settings,
                                                allow_known_future=True)
            companion = session.get(Dispatch, future["telegram_dispatch_id"])
            assert companion.id != ident and companion.attempts == 0
            companion.state = "sending"
            with pytest.raises(ValueError, match="EXTERNAL_OPERATIONS_NOT_CLEAR"):
                readback.publication_window(session, ledger, "older", value.core.settings,
                                            allow_known_future=True)
        assert len(sends) == 1
    finally:
        adapter.close()


@pytest.mark.parametrize("backend", ["reserve_controller", "postgres_reserve"])
def test_readback_accepts_valid_quarantine_in_read_only_transaction(
    request, backend, monkeypatch, readback,
):
    value = request.getfixturevalue(backend)
    adapter, sends, ident = returned_unknown_pair(value, monkeypatch)
    try:
        quarantine(value.core, ident)
        readback.load_verified_application(__version__)
        before = database_snapshot(value.core)
        with value.core.db.session() as session:
            if session.bind.dialect.name == "postgresql":
                session.execute(text("SET TRANSACTION READ ONLY"))
            assert readback.publication_window(session, value.cycle._load(), "another-record",
                                               value.core.settings, allow_known_future=False) is None
        assert database_snapshot(value.core) == before and len(sends) == 1
    finally:
        adapter.close()
