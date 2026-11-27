"""Exercise two offline inboxes via native quality, Hub approvals and due dispatches."""

import json
import os
from pathlib import Path
import pytest

from soak_inbox import FixtureMAX, FixtureTelegram, Inbox, dispatch_prepared


def empty_rollback_database(settings, name, sqlite_path):
    """The optional Linux fixture connects only through its private Unix socket."""
    from max_postiz_agent.db import Database
    from sqlalchemy import inspect
    from sqlalchemy.engine import URL

    socket_dir = os.environ.get("E8_ROLLBACK_POSTGRES_SOCKET")
    if socket_dir is None:
        url = "sqlite:///" + sqlite_path.as_posix()
    else:
        assert socket_dir == "/run/e8-a19-pg" and name in {"source", "queued", "unknown"}
        import shutil
        from conftest import ROOT
        shutil.copytree(ROOT / "migrations", settings.root / "migrations")
        shutil.copy2(ROOT / "alembic.ini", settings.root / "alembic.ini")
        url = URL.create("postgresql+psycopg", username="e8_a19", database=f"e8_a19_{name}_fixture",
                         query={"host": socket_dir}).render_as_string(hide_password=False)
    db = Database(settings, url=url)
    assert not inspect(db.engine).get_table_names(), "rollback fixture database already contains tables"
    db.initialize()
    return db


@pytest.fixture
def prepared_hub(request, tmp_path, monkeypatch):
    try:
        service = request.getfixturevalue("service")
    except pytest.FixtureLookupError:
        pytest.skip("pinned 0.15.28 service fixture plugin required")
    from conftest import write_topic
    from test_workflow import seed
    from max_postiz_agent.config import Settings
    from max_postiz_agent.hub import HubService

    monkeypatch.setenv("APP_AUTH_SECRET", "isolated-soak-fixture")
    topic = service.settings.topic
    topic["channels"][0]["publication"]["mode"] = "review"
    write_topic(service.settings.root, topic)
    service.activate(Settings.load(service.settings.root))
    targets = [{"id": name, "profile_id": "main", "platform": name, "route": route, "enabled": True,
                "destination": destination, "options": {"max_chars": 3500, "adapter_mode": "fake"}}
               for name, route, destination in (("max", "max_api", "-123"),
                                                ("telegram", "telegram_api", "-1001234567890"))]
    (Path(service.settings.root) / "config/publishing.json").write_text(json.dumps({
        "schema_version": "1.0", "postiz": {}, "tasks": [], "targets": targets}), encoding="utf-8")
    inboxes = {t["id"]: Inbox(tmp_path / (t["id"] + ".db"), t["destination"]) for t in targets}
    db = service.db
    if getattr(request, "param", None) == "rollback" and os.environ.get("E8_ROLLBACK_POSTGRES_SOCKET"):
        db = empty_rollback_database(service.settings, "source", tmp_path / "unused.db")
    hub = HubService(service.settings, db, editor=service.editor,
                     publisher=FixtureMAX(inboxes["max"]), http=service.http,
                     route_publishers={"telegram": FixtureTelegram(inboxes["telegram"], service.settings.root)})
    try:
        hub.activate()
        for t in targets:
            hub.pause_target(t["id"], False)
        draft_id = hub.edit_story("main", seed(hub))
        yield hub, draft_id, inboxes
    finally:
        hub.routes.close()
        hub.postiz.close()
        if db is not service.db:
            db.engine.dispose()


def test_native_due_and_independent_inbox_readback(prepared_hub, monkeypatch):
    hub, draft_id, inboxes = prepared_hub
    with pytest.raises(ValueError, match="SOAK_DRAFT_CHANGED_AFTER_VERIFICATION"):
        dispatch_prepared(hub, draft_id, inboxes, expected_revision=1, expected_content_sha256="0"*64)
    from sqlalchemy import select
    from max_postiz_agent.hub_models import Variant
    from soak_inbox import draft_pin
    with hub.db.session() as session:
        assert not session.scalars(select(Variant.id)).all()
        with pytest.raises(ValueError, match="SOAK_DRAFT_CONFIG_MISMATCH"):
            draft_pin(session, draft_id, config_id="0"*64)
    assert not any(inbox.count() for inbox in inboxes.values())
    with pytest.raises(ValueError, match="SOAK_VARIANT_MEDIA_DIFFERS_FROM_VERIFIED_ASSET"):
        dispatch_prepared(hub, draft_id, inboxes, expected_media_sha256="b"*64)
    assert not any(inbox.count() for inbox in inboxes.values())
    result = dispatch_prepared(hub, draft_id, inboxes)
    assert set(result) == {"max", "telegram"}
    assert all(row["attempts"] == 1 and row["synthetic_readback"] for row in result.values())
    monkeypatch.setattr(hub, "make_variants", lambda *_: pytest.fail("used draft reached variant preparation"))
    with pytest.raises(ValueError, match="SOAK_DRAFT_ALREADY_USED"):
        dispatch_prepared(hub, draft_id, inboxes)
    assert all(inbox.count() == 1 for inbox in inboxes.values())


