"""Read the combined E5/E6 native Postiz UI in a disposable owner session."""

import argparse
import base64
import hashlib
import json
import stat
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
EXPECTED_SCHEDULE_SCHEMA = "E5NativeScheduleExpectation/v1"


def load_expected_schedule(path, instance):
    """Load a bounded, non-authoritative E5 row-ID receipt from a read-only bind."""
    if path is None:
        return None
    file_path = Path(path)
    info = file_path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > 16_384:
        raise ValueError("NATIVE_SCHEDULE_EXPECTATION_FILE_INVALID")
    raw = file_path.read_bytes()

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("NATIVE_SCHEDULE_EXPECTATION_INVALID")
            result[key] = value
        return result

    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("NATIVE_SCHEDULE_EXPECTATION_INVALID") from exc
    fields = {
        "schema", "instance_id", "recipe_id", "recipe_revision", "reserve_id",
        "slot_ids", "slot_targets", "snapshot_sha256", "seed_kind",
    }
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError("NATIVE_SCHEDULE_EXPECTATION_INVALID")
    if (value["schema"] != EXPECTED_SCHEDULE_SCHEMA or value["instance_id"] != instance
            or not isinstance(value["recipe_id"], str) or not value["recipe_id"]
            or len(value["recipe_id"]) > 128
            or type(value["recipe_revision"]) is not int or value["recipe_revision"] < 1
            or not isinstance(value["reserve_id"], str) or not value["reserve_id"]
            or len(value["reserve_id"]) > 128
            or not isinstance(value["slot_ids"], list) or len(value["slot_ids"]) != 2
            or any(not isinstance(item, str) or not item or len(item) > 128 for item in value["slot_ids"])
            or len(set(value["slot_ids"])) != 2
            or not isinstance(value["slot_targets"], list) or len(value["slot_targets"]) != 2
            or not isinstance(value["snapshot_sha256"], str)
            or len(value["snapshot_sha256"]) != 64
            or any(char not in "0123456789abcdef" for char in value["snapshot_sha256"])
            or not isinstance(value["seed_kind"], str)
            or value["seed_kind"] not in {"planner-fixture-no-s10", "approved-s10-c05"}):
        raise ValueError("NATIVE_SCHEDULE_EXPECTATION_INVALID")
    slot_targets = value["slot_targets"]
    if any(not isinstance(item, dict) or set(item) != {"slot_id", "platform", "target_id"}
           or item["slot_id"] not in value["slot_ids"]
           or not isinstance(item["platform"], str)
           or item["platform"] not in {"max", "telegram"}
           or not isinstance(item["target_id"], str) or not item["target_id"]
           or len(item["target_id"]) > 128 for item in slot_targets):
        raise ValueError("NATIVE_SCHEDULE_EXPECTATION_INVALID")
    if ({item["slot_id"] for item in slot_targets} != set(value["slot_ids"])
            or {(item["platform"], item["target_id"]) for item in slot_targets}
            != {("max", "synthetic-max"), ("telegram", "synthetic-telegram")}):
        raise ValueError("NATIVE_SCHEDULE_EXPECTATION_INVALID")
    return value


def verify_expected_schedule(expected, slots, reserves):
    if expected is None:
        return
    if len(slots) != 2 or len(reserves) != 1:
        raise ValueError("NATIVE_SCHEDULE_EXPECTATION_MISMATCH")
    if {entry.get("slot_id") for entry in slots} != set(expected["slot_ids"]):
        raise ValueError("NATIVE_SCHEDULE_EXPECTATION_MISMATCH")
    if any(entry.get("logical_id") != expected["recipe_id"] for entry in slots):
        raise ValueError("NATIVE_SCHEDULE_EXPECTATION_MISMATCH")
    observed_targets = {
        (entry.get("slot_id"), target.get("platform"), target.get("target_id"))
        for entry in slots for target in entry.get("targets", [])
    }
    if observed_targets != {
        (item["slot_id"], item["platform"], item["target_id"])
        for item in expected["slot_targets"]
    }:
        raise ValueError("NATIVE_SCHEDULE_EXPECTATION_MISMATCH")
    reserve = reserves[0]
    if (reserve.get("reserve_id") != expected["reserve_id"]
            or reserve.get("recipe_id") != expected["recipe_id"]
            or reserve.get("recipe_revision") != expected["recipe_revision"]):
        raise ValueError("NATIVE_SCHEDULE_EXPECTATION_MISMATCH")


def _is_sha256(value):
    return (isinstance(value, str) and len(value) == 64
            and all(char in "0123456789abcdef" for char in value))


