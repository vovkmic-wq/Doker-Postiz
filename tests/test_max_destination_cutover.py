"""The MAX cutover preserves history while rebinding only unassigned reserve."""

import copy
import json

import httpx
import pytest
from sqlalchemy import select

from max_postiz_agent.config import AgentError
from max_postiz_agent.hub_models import Dispatch, Target, TargetApproval, Variant, VariantRevision
from test_hourly_reserve_controller import configure_hourly_telegram
from max_postiz_agent.source_activation import migrate_max_destination
from test_source_activation import align_runtime, database_state

pytest_plugins = ["test_hourly_reserve_controller"]


def prepare_browser_route(value):
    value.core.settings.app["max"]["adapter_mode"] = "browser"
    align_runtime(value)
    value.controller.prepare_once()


def proposal(value):
    settings = copy.deepcopy(value.core.settings)
    target = next(
        t for t in value.core.publishing["targets"] if t["id"] == value.cycle._policy()["target_id"]
    )
    publishing = copy.deepcopy(value.core.publishing)
    changed = next(t for t in publishing["targets"] if t["id"] == target["id"])
    changed["destination"] = "-81266613145757"
    changed["options"]["postiz_integration_id"] = "new_max_integration"
    settings.app["max"]["browser"]["channels"][changed["destination"]] = "Космический научпоп"
    integration = {
        "id": "new_max_integration",
        "identifier": "max-browser",
        "profile": changed["destination"],
        "accountId": changed["destination"],
        "disabled": False,
        "refreshNeeded": False,
    }
    return settings, publishing, integration, target


def cutover(value, settings, publishing, integration, target):
    return migrate_max_destination(
        value.cycle,
        settings,
        publishing,
        integration,
        expected_destination=target["destination"],
        expected_config_hash=value.core.settings.hash,
        expected_control_revision=value.state.read()["revision"],
    )


def exercise_cutover(value, monkeypatch):
    prepare_browser_route(value)
    value.controller.run_once()
    scheduled = value.cycle._load()["records"][0]
    assert scheduled["state"] == "pending"
    value.core.publisher.mode = "browser"
    value.stamp[0] = scheduled["due_at"] + 1
    assert value.core.dispatch_tick() == 1
    value.posts[scheduled["postiz_id"]]["state"] = "PUBLISHED"
    value.controller.run_once()
    previous_delivery = value.cycle._load()["records"][0]
    assert previous_delivery["state"] == "published"

    second = copy.deepcopy(value.article)
    second["url"] += "-new-channel"
    second["title"] += " Second"
    second["original"] += " Observers also detected an unusually strong stellar wind."
    value.controller.selector = lambda *_args, **kwargs: (
        copy.deepcopy(second) if len(kwargs["ledger"]["records"]) == 1 else None
    )
    value.controller.prepare_once()
    record = copy.deepcopy(value.cycle._load()["records"][-1])
    assert record["state"] == "quality_ready"
    value.state.control("pause", value.state.read()["revision"], "test-owner")
    before = database_state(value.core)
    calls = list(value.model_calls)
    writes = list(value.writes)
    settings, publishing, integration, old = proposal(value)
    result = cutover(value, settings, publishing, integration, old)
    assert result["rebound_records"] == [record["id"]]
    assert result["previous_destination"] == old["destination"]
    assert result["destination"] == integration["profile"]
    after = database_state(value.core)
    for table in (
        "editorial_preparation_claims",
        "publication_slots",
        "hub_approvals",
        "hub_dispatches",
        "hub_dispatch_attempts",
        "hub_bridge_posts",
    ):
        assert after[table] == before[table]
    assert set(before["hub_variant_revisions"]).issubset(after["hub_variant_revisions"])
    with value.core.db.session() as session:
        snapshots = list(
            session.scalars(
                select(VariantRevision)
                .where(VariantRevision.variant_id == record["variant_id"])
                .order_by(VariantRevision.revision)
            )
        )
        assert [row.payload["destination"] for row in snapshots] == [
            old["destination"],
            integration["profile"],
        ]
        approvals = session.scalars(
            select(TargetApproval).join(Variant).where(Variant.id == record["variant_id"])
        ).all()
        assert not approvals
    current = value.cycle._record(value.cycle._load(), record["id"])
    value.cycle._validate_reserve(current, paused_revision=value.state.read()["revision"])
    assert value.core.bridge.sync(force=True) == 0
    assert database_state(value.core)["hub_approvals"] == before["hub_approvals"]
    assert database_state(value.core)["hub_bridge_posts"] == before["hub_bridge_posts"]
    assert value.model_calls == calls and value.writes == writes
    assert value.cycle._load()["records"][0] == previous_delivery
    assert value.controller._due(value.state.read()["settings"], value.cycle._policy()) >= (
        previous_delivery["published_at"] + 3600
    )
    monkeypatch.setattr(
        value.core.publisher,
        "inspect",
        lambda destination: {
            "publish": destination == integration["profile"],
            "live_verified": True,
        },
    )
    bridge = value.core.bridge
    code = bridge.connect(old["id"], "state", "verifier")["code"]
    connection = bridge.exchange(code, "verifier")
    assert connection["id"] == integration["profile"]
    assert connection["name"] == "MAX — Космический научпоп"
    assert bridge.channel(connection["accessToken"]).destination == integration["profile"]


