"""Read the persisted S19/S20 output through the recipe owner's profile HTTP API."""

import os
import subprocess
from tempfile import TemporaryDirectory
import time
from pathlib import Path
import uuid

import httpx
import psycopg
from profiles_api import PLATFORM_CONTRACT_DIGEST
from profiles_api_entry import create_app
from recipe_schedule_reader import configured_reader
from registry import initialize
from recept_http import ReceptRequestRejected


def check_schedule_view(*, dsn, endpoint, s01, recipe_id, recipe_revision, profile):
    instance_id = profile["instance_id"]
    with psycopg.connect(dsn) as db:
        initialize(db)
    for key, val in {
        "EDITORIAL_INTERNAL_KEY": "fixture-key-" + uuid.uuid4().hex,
        "EDITORIAL_OWNER_USER_ID": "fixture-owner",
        "EDITORIAL_OWNER_ORGANIZATION_ID": "fixture-org",
    }.items():
        os.environ[key] = val
    headers = {
        "X-Editorial-Contract-Version": "1",
        "X-Editorial-Contract-Digest": PLATFORM_CONTRACT_DIGEST,
        "X-Editorial-Key": os.environ["EDITORIAL_INTERNAL_KEY"],
        "X-Editorial-Owner": "fixture-owner",
        "X-Editorial-Organization": "fixture-org",
    }
    with TemporaryDirectory(prefix="e5-schedule-") as directory:
        secret = Path(directory) / "token"
        with secret.open("x", encoding="utf-8") as stream:
            stream.write(s01.token)
        reader = configured_reader({"RECIPE_SCHEDULE_TOKEN_FILE": str(secret)})
    app = create_app(
        object(),
        store=object(),
        scope_instance_id=instance_id,
        control_connection_factory=lambda: psycopg.connect(dsn),
        recipe_schedule_reader=reader,
    )
    url = endpoint(app)
    with httpx.Client(base_url=url, timeout=8, trust_env=False) as browser:
        path = f"/internal/editorial/profile-instances/{instance_id}"
        assert (
            browser.put(
                path,
                json={
                    "command_id": str(uuid.uuid4()),
                    "expected_revision": None,
                    "config": profile,
                },
                headers=headers,
            ).status_code
            == 200
        )
        schedule = path + "/recipe-schedule"
        assert (
            browser.get(
                schedule + "/slot", headers={**headers, "X-Editorial-Owner": "other"}
            ).status_code
            == 403
        )
        assert (
            browser.get(
                schedule.replace(instance_id, "foreign-profile") + "/slot", headers=headers
            ).status_code
            == 404
        )
        slots = browser.get(schedule + "/slot", headers=headers)
        slots.raise_for_status()
        page = slots.json()
        assert (
            page["instance_id"] == instance_id
            and page["schema"] == "RecipeSchedule/v1"
            and page["next_cursor"] is None
        )
        assert len(page["entries"]) == 2 and {
            s["targets"][0]["platform"] for s in page["entries"]
        } == {"max", "telegram"}
        assert {s["logical_id"] for s in page["entries"]} == {recipe_id}
        assert all("evidence" not in s and s["state"] == "reserved" for s in page["entries"])
        entries = browser.get(schedule + "/reserve", headers=headers).json()["entries"]
        assert (
            len(entries) == 1
            and entries[0]["recipe_id"] == recipe_id
            and entries[0]["recipe_revision"] == recipe_revision
        )
        assert (
            browser.get(schedule + "/slot", params={"cursor": "/bad"}, headers=headers).status_code
            == 422
        )
    first = s01.post("state.list", {"kind": "slot", "limit": 1})
    assert len(first["entries"]) == 1 and 16 <= len(first["next_cursor"]) <= 512
    cursor = first["next_cursor"]
    second = s01.post("state.list", {"kind": "slot", "limit": 1, "cursor": cursor})
    assert len(second["entries"]) == 1 and "next_cursor" not in second
    assert [first["entries"][0]["id"], second["entries"][0]["id"]] == [
        entry["slot_id"] for entry in page["entries"]
    ]
    for kind, value in (
        ("reserve", cursor),
        ("slot", ("A" if cursor[0] != "A" else "B") + cursor[1:]),
    ):
        try:
            s01.post("state.list", {"kind": kind, "limit": 1, "cursor": value})
        except ReceptRequestRejected as exc:
            assert exc.status_code == 400
        else:
            raise AssertionError("Cross-kind or modified cursor accepted")
    if os.getenv("E5_SCHEDULE_BROWSER_FIXTURE"):
        browse_schedule(Path(os.environ["E5_SCHEDULE_BROWSER_FIXTURE"]), recipe_id)
    for op, payload in (
        ("state.list", {"kind": "recipe", "limit": 1}),
        ("state.read", {"resource": {"kind": "recipe", "id": recipe_id}}),
    ):
        try:
            s01.post(op, payload)
        except ReceptRequestRejected as exc:
            assert exc.status_code == 403
        else:
            raise AssertionError("Read-only schedule credential exceeded its scope")


def browse_profile(fixture, profile, verify):
    from playwright.sync_api import sync_playwright
    import playwright

    runtime = Path(playwright.__file__).parent / "driver/node"
    env = {
        **os.environ,
        "FRONTEND_URL": "http://127.0.0.1:14007",
        "EDITORIAL_INTERNAL_PORT": "18092",
        "EDITORIAL_INTERNAL_URL": "http://127.0.0.1:18092/internal/editorial",
    }
    with subprocess.Popen(
        [str(runtime), str(Path(__file__).with_name("schedule_browser_gateway.cjs")), str(fixture), profile],
        env=env,
    ) as gateway:
        try:
            for _ in range(80):
                if gateway.poll() is not None:
                    raise RuntimeError("Browser fixture gateway failed")
                try:
                    if (
                        httpx.get(env["FRONTEND_URL"], timeout=1, trust_env=False).status_code
                        == 200
                    ):
                        break
                except httpx.HTTPError:
                    time.sleep(0.1)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    executable_path="/usr/bin/google-chrome", args=["--no-sandbox"]
                )
                page = browser.new_page()
                attempted = []

                def limit_requests(route):
                    if route.request.method != "GET" or not route.request.url.startswith(
                        env["FRONTEND_URL"] + "/"
                    ):
                        attempted.append(route.request.method)
                        return route.abort()
                    return route.continue_()

                page.route("**/*", limit_requests)
                page.goto(env["FRONTEND_URL"])
                verify(page)
                assert not attempted
                browser.close()
        finally:
            gateway.terminate()


def browse_schedule(fixture, recipe_id):
    def verify(page):
        area = page.get_by_role("region", name="Рецептурное расписание")
        area.get_by_role("button", name="Показать слоты").click()
        area.get_by_text("MAX / synthetic-max", exact=False).wait_for()
        area.get_by_text("TELEGRAM / synthetic-telegram", exact=False).wait_for()
        assert area.get_by_role("listitem").count() == 2
        area.get_by_role("button", name="Показать резерв").click()
        area.get_by_text("ревизия 1", exact=False).wait_for()
        assert area.get_by_role("listitem").count() == 1 and recipe_id in area.inner_text()
        page.reload()
        area.get_by_role("button", name="Показать слоты").click()
        area.get_by_text("MAX / synthetic-max", exact=False).wait_for()
        assert area.get_by_role("listitem").count() == 2

    browse_profile(fixture, "recipes", verify)
    print("E5_SCHEDULE_BROWSER_RWR_OK slots=2 reserve=1 origin=loopback requests=GET")
