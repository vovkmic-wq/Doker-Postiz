"""Read the combined E5/E6 native Postiz UI in a disposable owner session."""

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "e3"))
from browser_probe import (
    BASE_URL,
    LOGIN_PATH,
    PROFILE_LIST_PATH,
    _FORBIDDEN_PATHS,
    _FORBIDDEN_PREFIXES,
    _blocked_background_kind,
    _get_json,
    _read_login,
    _same_origin_url,
)


def check(profile, instance, withdrawn=False):
    if instance != "e56-" + profile or profile not in {"recipes", "finance"}:
        raise ValueError("DEDICATED_E56_INSTANCE_REQUIRED")
    credentials = _read_login()
    violations = []
    blocked = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path="/usr/bin/google-chrome", args=["--no-sandbox"]
        )
        context = browser.new_context(service_workers="block")

        def guard(route):
            request = route.request
            kind = _blocked_background_kind(request.method, request.url)
            path = urlsplit(request.url).path
            if kind:
                blocked.append(kind)
                return route.abort()
            if (
                not _same_origin_url(request.url)
                or request.method not in {"GET", "HEAD"}
                or path in _FORBIDDEN_PATHS
                or path.startswith(_FORBIDDEN_PREFIXES)
            ):
                violations.append(True)
                return route.abort()
            route.continue_()

        context.route("**/*", guard)
        login = context.request.post(
            BASE_URL + LOGIN_PATH,
            data={"email": credentials[0], "password": credentials[1], "provider": "LOCAL"},
            max_redirects=0,
            timeout=15000,
        )
        if login.status != 200:
            raise ValueError("NATIVE_LOGIN_FAILED")
        page = context.new_page()
        page.on("pageerror", lambda _: violations.append(True))
        path = PROFILE_LIST_PATH + "/" + instance
        for attempt in range(2):
            response = page.goto(BASE_URL + "/profiles") if not attempt else page.reload()
            assert response and response.ok and page.url == BASE_URL + "/profiles"
            status, row = _get_json(context, path)
            assert (
                status == 200
                and row["instance_id"] == instance
                and row["config"]["profile"] == profile
            )
            assert row["config"]["state"] == "paused" and row["config"]["approval"] == {
                "mode": "manual"
            }
            assert row["config"]["publication"]["targets"] == []
            region = page.get_by_role(
                "region",
                name="Рецептурное расписание" if profile == "recipes" else "Финансовая сводка",
            )
            if profile == "recipes":
                for kind, label, size in [
                    ("slot", "Показать слоты", 2),
                    ("reserve", "Показать резерв", 1),
                ]:
                    status, data = _get_json(context, path + "/recipe-schedule/" + kind)
                    assert (
                        status == 200
                        and data["instance_id"] == instance
                        and len(data["entries"]) == size
                    )
                    region.get_by_role("button", name=label).click()
                    if kind == "slot":
                        for slot in data["entries"]:
                            target = slot["targets"][0]
                            region.get_by_text(
                                target["platform"].upper() + " / " + target["target_id"],
                                exact=False,
                            ).wait_for()
                    else:
                        region.get_by_text(data["entries"][0]["recipe_id"], exact=False).wait_for()
                    assert region.get_by_role("listitem").count() == size
            else:
                status, data = _get_json(context, path + "/finance-digest")
                assert (
                    status == 200
                    and data["instance_id"] == instance
                    and data["publishable"] is False
                )
                assert (
                    len(data["events"]) == (0 if withdrawn else 1)
                    and data["facts"]["conflict_count"] == 1
                )
                assert (
                    data["facts"]["fact_count"] == 2 and data["facts_state"] == "historical_review"
                )
                region.get_by_role("button", name="Показать сводку").click()
                region.locator("pre").wait_for()
                assert region.locator("pre").inner_text() == data["facts"]["body"]
                for event in data["events"]:
                    assert (
                        region.get_by_role("link", name=event["title"]).get_attribute("href")
                        == event["url"]
                    )
                assert region.get_by_role("link").count() == len(data["events"])
            foreign = "e56-" + ("finance" if profile == "recipes" else "recipes")
            status, _ = _get_json(context, PROFILE_LIST_PATH + "/" + foreign)
            assert status == 404
        assert not violations
        browser.close()
    return {
        "profile": profile,
        "native_owner_login": True,
        "reload": True,
        "foreign_http": 404,
        "blocked_background": len(blocked),
        "external_requests_sent": 0,
        "editorial_writes": 0,
        "withdrawn": withdrawn,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=["finance", "recipes"])
    parser.add_argument("--withdrawn", action="store_true")
    args = parser.parse_args()
    print(json.dumps(check(args.profile, "e56-" + args.profile, args.withdrawn)))