def load_expected_finance(path, instance, withdrawn):
    """Load exact historical facts and event projections for this fixture phase."""
    file_path = Path(path)
    if not stat.S_ISREG(file_path.lstat().st_mode):
        raise ValueError("NATIVE_FINANCE_EXPECTATION_INVALID")
    with file_path.open("rb") as stream:
        raw = stream.read(65_537)
    if len(raw) > 65_536:
        raise ValueError("NATIVE_FINANCE_EXPECTATION_INVALID")

    def unique_object(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("NATIVE_FINANCE_EXPECTATION_INVALID")
        return result

    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("NATIVE_FINANCE_EXPECTATION_INVALID") from exc
    fields = {"schema", "instance_id", "events", "facts_state", "facts"}
    if (not isinstance(value, dict) or set(value) != fields
            or value["schema"] != "E6NativeFinanceExpectation/v1"
            or value["instance_id"] != instance):
        raise ValueError("NATIVE_FINANCE_EXPECTATION_INVALID")
    events = value["events"]
    event_fields = {"event_id", "title", "url", "source_id", "event_at"}
    if (not isinstance(events, list)
            or any(not isinstance(event, dict) or set(event) != event_fields
                   or any(not isinstance(field, str) or not field for field in event.values())
                   for event in events)
            or len({event["event_id"] for event in events}) != len(events)):
        raise ValueError("NATIVE_FINANCE_EXPECTATION_INVALID")
    facts = value["facts"]
    if withdrawn:
        if value["facts_state"] != "rights_review" or facts is not None:
            raise ValueError("NATIVE_FINANCE_EXPECTATION_INVALID")
    elif (value["facts_state"] != "historical_review" or not isinstance(facts, dict)
            or set(facts) - {"evidence_sha256"} != {"body", "fact_count", "conflict_count"}
            or not isinstance(facts["body"], str) or not facts["body"]
            or ("evidence_sha256" in facts and not _is_sha256(facts["evidence_sha256"]))
            or type(facts["fact_count"]) is not int or facts["fact_count"] < 1
            or type(facts["conflict_count"]) is not int or facts["conflict_count"] < 0):
        raise ValueError("NATIVE_FINANCE_EXPECTATION_INVALID")
    return value


def verify_expected_finance(expected, data):
    """Check all event identities and the persisted historical preview projection."""
    actual_events = data["events"]
    actual_facts = data["facts"]
    expected_facts = expected["facts"]
    if expected_facts is not None:
        if not isinstance(actual_facts, dict) or not _is_sha256(actual_facts.get("evidence_sha256")):
            raise ValueError("NATIVE_FINANCE_EXPECTATION_MISMATCH")
        if "evidence_sha256" not in expected_facts:
            actual_facts = {key: value for key, value in actual_facts.items() if key != "evidence_sha256"}
    if (len(actual_events) != len(expected["events"])
            or {event["event_id"]: event for event in actual_events}
            != {event["event_id"]: event for event in expected["events"]}
            or data["facts_state"] != expected["facts_state"]
            or actual_facts != expected_facts):
        raise ValueError("NATIVE_FINANCE_EXPECTATION_MISMATCH")


def check(profile, instance, withdrawn=False, *, loopback_certificate=None, expected_schedule=None,
          expected_finance=None):
    if instance != "e56-" + profile or profile not in {"recipes", "finance"}:
        raise ValueError("DEDICATED_E56_INSTANCE_REQUIRED")
    expected = load_expected_schedule(expected_schedule, instance) if profile == "recipes" else None
    if expected_finance is not None:
        if profile != "finance":
            raise ValueError("NATIVE_FINANCE_EXPECTATION_INVALID")
        expected = load_expected_finance(expected_finance, instance, withdrawn)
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
                observed = {}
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
                    observed[kind] = data["entries"]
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
                verify_expected_schedule(expected, observed["slot"], observed["reserve"])
            else:
                status, data = _get_json(context, path + "/finance-digest")
                assert (
                    status == 200
                    and data["instance_id"] == instance
                    and data["publishable"] is False
                )
                if expected is None:
                    assert (
                        len(data["events"]) == (0 if withdrawn else 1)
                        and data["facts"]["conflict_count"] == 1
                    )
                    assert (
                        data["facts"]["fact_count"] == 2 and data["facts_state"] == "historical_review"
                    )
                else:
                    verify_expected_finance(expected, data)
                region.get_by_role("button", name="Показать сводку").click()
                if data["facts"] is None:
                    region.get_by_text("Проверьте права на источники показателей.", exact=True).wait_for()
                    assert region.locator("pre").count() == 0
                else:
                    region.locator("pre").wait_for()
                    assert region.locator("pre").inner_text() == data["facts"]["body"]
                for event in data["events"]:
                    assert (
                        event["url"] in [
                            link.get_attribute("href")
                            for link in region.get_by_role("link", name=event["title"], exact=True).all()
                        ]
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
    parser.add_argument("--expected-schedule", type=Path)
    parser.add_argument("--expected-finance", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.profile, "e56-" + args.profile, args.withdrawn,
                           loopback_certificate=args.loopback_certificate,
                           expected_schedule=args.expected_schedule,
                           expected_finance=args.expected_finance)))
