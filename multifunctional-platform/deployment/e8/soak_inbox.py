"""Offline MAX and Telegram endpoint substitutes for an isolated E8 HubService."""

from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

from max_postiz_agent.adapters import Delivery
from max_postiz_agent.config import inside


def media_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class Inbox:
    def __init__(self, path, destination, *, existing=False):
        self.path = Path(path)
        self.destination = destination
        if existing:
            if not self.path.is_file() or self.path.is_symlink():
                raise ValueError("SOAK_EXISTING_INBOX_REQUIRED")
            with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True)) as db:
                db.execute("SELECT id,request_id,destination,body,media,received FROM messages LIMIT 0")
            return
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS messages (id TEXT PRIMARY KEY, request_id TEXT, "
                       "destination TEXT NOT NULL, body TEXT NOT NULL, media TEXT NOT NULL, received REAL NOT NULL)")
            db.commit()

    def receive(self, destination, body, media, request_id):
        if destination != self.destination:
            raise ValueError("SOAK_DESTINATION_MISMATCH")
        ident = str(uuid4())
        # Store every call, including repeats, so duplicate sends cannot be hidden by the sink.
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("INSERT INTO messages VALUES (?,?,?,?,?,?)",
                       (ident, request_id, destination, body, json.dumps(media), time.time()))
            db.commit()
        return Delivery("confirmed", ident, verified=False, evidence={"fixture": True, "synthetic": True})

    def read(self, ident):
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT request_id,destination,body,media FROM messages WHERE id=?", (ident,)).fetchone()
        if not row:
            raise ValueError("SOAK_MESSAGE_MISSING")
        return {"request_id": row[0], "destination": row[1], "body": row[2], "media": json.loads(row[3])}

    def count(self):
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute("SELECT count(*) FROM messages").fetchone()[0]


class FixtureMAX:
    mode = "fixture"

    def __init__(self, inbox):
        self.inbox = inbox

    def upload_image(self, path):
        return media_hash(path)

    def upload_video(self, path):
        return media_hash(path)

    def publish(self, destination, body, attachment=None, request_id=None):
        return self.inbox.receive(destination, body, [attachment] if attachment else [], request_id)

    def close(self):
        pass


class FixtureTelegram:
    mode = "fixture"

    def __init__(self, inbox, root):
        self.inbox = inbox
        self.root = root

    def validate(self, destination, snapshot):
        if (self.inbox.destination != destination or destination != snapshot.get("destination")
                or snapshot.get("platform") != "telegram" or snapshot.get("route") != "telegram_api"):
            raise ValueError("SOAK_ROUTE_INVALID")
        return {"fixture": True, "preflight_only": True}

    def publish(self, destination, snapshot, request_id, *, authorize):
        self.validate(destination, snapshot)
        media = [media_hash(inside(self.root, m["path"])) for m in snapshot["media"]]
        if media != [m["sha256"] for m in snapshot["media"]]:
            raise ValueError("SOAK_MEDIA_CHANGED")
        authorize()
        return self.inbox.receive(destination, snapshot["body"], media, request_id)

    def close(self):
        pass


def draft_pin(session, draft_id, *, config_id=None):
    from sqlalchemy import select
    from max_postiz_agent.config import fingerprint
    from max_postiz_agent.db import Draft, DraftRevision

    draft = session.get(Draft, draft_id)
    if draft is None:
        raise ValueError("SOAK_DRAFT_NOT_FOUND")
    revision = session.scalars(select(DraftRevision).where(
        DraftRevision.draft_id == draft.id, DraftRevision.revision == draft.revision)).one()
    if revision.payload != draft.current or revision.config_id != draft.config_id:
        raise ValueError("SOAK_DRAFT_HISTORY_MISMATCH")
    if config_id is not None and draft.config_id != config_id:
        raise ValueError("SOAK_DRAFT_CONFIG_MISMATCH")
    return {"draft_id":draft.id, "draft_revision":draft.revision, "draft_content_sha256":fingerprint(draft.current),
            "story_id":draft.story_id, "draft":draft.current, "draft_state":draft.state}


def require_editorial_readiness(pin):
    if (pin["draft_state"] not in {"review_pending", "approved"} or pin["draft"].get("decision") != "accept"
            or pin["draft"].get("checks") != []):
        raise ValueError("SOAK_EDITORIAL_REVIEW_REQUIRED")


