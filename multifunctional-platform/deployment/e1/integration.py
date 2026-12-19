"""Exercise the installed editorial API, durable dispatch and Chromium on fixtures."""

import argparse
from contextlib import contextmanager
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import secrets
import shutil
import tempfile
import time
from unittest.mock import patch

import httpx
import uvicorn
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from sqlalchemy import text

from max_postiz_agent.adapters import Delivery
from max_postiz_agent import browser_worker
from max_postiz_agent.config import Settings, fingerprint
from max_postiz_agent.db import Database, now
from max_postiz_agent.hub import HubService
from max_postiz_agent.hub_models import Dispatch, Target, TargetApproval, Variant
from max_postiz_agent.postiz import PostizClient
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
        target.paused = False
        dispatch.due_at = now() - 5
        dispatch.snapshot = core.snapshot(variant, target)
        digest = fingerprint({"content": dispatch.snapshot, "due_at": dispatch.due_at})
        dispatch.snapshot_hash = digest
        approval = session.get(TargetApproval, dispatch.approval_id)
        approval.scheduled_at = dispatch.due_at
        approval.snapshot_hash = digest


def check_api(core, *, remote=False):
    credentials = {
        "X-Editorial-Key": os.environ.get("EDITORIAL_INTERNAL_KEY") or secrets.token_hex(32),
        "X-Editorial-Owner": os.environ.get("E1_OWNER_ID", "fixture-owner"),
        "X-Editorial-Organization": os.environ.get("E1_ORG_ID", "fixture-organization"),
    }
    os.environ.update(
        EDITORIAL_INTERNAL_KEY=credentials["X-Editorial-Key"],
        EDITORIAL_OWNER_USER_ID=credentials["X-Editorial-Owner"],
        EDITORIAL_OWNER_ORGANIZATION_ID=credentials["X-Editorial-Organization"],
    )
    client = (httpx.Client(base_url="http://editorial-api:8092", trust_env=False, timeout=5)
              if remote else TestClient(editorial_app(core, ServerState(core))))
    with client as api:
        response = api.get("/health")
        response.raise_for_status()
        assert response.json()["version"] == "0.15.28"
        assert response.json()["worker_mode"] == "api_only"
        assert api.get("/internal/editorial/settings").status_code == 403
        response = api.get("/internal/editorial/settings", headers=credentials)
        response.raise_for_status()
        assert response.json()["revision"] >= 1


def check_postiz(*, identity_only=False):
    base = "http://postiz:5000"
    password = os.environ["E1_POSTIZ_OWNER_SECRET"]
    owner = {"email": "owner@example.invalid", "password": password, "provider": "LOCAL"}
    with httpx.Client(base_url=base, trust_env=False, timeout=5) as api:
        for _ in range(30):
            try:
                if api.get("/api/auth/can-register").status_code == 200:
                    break
            except httpx.TransportError:
                pass
            time.sleep(2)
        else:
            raise RuntimeError("Postiz backend not ready")
        login = api.post("/api/auth/login", json=owner)
        if login.is_error:
            api.post("/api/auth/register", json={**owner, "company": "E1 Fixture"}).raise_for_status()
            login = api.post("/api/auth/login", json=owner)
        login.raise_for_status()
        cookie = SimpleCookie()
        for header in login.headers.get_list("set-cookie"):
            cookie.load(header)
        assert "auth" in cookie, "Postiz did not issue a session cookie"
        # The existing image advertises its build-time cookie domain. Send the
        # synthetic cookie only to this fixture's fixed internal Postiz host.
        user = api.get("/api/user/self", headers={
            "Cookie": "auth=" + cookie["auth"].coded_value,
        }).raise_for_status().json()
        assert user["activated"] and user["publicApi"]
        if identity_only:
            print(json.dumps({"owner": user["id"], "organization": user["orgId"]}))
            return
        headers = {"Cookie": "auth=" + cookie["auth"].coded_value, "Origin": base}
        state = api.get("/api/editorial/state", headers=headers).raise_for_status().json()
        assert state["paused"] is True
        command = {"action": "pause", "revision": state["revision"]}
        api.post("/api/editorial/control", headers=headers, json=command).raise_for_status()
        state = api.get("/api/editorial/state", headers=headers).raise_for_status().json()
        assert state["paused"] is True and state["revision"] == command["revision"] + 1
        assert api.post("/api/editorial/control", headers=headers, json=command).status_code == 409
    os.environ["POSTIZ_BASE_URL"] = base + "/api/public/v1"
    os.environ["POSTIZ_API_KEY"] = user["publicApi"]
    client = PostizClient({})
    try:
        assert client.integrations() == []
        assert client.posts() == []
    finally:
        client.close()


