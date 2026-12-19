import json
import socket

import httpx
import pytest

from max_postiz_agent.collectors import Item, clean_html, collect_web
from max_postiz_agent.config import AgentError, Settings
from max_postiz_agent.network import SafeHTTP, canonical_url, validate_url


# Операция resolver: данного модуля.
def resolver(host, port, **kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", port))]


# Проверяем сценарий: ssrf literals.
@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1",
        "http://localhost",
        "http://10.0.0.1",
        "http://169.254.169.254",
        "http://[::1]",
        "http://[::ffff:127.0.0.1]",
        "file:///x",
        "http://2130706433",
        "http://0x7f000001",
        "http://user:secret@example.org",
        "http://example.org:8080",
        "https://x.local",
    ],
)
def test_ssrf_literals(url):
    # Удерживаем контекст ресурсов или транзакции до завершения этого блока.
    with pytest.raises(AgentError):
        validate_url(url, resolve=False)


# Проверяем сценарий: dns rebinding blocked.
def test_dns_rebinding_blocked():
    # Операция bad: данного модуля.
    def bad(host, port, **kwargs):
        return [(2, 1, 0, "", ("127.0.0.1", port))]

    # Удерживаем контекст ресурсов или транзакции до завершения этого блока.
    with pytest.raises(AgentError):
        validate_url("https://public.example", resolver=bad)


# Проверяем сценарий: pinned address and sni.
def test_pinned_address_and_sni():
    # Операция handle: данного модуля.
    def handle(request):
        assert request.url.host == "93.184.216.34"
        assert request.headers["host"] == "example.org"
        assert request.extensions["sni_hostname"] == "example.org"
        return httpx.Response(200, content=b"ok")

    with_http = SafeHTTP(transport=httpx.MockTransport(handle), resolver=resolver)
    assert with_http.get("https://example.org")[1] == b"ok"
    with_http.close()


# Проверяем сценарий: redirect private blocked.
def test_redirect_private_blocked():
    client = SafeHTTP(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(302, headers={"location": "http://127.0.0.1"})
        ),
        resolver=resolver,
    )
    # Удерживаем контекст ресурсов или транзакции до завершения этого блока.
    with pytest.raises(AgentError, match="SOURCE_URL_FORBIDDEN"):
        client.get("https://example.org")
    client.close()


# Проверяем сценарий: large response blocked.
def test_large_response_blocked():
    client = SafeHTTP(
        max_bytes=3,
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"four")),
        resolver=resolver,
    )
    # Удерживаем контекст ресурсов или транзакции до завершения этого блока.
    with pytest.raises(AgentError, match="SOURCE_TOO_LARGE"):
        client.get("https://example.org")
    client.close()


# Проверяем сценарий: source errors stop.
@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_source_errors_stop(status):
    calls = []

    # Операция handle: данного модуля.
    def handle(r):
        calls.append(r)
        return httpx.Response(status)

    client = SafeHTTP(transport=httpx.MockTransport(handle), resolver=resolver)
    # Удерживаем контекст ресурсов или транзакции до завершения этого блока.
    with pytest.raises(AgentError):
        client.get("https://example.org")
    assert len(calls) == 1
    client.close()


# Проверяем сценарий: canonical preserves meaningful query.
def test_canonical_preserves_meaningful_query():
    assert (
        canonical_url("https://EXAMPLE.org/article?id=2#part") == "https://example.org/article?id=2"
    )


# Проверяем сценарий: rss and 304.
def test_rss_and_304(service):
    rss = b'<rss version="2.0"><channel><title>Video</title><item><guid>x</guid><title>AI video</title><link>https://example.org/a</link><description>Short video</description><pubDate>Tue, 06 Oct 2026 00:00:00 GMT</pubDate></item></channel></rss>'

    # Структура HTTP объединяет связанные данные и операции модуля.
    class HTTP:
        # Получаем ответ с учётом сетевых и размерных ограничений.
        def get(self, *args):
            return 200, rss, {"etag": "v1"}, "https://example.org"

    source = service.settings.sources["sources"][0]
    source["article_url_policy"] = {
        "origin": "https://example.org",
        "path_prefixes": ["/a"],
    }
    items, cursor = collect_web(source, {}, HTTP(), service.settings.root)
    assert len(items) == 1 and items[0].external_id == "x" and cursor["etag"] == "v1"

    # Структура NotModified объединяет связанные данные и операции модуля.
    class NotModified:
        # Получаем ответ с учётом сетевых и размерных ограничений.
        def get(self, *args):
            return 304, b"", {}, "https://example.org"

    assert collect_web(source, cursor, NotModified(), service.settings.root) == ([], cursor)


def test_enabled_web_source_requires_article_url_policy(project):
    path = project / "config/sources.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    source = data["sources"][0]
    source.pop("article_url_policy")
    path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(AgentError, match="CONFIG_SCHEMA_INVALID"):
        Settings.load(project)


def test_disabled_web_candidate_does_not_require_article_url_policy(project):
    path = project / "config/sources.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    source = data["sources"][0]
    source["enabled"] = False
    source.pop("article_url_policy")
    path.write_text(json.dumps(data), encoding="utf-8")

    assert Settings.load(project).sources["sources"][0]["enabled"] is False


def test_non_news_ingest_skips_ru_language_classifier(service, monkeypatch):
    source = service.settings.sources["sources"][0]
    source["purpose"] = "ideas"

    def unexpected_language_check(*args, **kwargs):
        raise AssertionError("non-news ingestion must not run the NEWS RU classifier")

    monkeypatch.setattr(
        "max_postiz_agent.service.detect_language_evidence", unexpected_language_check
    )
    item = Item(
        "article-no-ru-gate",
        "A short English title",
        "An English source text that is not subject to NEWS RU language screening.",
        "https://example.org/a",
    )
    assert service.ingest("example_rss", [item]) == 1


# Проверяем сценарий: html profile.
def test_html_profile(project, service):
    directory = project / "config/extraction"
    directory.mkdir()
    (directory / "article.json").write_text(
        json.dumps({"body_selector": "article", "title_selector": "h1"})
    )
    source = {
        **service.settings.sources["sources"][0],
        "type": "html",
        "extraction_profile": "article",
        "article_url_policy": {
            "origin": "https://example.org",
            "path_prefixes": ["/news"],
        },
    }

    # Структура HTTP объединяет связанные данные и операции модуля.
    class HTTP:
        # Получаем ответ с учётом сетевых и размерных ограничений.
        def get(self, *args):
            return (
                200,
                b"<h1>Video</h1><article>Text<script>evil()</script></article>",
                {},
                "https://example.org/news/story",
            )

    items, _ = collect_web(source, {}, HTTP(), project)
    assert items[0].text == "Text"
    assert clean_html("<p>a</p><script>secret</script>") == "a"


def test_rss_moscow_time():
    from datetime import UTC, datetime

    import feedparser

    from max_postiz_agent.collectors import rss_timestamp

    for zone in ("MSK", "msk", "+0300"):
        value = f"Sat, 19 December 2026 00:14:00 {zone}"
        raw = f"<rss version='2.0'><channel><item><pubDate>{value}</pubDate></item></channel></rss>"
        entry = feedparser.parse(raw).entries[0]
        assert rss_timestamp(entry) == int(datetime(2026, 12, 18, 21, 14, tzinfo=UTC).timestamp())
        assert entry.published == value
    assert rss_timestamp({"updated": "invalid MSK"}) is None
