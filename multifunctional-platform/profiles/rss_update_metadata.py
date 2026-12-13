"""Дополнение Item 0.15.28 из тех же проверенных байтов RSS/Atom."""

from __future__ import annotations

import calendar
import hashlib
import math
import re
from typing import Any

import feedparser


class RSSMetadataError(ValueError):
    """Stable error for response/receipt mismatch or ambiguous feed metadata."""


MCHS_FEEDS = frozenset(
    f"https://{region}.mchs.gov.ru/deyatelnost/press-centr/novosti/rss"
    for region in ("47", "78")
)


def attach_rss_updated_at(items: list[Any], capture: dict[str, Any], *, full_text: bool = False) -> int:
    """Bind exact raw receipt data to parsed Items and add available update dates.

    Региональные ленты МЧС передают текст в yandex:full-text при пустом
    description. Пополняем только пустое поле при явном выборе полного текста.
    Дата загрузки и публикации не заменяет дату обновления.
    """
    if not isinstance(items, list) or len(items) > 1000:
        raise RSSMetadataError("RSS_ITEM_BATCH_INVALID")
    if not isinstance(capture, dict) or set(capture) != {
        "requested_url", "final_url", "status", "content", "receipt"
    }:
        raise RSSMetadataError("RSS_CAPTURE_INVALID")
    content, receipt = capture["content"], capture["receipt"]
    if capture["status"] != 200 or not isinstance(content, bytes) or not isinstance(receipt, dict):
        raise RSSMetadataError("RSS_CAPTURE_INVALID")
    digest = hashlib.sha256(content).hexdigest()
    if (receipt.get("sha256") != digest or receipt.get("size_bytes") != len(content)
            or not receipt.get("asset_id")):
        raise RSSMetadataError("RSS_RAW_RECEIPT_MISMATCH")

    try:
        parsed = feedparser.parse(content)
        entries = parsed.entries
    except Exception as exc:
        raise RSSMetadataError("RSS_METADATA_PARSE_FAILED") from exc
    endpoint = capture["requested_url"]
    mchs = full_text is True and endpoint in MCHS_FEEDS
    if mchs and (capture["final_url"] != endpoint or parsed.bozo
                 or parsed.namespaces.get("yandex") != "http://news.yandex.ru"):
        raise RSSMetadataError("RSS_MCHS_FEED_INVALID")
    by_id: dict[str, Any] = {}
    for entry in entries:
        external_id = str(entry.get("id") or entry.get("link") or "")
        if not external_id:
            continue
        if external_id in by_id:
            raise RSSMetadataError("RSS_ENTRY_ID_AMBIGUOUS")
        by_id[external_id] = entry

    attached = 0
    for item in items:
        external_id = getattr(item, "external_id", None)
        entry = by_id.get(external_id) if isinstance(external_id, str) else None
        if mchs and not item.text:
            from max_postiz_agent.collectors import clean_html

            if (entry is None or entry.get("link") != item.url
                    or not re.fullmatch(re.escape(endpoint.removesuffix("rss")) + r"[0-9]+", item.url)):
                raise RSSMetadataError("RSS_MCHS_ARTICLE_MISMATCH")
            value = entry.get("yandex_full-text")
            text = clean_html(value) if isinstance(value, str) else ""
            if not 0 < len(text) <= 20000:
                raise RSSMetadataError("RSS_MCHS_TEXT_INVALID")
            item.text = text
        if entry is not None:
            # A typed feed byline may filter a candidate. Mentions in its title/body cannot.
            authors = entry.get("authors") or []
            if not isinstance(authors, list) or len(authors) > 100:
                raise RSSMetadataError("RSS_BYLINE_LIMIT")
            names = [author["name"].strip() for author in authors if isinstance(author, dict)
                     and isinstance(author.get("name"), str) and 0 < len(author["name"].strip()) <= 160]
            if names:
                names = list(dict.fromkeys(names))
                if getattr(item, "authors", names) != names:
                    raise RSSMetadataError("RSS_BYLINE_CONFLICT")
                item.authors = names
        updated = entry.get("updated_parsed") if entry is not None else None
        if updated is None:
            continue
        try:
            timestamp = calendar.timegm(updated)
        except (OverflowError, TypeError, ValueError):
            raise RSSMetadataError("RSS_UPDATED_AT_INVALID") from None
        if not isinstance(timestamp, int) or isinstance(timestamp, bool) or not math.isfinite(timestamp):
            raise RSSMetadataError("RSS_UPDATED_AT_INVALID")
        if timestamp <= 0 or timestamp > 253402300799:
            raise RSSMetadataError("RSS_UPDATED_AT_INVALID")
        existing = getattr(item, "updated_at", None)
        if existing is not None and existing != timestamp:
            raise RSSMetadataError("RSS_UPDATED_AT_CONFLICT")
        item.updated_at = timestamp
        attached += 1
    return attached