def test_offline_cutover_rebinds_only_unassigned_reserve(reserve_controller, monkeypatch):
    exercise_cutover(reserve_controller, monkeypatch)


def test_postgres_cutover_preserves_claims_and_external_history(postgres_reserve, monkeypatch):
    exercise_cutover(postgres_reserve, monkeypatch)


@pytest.mark.parametrize("blocker", ["pending", "wrong_remote_profile", "running"])
def test_cutover_fails_closed_without_changing_configuration(reserve_controller, blocker):
    value = reserve_controller
    prepare_browser_route(value)
    if blocker == "pending":
        value.controller.run_once()
    if blocker != "running":
        value.state.control("pause", value.state.read()["revision"], "test-owner")
    settings, publishing, integration, target = proposal(value)
    if blocker == "wrong_remote_profile":
        integration["profile"] = target["destination"]
    before = database_state(value.core)
    old_hash = value.core.settings.hash
    with pytest.raises(AgentError):
        cutover(value, settings, publishing, integration, target)
    assert database_state(value.core) == before
    assert value.core.settings.hash == old_hash


def test_max_cutover_keeps_an_existing_paired_delivery_and_telegram_binding(
    reserve_controller, monkeypatch
):
    value = reserve_controller
    value.core.settings.app["max"]["adapter_mode"] = "browser"
    with value.core.db.session() as db:
        old_destination = db.get(Target, "max").destination
    value.core.settings.app["max"]["browser"]["channels"] = {old_destination: "Тестовый канал"}
    (value.core.settings.root / "config/app.json").write_text(json.dumps(value.core.settings.app))
    align_runtime(value)

    def telegram(request):
        payload = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "ok": True,
                "result": {
                    "chat": {"id": -1001234567890, "type": "channel", "username": "science_test"},
                    "message_id": 101,
                    "text": payload["text"],
                    "entities": payload["entities"],
                },
            },
        )

    with configure_hourly_telegram(value, monkeypatch, telegram).client:
        value.controller.prepare_once()
        value.controller.run_once()
        scheduled = value.cycle._load()["records"][0]
        value.stamp[0] = scheduled["due_at"] + 1
        value.core.publisher.mode = "browser"
        assert value.core.dispatch_tick() == 1
        value.posts[scheduled["postiz_id"]]["state"] = "PUBLISHED"
        value.stamp[0] += 5
        assert value.core.publish_due(platform_routes_only=True) == 1
        value.controller.run_once()
        value.state.control("pause", value.state.read()["revision"], "test-owner")

        before = database_state(value.core)
        settings, publishing, integration, old = proposal(value)
        cutover(value, settings, publishing, integration, old)
        value.core.bridge.sync(force=True)
        after = database_state(value.core)
        for table in (
            "hub_approvals",
            "hub_dispatches",
            "hub_dispatch_attempts",
            "publication_slots",
            "hub_bridge_posts",
        ):
            assert after[table] == before[table]
        with value.core.db.session() as db:
            target = db.get(Target, "telegram")
            assert target.destination == "@science_test"
            assert target.options["hourly_mirror_of"] == "max"
            assert target.paused is True
            assert db.query(Dispatch).filter_by(state="published").count() == 2
