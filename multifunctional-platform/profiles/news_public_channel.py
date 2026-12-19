"""Parse already authorised public pages. No network, session or publication access."""

import re
from datetime import datetime

from bs4 import BeautifulSoup
from max_postiz_agent.collectors import Item, detect_language

from legacy_collector_adapter import candidate_from_legacy_item


def _page(data):
    if not isinstance(data, bytes) or not 0 < len(data) <= 2097152:
        raise ValueError("CHANNEL_PAGE_SIZE")
    return BeautifulSoup(data.decode("utf-8", "strict"), "html.parser")


def _stamp(node):
    times = node.select("time[datetime]")
    if len(times) != 1:
        raise ValueError("CHANNEL_DATE_INVALID")
    dt = datetime.fromisoformat(times[0]["datetime"])
    if dt.tzinfo is None or dt.microsecond:
        raise ValueError("CHANNEL_DATE_INVALID")
    return int(dt.timestamp())


def _text(node):
    for br in node.select("br"):
        br.replace_with("\n")
    return node.get_text().strip()


def _candidate(source, url, stamp, body):
    if not body or body.endswith(("...", "…")):
        raise ValueError("CHANNEL_BODY_INCOMPLETE")
    item = Item(url, body.splitlines()[0][:200], body, url, stamp, detect_language(body))
    return candidate_from_legacy_item(source, item)


def telegram_candidates(source, channel, data):
    if not re.fullmatch(r"[a-zA-Z0-9_]{5,32}", channel):
        raise ValueError("CHANNEL_NAME_INVALID")
    results = {}
    rejected = []
    posts = _page(data).select(".tgme_widget_message[data-post]")
    if not posts:
        raise ValueError("CHANNEL_LAYOUT_UNKNOWN")
    for post in posts:
        ref = post["data-post"]
        if not re.fullmatch(re.escape(channel) + r"/[1-9][0-9]{0,19}", ref):
            raise ValueError("CHANNEL_ID_MISMATCH")
        url = "https://t.me/" + ref
        try:
            if post.select_one(".tgme_widget_message_forwarded_from"):
                raise ValueError("CHANNEL_FORWARDED")
            nodes = post.select(".tgme_widget_message_text")
            if len(nodes) != 1:
                raise ValueError("CHANNEL_BODY_INCOMPLETE")
            if [a.get("href") for a in post.select("a.tgme_widget_message_date")] != [url]:
                raise ValueError("CHANNEL_LINK_MISMATCH")
            entry = _candidate(source, url, _stamp(post), _text(nodes[0]))
        except ValueError as exc:
            code = str(exc)
            rejected.append((url, code if code.startswith("CHANNEL_") else "CHANNEL_ITEM_INVALID"))
            continue
        if url in results and results[url] != entry:
            raise ValueError("CHANNEL_REVISION_CONFLICT")
        results[url] = entry
    return list(results.values()), rejected


def max_index(channel, data):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", channel):
        raise ValueError("CHANNEL_NAME_INVALID")
    entries = {}
    for link in _page(data).select("a.channel-post[href]"):
        url = link["href"]
        if not re.fullmatch(
            r"https://max\.ru/" + re.escape(channel) + r"/[a-zA-Z0-9_-]{1,128}", url
        ):
            raise ValueError("CHANNEL_LINK_MISMATCH")
        if link.select_one(".channel-post__forward"):
            continue
        previews = link.select(".channel-post__content")
        if len(previews) != 1:
            continue
        value = (_stamp(link), _text(previews[0]))
        if url in entries and entries[url] != value:
            raise ValueError("CHANNEL_REVISION_CONFLICT")
        entries[url] = value
    if not entries:
        raise ValueError("CHANNEL_NO_USABLE_POSTS")
    return entries


def max_candidate(source, channel, index_data, url, detail_data):
    stamp, preview = max_index(channel, index_data)[url]
    page = _page(detail_data)
    if [c.get("href") for c in page.select('link[rel="canonical"]')] != [url]:
        raise ValueError("CHANNEL_LINK_MISMATCH")
    dates = page.select("time.date[datetime]")
    if len(dates) != 1 or _stamp(dates[0].parent) != stamp:
        raise ValueError("CHANNEL_DATE_MISMATCH")
    body = "\n".join(_text(p) for p in page.select("p.paragraph"))
    prefix = " ".join(preview.split()).rstrip(".… ")
    if not prefix or not " ".join(body.split()).startswith(prefix):
        raise ValueError("CHANNEL_PREVIEW_MISMATCH")
    return _candidate(source, url, stamp, body)
