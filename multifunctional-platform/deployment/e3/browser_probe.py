"""Synthetic owner-only browser read/write/read acceptance for the E3 profile UI.

The probe is deliberately pinned to a disposable loopback Postiz test stack. It
authenticates through the native Postiz login form in an ephemeral Playwright
context, but never reads, persists, exports, or logs cookie values. The only
permitted profile mutation is creating the configured instance through /profiles.
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
from pathlib import Path
from urllib.parse import urlsplit

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import BrowserContext, Route, WebSocketRoute


BASE_URL = "http://127.0.0.1:14007"
BASE_ORIGIN = BASE_URL
LOGIN_PATH = "/api/auth/login"
PROFILE_LIST_PATH = "/api/editorial/profile-instances"
TARGET_BINDINGS_PATH = "/api/editorial/profile-target-bindings"
CONTRACT_HEADERS = {
    "X-Editorial-Contract-Version": "1",
    "X-Editorial-Contract-Digest":
        "sha256:09b3541762dcdca6e3fa5ec58d7b0b6747531f40af7a08838b560d287195da61",
}
_INSTANCE_ID = re.compile(r"^[a-z][a-z0-9-]{2,47}$")
_PROFILES = {"science", "news", "recipes", "finance", "trend-media"}
_LOGIN_KEYS = {"email", "password"}
_REPO_ROOT = Path(__file__).resolve().parents[3]
_FORBIDDEN_PATHS = {
    "/api/editorial/routes",
    "/api/editorial/route-action",
    "/api/editorial/control",
    "/api/editorial/settings",
}
_FORBIDDEN_PREFIXES = (
    "/api/editorial/dispatch",
    "/api/editorial/publish",
    "/api/editorial/approval",
)
_BLOCKED_BACKGROUND_EXTERNAL = {
    ("GET", "https", "js.stripe.com", "/clover/stripe.js"): "stripe-loader",
    ("GET", "https", "cdn.jsdelivr.net", "/gh/lipis/flag-icons/flags/4x3/gb.svg"):
        "flag-icon",
}
_BLOCKED_BACKGROUND_LOCAL = {
    ("POST", "http", "127.0.0.1:14007", "/api/copilot/chat"): "copilot-prefetch",
}
_POSTIZ_FONT_STYLESHEET = "https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;700&display=swap"


class ProbeFailure(Exception):
    """A stable, redacted browser-probe result code."""

    def __init__(self, code: str, *, diagnostic: dict | None = None):
        super().__init__(code)
        self.code = code
        self.diagnostic = diagnostic


def _read_login() -> tuple[str, str]:
    raw_path = os.environ.get("E3_TEST_LOGIN_FILE", "")
    if not raw_path:
        raise ProbeFailure("E3_LOGIN_FILE_REQUIRED")
    path = Path(raw_path)
    try:
        if not path.is_absolute():
            path = _REPO_ROOT / path
        lexical_path = Path(os.path.abspath(path))
        lexical_path.relative_to(_REPO_ROOT / "data")
        resolved_path = path.resolve(strict=True)
        resolved_path.relative_to((_REPO_ROOT / "data").resolve())
        if path.is_symlink() or not stat.S_ISREG(resolved_path.stat().st_mode):
            raise ValueError
        raw = resolved_path.read_bytes()
        if not 1 <= len(raw) <= 8192:
            raise ValueError
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, ValueError):
        raise ProbeFailure("E3_LOGIN_FILE_INVALID") from None
    if (not isinstance(value, dict) or set(value) != _LOGIN_KEYS
            or not isinstance(value.get("email"), str)
            or not value["email"].lower().endswith(".invalid")
            or len(value["email"]) > 254
            or not isinstance(value.get("password"), str)
            or not 12 <= len(value["password"]) <= 256
            or "\n" in value["password"] or "\r" in value["password"]):
        raise ProbeFailure("E3_SYNTHETIC_LOGIN_REQUIRED")
    return value["email"], value["password"]


def _configuration() -> tuple[str, str, str | None]:
    instance_id = os.environ.get("E3_INSTANCE_ID", "")
    profile = os.environ.get("E3_PROFILE", "")
    forbidden = os.environ.get("E3_FORBIDDEN_INSTANCE_ID") or None
    if not _INSTANCE_ID.fullmatch(instance_id) or profile not in _PROFILES:
        raise ProbeFailure("E3_INSTANCE_CONFIGURATION_INVALID")
    if forbidden is not None and (
        not _INSTANCE_ID.fullmatch(forbidden) or forbidden == instance_id
    ):
        raise ProbeFailure("E3_FORBIDDEN_INSTANCE_INVALID")
    return instance_id, profile, forbidden


def _same_origin_url(url: str, origin: str = BASE_ORIGIN) -> bool:
    try:
        parsed = urlsplit(url)
        expected = urlsplit(origin)
        return (
            parsed.scheme == expected.scheme
            and parsed.netloc == expected.netloc
            and parsed.username is None
            and parsed.password is None
        )
    except ValueError:
        return False


def _exact_loopback_endpoint(url: str, expected_path: str) -> bool:
    """Match one loopback endpoint without query strings or fragments."""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    return (
        _same_origin_url(url)
        and parsed.path == expected_path
        and not parsed.query
        and not parsed.fragment
    )


def _allowed_login_request(method: str, path: str, headers: dict[str, str], body: object,
                           *, email: str, password: str) -> bool:
    """Allow only the native login form's exact synthetic credential payload."""
    return (
        method == "POST"
        and path == LOGIN_PATH
        and headers.get("origin") == BASE_ORIGIN
        and headers.get("content-type", "").lower().startswith("application/json")
        and isinstance(body, dict)
        and set(body) == {"email", "password", "provider", "providerToken"}
        and body.get("email") == email
        and body.get("password") == password
        and body.get("provider") == "LOCAL"
        and body.get("providerToken") == ""
    )


