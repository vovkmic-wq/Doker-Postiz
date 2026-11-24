"""Run the installed autonomous CLI lifespan against existing science fixtures."""

import time
from threading import Lock

from fastapi.testclient import TestClient

from max_postiz_agent import server_cli
from max_postiz_agent.hub_models import Dispatch


pytest_plugins = ["test_hourly_reserve_controller"]


def test_autonomous_lifespan_prepares_and_schedules(postgres_reserve, monkeypatch):
    fixture = postgres_reserve
    core = fixture.core
    gate = Lock()
    ticks = []
    prepare = fixture.controller.prepare_once
    schedule = fixture.controller.run_once

    def prepare_once():
        with gate:
            return prepare()

    def run_once():
        with gate:
            value = schedule()
            ticks.append(value["phase"])
            return value

    # Use the repository's fake source, translation, review, spelling and Postiz
    # adapters. The CLI itself owns the two repeated loops and their shutdown.
    monkeypatch.setattr(fixture.controller, "prepare_once", prepare_once)
    monkeypatch.setattr(fixture.controller, "run_once", run_once)
    monkeypatch.setattr("max_postiz_agent.hourly_reserve.ReserveServerCycle",
                        lambda *_args, **_kwargs: fixture.controller)
    monkeypatch.setattr(server_cli, "build", lambda *_args, **_kwargs: core)
    monkeypatch.setattr(core, "close", lambda: None)

    def exercise(app, **_kwargs):
        with TestClient(app) as api:
            assert api.get("/health").json()["worker_mode"] == "autonomous"
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                with gate:
                    records = fixture.cycle._load()["records"]
                    if len(ticks) >= 3 and records and records[0]["state"] == "pending":
                        break
                time.sleep(0.1)
            else:
                raise AssertionError(f"continuous fixture did not reach pending, phases={ticks}")
            assert len(records) == 1
            assert fixture.model_calls and len(fixture.model_calls) == 1
            with core.db.session() as session:
                row = session.query(Dispatch).one()
                assert row.state == "pending" and row.attempts == 0

    monkeypatch.setattr("uvicorn.run", exercise)
    server_cli.main(["--root", str(core.settings.root), "serve"])
    stopped_at = len(ticks)
    time.sleep(0.2)
    assert len(ticks) == stopped_at
