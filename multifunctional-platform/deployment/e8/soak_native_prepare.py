"""Persist one scoped test claim, then run native 0.15.28 ingest and editor exactly once."""

from contextlib import ExitStack, contextmanager
from datetime import datetime
from importlib.metadata import version
import json
import os
import re
from pathlib import Path
from sqlalchemy import select

from max_postiz_agent.config import AgentError, fingerprint
from max_postiz_agent.db import Draft, DraftRevision, Job, Material


def utc_start(value):
    """Accept the controller UTC timestamp and the earlier integer epoch CLI."""
    if value.isascii() and value.isdigit():
        return int(value)
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset().total_seconds() or stamp.microsecond:
        raise ValueError("SOAK_INTERVAL_INVALID")
    return int(stamp.timestamp())


def require_isolation(hub, connections):
    from soak_inbox import FixtureMAX, FixtureTelegram

    databases = [conn.info.dbname for conn in connections] + [hub.db.engine.url.database]
    if (version("max-postiz-agent") != "0.15.28" or hub.db.engine.dialect.name != "postgresql"
            or len(set(databases)) != len(databases) or any(not name.endswith(("_fixture","_test")) for name in databases)
            or not isinstance(hub.publisher,FixtureMAX)
            or not isinstance(hub.routes.injected.get("telegram"),FixtureTelegram)
            or hub.settings.channel("main")["publication"]["mode"] != "review"):
        raise ValueError("SOAK_PREPARATION_ISOLATION_REQUIRED")


@contextmanager
def scoped_stores(args, db_paths, *, profile):
    import psycopg
    from news_model_editor import NewsModelEditor
    from soak_dispatch import open_fixture_hub

    with ExitStack() as stack:
        dbs = [stack.enter_context(psycopg.connect(path.read_text().strip(),connect_timeout=5,
                           options="-c default_transaction_read_only=on -c statement_timeout=15000"))
               for path in db_paths]
        hub,_ = stack.enter_context(open_fixture_hub(args.root,args.dsn_file,args.inbox_dir,profile=profile,
                                     editor_factory=NewsModelEditor if args.pinned_models else None))
        yield hub, dbs


def prepare_item(hub, *, item, source_id, profile, instance, revision, observation_id, expected_evidence, hour, journal):
    """Caller must first verify profile-specific source permissions and fixture scope."""
    if profile not in {"news", "finance", "recipes", "trend-media"}:
        raise ValueError("SOAK_PROFILE_UNSUPPORTED")
    if not isinstance(instance,str) or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}",instance):
        raise ValueError("SOAK_INVALID_INSTANCE")
    code = "SOAK_" + profile.upper() + "_"
    journal = Path(journal)
    if not journal.is_dir():
        raise ValueError(code + "PRIVATE_JOURNAL_REQUIRED")
    claim = journal / f"{instance}-{profile}-{hour:02}.claim"
    try:
        fd = os.open(claim, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise ValueError(code + "CLAIM_REQUIRES_RECONCILIATION") from None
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
            raise ValueError(code + "STORY_REQUIRES_REVIEW")
        job = session.scalar(select(Job).where(Job.key == f"edit:main:{story_id}:{hub.settings.hash}").with_for_update())
        if not job or job.state != "queued" or job.attempts:
            raise ValueError(code + "EDIT_ALREADY_CLAIMED")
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
            raise ValueError(code + "DRAFT_SCOPE_INVALID")
        ready = (draft.state in {"review_pending", "approved"} and draft.current.get("decision") == "accept"
                 and draft.current.get("checks") == [])
        job = session.get(Job, job_id, with_for_update=True)
        if not job or job.state != "blocked_unknown":
            raise ValueError(code + "EDIT_CLAIM_CHANGED")
        job.state = "succeeded"
        return {"state": "ready" if ready else "review_required", "instance_id": instance, "profile": profile,
                "hour": hour, "draft_id": draft_id, "draft_revision": draft.revision, "story_id": story_id,
                "material_id": material_id, "draft_content_sha256": fingerprint(draft.current),
                "profile_revision": revision, "observation_id": observation_id, "evidence_sha256": expected_evidence,
                "checks": draft.current.get("checks", []), "publishable": False}
