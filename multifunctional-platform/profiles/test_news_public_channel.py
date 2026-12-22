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
    preview = msg.replace(b"News", "📌News".encode())
    for body, accepted in (("📌 News", True), ("📍 News", False), ("📌 N ews", False)):
        rows, errors = public_channel_candidates(
            source(False), preview, details={url: detail.replace(b"News", body.encode())}
        )
        assert bool(rows) == accepted
        if accepted:
            assert rows[0]["text"] == body + " today"
        else:
            assert errors[0][1] == "DETAIL_PREVIEW_MISMATCH"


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


class _Page:
    MAX_CAPTURED_PAGES = 20

    def __init__(self, content):
        self.content = content
        self.captures = []

    def get(self, url):
        self.captures.append(url)
        return 200, self.content, {}, url


def test_telegram_rotates_and_prioritizes_edits_after_restart():
    import json
    from news_public_channel import collect_public_channel

    src = source(True)
    src["rights"] = {"status": "verified", "allowed_uses": ["summary"]}
    src["collector"]["max_items_per_run"] = 2

    def page(edit="News"):
        return _Page(
            "".join(
                f'<div class="tgme_widget_message" data-post="daily/{i}">'
                f'<a class="tgme_widget_message_date" href="https://t.me/daily/{i}">'
                f'<time datetime="2026-12-17T20:15:{i:02}Z"></time></a>'
                f'<p class="tgme_widget_message_text">{edit if i == 5 else "News"} {i}</p></div>'
                for i in range(1, 6)
            ).encode()
        )

    def poll(cursor, content):
        rows, saved = collect_public_channel(src, content, cursor=cursor)
        return [r.text for r in rows], json.loads(json.dumps(saved))

    first, cursor = poll({}, page())
    assert first == ["News 5", "News 4"]
    second, after = poll(cursor, page())
    assert second == ["News 3", "News 2"]
    assert poll(cursor, page()) == (second, after)
    edited, _ = poll(after, page("Edit"))
    assert edited == ["Edit 5", "News 1"]


def test_max_rotates_full_pages_and_detects_edit_behind_same_preview():
    from news_public_channel import collect_public_channel

    src = source(False)
    src["rights"] = {"status": "verified", "allowed_uses": ["summary"]}
    src["collector"]["max_items_per_run"] = 1
    preview = "".join(
        f'<div class="channel-posts__item"><a class="channel-post" href="https://max.ru/daily/{post}">'
        '<time datetime="2026-12-17T20:15:00Z"></time>'
        '<p class="channel-post__content">News...</p></a></div>'
        for post in ("ABC123", "ABC124")
    ).encode()

    class Pages(_Page):
        def get(self, url):
            self.content = (
                preview
                if url == src["url"]
                else (
                    f'<link rel="canonical" href="{url}"><time class="date" datetime="2026-12-17T20:15:00Z"></time>'
                    f'<p class="paragraph">News {self.suffix}</p>'
                ).encode()
            )
            return super().get(url)

    cursor = None
    for post, suffix in (("ABC123", "today"), ("ABC124", "today"), ("ABC123", "edited")):
        pages = Pages(None)
        pages.suffix = suffix
        rows, cursor = collect_public_channel(src, pages, cursor=cursor)
        assert pages.captures == [src["url"], "https://max.ru/daily/" + post]
        assert rows[0].text == "News " + suffix


def test_channel_order_is_bounded_and_invalid_cursor_fails_closed():
    from news_poll_worker import _cursor_marker
    from news_public_channel import _channel_batch

    rows = [dict(external_id=str(i), published_at=i, text="News") for i in range(100)]
    current, _ = _channel_batch(rows, 1, None, now=50)
    assert current == [rows[50]]
    selected, order = _channel_batch(rows, 100, None)
    assert len(selected) == 100
    assert len(_cursor_marker({"preview_order_v1": order})) <= 2048
    for invalid in ("!!!!", "AQ==", "A" * 1337, 42):
        with pytest.raises(ValueError, match="CHANNEL_CURSOR_INVALID"):
            _channel_batch(rows, 10, {"preview_order_v1": invalid})


@pytest.mark.parametrize("bad", [404, 410, 200, 403, 429, "relay404", "relay410"])
def test_max_missing_detail_with_one_item_limit(bad):
    from news_public_channel import collect_public_channel

    src = source(False)
    src["rights"] = {"status": "verified", "allowed_uses": ["summary"]}
    src["collector"]["max_items_per_run"] = 1
    preview = "".join(
        f'<div class="channel-posts__item"><a class="channel-post" href="https://max.ru/daily/{post}">'
        '<time datetime="2026-12-17T20:15:00Z"></time>'
        '<p class="channel-post__content">News...</p></a></div>'
        for post in ("ABC123", "ABC124", "ABC125")
    ).encode()

    class Pages(_Page):
        MAX_CAPTURED_PAGES = 3

        def get(self, url):
            if url.endswith("/ABC123"):
                self.captures.append(url)
                if isinstance(bad, str):
                    import httpx
                    from news_poll_runner import _RelaySourceHTTP

                    _RelaySourceHTTP._technical_status(
                        httpx.Response(int(bad[-3:]), request=httpx.Request("GET", url))
                    )
                    pytest.fail("missing MAX post was not classified")
                return bad, b"missing", {}, url
            self.content = preview if url == src["url"] else (
                f'<link rel="canonical" href="{url}"><time class="date" datetime="2026-12-17T20:15:00Z"></time>'
                '<p class="paragraph">News today</p>'
            ).encode()
            return super().get(url)

    pages = Pages(None)
    if bad in (403, 429):
        with pytest.raises(ValueError, match="CHANNEL_RESPONSE_INVALID"):
            collect_public_channel(src, pages)
        assert len(pages.captures) == 2
        return
    rows, cursor = collect_public_channel(src, pages, cursor={"channel_rejections": {}})
    assert [r.external_id for r in rows] == ["max:daily:ABC124"]
    assert sum(cursor["channel_rejections"].values()) == 1
    assert len(pages.captures) == 3
    src["collector"]["max_items_per_run"] = 100
    pages = Pages(None)
    rows, _ = collect_public_channel(src, pages, cursor=cursor)
    assert rows[0].external_id == "max:daily:ABC125"
    assert len(pages.captures) <= 3
