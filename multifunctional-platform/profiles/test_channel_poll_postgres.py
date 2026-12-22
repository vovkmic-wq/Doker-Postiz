"""Exercise the real scheduled poll entry point against disposable PostgreSQL."""

from contextlib import nullcontext

import pytest

from test_news_store import pg_connection as pg_connection
from test_news_poll_worker import (
    C05RawAssetAdapter,
    VolumeAssetStore,
    activation_for,
    profile_record,
    poll_activated_source,
    NOW,
    ROOT,
)


@pytest.mark.parametrize("platform", ["telegram", "max"])
@pytest.mark.parametrize("mismatch", [False, True])
def test_channel_worker(pg_connection, tmp_path, platform, mismatch):
    tg = platform == "telegram"
    origin = "https://t.me" if tg else "https://max.ru"
    source = profile_record()["config"]["sources"][0]
    source.update(
        kind="html",
        url=origin + ("/s/daily" if tg else "/daily"),
        article_url_policy={"origin": origin, "path_prefixes": ["/daily/"]},
    )
    source["collector"]["extraction_profile"] = platform + "_public_v1"
    record = profile_record(source)
    activation = activation_for(record)
    raw = C05RawAssetAdapter(
        VolumeAssetStore(tmp_path / "c05"),
        principal={"subject": "news-worker", "write_scopes": ["source"], "read_scopes": ["source"]},
    )
    url = origin + ("/daily/41" if tg else "/daily/ABC123")
    stamp = "2026-11-26T11:00:00Z"
    date = f'<time datetime="{stamp}"></time>'
    body = "News about public transport"
    link = url + "1" if mismatch else url
    page = (
        f'<div class="tgme_widget_message" data-post="daily/41">'
        f'<a class="tgme_widget_message_date" href="{link}">{date}</a>'
        f'<p class="tgme_widget_message_text">{body}</p></div>'
        if tg
        else f'<div class="channel-posts__item"><a class="channel-post" href="{url}">'
        f'{date}<p class="channel-post__content">News...</p></a></div>'
    )
    detail = (
        f'<link rel="canonical" href="{link}"><time class="date" datetime="{stamp}"></time>'
        f'<p class="paragraph">{body}</p>'
    )

    class Client:
        def get(self, address, headers=None):
            data = {source["url"]: page, url: detail}[address]
            return 200, data.encode(), {}, address

    for at in (NOW, NOW + 3600):
        result = poll_activated_source(
            profile_record=record,
            activation=activation,
            source_id="feed-one",
            activation_reader=lambda: activation,
            activation_fence=lambda: nullcontext(activation),
            connection=pg_connection,
            http=Client(),
            raw_store=raw,
            root=ROOT,
            now=lambda at=at: at,
        )
        rows = pg_connection.execute(
            "SELECT canonical_url FROM editorial_news.observations WHERE source_id='feed-one'"
        ).fetchall()
        pages = pg_connection.execute(
            "SELECT observation->>'parser_version' FROM editorial_news.source_observations "
            "WHERE source_id='feed-one'"
        ).fetchall()
        assert len(pages) == (1 if tg else 2) * (1 if at == NOW else 2)
        assert all(p[0].endswith(platform + "_public_v1") for p in pages)
        if mismatch:
            assert result["status"] == "failed"
            assert result["cursor_revision"] == 0
            assert result["error_code"] == (
                "PREVIEW_LINK_INVALID" if tg else "DETAIL_IDENTITY_INVALID"
            )
            assert rows == []
            break
        assert result["status"] == "success"
        assert rows == [(url,)]
