from datetime import datetime, timezone
import importlib.util
from pathlib import Path

from max_postiz_agent.config import AgentError


ROOT = Path(__file__).with_name("source-candidates")
spec = importlib.util.spec_from_file_location("catalog_probe", ROOT / "catalog_probe.py")
catalog_probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog_probe)
NOW = int(datetime(2026, 12, 13, 10, 5, tzinfo=timezone.utc).timestamp())
RSS_URL = "https://example.org/rss/"

FEED = b"""<rss version="2.0"><channel><title>News</title><link>https://example.org/</link>
<description>News</description>
<item><title>A</title><link>https://example.org/1</link><pubDate>Sat, 12 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>A2</title><link>https://example.org/1</link><pubDate>Sun, 13 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>B</title><link>https://elsewhere.org/2</link><pubDate>Sun, 13 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>C</title><link>https://example.org/3</link><pubDate>Sun, 13 Dec 2026 11:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_catalog_pin_has_exact_feed_inventory():
    rows = catalog_probe.read_rss_endpoints(ROOT / "565_candidates.disabled.json")
    assert len(rows) == 150
    assert len({number for number, _ in rows}) == 150


def test_catalog_probe_counts_fresh_same_origin_items_without_duplicates():
    result = catalog_probe.inspect_body(FEED, RSS_URL, NOW)
    assert result["items"] == result["dated_items"] == 4
    assert result["same_https_origin_items"] == 3
    assert result["unique_same_origin_links"] == 2
    assert result["fresh_same_origin_links_2h"] == 1
    assert result["latest_nonfuture_utc"] == "2026-12-13T10:00:00+00:00"
    assert catalog_probe.inspect_body(b"<html>not a feed</html>", RSS_URL, NOW)["result"] == "rss_invalid_or_empty"


def test_catalog_probe_requires_exact_https_endpoint_and_never_admits():
    class Redirect:
        def __init__(self, *, max_bytes, redirects):
            assert max_bytes == 2 * 1024 * 1024 and redirects == 0

        def get(self, url):
            assert url == RSS_URL
            return 200, FEED, {}, "https://other.example.org/rss/"

        def close(self):
            pass

    class Denied(Redirect):
        def get(self, url):
            raise AgentError("SOURCE_HTTP_403")

    insecure = catalog_probe.probe((1, "http://example.org/rss/"), NOW, Redirect)
    assert insecure["result"] == "https_required" and insecure["admitted"] is False
    redirect = catalog_probe.probe((1, RSS_URL), NOW, Redirect)
    assert redirect["result"] == "exact_endpoint_required" and redirect["admitted"] is False
    denied = catalog_probe.probe((1, RSS_URL), NOW, Denied)
    assert denied["reason_code"] == "SOURCE_HTTP_403" and denied["admitted"] is False


def test_forum_post_fragment_only_when_redundant_for_pinned_feed():
    url = dict(catalog_probe.read_rss_endpoints(ROOT / "565_candidates.disabled.json"))[540]
    post = "https://spb-projects.ru/forum/viewtopic.php?t=1326&p=627637"
    links = [post + "#p627637", post, post + "#p627638", post + "#other",
             post + "&p=627637#p627637", post.replace("1326", "0") + "#p627637",
             post.replace("viewtopic", "other") + "#p627637",
             post.replace("https:", "http:") + "#p627637",
             post.replace("spb-projects.ru", "elsewhere.org") + "#p627637"]
    items = "".join(
        f"<item><title>Test</title><link>{link.replace('&', '&amp;')}</link>"
        "<pubDate>Sun, 13 Dec 2026 10:00:00 GMT</pubDate></item>" for link in links
    )
    raw = b'<rss version="2.0"><channel>' + items.encode() + b"</channel></rss>"
    result = catalog_probe.inspect_body(raw, url, NOW)
    assert result["same_https_origin_items"] == 2
    assert result["unique_same_origin_links"] == result["fresh_same_origin_links_2h"] == 1
    assert catalog_probe.inspect_body(raw, url + "?other", NOW)["same_https_origin_items"] == 1


def test_msk_is_not_utc():
    feed = FEED.replace(b"Sun, 13 Dec 2026 10:00:00 GMT", b"Sun, 13 December 2026 10:00:00 MSK")
    result = catalog_probe.inspect_body(feed, RSS_URL, NOW)
    assert result["fresh_same_origin_links_2h"] == 0
    assert result["latest_nonfuture_utc"] == "2026-12-13T07:00:00+00:00"
