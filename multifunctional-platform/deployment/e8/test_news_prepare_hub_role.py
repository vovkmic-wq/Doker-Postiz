"""Verify the NEWS Hub grants with the native 0.15.28 preparation path."""

import os
from pathlib import Path
from secrets import token_hex
from time import time

import psycopg
from psycopg.conninfo import make_conninfo
import pytest
from sqlalchemy.engine import make_url

from max_postiz_agent.collectors import Item
from max_postiz_agent.config import AgentError
from max_postiz_agent.db import Database
from max_postiz_agent.hub import HubService
from max_postiz_agent.server_bootstrap import require_schema
from news_prepare_hub_role import provision_hub_prepare_role, require_hub_prepare_role
from news_prepare_runner import _finish_hub_job, _mark_hub_job_attempt, _NoExternalEffects, load_runtime_dsn
from registry import RegistryError, validate_disposable_test_database
from soak_feed import SOURCE_ORIGIN
from soak_hub_setup import create_tree, initialize_hub


ROOT = Path(__file__).resolve().parents[3]


def test_native_prepare_can_write_draft_but_cannot_approve_or_enqueue_a_send(tmp_path, monkeypatch):
    dsn = os.environ.get("NEWS_PREPARE_HUB_TEST_DSN")
    if not dsn:
        pytest.skip("NEWS_PREPARE_HUB_TEST_DSN is not configured")
    validate_disposable_test_database(dsn, disposable_marker=os.environ.get(
        "NEWS_PREPARE_HUB_TEST_DISPOSABLE", ""))
    assert make_url(dsn).database == "editorial_news_hub_test"
    dsn_file = tmp_path / "hub.dsn"
    dsn_file.write_text(dsn, encoding="utf-8")
    dsn_file.chmod(0o600)
    settings = create_tree(ROOT, tmp_path / "settings", "news", ROOT / "config/app.example.json")
    initialize_hub(settings, dsn_file, tmp_path / "inboxes")
    instance = "news-hub-" + token_hex(6)
    password = token_hex(32)
    with psycopg.connect(dsn) as admin:
        role = provision_hub_prepare_role(admin, instance_id=instance, password=password)
    runtime = make_url(dsn).set(username=role, password=password)
    runtime_dsn = tmp_path / "hub-prepare.dsn"
    runtime_dsn.write_text(runtime.render_as_string(hide_password=False), encoding="utf-8")
    runtime_dsn.chmod(0o600)
    monkeypatch.setenv("EDITORIAL_HUB_DATABASE_URL_FILE", str(runtime_dsn))
    monkeypatch.setenv("DATABASE_URL", "")
    load_runtime_dsn(settings)
    database = Database(settings)
    guard = _NoExternalEffects()
    core = HubService(settings, database, publisher=guard, postiz=guard, bootstrap_targets=False)
    try:
        require_schema(database)
        require_hub_prepare_role(database, instance)
        with pytest.raises(RegistryError, match="NEWS_PREPARE_HUB_ROLE_INVALID"):
            require_hub_prepare_role(database, "news-other")

        item = Item(
            external_id="e8-hub-role", url=SOURCE_ORIGIN + "/news/role-test",
            title="Новости исследовательской станции",
            text="Новости исследовательской станции. Команда представила итог наблюдений.",
            published_at=time(), language="ru",
        )
        assert core.ingest("feed-00", [item]) == 1
        with psycopg.connect(make_conninfo(dsn, user=role, password=password)) as prepare:
            story_id = prepare.execute("SELECT id FROM stories").fetchone()[0]
            prepare.commit()
        job = _mark_hub_job_attempt(core, story_id=story_id, source_id="feed-00", item=item)
        assert job["state"] == "claimed"
        draft_id = core.edit_story("main", story_id)
        _finish_hub_job(core, job["job_id"])
        with pytest.raises(AgentError, match="NEWS_PREPARE_EXTERNAL_EFFECT_FORBIDDEN"):
            guard.publish("synthetic")

        with psycopg.connect(make_conninfo(dsn, user=role, password=password), autocommit=True) as prepare:
            assert prepare.execute("SELECT state FROM drafts WHERE id=%s", (draft_id,)).fetchone()[0] in {
                "review_pending", "rejected",
            }
            assert prepare.execute("SELECT revision FROM draft_revisions").fetchall() == [(1,)]
            assert prepare.execute("SELECT state,attempts FROM jobs").fetchall() == [("succeeded", 1)]
            for statement in (
                "INSERT INTO hub_approvals DEFAULT VALUES",
                "INSERT INTO approvals DEFAULT VALUES",
                "INSERT INTO hub_dispatches DEFAULT VALUES",
                "INSERT INTO publication_intents DEFAULT VALUES",
                "UPDATE hub_targets SET paused=false",
                "UPDATE channels SET id=id",
                "UPDATE drafts SET state='approved'",
                "INSERT INTO draft_revisions (id,draft_id,revision,payload,config_id) "
                "SELECT 'e8-not-a-revision', draft_id, 2, payload, config_id FROM draft_revisions",
                "INSERT INTO drafts (id,channel_id,story_id,revision,state,current,config_id,"
                "scheduled_at,commercial) SELECT 'e8-not-approved', channel_id, story_id, revision, "
                "'scheduled', current, config_id, scheduled_at, commercial FROM drafts",
                "INSERT INTO jobs (id,key,kind,subject_id,config_id,state,due_at,lease_until,owner,"
                "attempts,error) SELECT 'e8-no-send', 'send:e8', 'publish', subject_id, "
                "config_id, 'queued', due_at, 0, NULL, 0, NULL FROM jobs",
            ):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    prepare.execute(statement)
        with psycopg.connect(dsn) as admin:
            assert admin.execute("SELECT count(*) FROM hub_approvals").fetchone() == (0,)
            assert admin.execute("SELECT count(*) FROM hub_dispatches").fetchone() == (0,)
            assert admin.execute("SELECT count(*) FROM drafts").fetchone() == (1,)
        owner_db = Database(settings, make_url(dsn).set(
            drivername="postgresql+psycopg").render_as_string(hide_password=False))
        try:
            with pytest.raises(RegistryError, match="NEWS_PREPARE_HUB_ROLE_INVALID"):
                require_hub_prepare_role(owner_db, instance)
        finally:
            owner_db.engine.dispose()
    finally:
        core.close()
        database.engine.dispose()
