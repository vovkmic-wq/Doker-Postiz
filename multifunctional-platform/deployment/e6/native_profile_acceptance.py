"""Read the combined E5/E6 native Postiz UI in a disposable owner session."""

import argparse
import base64
import hashlib
import json
import socket
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from playwright.sync_api import Error as PlaywrightError, sync_playwright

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


TLS_FIXTURE_HOST = "postiz-news.vm113.home.arpa"


def check(profile, instance, withdrawn=False, *, loopback_certificate=None):
    if instance != "e56-" + profile or profile not in {"recipes", "finance"}:
        raise ValueError("DEDICATED_E56_INSTANCE_REQUIRED")
    credentials = _read_login()
    origin = BASE_URL
    chrome_args = ["--no-sandbox"]
    if loopback_certificate is not None:
        addresses = {info[4][0] for info in socket.getaddrinfo(TLS_FIXTURE_HOST, 443)}
        if addresses != {"127.0.0.1"}:
            raise ValueError("E56_TLS_FIXTURE_LOOPBACK_REQUIRED")
        certificate = x509.load_pem_x509_certificate(loopback_certificate.read_bytes())
        spki = certificate.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        pin = base64.b64encode(hashlib.sha256(spki).digest()).decode("ascii")
        origin = f"https://{TLS_FIXTURE_HOST}"
        chrome_args += [
            f"--host-resolver-rules=MAP {TLS_FIXTURE_HOST} 127.0.0.1",
            f"--ignore-certificate-errors-spki-list={pin}",
            "--no-proxy-server",
        ]
    violations = []
    blocked = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=chrome_args)
        context = browser.new_context(service_workers="block")

        def guard(route):
            request = route.request
            kind = _blocked_background_kind(request.method, request.url, origin)
            path = urlsplit(request.url).path
            if kind:
                blocked.append(kind)
                return route.abort()
            if (
                not _same_origin_url(request.url, origin)
                or request.method not in {"GET", "HEAD"}
                or path in _FORBIDDEN_PATHS
                or path.startswith(_FORBIDDEN_PREFIXES)
            ):
                violations.append(True)
                return route.abort()
            route.continue_()

        context.route("**/*", guard)
        if loopback_certificate is not None:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                try:
                    ready = context.request.get(origin + "/api/auth/can-register", max_redirects=0, timeout=3000)
                    if ready.status == 200 and ready.json().get("register") is False:
                        break
                except PlaywrightError:
                    pass
                time.sleep(1)
            else:
                raise ValueError("E56_TLS_FIXTURE_REGISTRATION_NOT_READY")
        login = context.request.post(
            origin + LOGIN_PATH,
            data={"email": credentials[0], "password": credentials[1], "provider": "LOCAL"},
            max_redirects=0,
            timeout=15000,
        )
        if login.status != 200:
            raise ValueError(f"NATIVE_LOGIN_FAILED_HTTP_{login.status}")
        page = context.new_page()
        page.on("pageerror", lambda _: violations.append(True))
        path = PROFILE_LIST_PATH + "/" + instance
        for attempt in range(2):
            response = page.goto(origin + "/profiles") if not attempt else page.reload()
            assert response and response.ok and page.url == origin + "/profiles"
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
    parser.add_argument("--loopback-certificate", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.profile, "e56-" + args.profile, args.withdrawn,
                           loopback_certificate=args.loopback_certificate)))
