"""Compile paused profile sources to the source config consumed by 0.15.28 collectors.

This is a pure adapter. It never fetches a URL, advances a cursor, enables a
source, or creates a legacy worker. Runtime activation must enforce policy and
rights before invoking the installed 0.15.28 collector.
"""

from __future__ import annotations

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
