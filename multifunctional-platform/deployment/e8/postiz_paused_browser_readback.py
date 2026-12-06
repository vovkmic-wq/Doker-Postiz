"""Read-only browser verification of a restored paused E3 Postiz profile."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import socket
import stat
import time
from pathlib import Path
from urllib.parse import urlsplit


ORIGIN = "http://127.0.0.1:14007"
NEWS_INSTANCE = "news-ru-template"
NEWS_TLS_HOST = "postiz-news.vm113.home.arpa"
HEADERS = {
    "X-Editorial-Contract-Version": "1",
    "X-Editorial-Contract-Digest":
        "sha256:09b3541762dcdca6e3fa5ec58d7b0b6747531f40af7a08838b560d287195da61",
}
READ_PATHS = (
    "/api/editorial/profile-instances/",
    "/api/editorial/profile-target-bindings",
)
PROFILES = {"news", "recipes", "finance", "trend-media"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
KNOWN_BLOCKED = {
    ("GET", "https", "js.stripe.com", "/clover/stripe.js"),
    ("GET", "https", "cdn.jsdelivr.net", "/gh/lipis/flag-icons/flags/4x3/gb.svg"),
    ("POST", "http", "127.0.0.1:14007", "/api/copilot/chat"),
}
_FAILURE_STAGE = "init"


def profile_hashes(instance_id: str, record: object, activation: object,
                   bindings: object, rendered_config: object) -> tuple[str, str]:
    news_fixture = instance_id == NEWS_INSTANCE
    if not news_fixture and instance_id not in {f"e3-{profile}" for profile in PROFILES}:
        raise ValueError("E8_INSTANCE_ID_INVALID")
    if not isinstance(record, dict) or record.get("instance_id") != instance_id:
        raise ValueError("E8_PROFILE_READ_INVALID")
    config = record.get("config")
    profile = "news" if news_fixture else instance_id.removeprefix("e3-")
    sources = config.get("sources") if isinstance(config, dict) else None
    if (not isinstance(config, dict) or config.get("instance_id") != instance_id
            or config.get("profile") != profile or config.get("state") != "paused"
            or config.get("approval") != {"mode": "manual"}
            or not isinstance(sources, list) or len(sources) != (2 if news_fixture else 0)):
        raise ValueError("E8_PROFILE_NOT_PAUSED_MANUAL")
    publication = config.get("publication")
    revision = record.get("revision")
    if (not isinstance(publication, dict) or publication.get("targets") != []
            or not isinstance(revision, str) or not revision):
        raise ValueError("E8_PROFILE_TARGETS_OR_REVISION_INVALID")
    if (not isinstance(activation, dict) or activation.get("instance_id") != instance_id
            or activation.get("state") != "paused" or activation.get("source_ids") != []
            or activation.get("profile_revision") != revision):
        raise ValueError("E8_ACTIVATION_NOT_PAUSED_OR_STALE")
    if not isinstance(bindings, list) or bindings:
        raise ValueError("E8_TARGET_BINDINGS_NOT_EMPTY")
    if rendered_config != config:
        raise ValueError("E8_UI_CONFIG_MISMATCH")
    revision_sha = hashlib.sha256(revision.encode("utf-8")).hexdigest()
    config_json = json.dumps(config, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return revision_sha, hashlib.sha256(config_json.encode("utf-8")).hexdigest()


def read_login() -> tuple[str, str]:
    path = Path(os.environ["E8_TEST_LOGIN_FILE"])
    if not path.is_absolute() or path.is_symlink() or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("E8_LOGIN_FILE_INVALID")
    if os.name == "posix" and path.stat().st_mode & 0o077:
        raise ValueError("E8_LOGIN_FILE_PERMISSIONS_INVALID")
    value = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(value, dict) or set(value) != {"email", "password"}
            or not isinstance(value["email"], str)
            or not value["email"].lower().endswith(".invalid")
            or not isinstance(value["password"], str)
            or not 12 <= len(value["password"]) <= 256):
        raise ValueError("E8_SYNTHETIC_LOGIN_REQUIRED")
    return value["email"], value["password"]


def run(instance_id: str, expected_revision: str, expected_config: str, *,
        loopback_certificate: Path | None = None) -> dict:
    global _FAILURE_STAGE
    _FAILURE_STAGE = "validate_input"
    if ((instance_id == NEWS_INSTANCE) != (loopback_certificate is not None)
            or (instance_id != NEWS_INSTANCE
                and not re.fullmatch(r"e3-(news|recipes|finance|trend-media)", instance_id))
            or not re.fullmatch(r"[a-f0-9]{64}", expected_revision)
            or not re.fullmatch(r"[a-f0-9]{64}", expected_config)):
        raise ValueError("E8_READBACK_EXPECTATION_INVALID")
    email, password = read_login()
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError:
        raise ValueError("E8_PLAYWRIGHT_UNAVAILABLE") from None
    origin = ORIGIN
    chrome_args = []
    if loopback_certificate is not None:
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization

        addresses = {info[4][0] for info in socket.getaddrinfo(NEWS_TLS_HOST, 443)}
        if addresses != {"127.0.0.1"}:
            raise ValueError("E8_BROWSER_LOOPBACK_REQUIRED")
        certificate = x509.load_pem_x509_certificate(loopback_certificate.read_bytes())
        spki = certificate.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        pin = base64.b64encode(hashlib.sha256(spki).digest()).decode("ascii")
        origin = f"https://{NEWS_TLS_HOST}"
        chrome_args = ["--no-sandbox", "--no-proxy-server",
                       f"--host-resolver-rules=MAP {NEWS_TLS_HOST} 127.0.0.1",
                       f"--ignore-certificate-errors-spki-list={pin}"]
    expected_origin = urlsplit(origin)

    external_blocked = 0
    unexpected_external = 0
    known_background_blocked = 0
    blocked_mutations = 0
    unexpected_mutations = 0
    page_errors = 0

    def note_page_error(_error) -> None:
        nonlocal page_errors
        page_errors += 1

    def guard(route) -> None:
        nonlocal external_blocked, unexpected_external, known_background_blocked
        nonlocal blocked_mutations, unexpected_mutations
        request = route.request
        parsed = urlsplit(request.url)
        exact = (parsed.scheme == expected_origin.scheme and parsed.netloc == expected_origin.netloc
                 and parsed.username is None and parsed.password is None)
        if not exact:
            external_blocked += 1
            if (request.method, parsed.scheme.lower(), parsed.netloc.lower(), parsed.path) in KNOWN_BLOCKED:
                known_background_blocked += 1
            else:
                unexpected_external += 1
            route.abort()
            return
        if request.method.upper() not in SAFE_METHODS:
            blocked_mutations += 1
            if (request.method.upper(), "http", "127.0.0.1:14007", parsed.path) not in KNOWN_BLOCKED:
                unexpected_mutations += 1
            route.abort()
            return
        route.continue_()

    with sync_playwright() as playwright:
        _FAILURE_STAGE = "launch_browser"
        browser = playwright.chromium.launch(headless=True, executable_path="/usr/bin/google-chrome",
                                             args=chrome_args)
        context = browser.new_context(service_workers="block", viewport={"width": 1440, "height": 960})
        try:
            if loopback_certificate is not None:
                _FAILURE_STAGE = "registration_check"
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline:
                    try:
                        ready = context.request.get(origin + "/api/auth/can-register",
                                                    max_redirects=0, timeout=3000)
                        if ready.status == 200 and ready.json().get("register") is False:
                            break
                    except PlaywrightError:
                        pass
                    time.sleep(1)
                else:
                    raise ValueError("E8_BROWSER_REGISTRATION_NOT_READY")
            _FAILURE_STAGE = "login"
            login = context.request.post(
                origin + "/api/auth/login",
                data={"email": email, "password": password, "provider": "LOCAL"},
                max_redirects=0, timeout=15000,
            )
            if login.status != 200:
                raise ValueError(f"E8_TEST_OWNER_LOGIN_FAILED_HTTP_{login.status}")
            context.route("**/*", guard)
            page = context.new_page()
            page.on("pageerror", note_page_error)
            _FAILURE_STAGE = "open_profiles"
            response = page.goto(origin + "/profiles", wait_until="domcontentloaded", timeout=30000)
            if (response is None or response.status >= 400 or page.url != origin + "/profiles"):
                raise ValueError("E8_PROFILES_PAGE_FAILED")
            editor = page.get_by_label("JSON конфигурации (state=paused, approval=manual)")
            editor.wait_for(state="visible", timeout=30000)
            if editor.count() != 1:
                raise ValueError("E8_PROFILE_EDITOR_NOT_UNIQUE")

            def wait_for_profile_config() -> None:
                page.wait_for_function(
                    """instanceId => {
                      const node = document.querySelector('textarea');
                      try {
                        const config = JSON.parse(node?.value ?? 'null');
                        return config?.instance_id === instanceId && config?.state === 'paused';
                      } catch { return false; }
                    }""",
                    arg=instance_id, timeout=15000,
                )

            def browser_read() -> tuple[dict, dict, list, dict]:
                global _FAILURE_STAGE
                _FAILURE_STAGE = "browser_api_read"
                result = page.evaluate(
                    """async ({instanceId, headers}) => {
                      const paths = [
                        `/api/editorial/profile-instances/${encodeURIComponent(instanceId)}`,
                        `/api/editorial/profile-instances/${encodeURIComponent(instanceId)}/activation`,
                        '/api/editorial/profile-target-bindings',
                      ];
                      const values = [];
                      for (const path of paths) {
                        const response = await fetch(path, {method:'GET', credentials:'same-origin',
                          cache:'no-store', redirect:'error', headers});
                        let body = null;
                        try { body = await response.json(); } catch {}
                        values.push({status: response.status, body});
                      }
                      let rendered = null;
                      try { rendered = JSON.parse(document.querySelector('textarea')?.value ?? 'null'); } catch {}
                      return {values, rendered};
                    }""",
                    {"instanceId": instance_id, "headers": HEADERS},
                )
                if (not isinstance(result, dict) or not isinstance(result.get("values"), list)
                        or len(result["values"]) != 3
                        or any(row.get("status") != 200 for row in result["values"])):
                    raise ValueError("E8_BROWSER_API_READ_FAILED")
                return (result["values"][0]["body"], result["values"][1]["body"],
                        result["values"][2]["body"], result.get("rendered"))

            _FAILURE_STAGE = "wait_initial_ui_config"
            wait_for_profile_config()
            _FAILURE_STAGE = "read_initial_state"
            record, activation, bindings, rendered = browser_read()
            revision_sha, config_sha = profile_hashes(
                instance_id, record, activation, bindings, rendered,
            )
            if revision_sha != expected_revision or config_sha != expected_config:
                raise ValueError("E8_PROFILE_BASELINE_MISMATCH")

            _FAILURE_STAGE = "reload_profiles"
            page.reload(wait_until="domcontentloaded", timeout=30000)
            editor = page.get_by_label("JSON конфигурации (state=paused, approval=manual)")
            editor.wait_for(state="visible", timeout=30000)
            _FAILURE_STAGE = "wait_reloaded_ui_config"
            wait_for_profile_config()
            _FAILURE_STAGE = "read_reloaded_state"
            record2, activation2, bindings2, rendered2 = browser_read()
            revision_sha2, config_sha2 = profile_hashes(
                instance_id, record2, activation2, bindings2, rendered2,
            )
            if ((revision_sha2, config_sha2) != (revision_sha, config_sha)
                    or (record2, activation2, bindings2) != (record, activation, bindings)):
                raise ValueError("E8_BROWSER_RELOAD_READBACK_MISMATCH")
            if (unexpected_external or unexpected_mutations or page_errors):
                raise ValueError("E8_BROWSER_GUARD_FAILED")
            return {
                "schema": "e8-postiz-paused-browser-readback/v1",
                "state": "passed", "instance_id": instance_id,
                "profile_state": "paused", "approval_mode": "manual",
                "activation_state": "paused", "sources": len(record["config"]["sources"]),
                "publication_targets": 0, "target_bindings": 0,
                "revision_sha256": revision_sha, "config_sha256": config_sha,
                "browser_page": "/profiles", "reloads": 1,
                "http_mutations": 0, "blocked_known_background_requests": known_background_blocked,
                "blocked_external_attempts": external_blocked,
                "unexpected_external_requests": unexpected_external,
                "cookie_values_read": False, "cookie_values_logged": False,
            }
        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance_id")
    parser.add_argument("expected_revision_sha256")
    parser.add_argument("expected_config_sha256")
    parser.add_argument("--loopback-certificate", type=Path)
    args = parser.parse_args()
    try:
        receipt = run(args.instance_id, args.expected_revision_sha256, args.expected_config_sha256,
                      loopback_certificate=args.loopback_certificate)
        print(json.dumps(receipt, sort_keys=True, separators=(",", ":")))
    except Exception as error:
        code = (str(error) if isinstance(error, ValueError)
                and re.fullmatch(r"E8_[A-Z0-9_]{1,90}", str(error))
                else f"E8_BROWSER_READBACK_{_FAILURE_STAGE}_{type(error).__name__.upper()}")
        print(json.dumps({"schema": "e8-postiz-paused-browser-readback/v1",
                          "state": "blocked", "code": code, "http_mutations": 0},
                         sort_keys=True))
        raise SystemExit(1) from None
