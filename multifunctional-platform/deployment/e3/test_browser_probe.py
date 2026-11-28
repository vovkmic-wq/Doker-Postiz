"""Exact classifier cases for fail-closed E3 browser background requests."""

import pytest

from browser_probe import (
    BASE_ORIGIN, LOGIN_PATH, _allowed_login_request, _blocked_background_kind,
    _exact_loopback_endpoint,
)


SYNTHETIC_PASSWORD = "synthetic-password-123"  # noqa: S105 - inert fixture only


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
        ("POST", "https://unrecognized.example/collect"),
    ],
)
def test_background_classifier_rejects_variants_and_unknown_requests(method, url):
    assert _blocked_background_kind(method, url) is None
