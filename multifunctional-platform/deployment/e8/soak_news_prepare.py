"""Prepare one explicitly authorized synthetic news item through the pinned Hub."""
import argparse
from importlib.metadata import version
import json
import os
import sys
from pathlib import Path

from sqlalchemy import select

from max_postiz_agent.config import AgentError, fingerprint
from max_postiz_agent.db import Draft, DraftRevision, Job, Material
from news_preview import preview_news_item
from registry import get_current_profile
from soak_feed import HOURS, SOURCE_ORIGIN, TERMS_SHA256, identity
from soak_inbox import FixtureMAX, FixtureTelegram


def prepare_news(hub, events, control, *, instance, revision, observation_id, expected_evidence, hour, journal):
    """A local fixture call authorizes this exact input only. Never send or approve."""
    if (type(hour) is not int or not 0 <= hour < HOURS or version("max-postiz-agent") != "0.15.28"
            or not isinstance(hub.publisher, FixtureMAX) or not isinstance(hub.routes.injected.get("telegram"), FixtureTelegram)
            or hub.settings.channel("main")["publication"]["mode"] != "review"):
        raise ValueError("SOAK_NEWS_ISOLATION_REQUIRED")
    for db in (control, events):
        if not db.info.dbname.endswith(("_test", "_fixture")):
            raise ValueError("SOAK_DATABASE_NOT_DISPOSABLE")
    hub_db = hub.db.engine.url.database
    if (hub.db.engine.dialect.name != "postgresql" or not hub_db.endswith(("_test", "_fixture"))
            or len({hub_db, control.info.dbname, events.info.dbname}) != 3):
        raise ValueError("SOAK_SEPARATE_DATABASES_REQUIRED")
    record = get_current_profile(control, instance)
    item, proof = preview_news_item(events, record, revision, observation_id)
    source_id = proof["source_id"]
    source = hub.settings.source(source_id)
    binding = next(s for s in record["config"]["sources"] if s["source_id"] == source_id)
    if (not item.external_id.startswith(f"soak-news-{hour:02}-") or proof["evidence_sha256"] != expected_evidence
            or proof["license_terms_sha256"] != TERMS_SHA256 or source.get("endpoint") != binding["url"]
            or not binding["url"].startswith(SOURCE_ORIGIN + "/news/replay/") or source["channel_ids"] != ["main"]
            or source["rights"]["evidence_ref"] != "sha256:" + TERMS_SHA256):
        raise ValueError("SOAK_NEWS_AUTHORIZATION_MISMATCH")
    journal = Path(journal)
    if not journal.is_dir():
        raise ValueError("SOAK_NEWS_PRIVATE_JOURNAL_REQUIRED")
    claim = journal / f"{instance}-news-{hour:02}.claim"
    try:
        fd = os.open(claim, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise ValueError("SOAK_NEWS_CLAIM_REQUIRES_RECONCILIATION") from None
    with os.fdopen(fd, "w", encoding="utf8") as stream:
        json.dump({"observation_id": observation_id, "expected_evidence": expected_evidence,
                   "profile_revision": revision, "instance_id": instance}, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    if os.name == "posix":
        directory_fd = os.open(journal, os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    hub.ingest(source_id, [item])
    with hub.db.session.begin() as session:
        material = session.scalars(select(Material).where(Material.source_id == source_id,
                                   Material.external_id == item.external_id, Material.url == item.url,
                                   Material.title == item.title, Material.text == item.text)).one()
        material_id, story_id = material.id, material.story_id
        if session.scalars(select(Material.id).where(Material.story_id == story_id)).all() != [material_id]:
            raise ValueError("SOAK_NEWS_STORY_REQUIRES_REVIEW")
        job = session.scalar(select(Job).where(Job.key == f"edit:main:{story_id}:{hub.settings.hash}").with_for_update())
        if not job or job.state != "queued" or job.attempts:
            raise ValueError("SOAK_NEWS_EDIT_ALREADY_CLAIMED")
        # A missing model response must never leave the generic edit queue eligible for another attempt.
        job.state = "blocked_unknown"
        job.attempts = 1
        job_id = job.id
    try:
        draft_id = hub.edit_story("main", story_id)
    except AgentError as error:
        if error.code == "OFFLINE_TRANSLATION_UNAVAILABLE":
            with hub.db.session.begin() as session:
                job = session.get(Job, job_id, with_for_update=True)
                if job and job.state == "blocked_unknown":
                    job.state, job.error = "dead_letter", error.code
        raise
    with hub.db.session.begin() as session:
        draft = session.get(Draft, draft_id)
        history = session.scalars(select(DraftRevision).where(DraftRevision.draft_id == draft_id,
                                  DraftRevision.revision == draft.revision)).one()
        if (draft.story_id != story_id or draft.config_id != hub.settings.hash or history.payload != draft.current
                or draft.current["source_ids"] != [material_id]):
            raise ValueError("SOAK_NEWS_DRAFT_SCOPE_INVALID")
        ready = (draft.state in {"review_pending", "approved"} and draft.current.get("decision") == "accept"
                 and draft.current.get("checks") == [])
        job = session.get(Job, job_id, with_for_update=True)
        if not job or job.state != "blocked_unknown":
            raise ValueError("SOAK_NEWS_EDIT_CLAIM_CHANGED")
        job.state = "succeeded"
        return {"state": "ready" if ready else "review_required", "instance_id": instance, "profile": "news",
                "hour": hour, "draft_id": draft_id, "draft_revision": draft.revision, "story_id": story_id,
                "material_id": material_id, "draft_content_sha256": fingerprint(draft.current),
                "profile_revision": revision, "observation_id": observation_id, "evidence_sha256": expected_evidence,
                "checks": draft.current.get("checks", []), "publishable": False}

def main():
    import psycopg
    from soak_dispatch import open_fixture_hub

    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("root", "dsn-file", "inbox-dir", "control-dsn-file", "events-dsn-file", "permit-file", "journal"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--hour", type=int, required=True)
    parser.add_argument("--start", type=int, required=True)
    parser.add_argument("--pinned-models", action="store_true",
                        help="Run Qwen/MADLAD/Ministral on the configured private test model services")
    args = parser.parse_args()
    try:
        permit = json.loads(args.permit_file.read_bytes())
        if (set(permit) != {"scope", "instance", "revision", "start", "hours"}
                or permit["scope"] != "synthetic-news-prepare" or type(permit["hours"]) is not int
                or permit["start"] != args.start or not 0 <= args.hour < permit["hours"] <= HOURS):
            raise ValueError("SOAK_NEWS_PERMIT_INVALID")
        instance, revision = permit["instance"], permit["revision"]
        with psycopg.connect(args.events_dsn_file.read_text().strip()) as events, psycopg.connect(
                args.control_dsn_file.read_text().strip()) as control:
            with events.cursor() as cursor:
                cursor.execute("SELECT observation_id FROM editorial_news.observations WHERE instance_id=%s "
                               "AND source_id='feed-00' AND external_id=%s AND published_at=%s AND gate_accepted "
                               "AND decision='new_event'", (instance, identity("news", args.hour, 0, 0),
                                                            args.start + args.hour * 3600))
                rows = cursor.fetchall()
            if len(rows) != 1:
                raise ValueError("SOAK_NEWS_EXACT_INPUT_REQUIRED")
            ident, = rows[0]
            _, proof = preview_news_item(events, get_current_profile(control, instance), revision, ident)
            from news_model_editor import NewsModelEditor
            with open_fixture_hub(args.root, args.dsn_file, args.inbox_dir,
                                  editor_factory=NewsModelEditor if args.pinned_models else None) as (hub, _):
                result = prepare_news(hub, events, control, instance=instance, revision=revision, observation_id=ident,
                                      expected_evidence=proof["evidence_sha256"], hour=args.hour, journal=args.journal)
        print(json.dumps(result, sort_keys=True))
        return 0 if result["state"] == "ready" else 2
    except Exception as exc:
        # The transport, model and database errors may contain sensitive context.
        code = getattr(exc, "code", None)
        if not isinstance(code, str) and isinstance(exc, ValueError) and str(exc).startswith("SOAK_"):
            code = str(exc)
        if not isinstance(code, str) or not code.replace("_", "").isalnum() or not code.isupper() or len(code) > 96:
            code = "SOAK_NEWS_PREPARE_FAILED"
        print(json.dumps({"state": "failed", "code": code}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
