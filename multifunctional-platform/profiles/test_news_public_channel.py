import pytest

from news_public_channel import public_channel_candidates


def source(tg):
    domain = "https://t.me" if tg else "https://max.ru"
    return dict(
        kind="html",
        enabled=False,
        source_id="spb-test",
        url=domain + ("/s" if tg else "") + "/daily",
        collector=dict(
            max_items_per_run=10, extraction_profile=("telegram" if tg else "max") + "_public_v1"
        ),
        article_url_policy=dict(origin=domain, path_prefixes=["/daily/"]),
    )


def test_telegram_rejects_bad_neighbours():
    msg = b'<div class="tgme_widget_message" data-post="daily/41"><a class="tgme_widget_message_date" href="https://t.me/daily/41"><time datetime="2026-12-17T20:15:17Z"></time></a><p class="tgme_widget_message_text">News</p><p class="tgme_widget_message_text">News</p></div>'
    rows, errors = public_channel_candidates(
        source(True),
        msg.replace(b"t.me/", b"t.me.evil/") + msg.replace(b"News", b"Old", 1) + msg + msg,
    )
    assert [r["text"] for r in rows] == ["News"]
    assert [x[1] for x in errors] == [
        "PREVIEW_LINK_INVALID",
        "PREVIEW_TEXT_AMBIGUOUS",
        "PREVIEW_DUPLICATE",
    ]


def test_max_requires_matching_detail():
    url = "https://max.ru/daily/ABC123"
    msg = b'<div class="channel-posts__item"><a class="channel-post" href="https://max.ru/daily/ABC123"><time datetime="2026-12-17T20:15:00Z"></time><p class="channel-post__content">News...</p></a></div>'
    detail = b'<link rel="canonical" href="https://max.ru/daily/ABC123"><time class="date" datetime="2026-12-17T20:15:00Z"></time><p class="paragraph">News today</p>'
    for bad in (
        None,
        detail.replace(b"ABC123", b"ABC234"),
        detail.replace(b"15:00", b"15:01"),
        detail.replace(b"News", b"Old"),
        detail.replace(b"today", b"..."),
    ):
        rows, errors = public_channel_candidates(source(False), msg, details={url: bad})
        assert not rows and len(errors) == 1
    rows, errors = public_channel_candidates(source(False), msg, details={url: detail})
    assert not errors and rows[0]["text"] == "News today"


@pytest.mark.parametrize("old,new", [(b"News", b"Edit"), (b"15:17", b"15:18")])
def test_ambiguous_revision_excludes_both_and_keeps_neighbour(old, new):
    msg = b'<div class="tgme_widget_message" data-post="daily/41"><a class="tgme_widget_message_date" href="https://t.me/daily/41"><time datetime="2026-12-17T20:15:17Z"></time></a><p class="tgme_widget_message_text">News</p></div>'
    other = msg.replace(b"/41", b"/42")
    for pair in (msg + msg.replace(old, new), msg.replace(old, new) + msg):
        rows, errors = public_channel_candidates(source(True), pair + other)
        assert [row["external_id"] for row in rows] == ["telegram:daily:42"]
        assert errors == [(1, "PREVIEW_REVISION_CONFLICT")]


def test_channel_origin_scope():
    src = source(True)
    src["article_url_policy"]["path_prefixes"] = ["/"]
    with pytest.raises(ValueError, match="PREVIEW_SCOPE_INVALID"):
        public_channel_candidates(src, b"x")
