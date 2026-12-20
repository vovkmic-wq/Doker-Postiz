"""VM113 NEWS: exact future Go revisions under the 2026-12-20 owner mandate."""

import base64
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

ACTOR = "news_ru_auto_v1"
SINCE = 1797795178
INSTANCE = "news-ru-production-vm113"
PINS = {
    "max": "3d4f8077653c4c5c774504238a1c2271f9d48146e303052b95ec957c77bef1f6",
    "telegram": "5d6106a763dfd6b7cbc751e1a3d8c69abce946c146c08c5b4e1079aa20ec0cf8",
}
DEST = {"max": "-82060464672925", "telegram": "-1005664639980"}
DB = "4a4772aaf9930e3bcd284ef431d7f5a88ce757825a235d44b07877f7ecf6d272"
SOURCES = "4e104d838f0f6a0299dbb8f9e7739768c3be3cf82f51c7fd1205e5512bd84d44"

# No inherited approvals, pending schedules, manual variants or old stories.
CANDIDATES = """
SELECT d.id,d.current::jsonb AS draft,o.source_id,o.canonical_url AS url,o.external_id,
       c.draft_sha256,c.evidence_sha256,o.event_id,c.claim_id,c.result::jsonb AS verdict
FROM editorial_news.prepare_claims c
JOIN editorial_news.observations o USING (instance_id, observation_id)
JOIN drafts d ON d.id=c.draft_id AND d.story_id=c.story_id
JOIN draft_revisions r ON r.draft_id=d.id AND r.revision=d.revision
JOIN materials m ON m.id=c.material_id AND m.story_id=d.story_id
WHERE c.state='completed' AND c.error_code IS NULL AND c.instance_id=:instance
 AND c.created_at >= to_timestamp(:since)
 AND o.published_at BETWEEN extract(epoch FROM clock_timestamp())-6540
                         AND extract(epoch FROM clock_timestamp())
 AND o.gate_accepted AND o.gate_requested_use='summary' AND o.decision='new_event'
 AND o.source_id=m.source_id AND o.canonical_url=m.url
 AND d.state='review_pending' AND d.revision=1 AND c.draft_revision=d.revision
 AND d.scheduled_at IS NULL AND d.channel_id='main' AND NOT d.commercial
 AND d.current::text=r.payload::text AND d.config_id=r.config_id
 AND c.draft_sha256=encode(sha256(convert_to(r.payload::text,'UTF8')),'hex')
 AND c.result::jsonb->>'draft_sha256'=c.draft_sha256
 AND c.result::jsonb->>'draft_id'=d.id AND c.result::jsonb->>'draft_revision'='1'
 AND d.current::jsonb->'source_ids'=jsonb_build_array(m.id)
 AND NOT EXISTS (SELECT 1 FROM hub_variants v WHERE v.draft_id=d.id)
 AND NOT EXISTS (SELECT 1 FROM editorial_news.observations prior
    JOIN editorial_news.prepare_claims pc USING(instance_id,observation_id)
    JOIN hub_variants v ON pc.draft_id=v.draft_id
    WHERE prior.instance_id=o.instance_id AND (prior.event_id=o.event_id
       OR prior.canonical_url=o.canonical_url OR prior.text_hash=o.text_hash))
ORDER BY o.published_at DESC LIMIT 20
"""
CLEAR = """
SELECT NOT EXISTS (SELECT 1 FROM hub_dispatches WHERE state NOT IN ('cancelled','published')
 OR (state='published' AND NOT verified) OR lease_until>0 OR owner IS NOT NULL
 OR due_at>extract(epoch FROM now())-3600 AND state='published')
 AND NOT EXISTS (SELECT 1 FROM hub_dispatch_attempts WHERE created_at>extract(epoch FROM now())-3600)
 AND NOT EXISTS (SELECT 1 FROM hub_bridge_posts WHERE mutation_owner<>'' OR mutation_until>0)
 AND NOT EXISTS (SELECT 1 FROM audit_events WHERE action='target_pause'
     AND at>=:since AND actor<>:actor)
"""


def require(ok, code):
    if not ok:
        raise RuntimeError(code)