def _login_timeout_code(*, request_seen: bool, request_allowed: bool) -> str:
    """Distinguish a missing browser request from a blocked request or missing response."""
    if request_allowed:
        return "E3_TEST_OWNER_LOGIN_RESPONSE_TIMEOUT"
    if request_seen:
        return "E3_TEST_OWNER_LOGIN_REQUEST_REJECTED"
    return "E3_TEST_OWNER_LOGIN_REQUEST_NOT_OBSERVED"


def _block_websocket(route: WebSocketRoute, attempts: list[dict[str, str]]) -> None:
    """Block every browser WebSocket and retain only redacted endpoint metadata."""
    try:
        parsed = urlsplit(route.url)
        endpoint = {
            "scheme": parsed.scheme.lower(),
            "host": parsed.netloc.lower(),
        }
        if parsed.username is not None or parsed.password is not None:
            endpoint = {"scheme": "<invalid>", "host": "<invalid>"}
    except (AttributeError, ValueError):
        endpoint = {"scheme": "<invalid>", "host": "<invalid>"}
    attempts.append(endpoint)
    route.close(code=1008, reason="E3 browser probe blocks WebSocket")


def _blocked_background_kind(method: str, url: str, origin: str = BASE_ORIGIN) -> str | None:
    """Recognize only the exact upstream background requests seen on E3 /profiles.

    The browser route always aborts these requests before they reach a network.
    Only the literal upstream font URL may contain a query.
    """
    if method.upper() == "GET" and url == _POSTIZ_FONT_STYLESHEET:
        return "postiz-font-stylesheet"
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if (parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment):
        return None
    key = (method.upper(), parsed.scheme.lower(), parsed.netloc.lower(), parsed.path)
    if _same_origin_url(url, origin):
        return _BLOCKED_BACKGROUND_LOCAL.get((key[0], "http", "127.0.0.1:14007", key[3]))
    return _BLOCKED_BACKGROUND_EXTERNAL.get(key)


def _get_json(context: BrowserContext, path: str) -> tuple[int, object]:
    """Fetch through the browser's same-origin cookie jar without exposing it."""
    result = context.pages[0].evaluate(
        """async ({path, headers}) => {
          const response = await fetch(path, {
            method: 'GET', credentials: 'same-origin', cache: 'no-store',
            redirect: 'error', headers,
          });
          let body;
          try { body = await response.json(); } catch { body = null; }
          return {status: response.status, body};
        }""",
        {"path": path, "headers": CONTRACT_HEADERS},
    )
    if not isinstance(result, dict) or type(result.get("status")) is not int:
        raise ProbeFailure("E3_BROWSER_READ_INVALID")
    return result["status"], result.get("body")


def _has_visible_exact_heading(page, name: str) -> bool:
    """Check duplicate responsive headings without triggering Playwright strict mode."""
    headings = page.get_by_role("heading", name=name, exact=True)
    return any(headings.nth(index).is_visible() for index in range(headings.count()))


