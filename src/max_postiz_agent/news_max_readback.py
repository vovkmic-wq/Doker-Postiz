"""Reconcile a single text-only NEWS MAX dispatch from its public post, without sending."""

import base64
import hashlib
import json
import re
from datetime import datetime
from decimal import Decimal

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import or_, select

from .config import AgentError, fingerprint
from .db import now
from .hub_models import BridgePost, Dispatch, DispatchAttempt, Target, TargetApproval, Variant
from .preapproval_retirement import assert_mutable

_TARGET = "spb_news_max"


def _require(ok, reason="MAX_READBACK_BINDING_INVALID"):
    if not ok:
        raise AgentError(reason, 409)


def _fetch(url):
    with httpx.Client(timeout=12, trust_env=False, follow_redirects=False) as client:
        with client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as response:
            _require(
                response.status_code == 200
                and response.headers.get("content-type", "").split(";")[0] == "text/html"
                and response.headers.get("content-encoding", "identity") == "identity",
                "MAX_READBACK_HTTP_INVALID",
            )
            raw = bytearray()
            for block in response.iter_raw():
                _require(len(raw) + len(block) <= 1048576, "MAX_READBACK_TOO_LARGE")
                raw.extend(block)
            return bytes(raw)


# The MAX page also carries unrelated posts. Bind only the primary message, without
# evaluating JavaScript, and compare it with the independently rendered paragraphs.
_MESSAGE = re.compile(
    r"linkInfo:\{channel:\{[^{}]{0,1024}?,channelId:([1-9][0-9]{0,18}),[^{}]*\},"
    r'message:\{id:([1-9][0-9]{0,19}),link:"([^"]+)",createdAt:"([^"]+)",'
    r'updatedAt:"[^"]+",text:'
)


def _parse(raw, url, destination, body, due, first_unknown):
    doc = BeautifulSoup(raw.decode("utf8"), "html.parser")
    links = doc.select("link[rel=canonical]")
    times = doc.select("time.date[datetime]")
    _require(len(links) == len(times) == 1 and links[0].get("href") == url, "MAX_READBACK_PAGE")
    matches = [
        (script.string, m)
        for script in doc.find_all("script")
        if script.string
        for m in _MESSAGE.finditer(script.string)
    ]
    _require(len(matches) == 1, "MAX_READBACK_MESSAGE")
    script, match = matches[0]
    channel, external_id, link, created = match.groups()
    _require("-" + channel == destination and link == url, "MAX_READBACK_DESTINATION")
    slug = link.rsplit("/", 1)[-1]
    if len(slug) == 11:
        # MAX permalinks encode the exact uint64. Browser JSON may contain
        # the shortest decimal rendering of its binary64 representation.
        data = base64.urlsafe_b64decode(slug + "=")
        exact = int.from_bytes(data, "big")
        rendered_id = str(int(Decimal(repr(float(exact)))))
        _require(
            exact > 0
            and base64.urlsafe_b64encode(data).decode("ascii").rstrip("=") == slug
            and external_id in (str(exact), rendered_id),
            "MAX_READBACK_ID",
        )
        external_id = str(exact)
    text, end = json.JSONDecoder().raw_decode(script, match.end())
    _require(script.startswith(",", end) and text == body, "MAX_READBACK_TEXT")
    for br in doc.select("p.paragraph br"):
        br.replace_with("\n")
    rendered = "\n\n".join(
        p.get_text()
        for p in doc.select("p.paragraph")
        if not p.find_parent("a", class_="channel-post")
    )
    _require(rendered == body, "MAX_READBACK_RENDERED_TEXT")
    stamp = datetime.fromisoformat(created)
    visible = datetime.fromisoformat(times[0]["datetime"])
    _require(
        stamp.tzinfo
        and visible.tzinfo
        and int(stamp.timestamp()) == int(visible.timestamp())
        and due <= stamp.timestamp() < due + 600
        and stamp.timestamp() <= first_unknown,
        "MAX_READBACK_TIME",
    )
    return external_id, stamp.isoformat()


