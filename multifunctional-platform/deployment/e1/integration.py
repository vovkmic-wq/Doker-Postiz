"""Exercise the installed editorial API, durable dispatch and Chromium on fixtures."""

import json
import os
from pathlib import Path
import secrets
import shutil
import tempfile

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from sqlalchemy import text

from max_postiz_agent.adapters import Delivery
from max_postiz_agent.config import Settings, fingerprint
from max_postiz_agent.db import Database, now
from max_postiz_agent.hub import HubService
from max_postiz_agent.hub_models import Dispatch, Target, TargetApproval, Variant
from max_postiz_agent.server_api import editorial_app
from max_postiz_agent.server_models import EditorialControl
from max_postiz_agent.server_state import CONTROL_ID, ServerState
from mobile_test_stand import FixturePostiz, FixturePublisher, seed


FIXTURE_ID = "vk_fixture"
DATABASE = "postgresql+psycopg://mobile_test@fixture-db:5432/editorial_mobile_fixture"


def activate_fixture(core):
    with core.db.session.begin() as session:
        session.get(EditorialControl, CONTROL_ID).paused = False
        dispatch = session.get(Dispatch, FIXTURE_ID)
        variant = session.get(Variant, dispatch.variant_id)
        target = session.get(Target, variant.target_id)
        target.route = "manual"
        dispatch.due_at = now() - 5
        dispatch.snapshot = core.snapshot(variant, target)
        digest = fingerprint({"content": dispatch.snapshot, "due_at": dispatch.due_at})
        dispatch.snapshot_hash = digest
        approval = session.get(TargetApproval, dispatch.approval_id)
        approval.scheduled_at = dispatch.due_at
        approval.snapshot_hash = digest


def check_api(core):
    credentials = {
        "X-Editorial-Key": secrets.token_hex(32),
        "X-Editorial-Owner": "fixture-owner",
        "X-Editorial-Organization": "fixture-organization",
    }
    os.environ.update(
        EDITORIAL_INTERNAL_KEY=credentials["X-Editorial-Key"],
        EDITORIAL_OWNER_USER_ID=credentials["X-Editorial-Owner"],
        EDITORIAL_OWNER_ORGANIZATION_ID=credentials["X-Editorial-Organization"],
    )
    with TestClient(editorial_app(core, ServerState(core))) as api:
        response = api.get("/health")
        response.raise_for_status()
        assert response.json()["version"] == "0.15.28"
        assert response.json()["worker_mode"] == "api_only"
        assert api.get("/internal/editorial/settings").status_code == 403
        response = api.get("/internal/editorial/settings", headers=credentials)
        response.raise_for_status()
        assert response.json()["revision"] >= 1


def check_dispatch(core):
    calls = []

    def fixture_quality(_session, variant, target):
        if variant.id != FIXTURE_ID or target.id != FIXTURE_ID or target.route != "manual":
            raise RuntimeError("unexpected fixture approval")

    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
        page = browser.new_page(offline=True)
        page.set_content("""
            <button onclick="this.disabled=true;
                document.querySelector('output').textContent='fixture-receipt'">Send fixture</button>
            <output></output>
        """)

        def fixture_send(dispatch, target):
            assert dispatch.id == FIXTURE_ID and target.id == FIXTURE_ID and target.route == "manual"
            assert not calls
            calls.append(dispatch.id)
            page.get_by_role("button", name="Send fixture").click()
            receipt = page.locator("output").inner_text()
            assert receipt == "fixture-receipt"
            return Delivery("confirmed", receipt, verified=False, evidence={"fixture": True})

        # The inherited fixture has no source article. Substitute only its content
        # quality check and external transport. Claims and approval checks stay real.
        core._quality = fixture_quality
        core._send = fixture_send
        assert core.publish_due() == 1
        assert core.publish_due() == 0
        assert calls == [FIXTURE_ID]
        browser.close()

    with core.db.session() as session:
        delivered = session.get(Dispatch, FIXTURE_ID)
        unknown = session.get(Dispatch, "telegram_fixture")
        assert (delivered.state, delivered.attempts, delivered.external_id, delivered.verified) == (
            "published", 1, "fixture-receipt", False)
        assert (unknown.state, unknown.attempts) == ("unknown", 1)


def main():
    with tempfile.TemporaryDirectory(prefix="editorial-e1-") as directory:
        root = Path(directory) / "project"
        shutil.copytree("/inputs/project", root)
        settings = Settings.load(root)
        database = Database(settings, url=DATABASE)
        database.initialize()
        with database.session() as session:
            assert session.execute(text("select current_database()")).scalar_one() == "editorial_mobile_fixture"
        core = HubService(settings, database, publisher=FixturePublisher(), postiz=FixturePostiz(),
                          bootstrap_targets=False)
        try:
            seed(core)
            check_api(core)
            activate_fixture(core)
            check_dispatch(core)
        finally:
            core.close()
    print(json.dumps({"postgresql": "passed", "editorial_api": "passed",
                      "browser_sandbox": "passed", "synthetic_dispatches": 1,
                      "repeated_dispatches": 0, "external_publications": 0}))


if __name__ == "__main__":
    main()