def permitted(source):
    rights = source["rights"]
    if not (
        source["enabled"] is True
        and source["id"] not in {"lenobl-47news", "spb-lo-006", "spb-lo-010"}
        and all(rights[k] is True for k in ("verified", "allow_storage", "allow_derivative"))
        and bool(re.fullmatch("sha256:[0-9a-f]{64}", rights["evidence_ref"]))
    ):
        return False
    if source["type"] == "rss":
        return True
    # Mirror the pinned Go inboxScope and facts-v1 grant. Go checks the
    # corresponding active reader, numeric channel and evidence before inference.
    origin = {"telegram": "https://t.me", "max": "https://max.ru"}.get(source["type"])
    chat = source.get("external_chat_id")
    endpoint = source["endpoint"]
    if not (
        origin
        and re.fullmatch(re.escape(origin) + "/[A-Za-z0-9_]{3,64}", endpoint)
        and isinstance(chat, str)
        and re.fullmatch("-?[1-9][0-9]{0,18}", chat)
        and -(2**63) <= int(chat) < 2**63
        and not source.get("extraction_profile")
        and source.get("article_url_policy")
        == {"origin": origin, "path_prefixes": [urlsplit(endpoint).path + "/"]}
    ):
        return False
    grant = rights.get("fact_use")
    return (
        isinstance(grant, dict)
        and grant.get("contract") == "facts-v1"
        and set(grant)
        <= {"contract", "automatic_read", "ai_processing", "original_report", "evidence_ref"}
        and all(
            grant.get(k) is True for k in ("automatic_read", "ai_processing", "original_report")
        )
        and grant.get("evidence_ref", rights["evidence_ref"]) == rights["evidence_ref"]
    )


def matches_post(source, link, message):
    """Compare the exact canonical post, not just its platform's hostname."""
    if source["type"] == "rss":
        return True
    if not isinstance(message, str) or not re.fullmatch("[1-9][0-9]{0,19}", message):
        return False
    if source["type"] == "telegram":
        slug = message
    elif source["type"] == "max" and int(message) < 2**64:
        slug = (
            base64.urlsafe_b64encode(int(message).to_bytes(8, "big")).rstrip(b"=").decode("ascii")
        )
    else:
        return False
    return link == source["endpoint"] + "/" + slug


def release_body(origin, target, title, body):
    """Mark messenger tests on the outgoing revision, before its approval hash."""
    if origin in ("telegram", "max") and not body.startswith("тест\n"):
        body = "тест\n\n" + body
    return title + "\n\n" + body if target == "max" else body


def eligible(row, sources):
    d, out = row["draft"], row["verdict"]
    route = out.get("review_route") or {}
    source = sources.get(row["source_id"])
    if (
        not source
        or not permitted(source)
        or not matches_post(source, row["url"], row.get("external_id"))
    ):
        return False
    url = urlsplit(row["url"])
    host = urlsplit(source["endpoint"]).hostname
    title, body = d["title"].strip(), d["body"]
    if not (
        out.get("state") == "ready"
        and out.get("editorial_status") in ("PASS", "WARNING")
        and out.get("quality_state") == d.get("decision") == "accept"
        and out.get("checks") == d.get("checks") == d.get("reason_codes") == []
        and route == d.get("review_route")
        and route.get("mode") in ("required", "skipped")
        and route.get("reason", "").startswith("selective-v3:")
        and d.get("language") == "ru"
        and row["event_id"]
        and re.fullmatch("[a-f0-9]{64}", row["evidence_sha256"] or "")
        and url.scheme == "https"
        and url.netloc == host
        and url.path not in ("", "/")
        and title
        and title == d["title"]
        and title not in body
        and row["url"] in body
        and len(title) + len(body) < 3400
    ):
        return False
    # Extra conditions can only narrow the pinned registry. No custom rewrites.
    if source["id"] in {"spb-lo-083", "spb-lo-084"}:
        return (
            "МЧС" in body
            and "creativecommons.org/licenses/by/4.0" in body
            and "адаптац" in body.lower()
        )
    if source["id"] == "spb-lo-023":
        return "закс.ру" in body.lower() or "zaks.ru" in body.replace(row["url"], "").lower()
    if source["id"] == "spb-lo-113":
        return "волхов" in body.lower() and "pro-volhov.ru" in body.replace(row["url"], "").lower()
    return True