def check_dispatch(core, *, native=False):
    calls = []

    def fixture_quality(_session, variant, target):
        if variant.id != FIXTURE_ID or target.id != FIXTURE_ID or target.route != "manual":
            raise RuntimeError("unexpected fixture approval")

    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
        page = browser.new_page(offline=not native)
        if native:
            html = Path("/inputs/max-browser.html").read_text(encoding="utf-8")
            page.route("**/*", lambda route: route.fulfill(body=html, content_type="text/html")
                       if route.request.is_navigation_request()
                       and route.request.url.startswith("https://web.max.ru/") else route.abort())
            config = core.settings.root / "config/app.json"
            app = json.loads(config.read_text(encoding="utf-8"))
            app["max"].update(adapter_mode="browser", browser={
                "profile_dir": "data/max-browser", "channel": "chrome", "headless": True,
                "operation_timeout_seconds": 30, "channels": {"-123": "Тест"},
            })
            config.write_text(json.dumps(app), encoding="utf-8")
            browser_settings = Settings.load(core.settings.root)
        else:
            page.set_content("""
            <button onclick="this.disabled=true;
                document.querySelector('output').textContent='fixture-receipt'">Send fixture</button>
            <output></output>
            """)

        def fixture_send(dispatch, target):
            assert dispatch.id == FIXTURE_ID and target.id == FIXTURE_ID and target.route == "manual"
            assert not calls
            calls.append(dispatch.id)
            if native:
                @contextmanager
                def opened(*_args, **_kwargs):
                    yield page

                payload = {"request_id": "e1-native-dispatch", "chat_id": "-123",
                           "text": dispatch.snapshot["body"], "attachment": None}
                with patch.object(browser_worker, "session", opened):
                    assert browser_worker.publish(browser_settings, payload)["state"] == "confirmed"
                    assert browser_worker.publish(browser_settings, payload)["state"] == "confirmed"
                assert page.get_by_role("listitem").count() == 1
                receipt = "fixture-receipt"
            else:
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
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=["api", "worker", "embedded", "identity"],
                        default="embedded", nargs="?")
    role = parser.parse_args().role
    if role == "identity":
        check_postiz(identity_only=True)
        return
    with tempfile.TemporaryDirectory(prefix="editorial-e1-") as directory:
        root = Path(directory) / "project"
        shutil.copytree("/inputs/project", root)
        settings = Settings.load(root)
        database = Database(settings, url=DATABASE)
        if role != "worker":
            database.initialize()
        with database.session() as session:
            assert session.execute(text("select current_database()")).scalar_one() == "editorial_mobile_fixture"
        core = HubService(settings, database, publisher=FixturePublisher(), postiz=FixturePostiz(),
                          bootstrap_targets=False)
        try:
            if role != "worker":
                seed(core)
            if role == "api":
                uvicorn.run(editorial_app(core, ServerState(core)), host="0.0.0.0",  # noqa: S104 - Docker-only internal fixture network
                            port=8092,
                            access_log=False, proxy_headers=False)
                return
            check_api(core, remote=role == "worker")
            if role == "worker":
                check_postiz()
            activate_fixture(core)
            check_dispatch(core, native=role == "worker")
        finally:
            core.close()
    print(json.dumps({"postgresql": "passed", "editorial_api": "passed",
                      "browser_sandbox": "passed", "synthetic_dispatches": 1,
                      "repeated_dispatches": 0, "external_publications": 0,
                      "separate_processes": role == "worker", "native_max_fixture": role == "worker",
                      "postiz_http": role == "worker", "postiz_bridge_pause": role == "worker"}))


if __name__ == "__main__":
    main()