def test_opening_a_lost_inbox_does_not_recreate_messages(tmp_path):
    missing = tmp_path / "unmounted-inbox.sqlite3"
    with pytest.raises(ValueError, match="SOAK_EXISTING_INBOX_REQUIRED"):
        Inbox(missing, "-123", existing=True)
    assert not missing.exists()


def test_standalone_fixture_checks_both_default_route_tables(tmp_path):
    from soak_dispatch import require_isolated_routes

    v4 = tmp_path / "route"
    v6 = tmp_path / "ipv6_route"
    local = "0" * 32 + " 00 " + "0" * 32 + " 00 " + "0" * 32 + " ffffffff 00000001 00000000 00200200 lo\n"
    v4.write_text("Iface Destination Gateway Flags\neth0 000012C6 00000000 0001\n")
    v6.write_text(local)
    require_isolated_routes(tmp_path)
    v6.write_text(local + local.replace(" lo", " eth0"))
    with pytest.raises(ValueError, match="without a default route"):
        require_isolated_routes(tmp_path)
    v6.write_text(local)
    v4.write_text("Iface Destination Gateway Flags\neth0 00000000 010012C6 0003\n")
    with pytest.raises(ValueError, match="without a default route"):
        require_isolated_routes(tmp_path)


@pytest.mark.parametrize("prepared_hub", ["rollback"], indirect=True)
def test_native_stale_backup_and_unknown_backup_cannot_repeat_inbox_effects(prepared_hub, tmp_path, monkeypatch):
    import shutil
    from cryptography.fernet import Fernet
    from sqlalchemy import select
    from max_postiz_agent.backup import backup, restore
    from max_postiz_agent.config import Settings
    from max_postiz_agent.hub import HubService
    from max_postiz_agent.hub_models import Dispatch, Target, Variant

    hub, draft, inboxes = prepared_hub
    from max_postiz_agent.adapters import Delivery

    key = Fernet.generate_key()
    queued = tmp_path / "before-delivery.enc"
    unknown = tmp_path / "after-lost-ack.enc"
    received = []
    native_publish = hub.publish_due
    native_receive = inboxes["max"].receive

    def capture_queue_then_publish():
        if not queued.exists():
            hub.pause("main", True)
            for name in inboxes:
                hub.pause_target(name, True)
            backup(hub, queued, key)
            hub.pause("main", False)
            for name in inboxes:
                hub.pause_target(name, False)
        return native_publish()

    def capture_after_max_write(*args, **kwargs):
        result = native_receive(*args, **kwargs)
        received.append(result.external_id)
        return Delivery("unknown")

    monkeypatch.setattr(hub, "publish_due", capture_queue_then_publish)
    monkeypatch.setattr(inboxes["max"], "receive", capture_after_max_write)
    with pytest.raises(ValueError, match="SOAK_DISPATCH_COUNT_MISMATCH"):
        dispatch_prepared(hub, draft, inboxes)
    assert len(received) == 1
    with hub.db.session() as session:
        persisted = {d.id: d.snapshot_hash for d in session.scalars(select(Dispatch))}
    counts = {name: inbox.count() for name, inbox in inboxes.items()}
    assert counts["max"] == 1
    hub.pause("main", True)
    for name in inboxes:
        hub.pause_target(name, True)
    backup(hub, unknown, key)

    for archive in (queued, unknown):
        root = tmp_path / archive.stem
        root.mkdir()
        for directory in ("schemas", "config", "prompts"):
            shutil.copytree(hub.settings.root / directory, root / directory)
        shutil.copy2(hub.settings.root / "TOPIC.md", root / "TOPIC.md")
        settings = Settings.load(root)
        database = empty_rollback_database(settings, "queued" if archive == queued else "unknown", root / "fixture.db")
        clone = HubService(settings, database, publisher=FixtureMAX(inboxes["max"]),
                           route_publishers={"telegram": FixtureTelegram(inboxes["telegram"], root)},
                           bootstrap_targets=False)
        try:
            restore(clone, archive, key)
            with database.session() as session:
                states = dict(session.execute(select(Variant.target_id, Dispatch.state).join(Dispatch)).all())
                assert set(states) == set(inboxes)
                assert {d.id: d.snapshot_hash for d in session.scalars(select(Dispatch))} == persisted
                assert {t.id:t.paused for t in session.scalars(select(Target))} == {"max": True, "telegram": True}
                if archive == unknown:
                    assert states["max"] == "unknown"
                else:
                    assert set(states.values()) == {"pending"}
            assert clone.publish_due() == 0
            with database.session() as session:
                assert dict(session.execute(select(Variant.target_id, Dispatch.state).join(Dispatch)).all()) == states
            assert counts == {name: inbox.count() for name, inbox in inboxes.items()}
            assert inboxes["max"].read(received[0])["destination"] == inboxes["max"].destination
        finally:
            clone.close()
