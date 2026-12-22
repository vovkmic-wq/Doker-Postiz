"""NEWS: независимый запуск уже согласованных заданий и чтение публичного Telegram."""

import hashlib
import re
from datetime import datetime

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select

from .config import AgentError, fingerprint
from .hub_models import Dispatch, DispatchAttempt, TargetApproval
from .telegram_publisher import telegram_message_text


def dispatch_state(core, ident, pin, target):
    """После рестарта только нетронутое задание может дойти до отправителя."""
    with core.db.session() as s:
        row = s.get(Dispatch, ident)
        if not row or row.snapshot_hash != pin or row.snapshot.get("target_id") != target:
            raise AgentError("NEWS_DISPATCH_BINDING_CHANGED", 409)
        if row.state == "pending" and (
            row.owner
            or row.lease_until
            or row.attempts
            or row.external_id
            or row.permalink
            or row.verified
            or row.error
            or s.scalar(
                select(DispatchAttempt.id).where(DispatchAttempt.dispatch_id == ident).limit(1)
            )
        ):
            return "reconciliation_required"
        return row.state


def dispatch_independently(jobs, state, send_once, readback):
    """Каждый отправитель сам проверяет паузу, допуск, привязку и захватывает задание."""
    results = {}
    for job in dict.fromkeys(jobs):
        try:
            status = state(job)
            if status == "pending":
                send_once(job)
                status = state(job)
            results[job] = status
        except Exception:
            # Ответ мог потеряться после внешнего эффекта. Никаких повторов здесь.
            results[job] = "reconciliation_required"
    # Чтение внешних каналов может задержаться. Сначала обслуживаем все адреса.
    for job, status in results.items():
        if status == "published":
            try:
                results[job] = "verified" if readback(job) else "unverified"
            except Exception:
                results[job] = "reconciliation_required"
    return results


def run_news_dispatches(core, jobs, launch, readback):
    """jobs maps exact dispatch IDs to (snapshot hash, target ID), in launch order.

    launch starts the existing scoped worker for one ID. It must not batch destinations.
    Re-read the same pinned row after each call, including after public readback.
    """
    frozen = dict(jobs)

    def state(ident):
        pin, target = frozen[ident]
        return dispatch_state(core, ident, pin, target)

    def verify(ident):
        pin, target = frozen[ident]
        with core.db.session() as s:
            row = s.get(Dispatch, ident)
            if row.snapshot_hash != pin or row.snapshot.get("target_id") != target:
                raise AgentError("NEWS_DISPATCH_BINDING_CHANGED", 409)
            needs_read = not row.verified
        if needs_read:
            readback(ident, pin, target)
        with core.db.session() as s:
            row = s.get(Dispatch, ident)
            return (
                row.state == "published"
                and row.snapshot_hash == pin
                and row.snapshot.get("target_id") == target
                and row.verified
            )

    return dispatch_independently(frozen, state, launch, verify)


def _widget(url, proxy=None):
    with httpx.Client(proxy=proxy, timeout=12, trust_env=False, follow_redirects=False) as client:
        with client.stream("GET", url + "?embed=1&mode=tme") as r:
            if (
                r.status_code != 200
                or r.headers.get("content-type", "").split(";")[0] != "text/html"
            ):
                raise AgentError("TELEGRAM_READBACK_UNAVAILABLE", 409)
            raw = bytearray()
            for chunk in r.iter_bytes(65536):
                raw.extend(chunk)
                if len(raw) > 2097152:
                    raise AgentError("TELEGRAM_READBACK_TOO_LARGE", 409)
            return bytes(raw)


def _identity(s, ident, pin, target, destination, handle):
    d = s.scalar(select(Dispatch).where(Dispatch.id == ident).with_for_update())
    if not d or d.state != "published" or not re.fullmatch("[1-9][0-9]{0,18}", d.external_id or ""):
        raise AgentError("TELEGRAM_READBACK_NOT_PUBLISHED", 409)
    path = handle + "/" + d.external_id
    snap = d.snapshot
    a = s.get(TargetApproval, d.approval_id, with_for_update=True)
    if (
        not re.fullmatch("[A-Za-z][A-Za-z0-9_]{4,31}", handle)
        or d.permalink != "https://t.me/" + path
        or snap.get("media")
        or snap.get("route") != "telegram_api"
        or snap.get("platform") != "telegram"
        or snap.get("destination") != destination
        or snap.get("target_id") != target
        or not a
        or a.revoked
        or a.scheduled_at != d.due_at
        or d.attempts != 1
        or snap.get("variant_id") != d.variant_id
        or snap.get("revision") != d.revision
        or a.variant_id != d.variant_id
        or a.revision != d.revision
        or a.snapshot_hash != pin
        or d.snapshot_hash != pin
        or fingerprint({"content": snap, "due_at": d.due_at}) != pin
        or d.owner
        or d.lease_until
        or d.error
        or not s.scalar(
            select(DispatchAttempt.id)
            .where(DispatchAttempt.dispatch_id == ident, DispatchAttempt.result == "published")
            .limit(1)
        )
    ):
        raise AgentError("TELEGRAM_READBACK_BINDING_INVALID", 409)
    return d, (path, d.permalink, telegram_message_text(snap["title"], snap["body"]))


def verify_telegram(core, ident, pin, target, destination, handle, *, proxy=None):
    """Только уже доставленный одиночный текст. Сетевой запрос вне транзакции."""
    args = (ident, pin, target, destination, handle)
    with core.db.session() as s:
        row, expected = _identity(s, *args)
        if row.verified:
            return True
    path, url, body = expected
    raw = _widget(url, proxy)
    soup = BeautifulSoup(raw.decode("utf8"), "html.parser")
    posts = soup.select(".tgme_widget_message[data-post]")
    if len(posts) != 1 or posts[0]["data-post"] != path:
        raise AgentError("TELEGRAM_READBACK_POST_MISMATCH", 409)
    texts = posts[0].select(".tgme_widget_message_text")
    times = posts[0].select("time[datetime]")
    if len(texts) != 1 or len(times) != 1:
        raise AgentError("TELEGRAM_READBACK_INCOMPLETE", 409)
    stamp = datetime.fromisoformat(times[0]["datetime"])
    for br in texts[0].select("br"):
        br.replace_with(chr(10))
    if texts[0].get_text() != body or stamp.tzinfo is None:
        raise AgentError("TELEGRAM_READBACK_TEXT_MISMATCH", 409)
    with core.db.session.begin() as s:
        row, current = _identity(s, *args)
        if current != expected:
            raise AgentError("TELEGRAM_READBACK_CHANGED", 409)
        if not row.verified:
            row.verified = True
            core.db.audit(
                s,
                "platform_transport",
                "telegram_public_readback",
                ident,
                snapshot_hash=pin,
                permalink=url,
                published_at=stamp.isoformat(),
                response_sha256=hashlib.sha256(raw).hexdigest(),
                text_sha256=hashlib.sha256(body.encode()).hexdigest(),
            )
    return True
