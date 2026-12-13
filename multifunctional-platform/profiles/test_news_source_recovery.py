"""Recovery decisions never grant activation or fetch a second page."""

import hashlib

import pytest

from news_source_recovery import parked, recover_article, schedule_recheck
from source_polling import poll_due, record_poll_outcome


def test_recheck_only_after_cooldown_and_success_clears_it():
    policy = dict(min_interval_seconds=60, backoff_base_seconds=30, backoff_max_seconds=3600)
    state = {}
    for n in range(1, 4):
        now = n * 1000
        failed = record_poll_outcome(policy, state, outcome="failure", now=now,
                                     error_code="ARTICLE_SELECTOR_NO_MATCH")
        state = schedule_recheck(failed, state)
        assert parked(state) == (n == 3)
    assert not poll_due(state, now=now + 21599)["due"]
    assert poll_due(state, now=now + 21600)["due"]
    assert not parked(record_poll_outcome(policy, state, outcome="success", now=now + 21600))
    blocked = record_poll_outcome(policy, {}, outcome="failure", now=now,
                                  error_code="SOURCE_CAPTCHA_REQUIRED")
    assert schedule_recheck(blocked, {})["next_poll_at"] == now + 21600


def fixture(extra=""):
    url = "https://news.example.org/news/1"
    source = {"type": "html", "extraction_profile": "regional", "endpoint": url,
              "language_hint": "ru", "article_url_policy": {
                  "origin": "https://news.example.org", "path_prefixes": ["/news/"]}}
    raw = (f'<meta charset="utf-8"><meta property="og:title" content="Город">'
           f'<article><h1>Город</h1><time datetime="2026-12-01T10:00:00+03:00"></time>'
           f'<section class="entry-content"><p>{"Транспорт в городе. " * 8}</p></section>'
           f'{extra}</article>').encode()
    return source, dict(status=200, requested_url=url, final_url=url, content=raw,
                        receipt={"sha256": hashlib.sha256(raw).hexdigest()})


def test_select_validated_css_from_same_capture():
    source, capture = fixture()
    item = recover_article(source, capture)
    assert item.title == "Город" and item.text.startswith("Транспорт")
    assert item.published_at and capture["css_rule"] == "css-v1-4"


@pytest.mark.parametrize("extra", [
    "<article></article>", '<section class="article-body"></section>',
    '<div class="paywall"></div>', '<input type="password">', '<div class="h-captcha"></div>',
])
def test_untrusted_or_ambiguous_html_is_never_used(extra):
    with pytest.raises(ValueError):
        recover_article(*fixture(extra))


def test_redirect_and_changed_capture_fail_closed():
    source, capture = fixture()
    with pytest.raises(ValueError, match="SCOPE"):
        recover_article(source, {**capture, "final_url": "https://elsewhere.example.org/"})
    with pytest.raises(ValueError, match="CAPTURE"):
        recover_article(source, {**capture, "content": b"changed"})
