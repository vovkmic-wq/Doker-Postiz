"""Read-only context for independently replaying a profile artifact and its native draft."""

import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

import psycopg
from sqlalchemy import text
from sqlalchemy.engine import make_url

from max_postiz_agent.config import Settings, fingerprint
from max_postiz_agent.db import Database, Material
from registry import get_current_profile
from soak_inbox import draft_pin, require_editorial_readiness


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode()).hexdigest()


def parser_for(profile, locators=(), paths=()):
    parser = argparse.ArgumentParser(description=f"Replay persisted {profile} preparation evidence.")
    for name in ("start", "instance", "profile-revision", "draft-id", *locators):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--hour", required=True, type=int, choices=range(72))
    for name in ("control-dsn-file", "hub-dsn-file", "settings-root", *paths):
        parser.add_argument("--" + name, required=True, type=Path)
    return parser


@contextmanager
def stores(args, profile, *names):
    start = datetime.fromisoformat(args.start.replace("Z", "+00:00"))
    if start.tzinfo is None or start.utcoffset().total_seconds() or start.microsecond:
        raise ValueError("SOAK_INTERVAL_INVALID")
    start_epoch = int(start.timestamp()) + 3600 * args.hour
    settings = Settings.load(args.settings_root)
    uri = make_url(args.hub_dsn_file.read_text().strip())
    if uri.get_backend_name() != "postgresql" or not (uri.database or "").endswith(("_fixture", "_test")):
        raise ValueError("SOAK_DATABASE_NOT_DISPOSABLE")
    with ExitStack() as stack:
        dbs = {}
        for name in ("control", *names):
            dsn = getattr(args, name + "_dsn_file").read_text().strip()
            db = stack.enter_context(psycopg.connect(dsn, connect_timeout=5,
                options="-c default_transaction_read_only=on -c statement_timeout=15000"))
            if not db.info.dbname.endswith(("_fixture", "_test")) or db.info.dbname == uri.database:
                raise ValueError("SOAK_DATABASE_NOT_DISPOSABLE")
            dbs[name] = db
        record = get_current_profile(dbs["control"], args.instance)
        if (not record or record["revision"] != args.profile_revision or record["config"]["profile"] != profile
                or record["config"]["instance_id"] != args.instance):
            raise ValueError("SOAK_PROFILE_REVISION_MISMATCH")
        hub = Database(settings, uri.set(drivername="postgresql+psycopg").render_as_string(hide_password=False))
        stack.callback(hub.engine.dispose)
        session = stack.enter_context(hub.session())
        session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        pin = draft_pin(session, args.draft_id, config_id=settings.hash)
        ids = pin["draft"]["source_ids"]
        if len(ids) != 1:
            raise ValueError("SOAK_DRAFT_MATERIAL_AMBIGUOUS")
        material = session.get(Material, ids[0])
        if (material is None or material.story_id != pin["story_id"]
                or material.text_hash != fingerprint(" ".join(material.text.casefold().split()))):
            raise ValueError("SOAK_DRAFT_MATERIAL_MISMATCH")
        yield dbs, record, settings, pin, material, start_epoch


def check_window(value, epoch):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError("SOAK_TIMESTAMP_WITHOUT_TIMEZONE")
        value = value.astimezone(timezone.utc).timestamp()
    if not epoch <= value < epoch + 3600:
        raise ValueError("SOAK_EVIDENCE_OUTSIDE_HOUR")


def result(args, profile, pin, material, evidence):
    require_editorial_readiness(pin)
    return {"profile": profile, "instance_id": args.instance, "profile_revision": args.profile_revision,
            "hour": args.hour, "draft_id": args.draft_id, "draft_revision": pin["draft_revision"],
            "draft_content_sha256": pin["draft_content_sha256"], "story_id": pin["story_id"],
            "material_id": material.id, "evidence_sha256": digest(evidence)}


def matches_document(material, pin, body):
    """Allow the original 0.15.28 editor's exact title and source citation wrapper."""
    wrapped = material.title + "\n\n" + body + "\n\nИсточник: " + material.url
    return (material.text == body and pin["draft"]["title"] == material.title
            and pin["draft"]["body"] in (body, wrapped))
