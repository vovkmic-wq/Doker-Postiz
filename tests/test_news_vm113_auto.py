"""NEWS VM113. Local-only isolated PostgreSQL and fixture publishers."""

import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from max_postiz_agent.db import Base, Draft, DraftRevision
from max_postiz_agent.hub_models import Target
from max_postiz_agent.server_state import ServerState
from max_postiz_agent.server_models import EditorialControl
from test_four_platform_hub import four_hub as four_hub
from test_workflow import seed


@pytest.fixture
def policy(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "multifunctional-platform/deployment/e8")
    )
    import news_auto_policy

    return news_auto_policy


def source():
    return dict(
        id="example_rss",
        type="rss",
        enabled=True,
        endpoint="https://example.org/rss",
        rights=dict(
            verified=True,
            allow_storage=True,
            allow_derivative=True,
            evidence_ref="sha256:" + "a" * 64,
        ),
    )


@pytest.mark.parametrize(
    "reason",
    [
        "manual",
        "refused",
        "bad_hash",
        "changed_url",
        "rights",
        "blocked",
        "review",
        "site",
        "missing_title",
    ],
)
def test_fail_closed(policy, reason):
    route = dict(mode="required", reason="selective-v3:claim_inference")
    row = dict(
        draft=dict(
            title="Фестиваль",
            body="Открытие. https://example.org/a",
            checks=[],
            reason_codes=[],
            language="ru",
            decision="accept",
            review_route=route,
        ),
        verdict=dict(
            quality_state="accept",
            state="ready",
            editorial_status="PASS",
            checks=[],
            review_route=route,
        ),
        event_id="e",
        source_id="example_rss",
        url="https://example.org/a",
        evidence_sha256="b" * 64,
    )
    channel = source()
    sources = {"example_rss": channel}
    assert policy.eligible(row, sources)
    if reason == "manual":
        route["mode"] = "manual"
    elif reason == "refused":
        row["verdict"]["checks"] = ["EDITOR_REVIEW_REQUIRED"]
    elif reason == "bad_hash":
        row["evidence_sha256"] = ""
    elif reason == "changed_url":
        row["url"] = "https://example.org/c"
    elif reason == "rights":
        channel["rights"]["verified"] = False
    elif reason == "blocked":
        channel["id"] = "spb-lo-006"
    elif reason == "review":
        row["verdict"]["editorial_status"] = "REVIEW_REQUIRED"
    elif reason == "site":
        channel["endpoint"] = "https://other.invalid/rss"
    else:
        row["draft"]["title"] = ""
    assert not policy.eligible(row, sources)


def test_atomic_pair_pg(policy, four_hub, monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Requires isolated TEST_DATABASE_URL")
    url = make_url(dsn)
    assert url.database.startswith("test_") or url.database.endswith("_tests")
    assert url.get_backend_name() == "postgresql" and not url.query
    engine = create_engine(url.set(drivername="postgresql+psycopg"))
    with engine.connect() as conn, conn.begin() as tx:
        schema = "auto_" + uuid4().hex
        conn.exec_driver_sql("CREATE SCHEMA " + schema)
        conn.exec_driver_sql("SET LOCAL search_path TO " + schema)
        Base.metadata.create_all(conn)
        monkeypatch.setattr(
            policy, "CANDIDATES", policy.CANDIDATES.replace("editorial_news.", schema + ".")
        )
        hub = four_hub
        sessions = sessionmaker(
            conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        monkeypatch.setattr(hub.db, "session", sessions)
        monkeypatch.setattr(hub.db, "engine", engine)
        from max_postiz_agent import news_dispatch_worker

        monkeypatch.setattr(
            news_dispatch_worker,
            "target_scope",
            lambda c, t, *a, **kw: {"destination": policy.DEST[t[9:]]},
        )
        monkeypatch.setitem(
            sys.modules,
            "storage_admission",
            SimpleNamespace(check_storage_admission=lambda *a, **kw: {"allowed": True}),
        )
        monkeypatch.setattr(policy, "DEST", {"max": "-123", "telegram": "-1001234567890"})
        # The fixture has four fake routes. Register only its two news transports.
        hub.activate()
        with sessions.begin() as db:
            pins = {}
            for t in db.query(Target):
                if t.platform not in policy.DEST:
                    t.enabled = False
                else:
                    t.id = "spb_news_" + t.platform
                    t.paused = True
                    pins[t.platform] = t.binding_hash
            db.merge(
                EditorialControl(
                    id="main", paused=False, revision=9, updated_by="owner", settings={}, runtime={}
                )
            )
        monkeypatch.setattr(policy, "PINS", pins)
        key = hub.edit_story("main", seed(hub))
        route = {"mode": "required", "reason": "selective-v3:test"}
        with sessions.begin() as db:
            db.get(EditorialControl, "main").paused = True
            d = db.get(Draft, key)
            d.current = dict(
                d.current,
                title="Событие",
                body=d.current["body"] + "\nhttps://example.org/a",
                language="ru",
                decision="accept",
                review_route=route,
                checks=[],
                reason_codes=[],
            )
            db.query(DraftRevision).filter_by(draft_id=key).one().payload = d.current
        conn.execute(
            text(
                """create table observations as select 'x' as observation_id,:instance as instance_id,'e' as event_id,source_id,url as canonical_url,extract(epoch from now()) as published_at,true as gate_accepted,'summary' as gate_requested_use,'new_event' as decision,text_hash from materials"""
            ),
            dict(instance=policy.INSTANCE),
        )
        conn.execute(
            text("""create table prepare_claims as select 'x' as observation_id,:instance as instance_id,'c' as claim_id, now() as created_at,'completed' as state,NULL::text as error_code,d.id as draft_id,d.story_id,m.id as material_id,d.revision as draft_revision,repeat('a',64) as evidence_sha256,
            encode(sha256(convert_to(d.current::text,'UTF8')),'hex') as draft_sha256,
            jsonb_build_object('draft_id',d.id,'draft_revision',1,'draft_sha256',encode(sha256(convert_to(d.current::text,'UTF8')),'hex'),'state','ready','quality_state','accept','editorial_status','PASS','checks','[]'::jsonb,'review_route',d.current::jsonb->'review_route') as result from drafts d join materials m using(story_id)"""),
            dict(instance=policy.INSTANCE),
        )
        args = hub, ServerState(hub), conn, {"example_rss": source()}, True
        approve = hub.approve_variant
        calls = []

        def fail_second(*a, **kw):
            calls.append(kw["actor"])
            if len(calls) == 2:
                raise RuntimeError("no second approval")
            return approve(*a, **kw)

        monkeypatch.setattr(hub, "approve_variant", fail_second)
        with pytest.raises(RuntimeError, match="no second approval"), conn.begin_nested():
            policy.transact(*args)
        assert calls == [policy.ACTOR] * 2
        assert conn.scalar(text("select paused from editorial_control where id='main'"))
        assert not conn.scalar(text("select count(*) from hub_dispatches"))
        monkeypatch.setattr(hub, "approve_variant", approve)
        result = policy.transact(*args)
        assert len(result["jobs"]) == 2 and all(j[4] > time.time() for j in result["jobs"])
        assert (
            conn.scalar(text("select count(*) from hub_approvals where actor='news_ru_auto_v1'"))
            == 2
        )
        assert not conn.execute(
            text(policy.CANDIDATES), {"instance": policy.INSTANCE, "since": policy.SINCE}
        ).all()
        tx.rollback()
    engine.dispose()
