"""NEWS RU — полный текст только из подтверждённой ленты регионального МЧС."""
import hashlib

import pytest

from max_postiz_agent.collectors import collect_web
from rss_update_metadata import RSSMetadataError, attach_rss_updated_at


def fixture(region="78", namespace="http://news.yandex.ru", summary=""):
    base = f"https://{region}.mchs.gov.ru/deyatelnost/press-centr/novosti/"
    url = base + "rss"
    content = f"""<rss version="2.0" xmlns:yandex="{namespace}"><channel><item>
    <link>{base}123</link><title>Сообщение</title><description>{summary}</description>
    <yandex:full-text><![CDATA[<p>Полный текст сообщения.</p><script>bad()</script>]]></yandex:full-text>
    </item></channel></rss>""".encode()
    capture = dict(requested_url=url, final_url=url, status=200, content=content,
                   receipt=dict(asset_id="test", sha256=hashlib.sha256(content).hexdigest(),
                                size_bytes=len(content)))

    class HTTP:
        def get(self, endpoint, headers):
            assert endpoint == url
            return 200, content, {}, url

    policy = dict(origin=f"https://{region}.mchs.gov.ru", path_prefixes=["/deyatelnost/press-centr/novosti/"])
    items, _ = collect_web(dict(type="rss", endpoint=url, full_text=True, max_items_per_run=10,
                                article_url_policy=policy),
                           {}, HTTP(), None)
    return items, capture


@pytest.mark.parametrize("region", ["47", "78"])
def test_mchs_full_text_requires_explicit_opt_in(region):
    items, capture = fixture(region)
    attach_rss_updated_at(items, capture)
    assert items[0].text == ""
    attach_rss_updated_at(items, capture, full_text=True)
    assert items[0].text == "Полный текст сообщения."


@pytest.mark.parametrize("change", ["redirect", "region", "namespace", "article", "receipt", "summary"])
def test_mchs_rejects_mismatches_and_preserves_existing_text(change):
    items, capture = fixture("50" if change == "region" else "78",
                             "urn:other" if change == "namespace" else "http://news.yandex.ru",
                             "Аннотация" if change == "summary" else "")
    if change == "redirect":
        capture["final_url"] += "/other"
    if change == "article":
        items[0].url += "0"
    if change == "receipt":
        capture["receipt"]["sha256"] = "0" * 64
    if change in {"receipt", "article", "namespace", "redirect"}:
        with pytest.raises(RSSMetadataError):
            attach_rss_updated_at(items, capture, full_text=True)
    else:
        attach_rss_updated_at(items, capture, full_text=True)
    assert items[0].text == ("Аннотация" if change == "summary" else "")


@pytest.mark.parametrize("value", ["", "я" * 20001], ids=["empty", "over-limit"])
def test_invalid_full_text_does_not_create_a_truncated_item(value):
    items, capture = fixture()
    content = capture["content"].replace("Полный текст сообщения.".encode(), value.encode())
    capture["content"] = content
    capture["receipt"].update(size_bytes=len(content), sha256=hashlib.sha256(content).hexdigest())
    with pytest.raises(RSSMetadataError, match="RSS_MCHS_TEXT_INVALID"):
        attach_rss_updated_at(items, capture, full_text=True)
    assert items[0].text == ""