def _identity(core, s, ident, pin, target, destination, permalink):
    variant_id = s.scalar(select(Dispatch.variant_id).where(Dispatch.id == ident))
    _require(variant_id)
    variant = s.get(Variant, variant_id, with_for_update=True)
    t = s.get(Target, target, with_for_update=True)
    d = s.get(Dispatch, ident, with_for_update=True)
    _require(variant and t and d and d.variant_id == variant.id and variant.target_id == t.id)
    assert_mutable(s, variant.id)
    a = s.get(TargetApproval, d.approval_id, with_for_update=True)
    bridge = s.scalar(
        select(BridgePost).where(BridgePost.variant_id == variant.id).with_for_update()
    )
    _require(
        a
        and not a.revoked
        and a.actor == "owner"
        and a.variant_id == variant.id
        and a.revision == d.revision == variant.revision
        and a.scheduled_at == d.due_at
        and a.snapshot_hash == d.snapshot_hash == pin
        and fingerprint({"content": d.snapshot, "due_at": d.due_at}) == pin
        and core.snapshot(variant, t) == d.snapshot
        and variant.binding_hash == t.binding_hash
        and t.route == "max_browser"
        and t.platform == "max"
        and t.destination == destination
        and not d.snapshot.get("media")
        and d.snapshot.get("body")
        and (not bridge or (not bridge.mutation_owner and not bridge.mutation_until))
        and d.attempts == 1
        and d.owner is None
        and d.lease_until == 0
        and not d.error
    )
    if d.state == "published":
        _require(d.verified and d.permalink == permalink and d.external_id)
        return d, variant, None
    _require(
        d.state == variant.state == "unknown"
        and not d.verified
        and not d.external_id
        and not d.permalink
    )
    attempts = s.execute(
        select(DispatchAttempt.result, DispatchAttempt.created_at)
        .where(DispatchAttempt.dispatch_id == ident)
        .order_by(DispatchAttempt.created_at)
    ).all()
    _require(attempts and all(r.result == "unknown" for r in attempts))
    return d, variant, (d.snapshot["body"], d.due_at, attempts[0].created_at)


def verify_max(core, ident, pin, target, destination, permalink):
    """Resolve unknown only after independent TLS read and an unchanged approval."""
    _require(
        target == _TARGET
        and re.fullmatch(r"https://max\.ru/[A-Za-z0-9_]{3,64}/[A-Za-z0-9_-]{6,64}", permalink),
        "MAX_READBACK_URL",
    )
    args = (ident, pin, target, destination, permalink)
    with core.db.session() as s:
        _, _, frozen = _identity(core, s, *args)
        if frozen is None:
            return True
    raw = _fetch(permalink)
    external_id, stamp = _parse(raw, permalink, destination, *frozen)
    with core.db.session.begin() as s:
        d, variant, current = _identity(core, s, *args)
        if current is None:
            return True
        _require(current == frozen, "MAX_READBACK_CHANGED")
        other = s.scalar(
            select(Dispatch.id)
            .join(Variant, Variant.id == Dispatch.variant_id)
            .where(
                Dispatch.id != ident,
                or_(
                    Dispatch.permalink == permalink,
                    (Variant.target_id == target) & (Dispatch.external_id == external_id),
                ),
            )
            .limit(1)
        )
        _require(not other, "MAX_READBACK_DUPLICATE")
        observed = now()
        d.state = variant.state = "published"
        d.verified, d.external_id, d.permalink = True, external_id, permalink
        s.add(DispatchAttempt(dispatch_id=ident, result="published", created_at=observed))
        core.db.audit(
            s,
            "platform_transport",
            "route_reconcile_read_only",
            ident,
            snapshot_hash=pin,
            verified=True,
            result="published",
            evidence={
                "fixture": False,
                "verification": "browser_readback",
                "independent_readback": True,
                "method": "max_public_html",
                "observed_at": observed,
                "published_at": stamp,
                "permalink": permalink,
                "external_id": external_id,
                "destination": destination,
                "response_sha256": hashlib.sha256(raw).hexdigest(),
                "text_sha256": hashlib.sha256(frozen[0].encode()).hexdigest(),
            },
        )
    return True
