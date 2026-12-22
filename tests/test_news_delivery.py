"""NEWS RU — изолированные адресаты и независимое чтение Telegram."""

from html import escape

import pytest

from max_postiz_agent.config import AgentError
from max_postiz_agent.hub_models import Dispatch, DispatchAttempt
from max_postiz_agent.news_delivery import dispatch_independently, dispatch_state, verify_telegram
from max_postiz_agent.telegram_publisher import telegram_message_text
from test_four_platform_hub import four_hub as four_hub
from test_hub import approve, variants

pytest_plugins = ["test_four_platform_hub"]


@pytest.mark.parametrize("order", [("telegram", "max"), ("max", "telegram")])
@pytest.mark.parametrize("outcome", ["lost", "unverified", "crash"])
def test_restart_is_scoped(order, outcome):
    calls = []
    states = dict.fromkeys(order, "pending")

    def send(k):
        calls.append(k)
        states[k] = "sending"
        if k == order[0]:
            if outcome == "lost":
                states[k] = "unknown"
                raise TimeoutError
            if outcome == "crash":
                raise SystemExit
        states[k] = "published"

    def check(k):
        return k != order[0]

    def run():
        return dispatch_independently(order, states.__getitem__, send, check)

    if outcome == "crash":
        with pytest.raises(SystemExit):
            run()
    else:
        assert run()[order[1]] == "verified"
    assert run()[order[0]] in {"unknown", "sending", "unverified"}
    assert calls == list(order)


def test_public_read_requires_exact_post_and_is_idempotent(four_hub, monkeypatch):
    core = four_hub
    ident = approve(core, variants(core)["telegram"])
    with core.db.session.begin() as s:
        row = s.get(Dispatch, ident)
        row.state = "published"
        row.attempts = 1
        row.external_id = "2"
        row.permalink = "https://t.me/fixture_channel/2"
        s.add(DispatchAttempt(dispatch_id=ident, result="published"))
        body = telegram_message_text(row.snapshot["title"], row.snapshot["body"])
        pin = row.snapshot_hash
    html = (
        '<div class="tgme_widget_message" data-post="fixture_channel/2"><div class="tgme_widget_message_text">'
        + escape(body).replace(chr(10), "<br>")
        + '</div><time datetime="2026-12-19T08:15:04+00:00"></time></div>'
    )
    for bad in (
        html + html,
        html.replace("/2", "/3"),
        html.replace("fixture_channel", "other_channel"),
        html.replace("</div>", "!</div>"),
    ):
        monkeypatch.setattr(
            "max_postiz_agent.news_delivery._widget", lambda url, proxy, bad=bad: bad.encode()
        )
        with pytest.raises(AgentError):
            verify_telegram(core, ident, pin, "telegram", "-1001234567890", "fixture_channel")
    with core.db.session() as s:
        assert not s.get(Dispatch, ident).verified
    monkeypatch.setattr("max_postiz_agent.news_delivery._widget", lambda url, proxy: html.encode())
    for _ in range(2):
        assert verify_telegram(core, ident, pin, "telegram", "-1001234567890", "fixture_channel")
    with core.db.session() as s:
        assert s.get(Dispatch, ident).verified
        assert s.get(Dispatch, ident).attempts == 1
    assert not core.fixture_publishers["telegram"].publications


def test_pending_with_prior_attempt_is_never_sent(four_hub):
    core = four_hub
    ident = approve(core, variants(core)["telegram"])
    with core.db.session.begin() as s:
        row = s.get(Dispatch, ident)
        pin = row.snapshot_hash
        s.add(DispatchAttempt(dispatch_id=ident, result="unknown"))
    result = dispatch_independently(
        [ident],
        lambda k: dispatch_state(core, k, pin, "telegram"),
        lambda k: pytest.fail("send"),
        lambda k: pytest.fail("read"),
    )
    assert result[ident] == "reconciliation_required"


@pytest.mark.parametrize("order", [("telegram", "max"), ("max", "telegram")])
@pytest.mark.parametrize("first_result", ["confirmed", "unknown"])
def test_scoped_hub_restart(four_hub, monkeypatch, order, first_result):
    from contextlib import contextmanager
    from max_postiz_agent import news_send_admission
    from max_postiz_agent.adapters import Delivery
    from max_postiz_agent.news_dispatch_worker import target_scope
    from test_news_dispatch_worker import (
        _max_browser_binding,
        _ensure_running_control,
        _approved_hash,
    )

    core = four_hub
    _ensure_running_control(core)
    _max_browser_binding(core)
    core.sync_targets()
    for key in order:
        core.pause_target(key, False, actor="owner")
    from pathlib import Path

    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "multifunctional-platform" / "profiles")
    )
    core.editorial_leader_proof, core.editorial_leader_check = object(), lambda: None
    ids = variants(core)
    jobs = {k: approve(core, ids[k]) for k in order}
    with core.db.session() as db:
        pins = {k: db.get(Dispatch, jobs[k]).snapshot_hash for k in order}
    scopes = {
        k: target_scope(
            core,
            k,
            _approved_hash(core, k),
            core.dispatch_database_identity_sha256(),
            max_browser=k == "max",
            dispatch_id=jobs[k],
        )
        for k in order
    }
    seen = []
    monkeypatch.setenv("EDITORIAL_STORAGE_ADMISSION_MODE", "required")
    monkeypatch.setenv("EDITORIAL_PROFILE", "news")
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "news-fixture")

    @contextmanager
    def admission():
        yield {
            "operation": "new_send",
            "profile": "news",
            "instance_id": "news-fixture",
            "allowed": True,
            "state": "allowed",
            "reason_code": "STORAGE_ADMISSION_ALLOWED",
            "policy_id": "policy",
            "policy_revision": 1,
            "policy_sha256": "a" * 64,
            "snapshot_sha256": "b" * 64,
            "ready_sha256": "c" * 64,
        }

    def send(d, t, *, stop_requested=None):
        seen.append(t.id)
        return Delivery(
            first_result if t.id == order[0] else "confirmed", "fixture", verified=t.id == order[1]
        )

    def read(k):
        assert seen == list(order)
        if k == order[0]:
            raise TimeoutError
        return True

    monkeypatch.setattr(news_send_admission, "locked_new_send_admission", admission)
    monkeypatch.setattr(core, "_send", send)
    from max_postiz_agent.news_delivery import run_news_dispatches

    by_id = {jobs[k]: k for k in order}
    for _ in range(2):
        result = run_news_dispatches(
            core,
            {jobs[k]: (pins[k], k) for k in order},
            lambda ident: core.publish_due(target_scope=scopes[by_id[ident]]),
            lambda ident, pin, target: read(target),
        )
        assert result[jobs[order[1]]] == "verified", result
        assert result[jobs[order[0]]] == (
            "unknown" if first_result == "unknown" else "reconciliation_required"
        )
    assert seen == list(order)
    with core.db.session() as db:
        assert all(db.get(Dispatch, key).attempts == 1 for key in jobs.values())
