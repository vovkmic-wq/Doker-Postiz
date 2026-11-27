"""Exact classifier cases for fail-closed E3 browser background requests."""

import pytest

from browser_probe import _blocked_background_kind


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
