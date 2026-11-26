"""Compile paused profile sources to the source config consumed by 0.15.28 collectors.

This is a pure adapter. It never fetches a URL, advances a cursor, enables a
source, or creates a legacy worker. Runtime activation must enforce policy and
rights before invoking the installed 0.15.28 collector.
"""

from __future__ import annotations

import math
from typing import Any


KIND_MAP = {"rss": "rss", "html": "html", "api": "json_api"}
_MISSING_OPTIONAL_FIELD = "__editorial_optional_field_not_configured__"


def compile_collector_source(source: dict[str, Any]) -> dict[str, Any]:
    """Return the bounded `collect_web` input shape from the pinned 0.15.28 code."""
    if source.get("enabled") is not False:
        raise ValueError("SOURCE_ACTIVATION_NOT_IMPLEMENTED")
    kind = source.get("kind")
    if kind not in KIND_MAP:
        raise ValueError("SOURCE_KIND_UNSUPPORTED")
    collector = source["collector"]
    compiled = {
        "id": source["source_id"],
        "type": KIND_MAP[kind],
        "endpoint": source["url"],
        "max_items_per_run": collector["max_items_per_run"],
        "language_hint": collector["language_hint"],
        "full_text": collector["full_text"],
    }
    if kind == "html":
        compiled["extraction_profile"] = collector["extraction_profile"]
    if kind == "api":
        api = {**collector["api"], "fields": dict(collector["api"]["fields"])}
        # 0.15.28's collect_json defaults a missing published_at mapping to an
        # empty path; its field() then returns the whole row and date parsing fails.
        # An explicit absent-field path preserves the intended optional semantics.
        api["fields"].setdefault("published_at", _MISSING_OPTIONAL_FIELD)
        api["fields"].setdefault("title", _MISSING_OPTIONAL_FIELD)
        compiled["api"] = api
    return compiled


def candidate_from_legacy_item(source_id: str, item: Any) -> dict[str, Any]:
    """Map one exact 0.15.28 collector Item to the NEWS candidate contract.

    This adapter is pure: it does not enable or call a collector, inspect rights,
    persist a cursor, or create a draft. Missing dates and unhandled media fail
    closed so callers cannot advance a source cursor with a silently incomplete
    candidate batch.
    """
    if not isinstance(source_id, str) or not source_id.strip() or len(source_id) > 128:
        raise ValueError("LEGACY_SOURCE_ID_INVALID")
    try:
        external_id = item.external_id
        title = item.title
        text = item.text
        url = item.url
        published_at = item.published_at
        language = item.language
        media = getattr(item, "media", [])
    except (AttributeError, TypeError):
        raise ValueError("LEGACY_ITEM_INVALID") from None
    if not isinstance(external_id, str) or not external_id.strip() or len(external_id) > 512:
        raise ValueError("LEGACY_ITEM_ID_INVALID")
    if not isinstance(title, str) or not title.strip() or len(title) > 2000:
        raise ValueError("LEGACY_ITEM_TITLE_INVALID")
    if not isinstance(text, str) or not text.strip() or len(text) > 20000:
        raise ValueError("LEGACY_ITEM_TEXT_INVALID")
    if not isinstance(url, str) or not url.strip() or len(url) > 2048:
        raise ValueError("LEGACY_ITEM_URL_INVALID")
    if (
        isinstance(published_at, bool)
        or not isinstance(published_at, (int, float))
        or not _finite_timestamp(published_at)
        or published_at <= 0
        or published_at > 253402300799
    ):
        raise ValueError("LEGACY_ITEM_PUBLISHED_AT_INVALID")
    if not isinstance(language, str) or not language.strip() or len(language) > 35:
        raise ValueError("LEGACY_ITEM_LANGUAGE_INVALID")
    if media not in (None, []):
        raise ValueError("LEGACY_ITEM_MEDIA_UNSUPPORTED")
    return {
        "source_id": source_id,
        "external_id": external_id,
        "title": title,
        "text": text,
        "url": url,
        "published_at": published_at,
        "language": language,
    }


def _finite_timestamp(value: int | float) -> bool:
    try:
        return math.isfinite(value)
    except (OverflowError, TypeError):
        return False


def candidates_from_legacy_items(source_id: str, items: list[Any]) -> list[dict[str, Any]]:
    """Validate and map one bounded collector result before any cursor commit."""
    if not isinstance(items, list) or len(items) > 1000:
        raise ValueError("LEGACY_ITEM_BATCH_INVALID")
    return [candidate_from_legacy_item(source_id, item) for item in items]
