import json
from datetime import datetime, timezone
from html import escape

import pytest
from sqlalchemy import select

from max_postiz_agent import news_max_readback as readback
from max_postiz_agent.config import AgentError
from max_postiz_agent.db import Audit, now
from max_postiz_agent.hub_models import Dispatch, DispatchAttempt, TargetApproval, Variant
from test_four_platform_hub import four_hub as four_hub
from test_hub import approve, variants
from test_news_dispatch_worker import _max_browser_binding

pytest_plugins = ["test_four_platform_hub"]
URL = "https://max.ru/fixture_channel/Abcd-123"


def test_canonical_permalink_preserves_uint64_when_html_rounds_id():
    url = "https://max.ru/fixture_channel/AaKTxD4oayQ"
    stamp = "2026-12-20T14:04:01+00:00"
    raw = page("fixture", stamp).replace(URL.encode(), url.encode())
    for number in (b"117819011330763550", b"117819011330763556"):
        data = raw.replace(b"id:789", b"id:" + number)
        assert readback._parse(data, url, "-123", "fixture", 1797775200, 1797775500)[0] == (
            "117819011330763556"
        )
    for number in (b"117819011330763557", b"117819011330763580"):
        with pytest.raises(AgentError, match="MAX_READBACK_ID"):
            readback._parse(
                raw.replace(b"id:789", b"id:" + number),
                url,
                "-123",
                "fixture",
                1797775200,
                1797775500,
            )


def page(body, stamp):
    markup = "".join(
        '<p class="paragraph">' + escape(x).replace("\n", "<br/>") + "</p>"
        for x in body.split("\n\n")
    )
    return (
        f'<link rel="canonical" href="{URL}"><time class="date" datetime="{stamp}"></time>'
        + markup
        + '<script>linkInfo:{channel:{title:"fixture",channelId:123,isVerified:false},'
        + 'message:{id:789,link:"'
        + URL
        + '",createdAt:"'
        + stamp
        + '",updatedAt:"'
        + stamp
        + '",text:'
        + json.dumps(body, ensure_ascii=False)
        + ",markup:[]}}</script>"
    ).encode()


@pytest.fixture
def lost(four_hub, monkeypatch):
    core = four_hub
    _max_browser_binding(core)
    monkeypatch.setattr(readback, "_TARGET", "max")
    ident = approve(core, variants(core)["max"], now() - 10)
    with core.db.session.begin() as s:
        d = s.get(Dispatch, ident)
        d.state = s.get(Variant, d.variant_id).state = "unknown"
        d.attempts = 1
        s.get(TargetApproval, d.approval_id).actor = "owner"
        s.add(DispatchAttempt(dispatch_id=ident, result="unknown"))
        raw = page(
            d.snapshot["body"], datetime.fromtimestamp(d.due_at + 1, timezone.utc).isoformat()
        )
        args = (core, ident, d.snapshot_hash, "max", "-123", URL)
    return args, raw


def test_unknown_without_journal_is_confirmed_once(lost, monkeypatch):
    args, raw = lost
    core, ident = args[:2]
    reads = []
    monkeypatch.setattr(readback, "_fetch", lambda url: reads.append(url) or raw)
    for _ in range(2):
        assert readback.verify_max(*args)
    assert reads == [URL]
    with core.db.session() as s:
        d = s.get(Dispatch, ident)
        assert d.state == s.get(Variant, d.variant_id).state == "published"
        assert d.attempts == 1 and d.verified and d.external_id == "789" and d.permalink == URL
        assert sorted(s.scalars(select(DispatchAttempt.result))) == ["published", "unknown"]
        log = s.scalar(select(Audit).where(Audit.action == "route_reconcile_read_only"))
        assert log.details["evidence"]["method"] == "max_public_html"


def test_refuse_changed_evidence_and_late_revocation(lost, monkeypatch):
    args, raw = lost
    core, ident = args[:2]
    for invalid in (
        raw + raw,
        raw.replace(b"123,is", b"888,is"),
        raw.replace(b'text:"', b'text:"!'),
        raw.replace(b'paragraph">', b'paragraph">!'),
        raw.replace(b'link:"', b'link:"!'),
        page("other", "2020-01-01T10:00:00+00:00"),
    ):
        monkeypatch.setattr(readback, "_fetch", lambda url, value=invalid: value)
        with pytest.raises(AgentError):
            readback.verify_max(*args)

    def revoke(url):
        with core.db.session.begin() as s:
            s.get(TargetApproval, s.get(Dispatch, ident).approval_id).revoked = True
        return raw

    monkeypatch.setattr(readback, "_fetch", revoke)
    with pytest.raises(AgentError):
        readback.verify_max(*args)
    with core.db.session() as s:
        d = s.get(Dispatch, ident)
        assert d.state == "unknown" and not d.verified and d.attempts == 1
        assert list(s.scalars(select(DispatchAttempt.result))) == ["unknown"]


def test_reject_reused_stale_or_future_text():
    body = "Город\n\nСобытие\nИсточник"
    raw = page(body, "2026-03-01T00:00:00+00:00")
    stamp = datetime(2026, 3, 1, tzinfo=timezone.utc).timestamp()
    for due, end in ((stamp + 1, stamp + 2), (stamp - 600, stamp), (stamp - 2, stamp - 1)):
        with pytest.raises(AgentError, match="MAX_READBACK_TIME"):
            readback._parse(raw, URL, "-123", body, due, end)


def test_never_request_an_unbound_url_or_dispatch(lost, monkeypatch):
    args, _ = lost
    core, ident, pin, target, destination, url = args
    monkeypatch.setattr(readback, "_fetch", lambda *_: pytest.fail("unexpected GET"))
    for bad in (
        url.replace("max.ru/", "max.ru.evil/"),
        url.replace("max.ru/", "max.ru@evil/"),
        url + "?next=other",
        url + "/..",
    ):
        with pytest.raises(AgentError):
            readback.verify_max(*args[:-1], bad)
    with pytest.raises(AgentError):
        readback.verify_max(core, ident, "0" * 64, target, destination, url)
    with core.db.session.begin() as s:
        s.get(Dispatch, ident).lease_until = now() + 60
    with pytest.raises(AgentError):
        readback.verify_max(*args)
    with core.db.session.begin() as s:
        d = s.get(Dispatch, ident)
        d.lease_until, d.state = 0, "sending"
    with pytest.raises(AgentError):
        readback.verify_max(*args)


def test_receipt_already_bound_to_another_dispatch(lost, monkeypatch):
    args, raw = lost
    core, ident = args[:2]
    with core.db.session.begin() as s:
        d = s.get(Dispatch, ident)
        s.add(
            Dispatch(
                variant_id=d.variant_id,
                revision=d.revision,
                approval_id=d.approval_id,
                snapshot_hash="0" * 64,
                snapshot=d.snapshot,
                state="published",
                due_at=d.due_at - 3600,
                permalink=URL,
                external_id="789",
            )
        )
    monkeypatch.setattr(readback, "_fetch", lambda url: raw)
    with pytest.raises(AgentError, match="MAX_READBACK_DUPLICATE"):
        readback.verify_max(*args)
    with core.db.session() as s:
        assert s.get(Dispatch, ident).state == "unknown"