def transact(core, state, conn, sources, apply):
    from sqlalchemy import text
    from max_postiz_agent.config import fingerprint
    from max_postiz_agent.server_state import target_pause_state
    from max_postiz_agent.news_dispatch_worker import target_scope
    from max_postiz_agent.hub_models import Dispatch
    from storage_admission import check_storage_admission

    args = {"actor": ACTOR, "since": SINCE, "instance": INSTANCE}
    conn.execute(text("SET LOCAL lock_timeout='2s'"))
    conn.execute(text("SET LOCAL statement_timeout='5s'"))
    for role, pin in PINS.items():
        scope = target_scope(
            core,
            "spb_news_" + role,
            pin,
            DB,
            max_browser=role == "max",
            dispatch_id="00000000-0000-4000-8000-000000000001",
        )
        require(scope["destination"] == DEST[role], "DESTINATION_CHANGED")
    ctrl = conn.execute(
        text(
            "SELECT paused,revision,updated_by,runtime FROM editorial_control WHERE id='main' FOR UPDATE"
        )
    ).one()
    require(
        ctrl.paused
        and (
            (ctrl.revision == 9 and ctrl.updated_by == "owner")
            or (ctrl.revision > 9 and ctrl.updated_by == ACTOR)
        ),
        "MANUAL_CONTROL",
    )
    targets = conn.execute(
        text(
            "SELECT id,platform,binding_hash,paused,destination FROM hub_targets WHERE enabled FOR UPDATE"
        )
    ).all()
    require(
        len(targets) == 2
        and all(
            t.paused
            and t.id == "spb_news_" + t.platform
            and t.destination == DEST[t.platform]
            and t.binding_hash == PINS[t.platform]
            and not target_pause_state(ctrl.runtime, t.id)["active"]
            for t in targets
        ),
        "MANUAL_TARGET",
    )
    require(conn.scalar(text(CLEAR), args), "DELIVERY_OR_PAUSE_FENCE")
    rows = conn.execute(text(CANDIDATES), args).mappings()
    picked = next((r for r in rows if eligible(r, sources)), None)
    if picked is None:
        return {"status": "waiting"}
    if not apply:
        return {"status": "eligible"}
    require(
        check_storage_admission("new_send", instance_id=INSTANCE, profile="news")["allowed"],
        "STORAGE",
    )
    require(not core.bridge.enabled, "BRIDGE_CHANGED")
    key = picked["id"]
    conn.execute(text("SELECT id FROM drafts WHERE id=:key FOR UPDATE"), {"key": key}).one()
    require(
        any(r == picked for r in conn.execute(text(CANDIDATES), args).mappings()),
        "REVISION_CHANGED",
    )
    state.control("start", ctrl.revision, ACTOR)
    for t in targets:
        core.pause_target(t.id, False, ACTOR)
    variants = core.make_variants(key)
    require(len(variants) == 2, "VARIANTS")
    due = int(time.time()) + 5
    jobs = []
    for ident in variants:
        with core.db.session() as db:
            v = core._variant(db, ident)
            t = core._target(db, v.target_id)
            title, body = picked["draft"]["title"], picked["draft"]["body"]
            require(
                v.revision == 1
                and v.title == title
                and v.body == body
                and not v.media
                and len(v.sources) == 1
                and v.sources[0]["url"] == picked["url"],
                "CONTENT_CHANGED",
            )
        outgoing = release_body(sources[picked["source_id"]]["type"], t.platform, title, body)
        if outgoing != body:
            core.revise_variant(ident, 1, outgoing, actor=ACTOR)
        with core.db.session() as db:
            v = core._variant(db, ident)
            require(v.body == outgoing and v.title == title, "CONTENT_CHANGED")
            digest = fingerprint(core.snapshot(v, t))
        did = core.approve_variant(ident, v.revision, digest, due, actor=ACTOR)
        with core.db.session.begin() as db:
            job = db.get(Dispatch, did)
            core._valid_dispatch(db, job)
            core.db.audit(
                db,
                ACTOR,
                "news_ru_auto_scope",
                did,
                claim=picked["claim_id"],
                revision=v.revision,
                draft_sha256=picked["draft_sha256"],
                evidence_sha256=picked["evidence_sha256"],
                sources_sha256=SOURCES,
                destination=t.destination,
                scheduled_at=due,
            )
            jobs.append(
                [t.platform, did, t.binding_hash, job.snapshot_hash, due, key, v.revision, 1]
            )
    require({j[0] for j in jobs} == set(PINS), "PAIR")
    return {"status": "approved", "jobs": jobs}


def run(mode, sources):
    from sqlalchemy import text
    from sqlalchemy.orm import sessionmaker
    from max_postiz_agent.news_dispatch_worker import build
    from max_postiz_agent.server_state import ServerState

    os.environ["DATABASE_URL"] = (
        Path("/run/db").read_text().strip().replace("postgresql://", "postgresql+psycopg://", 1)
    )
    core = build(Path("/srv/editorial"), activate=False, initialize=False)
    require(core.dispatch_database_identity_sha256() == DB, "WRONG_DATABASE")
    state = ServerState(core)
    if mode == "close":
        with core.db.session() as db:
            row = db.execute(
                text("SELECT paused,revision,updated_by FROM editorial_control WHERE id='main'")
            ).one()
        if not row.paused and row.updated_by == ACTOR:
            state.control("pause", row.revision, ACTOR)
        return {"status": "closed"}
    require(mode in ("inspect", "apply"), "BAD_MODE")
    with core.db.engine.connect() as conn:
        with conn.begin() as tx:
            core.db.session = sessionmaker(
                conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
            )
            result = transact(core, state, conn, sources, mode == "apply")
            if mode != "apply":
                tx.rollback()
            return result


if __name__ == "__main__":
    sys.path.insert(0, "/opt/editorial/profiles")
    try:
        print(json.dumps(run(sys.argv[1], json.load(sys.stdin))))
    except Exception as exc:
        reason = str(getattr(exc, "code", "") or exc)
        print(reason if re.fullmatch("[A-Z_]{3,72}", reason) else type(exc).__name__)
        sys.exit(1)
