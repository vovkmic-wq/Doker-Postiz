"""Compile paused profile sources to the source config consumed by 0.15.28 collectors.

This is a pure adapter. It never fetches a URL, advances a cursor, enables a
source, or creates a legacy worker. Runtime activation must enforce policy and
rights before invoking the installed 0.15.28 collector.
"""

from __future__ import annotations

import math
from typing import Any

from news_events import MAX_NEWS_RU_RSS_ORIGINAL_CHARS


KIND_MAP = {"rss": "rss", "html": "html", "api": "json_api"}
NEWS_POLL_REQUESTED_USE = "summary"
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
    article_url_policy = source.get("article_url_policy")
    if not isinstance(article_url_policy, dict):
        raise ValueError("SOURCE_ARTICLE_URL_POLICY_REQUIRED")
    compiled["article_url_policy"] = {
        "origin": article_url_policy.get("origin"),
        "path_prefixes": list(article_url_policy.get("path_prefixes", [])),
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
        updated_at = getattr(item, "updated_at", None)
        language = item.language
        media = getattr(item, "media", [])
    except (AttributeError, TypeError):
        raise ValueError("LEGACY_ITEM_INVALID") from None
    if not isinstance(external_id, str) or not external_id.strip() or len(external_id) > 512:
        raise ValueError("LEGACY_ITEM_ID_INVALID")
    if not isinstance(title, str) or not title.strip() or len(title) > 2000:
        raise ValueError("LEGACY_ITEM_TITLE_INVALID")
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_NEWS_RU_RSS_ORIGINAL_CHARS:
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
    if updated_at is not None and (
        isinstance(updated_at, bool)
        or not isinstance(updated_at, (int, float))
        or not _finite_timestamp(updated_at)
        or updated_at <= 0
        or updated_at > 253402300799
    ):
        raise ValueError("LEGACY_ITEM_UPDATED_AT_INVALID")
    if not isinstance(language, str) or not language.strip() or len(language) > 35:
        raise ValueError("LEGACY_ITEM_LANGUAGE_INVALID")
    if media not in (None, []):
        raise ValueError("LEGACY_ITEM_MEDIA_UNSUPPORTED")
    candidate = {
        "source_id": source_id,
        "external_id": external_id,
        "title": title,
        "text": text,
        "url": url,
        "published_at": published_at,
        "language": language,
    }
    authors = getattr(item, "authors", None)
    if authors:
        if (not isinstance(authors, list) or len(authors) > 100 or
                any(not isinstance(name, str) or not 0 < len(name.strip()) <= 160 for name in authors)):
            raise ValueError("LEGACY_ITEM_BYLINE_INVALID")
        candidate["authors"] = list(authors)
    if updated_at is not None:
        candidate["updated_at"] = updated_at
    return candidate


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


ITEM_FAILURES = frozenset({
    "SOURCE_ARTICLE_URL_OUTSIDE_POLICY",
    "LEGACY_ITEM_ID_INVALID", "LEGACY_ITEM_TITLE_INVALID", "LEGACY_ITEM_TEXT_INVALID",
    "LEGACY_ITEM_URL_INVALID", "LEGACY_ITEM_PUBLISHED_AT_INVALID", "LEGACY_ITEM_UPDATED_AT_INVALID",
    "LEGACY_ITEM_LANGUAGE_INVALID", "LEGACY_ITEM_MEDIA_UNSUPPORTED", "LEGACY_ITEM_BYLINE_INVALID",
    "CANDIDATE_URL_INVALID", "ITEM_NUL_CHARACTER", "ITEM_ENCODING_INVALID",
})


def valid_item_rejections(rejected):
    if not isinstance(rejected, dict) or not rejected or not rejected.keys() <= ITEM_FAILURES:
        return False
    seen = set()
    for positions in rejected.values():
        if not isinstance(positions, list) or not positions:
            return False
        for pos in positions:
            if type(pos) is not int or not 1 <= pos <= 1000 or pos in seen:
                return False
            seen.add(pos)
    return True


def partition_rss_items(source_id, items):
    """Keep 1-based positions in the captured parser output, never raw values in logs."""
    from news_events import canonical_news_url

    if not isinstance(items, list) or len(items) > 1000:
        raise ValueError("LEGACY_ITEM_BATCH_INVALID")
    valid, rejected = [], {}
    for position, item in enumerate(items, 1):
        try:
            candidate = candidate_from_legacy_item(source_id, item)
            canonical_news_url(candidate["url"])
            if any(isinstance(v, str) and "\x00" in v for v in candidate.values()):
                raise ValueError("ITEM_NUL_CHARACTER")
        except ValueError as exc:
            code = str(exc)
            if code not in ITEM_FAILURES:
                raise
            rejected.setdefault(code, []).append(position)
        else:
            valid.append(item)
    if rejected and not valid:
        # Keep the old failure path and cursor when no record can be processed.
        raise ValueError(next(iter(rejected)))
    return valid, rejected


def commit_legacy_poll_batch(
    connection,
    *,
    source_id: str,
    items: list[Any],
    profile: dict[str, Any],
    source_observation: dict[str, Any],
    raw_receipt: dict[str, Any],
    next_cursor: Any,
    expected_cursor_revision: int,
    poll_id: str,
    poll_state: dict[str, Any],
    expected_poll_revision: int,
    activation_revision: int,
    profile_revision: str,
    raw_pages: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Adapt a complete legacy result and atomically persist it through NEWS storage.

    Candidate validation completes before opening the database transaction. The
    existing NEWS store owns cursor/poll CAS and atomic persistence for all raw
    pagination receipts; this wrapper
    neither fetches a source nor changes profile activation or publication state.
    """
    candidates = candidates_from_legacy_items(source_id, items)
    if profile.get("profile") == "news":
        # A collector item cannot choose its downstream use. NEWS polling
        # explicitly requests a summary, which the rights gate must independently
        # allow before the observation is accepted.
        for candidate in candidates:
            candidate["requested_use"] = NEWS_POLL_REQUESTED_USE
    if profile.get("pipeline", {}).get("translation") == "none":
        if (profile.get("profile") != "news" or profile.get("topics", {}).get("languages") != ["ru"]
                or profile.get("pipeline") != {"translation": "none", "independent_review": "required"}):
            raise ValueError("NEWS_RU_NO_TRANSLATION_PROFILE_REQUIRED")
        from news_ru_language import validate_russian_material
        from max_postiz_agent.collectors import detect_language

        for candidate in candidates:
            # 0.15.28 RSS collectors copy the feed's static language_hint onto
            # every item. Derive the per-item parser signal from its own text.
            candidate["language"] = detect_language(candidate["title"] + " " + candidate["text"])
            language_gate = validate_russian_material(
                candidate["title"], candidate["text"], candidate["language"]
            )
            if language_gate["accepted"]:
                candidate["language"] = "ru"
            else:
                candidate["language"] = "unknown"
                candidate["language_gate_reason"] = language_gate["reason_code"]
    try:
        from news_store import commit_source_poll_batch
    except ImportError as exc:
        raise RuntimeError("NEWS_STORE_UNAVAILABLE") from exc
    return commit_source_poll_batch(
        connection,
        profile=profile,
        source_observation=source_observation,
        raw_receipt=raw_receipt,
        next_cursor=next_cursor,
        expected_cursor_revision=expected_cursor_revision,
        poll_id=poll_id,
        poll_state=poll_state,
        expected_poll_revision=expected_poll_revision,
        activation_revision=activation_revision,
        profile_revision=profile_revision,
        candidates=candidates,
        raw_pages=raw_pages,
    )
