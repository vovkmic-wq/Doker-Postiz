"""Exact classifier cases for fail-closed E3 browser background requests."""

import pytest

from browser_probe import (
    BASE_ORIGIN, LOGIN_PATH, _allowed_login_request, _block_websocket,
    _blocked_background_kind, _exact_loopback_endpoint, _login_timeout_code, _same_origin_url,
)


SYNTHETIC_PASSWORD = "synthetic-password-123"  # noqa: S105 - inert fixture only


class _FakeWebSocketRoute:
    def __init__(self, url):
        self.url = url
        self.closed = None

    def close(self, *, code, reason):
        self.closed = (code, reason)


@pytest.mark.parametrize(
    ("request_seen", "request_allowed", "expected"),
    [
        (False, False, "E3_TEST_OWNER_LOGIN_REQUEST_NOT_OBSERVED"),
        (True, False, "E3_TEST_OWNER_LOGIN_REQUEST_REJECTED"),
        (True, True, "E3_TEST_OWNER_LOGIN_RESPONSE_TIMEOUT"),
    ],
)
def test_login_timeout_reports_observed_stage(request_seen, request_allowed, expected):
    assert _login_timeout_code(
        request_seen=request_seen, request_allowed=request_allowed,
    ) == expected


def test_websocket_guard_closes_connection_and_keeps_only_redacted_endpoint():
    route = _FakeWebSocketRoute("wss://telemetry.example/ws/session-secret?token=query-secret")
    attempts = []

    _block_websocket(route, attempts)

    assert route.closed == (1008, "E3 browser probe blocks WebSocket")
    assert attempts == [{"scheme": "wss", "host": "telemetry.example"}]
    assert "secret" not in repr(attempts)


def test_websocket_guard_redacts_urls_with_userinfo():
    route = _FakeWebSocketRoute("wss://user:secret@telemetry.example/ws")
    attempts = []

    _block_websocket(route, attempts)

    assert attempts == [{"scheme": "<invalid>", "host": "<invalid>"}]
    assert "secret" not in repr(attempts)


def _login_request(body=None, *, method="POST", path=LOGIN_PATH, origin=BASE_ORIGIN,
                   content_type="application/json"):
    return _allowed_login_request(
        method, path, {"origin": origin, "content-type": content_type},
        body if body is not None else {
            "email": "owner@example.invalid", "password": SYNTHETIC_PASSWORD,
            "provider": "LOCAL", "providerToken": "",
        },
        email="owner@example.invalid", password=SYNTHETIC_PASSWORD,
    )


def test_native_login_guard_accepts_exact_synthetic_form_payload():
    assert _login_request()


@pytest.mark.parametrize("suffix", ["?redirect=/", "#fragment"])
def test_mutation_endpoint_guard_rejects_query_and_fragment(suffix):
    assert not _exact_loopback_endpoint(BASE_ORIGIN + LOGIN_PATH + suffix, LOGIN_PATH)
    assert not _exact_loopback_endpoint(
        BASE_ORIGIN + "/api/editorial/profile-instances/e3-news" + suffix,
        "/api/editorial/profile-instances/e3-news",
    )


def test_mutation_endpoint_guard_accepts_only_exact_loopback_url():
    assert _exact_loopback_endpoint(BASE_ORIGIN + LOGIN_PATH, LOGIN_PATH)


@pytest.mark.parametrize("override", [
    {"method": "GET"}, {"path": "/api/auth/register"},
    {"origin": "http://localhost:14007"}, {"content_type": "text/plain"},
])
def test_native_login_guard_rejects_wrong_method_route_or_origin(override):
    assert not _login_request(**override)


@pytest.mark.parametrize("field,value", [
    ("email", "owner@example.com"), ("password", "different-password"),
    ("provider", "GOOGLE"), ("providerToken", "not-empty"),
])
def test_native_login_guard_rejects_non_fixture_credentials(field, value):
    body = {
        "email": "owner@example.invalid", "password": SYNTHETIC_PASSWORD,
        "provider": "LOCAL", "providerToken": "",
    }
    body[field] = value
    assert not _login_request(body)


@pytest.mark.parametrize(
    ("method", "url", "expected"),
    [
        ("GET", "https://js.stripe.com/clover/stripe.js", "stripe-loader"),
        ("GET", "https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;700&display=swap",
         "postiz-font-stylesheet"),
        (
            "GET",
            "https://cdn.jsdelivr.net/gh/lipis/flag-icons/flags/4x3/gb.svg",
            "flag-icon",
        ),
        (
            "POST",
            "http://127.0.0.1:14007/api/copilot/chat",
            "copilot-prefetch",
        ),
        ("get", "https://js.stripe.com/clover/stripe.js", "stripe-loader"),
    ],
)
def test_only_exact_known_background_requests_are_classified(method, url, expected):
    assert _blocked_background_kind(method, url) == expected


def test_https_fixture_local_classification_stays_on_its_origin():
    origin = "https://postiz-news.vm113.home.arpa"
    path = "/api/copilot/chat"
    assert _same_origin_url(origin + path, origin)
    assert _blocked_background_kind("POST", origin + path, origin) == "copilot-prefetch"
    assert _blocked_background_kind("POST", BASE_ORIGIN + path, origin) is None
    assert not _same_origin_url(origin.replace("https:", "http:") + path, origin)
    assert not _same_origin_url(origin + ".invalid" + path, origin)


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", "http://js.stripe.com/clover/stripe.js"),
        ("POST", "https://js.stripe.com/clover/stripe.js"),
        ("GET", "https://sub.js.stripe.com/clover/stripe.js"),
        ("GET", "https://js.stripe.com/clover/stripe.js/"),
        ("GET", "https://js.stripe.com/clover/stripe.js?source=test"),
        ("GET", "https://js.stripe.com:443/clover/stripe.js"),
        (
            "GET",
            "https://cdn.jsdelivr.net/gh/lipis/flag-icons/flags/4x3/gb.svg?x=1",
        ),
        ("GET", "http://127.0.0.1:14007/api/copilot/chat"),
        ("PUT", "http://127.0.0.1:14007/api/copilot/chat"),
        ("POST", "http://localhost:14007/api/copilot/chat"),
        ("POST", "http://127.0.0.1:14007/api/copilot/chat?prompt=x"),
        ("POST", "http://user@127.0.0.1:14007/api/copilot/chat"),
        ("GET", "https://cdn.jsdelivr.net/gh/lipis/flag-icons/flags/4x3/us.svg"),
        ("GET", "https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;700&display=swap&extra=1"),
        ("POST", "https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;700&display=swap"),
        ("POST", "https://unrecognized.example/collect"),
    ],
)
def test_background_classifier_rejects_variants_and_unknown_requests(method, url):
    assert _blocked_background_kind(method, url) is None
