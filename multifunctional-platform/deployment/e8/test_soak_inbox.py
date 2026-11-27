"""Exercise two offline inboxes via native quality, Hub approvals and due dispatches."""

import json
from pathlib import Path
import pytest

from soak_inbox import FixtureMAX, FixtureTelegram, Inbox, dispatch_prepared


def test_native_due_and_independent_inbox_readback(request, tmp_path, monkeypatch):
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
    hub = HubService(service.settings, service.db, editor=service.editor,
                     publisher=FixtureMAX(inboxes["max"]), http=service.http,
                     route_publishers={"telegram": FixtureTelegram(inboxes["telegram"], service.settings.root)})
    try:
        hub.activate()
        for t in targets:
            hub.pause_target(t["id"], False)
        draft_id = hub.edit_story("main", seed(hub))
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
        with pytest.raises(ValueError, match="SOAK_DRAFT_ALREADY_USED"):
            dispatch_prepared(hub, draft_id, inboxes)
        assert all(inbox.count() == 1 for inbox in inboxes.values())
    finally:
        hub.routes.close()
        hub.postiz.close()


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
