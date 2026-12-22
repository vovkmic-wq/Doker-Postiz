import json
import sqlite3
import uuid

import pytest

import news_schedule as plan


def database():
    db = sqlite3.connect(":memory:")
    db.executescript("""
    create table hub_targets(id, platform, binding_hash, enabled, paused);
    create table hub_variants(id,target_id,draft_id,binding_hash,state,revision,source_revision);
    create table hub_dispatches(id,variant_id,approval_id,state,attempts,lease_until,owner,error,
                              external_id,permalink,verified,due_at,snapshot_hash,revision);
    create table hub_approvals(id,variant_id,revoked,actor,revision,scheduled_at,snapshot_hash);
    create table hub_dispatch_attempts(dispatch_id);
    create table hub_bridge_posts(mutation_owner,mutation_until);
    create table editorial_control(id,paused);
    insert into editorial_control values ('main',0);
    """)
    for role in ["max", "telegram"]:
        target = "spb_news_" + role
        db.execute("insert into hub_targets values(?,?,?,1,0)", (target, role, "a" * 64))
        db.execute(
            "insert into hub_variants values(?,?,?,?,'approved',1,1)",
            (role, target, str(uuid.uuid4()), "a" * 64),
        )
        db.execute(
            "insert into hub_approvals values(?,?,0,'owner',1,100,?)", (role, role, "b" * 64)
        )
        db.execute(
            "insert into hub_dispatches values(?,?,?,'pending',0,0,null,null,null,null,0,100,?,1)",
            (str(uuid.uuid4()), role, role, "b" * 64),
        )
    return db


@pytest.mark.parametrize("reverse", [False, True])
def test_failure_and_restart(tmp_path, reverse):
    db = database()
    rows = db.execute(plan.QUERY, {"now": 101}).fetchall()
    assert len(rows) == 2
    rows.sort(reverse=reverse)
    seen = []

    def launch(key):
        seen.append(key)
        if len(seen) == 1:
            raise TimeoutError

    pins = dict.fromkeys(("max", "telegram"), "a" * 64)
    assert plan.submit(rows, pins, tmp_path, launch) == ["reconcile", "submitted"]
    assert plan.submit(rows, pins, tmp_path, launch) == ["reconcile", "reconcile"]
    assert len(set(seen)) == len(seen) == 2


@pytest.mark.parametrize(
    "change",
    [
        "update hub_targets set paused=1 where platform='max'",
        "update hub_approvals set revoked=1 where id='max'",
        "update hub_dispatches set state='unknown' where variant_id='max'",
        "update hub_dispatches set state='sending' where variant_id='max'",
        "update hub_dispatches set attempts=1 where variant_id='max'",
        "insert into hub_dispatch_attempts select id from hub_dispatches where variant_id='max'",
        "update hub_variants set revision=2 where id='max'",
        "update hub_approvals set scheduled_at=101 where id='max'",
    ],
)
def test_per_channel(change):
    db = database()
    db.execute(change)
    assert [r[0] for r in db.execute(plan.QUERY, {"now": 100})] == ["telegram"]
    assert len(db.execute(plan.QUERY, {"now": 699.99}).fetchall()) == 1
    for now in [99, 700]:
        assert not db.execute(plan.QUERY, {"now": now}).fetchall()
    db.execute("update editorial_control set paused=1")
    assert not db.execute(plan.QUERY, {"now": 100}).fetchall()


def test_parallel_handoff_only_first_per_transport(tmp_path, monkeypatch):
    db = database()
    cursor = db.execute(plan.QUERY, {"now": 101})
    rows = [dict(zip([c[0] for c in cursor.description], row, strict=True)) for row in cursor]
    later = dict(rows[1], id=str(uuid.uuid4()), due_at=101)
    rows.append(later)
    pending = []

    def enqueue(cmd, **kwargs):
        assert cmd[:3] == ["systemctl", "start", "--no-block"]
        assert kwargs["check"]
        key = cmd[3].removeprefix("news113-dispatch@").removesuffix(".service")
        pending.append(json.loads((tmp_path / (key + ".json")).read_text())[1])

    class Directory:
        def resolve(self):
            return self

        def stat(self):
            return type("Stat", (), {"st_uid": 0, "st_mode": 0o700})()

        def __truediv__(self, path):
            return tmp_path / path

    monkeypatch.setattr(plan.subprocess, "run", enqueue)
    directory = Directory()
    monkeypatch.setattr(plan, "_sync_directory", lambda path: None)
    pins = dict.fromkeys(("max", "telegram"), "a" * 64)

    def poll():
        return plan.scheduled(pins, directory, lambda sql: json.dumps(rows))

    assert poll() == ["submitted", "submitted", "deferred"]
    assert pending == [rows[0]["id"], rows[1]["id"]]
    assert poll() == ["reconcile", "reconcile", "deferred"]
    rows[:] = [later]
    assert poll() == ["submitted"]
    assert pending[-1] == later["id"]