def dispatch_prepared(hub, draft_id, inboxes, *, expected_revision=None, expected_content_sha256=None, expected_media_sha256=None):
    """Run the native exact-approval and due paths for one newly prepared fixture draft."""
    from importlib.metadata import version
    from max_postiz_agent.config import fingerprint
    from max_postiz_agent.db import now
    from max_postiz_agent.hub_models import Dispatch, Target, Variant
    from sqlalchemy import select

    if version("max-postiz-agent") != "0.15.28":
        raise ValueError("SOAK_VERSION_MISMATCH")
    if not isinstance(hub.publisher, FixtureMAX) or hub.publisher.inbox is not inboxes["max"]:
        raise ValueError("SOAK_MAX_INBOX_REQUIRED")
    telegram = hub.routes.injected.get("telegram")
    if not isinstance(telegram, FixtureTelegram) or telegram.inbox is not inboxes["telegram"]:
        raise ValueError("SOAK_TELEGRAM_INBOX_REQUIRED")
    with hub.db.session() as session:
        targets = {row.id: row for row in session.scalars(select(Target))}
        if set(targets) != {"max", "telegram"}:
            raise ValueError("SOAK_TARGETS_MISMATCH")
        for name, target in targets.items():
            if (target.platform != name or target.destination != inboxes[name].destination
                    or target.route not in ({"max_browser", "max_api"} if name == "max" else {"telegram_api"})):
                raise ValueError("SOAK_TARGETS_MISMATCH")
        unresolved = session.scalar(select(Dispatch.id).where(Dispatch.state.notin_(("published", "cancelled"))).limit(1))
        if unresolved:
            raise ValueError("SOAK_DISPATCH_RECONCILIATION_REQUIRED")
        prior_dispatch = session.scalar(
            select(Dispatch.id).join(Variant, Variant.id == Dispatch.variant_id)
            .where(Variant.draft_id == draft_id).limit(1)
        )
        if prior_dispatch:
            raise ValueError("SOAK_DRAFT_ALREADY_USED")
    def verified_pin(session):
        pin = draft_pin(session, draft_id, config_id=hub.settings.hash)
        if expected_revision is not None or expected_content_sha256 is not None:
            if pin["draft_revision"] != expected_revision or pin["draft_content_sha256"] != expected_content_sha256:
                raise ValueError("SOAK_DRAFT_CHANGED_AFTER_VERIFICATION")
            require_editorial_readiness(pin)
        return pin

    with hub.db.session() as session:
        verified_pin(session)
    variants = hub.make_variants(draft_id)
    requests = {}
    snapshots = {}
    with hub.db.session() as session:
        if len(variants) != 2 or session.scalar(select(Dispatch.id).where(Dispatch.variant_id.in_(variants)).limit(1)):
            raise ValueError("SOAK_DRAFT_ALREADY_USED")
        pin = verified_pin(session)
        for ident in variants:
            variant = session.get(Variant, ident)
            if (variant.source_revision != pin["draft_revision"] or variant.title != pin["draft"].get("title", "")
                    or variant.body != pin["draft"]["body"]
                    or {s["id"] for s in variant.sources} != set(pin["draft"]["source_ids"])):
                raise ValueError("SOAK_VARIANT_DIFFERS_FROM_VERIFIED_DRAFT")
            frozen = hub.snapshot(variant, session.get(Target, variant.target_id))
            if expected_media_sha256 is not None and [m["sha256"] for m in frozen["media"]] != [expected_media_sha256]:
                raise ValueError("SOAK_VARIANT_MEDIA_DIFFERS_FROM_VERIFIED_ASSET")
            snapshots[variant.target_id] = (ident, variant.revision, frozen)
    counts = {name: inbox.count() for name, inbox in inboxes.items()}
    due = now() - 1
    for name, (ident, revision, frozen) in snapshots.items():
        requests[name] = hub.approve_variant(ident, revision, fingerprint(frozen), due, actor="synthetic-soak")
    delivered = hub.publish_due()
    if delivered != 2 or hub.publish_due() != 0:
        raise ValueError("SOAK_DISPATCH_COUNT_MISMATCH")
    result = {}
    with hub.db.session() as session:
        for name, ident in requests.items():
            row = session.get(Dispatch, ident)
            body = row.snapshot["body"]
            media = [m["sha256"] for m in row.snapshot["media"]]
            actual = inboxes[name].read(row.external_id)
            if (row.state != "published" or row.attempts != 1 or row.snapshot != snapshots[name][2]
                    or actual["destination"] != row.snapshot["destination"] or actual["body"] != body
                    or actual["media"] != media or (name == "telegram" and actual["request_id"] != ident)
                    or inboxes[name].count() != counts[name] + 1):
                raise ValueError("SOAK_INDEPENDENT_READBACK_FAILED")
            result[name] = {"dispatch_id": ident, "revision": row.revision, "snapshot_hash": row.snapshot_hash,
                            "message_id": row.external_id, "body_sha256": hashlib.sha256(body.encode()).hexdigest(),
                            "media_sha256": media, "attempts": row.attempts, "synthetic_readback": True}
    return result