def _validate_profile(record: object, *, instance_id: str, profile: str) -> dict:
    if not isinstance(record, dict) or record.get("instance_id") != instance_id:
        raise ProbeFailure("E3_PROFILE_READ_INVALID")
    config = record.get("config")
    if (not isinstance(config, dict) or config.get("instance_id") != instance_id
            or config.get("profile") != profile or config.get("state") != "paused"
            or config.get("approval") != {"mode": "manual"}
            or config.get("sources") != []):
        raise ProbeFailure("E3_PROFILE_INVARIANT_FAILED")
    publication = config.get("publication")
    if not isinstance(publication, dict) or publication.get("targets") != []:
        raise ProbeFailure("E3_PROFILE_TARGETS_NOT_EMPTY")
    revision = record.get("revision")
    if not isinstance(revision, str) or not revision:
        raise ProbeFailure("E3_PROFILE_REVISION_INVALID")
    return config


def run() -> dict:
    email, password = _read_login()
    instance_id, profile, forbidden_id = _configuration()
    chromium_executable = os.environ.get("E3_CHROMIUM_EXECUTABLE") or None
    if chromium_executable is not None:
        executable_path = Path(chromium_executable)
        if not executable_path.is_absolute() or not executable_path.is_file():
            raise ProbeFailure("E3_CHROMIUM_EXECUTABLE_INVALID")
    external_requests: list[dict[str, str]] = []
    blocked_background_attempts: list[dict[str, str]] = []
    blocked_websocket_attempts: list[dict[str, str]] = []
    forbidden_mutations: list[str] = []
    forbidden_routes: list[str] = []
    request_paths: list[str] = []
    login_requests_seen: list[str] = []
    allowed_login_requests: list[str] = []
    allowed_mutations: list[str] = []
    page_errors: list[bool] = []
    create_route = f"/api/editorial/profile-instances/{instance_id}"

    def guard_failure() -> ProbeFailure:
        return ProbeFailure("E3_BROWSER_GUARD_VIOLATION", diagnostic={
            "unexpected_external_request_count": len(external_requests),
            "external_hosts": sorted({row["host"] for row in external_requests}),
            "blocked_websocket_attempt_count": len(blocked_websocket_attempts),
            "forbidden_mutation_count": len(forbidden_mutations),
            "forbidden_route_count": len(forbidden_routes),
            "allowed_profile_mutation_count": len(allowed_mutations),
        })

    def guard(route: Route) -> None:
        request = route.request
        parsed = urlsplit(request.url)
        path = parsed.path
        request_paths.append(path or "/")
        if request.method.upper() == "POST" and path == LOGIN_PATH:
            # Keep only a countable marker. Never inspect or retain login bytes here.
            login_requests_seen.append("observed")
        background_kind = _blocked_background_kind(request.method, request.url)
        if background_kind is not None:
            blocked_background_attempts.append({
                "kind": background_kind,
                "method": request.method,
                "scheme": parsed.scheme.lower(),
                "host": parsed.netloc.lower(),
                "path": path or "/",
            })
            route.abort()
            return
        if not _same_origin_url(request.url):
            external_requests.append({
                "method": request.method,
                "scheme": parsed.scheme.lower(),
                "host": parsed.hostname or "<invalid-origin>",
                "path": path or "<invalid-origin>",
            })
            route.abort()
            return

        if path in _FORBIDDEN_PATHS or path.startswith(_FORBIDDEN_PREFIXES):
            forbidden_routes.append(path)
            route.abort()
            return

        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            if (request.method == "POST"
                    and _exact_loopback_endpoint(request.url, LOGIN_PATH)
                    and not allowed_login_requests):
                try:
                    login_body = request.post_data_json
                except Exception:
                    login_body = None
                if _allowed_login_request(request.method, path, request.headers, login_body,
                                          email=email, password=password):
                    allowed_login_requests.append(f"{request.method} {path}")
                    route.continue_()
                    return

            # The one allowed write is the standard UI creation of the fixed,
            # current instance. Inspect it only in memory; never log its body.
            headers = request.headers
            allowed = (
                request.method == "PUT"
                and _exact_loopback_endpoint(request.url, create_route)
                and headers.get("origin") == BASE_ORIGIN
                and headers.get("content-type", "").lower().startswith("application/json")
                and not allowed_mutations
            )
            body = None
            if allowed:
                try:
                    body = request.post_data_json
                except Exception:
                    allowed = False
            config = body.get("config") if isinstance(body, dict) else None
            publication = config.get("publication") if isinstance(config, dict) else None
            if (not allowed or not isinstance(body, dict)
                    or body.get("expected_revision", "not-null") is not None
                    or not isinstance(body.get("command_id"), str)
                    or not re.fullmatch(
                        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
                        body.get("command_id", ""), re.IGNORECASE,
                    )
                    or not isinstance(config, dict)
                    or config.get("instance_id") != instance_id
                    or config.get("profile") != profile
                    or config.get("state") != "paused"
                    or config.get("approval") != {"mode": "manual"}
                    or config.get("sources") != []
                    or not isinstance(publication, dict)
                    or publication.get("targets") != []):
                forbidden_mutations.append(f"{request.method} {path}")
                route.abort()
                return
            allowed_mutations.append(f"{request.method} {path}")
        route.continue_()

    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, sync_playwright
    except ImportError:
        raise ProbeFailure("E3_PLAYWRIGHT_UNAVAILABLE") from None

    with sync_playwright() as playwright:
        launch_options = {"headless": True}
        if chromium_executable is not None:
            launch_options["executable_path"] = chromium_executable
        browser = playwright.chromium.launch(**launch_options)
        context = browser.new_context(
            viewport={"width": 1440, "height": 960}, service_workers="block", locale="en-US",
        )
        # BrowserContext cookies are ephemeral. The probe never reads cookie
        # headers, browser storage, or response Set-Cookie values.
        context.route("**/*", guard)
        # HTTP routing does not cover WebSocket handshakes. No WebSocket is
        # required by this acceptance; block all of them before creating pages.
        context.route_web_socket(
            "**/*", lambda websocket: _block_websocket(websocket, blocked_websocket_attempts),
        )
        try:
            page = context.new_page()
            page.on("pageerror", lambda _error: page_errors.append(True))
            try:
                login_page = page.goto(BASE_URL + "/auth/login", wait_until="domcontentloaded", timeout=30000)
                if (not login_page or login_page.status >= 400 or not _same_origin_url(page.url)
                        or urlsplit(page.url).path != "/auth/login"):
                    raise ProbeFailure("E3_TEST_OWNER_LOGIN_PAGE_UNAVAILABLE")
            except PlaywrightTimeoutError:
                raise ProbeFailure("E3_TEST_OWNER_LOGIN_PAGE_TIMEOUT") from None
            try:
                # The pinned Postiz Input renders its caption as a div, not a label.
                email_selector = 'input[name="email"][type="email"]'
                credential_field = 'input[name="password"][type="password"]'
                login_form = page.locator("form").filter(
                    has=page.locator(email_selector),
                ).filter(has=page.locator(credential_field))
                email_input = login_form.locator(email_selector)
                password_input = login_form.locator(credential_field)
                sign_in = login_form.locator('button[type="submit"]')
                email_input.wait_for(state="visible", timeout=15000)
                password_input.wait_for(state="visible", timeout=15000)
                sign_in.wait_for(state="visible", timeout=15000)
                if any(node.count() != 1 for node in (login_form, email_input, password_input, sign_in)):
                    raise ProbeFailure("E3_TEST_OWNER_LOGIN_FORM_NOT_UNIQUE")
            except PlaywrightTimeoutError:
                raise ProbeFailure("E3_TEST_OWNER_LOGIN_FORM_TIMEOUT") from None
            try:
                with page.expect_response(
                    lambda response: (
                        _exact_loopback_endpoint(response.url, LOGIN_PATH)
                        and response.request.method == "POST"
                    ),
                    timeout=15000,
                ) as login_response:
                    email_input.fill(email)
                    password_input.fill(password)
                    sign_in.click(timeout=15000)
                login = login_response.value
            except PlaywrightTimeoutError:
                raise ProbeFailure(_login_timeout_code(
                    request_seen=bool(login_requests_seen),
                    request_allowed=bool(allowed_login_requests),
                )) from None
            if login.status != 200:
                raise ProbeFailure(f"E3_TEST_OWNER_LOGIN_FAILED_HTTP_{login.status}")
            if len(allowed_login_requests) != 1:
                raise ProbeFailure("E3_TEST_OWNER_LOGIN_GUARD_FAILED")
            try:
                response = page.goto(BASE_URL + "/profiles", wait_until="domcontentloaded", timeout=30000)
            except PlaywrightTimeoutError:
                raise ProbeFailure("E3_PROFILES_PAGE_TIMEOUT") from None
            except Exception:
                raise ProbeFailure("E3_PROFILES_PAGE_UNAVAILABLE") from None
            if (not response or response.status >= 400 or not _same_origin_url(page.url)
                    or urlsplit(page.url).path != "/profiles"):
                raise ProbeFailure("E3_PROFILES_PAGE_REDIRECTED")
            try:
                create_button = page.get_by_role(
                    "button", name="Создать на паузе", exact=True,
                )
                create_button.wait_for(state="visible", timeout=45000)
                if create_button.count() != 1:
                    raise ProbeFailure("E3_CREATE_BUTTON_NOT_UNIQUE")
                if not _has_visible_exact_heading(page, "Экземпляры редакции"):
                    raise ProbeFailure("E3_PROFILES_HEADING_MISSING")
            except ProbeFailure:
                raise
            except Exception:
                raise ProbeFailure("E3_PROFILES_UI_NOT_READY") from None

            list_status, instances = _get_json(context, PROFILE_LIST_PATH)
            binding_status, bindings = _get_json(context, TARGET_BINDINGS_PATH)
            if list_status != 200 or not isinstance(instances, list):
                raise ProbeFailure("E3_PROFILE_LIST_READ_FAILED")
            if any(isinstance(row, dict) and row.get("instance_id") == instance_id for row in instances):
                raise ProbeFailure("E3_FIXTURE_INSTANCE_ALREADY_EXISTS")
            if binding_status != 200 or not isinstance(bindings, list) or bindings:
                raise ProbeFailure("E3_FIXTURE_TARGET_BINDINGS_NOT_EMPTY")

            if forbidden_id:
                status, _body = _get_json(
                    context,
                    f"{PROFILE_LIST_PATH}/{forbidden_id}",
                )
                # Current UI is pinned to one instance; a sibling that exists
                # in the control registry must still be invisible through this BFF.
                if status not in {403, 404}:
                    raise ProbeFailure("E3_CROSS_INSTANCE_READ_ALLOWED")

            # Reject all unexpected external attempts, writes, or protected
            # routes before the one authorized profile-creation mutation.
            if (external_requests or blocked_websocket_attempts
                    or forbidden_mutations or forbidden_routes):
                raise guard_failure()

            page.get_by_role("button", name="Создать на паузе").click()
            try:
                page.get_by_role("status").filter(
                    has_text=f"Создан paused экземпляр {instance_id}"
                ).wait_for(timeout=15000)
            except Exception:
                raise ProbeFailure("E3_PROFILE_CREATE_FAILED") from None

            page.reload(wait_until="domcontentloaded", timeout=30000)
            try:
                profile_heading = page.get_by_role(
                    "heading",
                    name=re.compile(
                        rf"^{re.escape(instance_id)} · {re.escape(profile)} "
                        r"· revision sha256:[0-9a-f]{64}$"
                    ),
                )
                profile_heading.wait_for(state="visible", timeout=45000)
                if profile_heading.count() != 1:
                    raise ProbeFailure("E3_PROFILE_HEADING_NOT_UNIQUE")
                editor_region = page.get_by_role(
                    "region", name="Редакция профиля", exact=True,
                )
                editor_region.wait_for(state="visible", timeout=15000)
                if editor_region.count() != 1:
                    raise ProbeFailure("E3_PROFILE_EDITOR_REGION_NOT_UNIQUE")
                json_editor = editor_region.get_by_role("textbox")
                if json_editor.count() != 1:
                    raise ProbeFailure("E3_PROFILE_EDITOR_NOT_UNIQUE")
                json_editor.wait_for(state="visible", timeout=15000)
                editor_accessible_name = json_editor.aria_snapshot().split(": ", 1)[0]
                if editor_accessible_name != (
                    '- textbox "JSON конфигурации (state=paused, approval=manual)"'
                ):
                    raise ProbeFailure("E3_PROFILE_EDITOR_NAME_MISMATCH")
                if not _has_visible_exact_heading(page, "Экземпляры редакции"):
                    raise ProbeFailure("E3_PROFILES_HEADING_MISSING_AFTER_RELOAD")
            except ProbeFailure:
                raise
            except Exception:
                raise ProbeFailure("E3_PROFILE_RELOAD_FAILED") from None

            profile_status, record = _get_json(
                context,
                f"{PROFILE_LIST_PATH}/{instance_id}",
            )
            activation_status, activation = _get_json(
                context,
                f"{PROFILE_LIST_PATH}/{instance_id}/activation",
            )
            bindings_status, final_bindings = _get_json(context, TARGET_BINDINGS_PATH)
            if profile_status != 200 or activation_status != 200 or bindings_status != 200:
                raise ProbeFailure("E3_PROFILE_REREAD_FAILED")
            config = _validate_profile(record, instance_id=instance_id, profile=profile)
            if (not isinstance(activation, dict) or activation.get("state") != "paused"
                    or activation.get("source_ids") != []):
                raise ProbeFailure("E3_POLLING_NOT_PAUSED")
            if final_bindings != []:
                raise ProbeFailure("E3_TARGET_BINDING_CREATED")
            try:
                rendered_config = json.loads(
                    page.get_by_label("JSON конфигурации (state=paused, approval=manual)").input_value()
                )
            except Exception:
                raise ProbeFailure("E3_UI_REREAD_INVALID") from None
            if rendered_config != config:
                raise ProbeFailure("E3_UI_API_STATE_MISMATCH")
            alerts = [
                value.strip()
                for value in page.get_by_role("alert").all_text_contents()
                if value.strip()
            ]
            if alerts:
                raise ProbeFailure("E3_BROWSER_ALERT_PRESENT")
            if (external_requests or blocked_websocket_attempts
                    or forbidden_mutations or forbidden_routes
                    or len(allowed_mutations) != 1):
                raise guard_failure()
            if page_errors:
                raise ProbeFailure("E3_BROWSER_PAGE_ERROR")

            return {
                "schema": "e3-browser-smoke/v1",
                "state": "passed",
                "origin": BASE_ORIGIN,
                "instance_id": instance_id,
                "profile": profile,
                "revision": record["revision"],
                "reload_verified": True,
                "paused": True,
                "approval_mode": "manual",
                "profile_editor_region_count": 1,
                "profile_editor_textbox_count": 1,
                "profile_editor_accessible_name": editor_accessible_name,
                "nonempty_alert_count": 0,
                "source_count": len(config["sources"]),
                "target_count": len(config["publication"]["targets"]),
                "target_binding_count": len(final_bindings),
                "activation_state": activation["state"],
                "cross_instance_read_blocked": forbidden_id is not None,
                "unexpected_external_request_count": len(external_requests),
                "blocked_background_attempt_count": len(blocked_background_attempts),
                "blocked_background_attempts": blocked_background_attempts,
                "blocked_websocket_attempt_count": len(blocked_websocket_attempts),
                "blocked_websocket_attempts": blocked_websocket_attempts,
                "unexpected_external_requests": external_requests,
                "request_paths": request_paths,
                "mutating_requests": allowed_mutations,
                "forbidden_mutation_count": len(forbidden_mutations),
                "forbidden_route_count": len(forbidden_routes),
                "cookie_values_read": False,
                "cookie_values_logged": False,
                "browser_login_status": login.status,
                "browser_login_request_count": len(allowed_login_requests),
                "external_actions": 0,
                "page_errors": len(page_errors),
            }
        finally:
            # Closing the context discards its ephemeral authentication cookie.
            context.close()
            browser.close()


def main() -> int:
    try:
        result = run()
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        return 0
    except ProbeFailure as exc:
        result = {"schema": "e3-browser-smoke/v1", "state": "failed", "code": exc.code}
        if exc.diagnostic is not None:
            result["diagnostic"] = exc.diagnostic
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
        return 1
    except Exception as exc:
        if exc.__class__.__name__ == "TimeoutError":
            print(json.dumps({"schema": "e3-browser-smoke/v1", "state": "failed",
                              "code": "E3_BROWSER_TIMEOUT"}, sort_keys=True, separators=(",", ":")))
            return 1
        print(json.dumps({"schema": "e3-browser-smoke/v1", "state": "failed",
                          "code": "E3_BROWSER_PROBE_FAILED"}, sort_keys=True, separators=(",", ":")))
        return 1


if __name__ == "__main__":
    sys.exit(main())
