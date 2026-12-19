"""Детерминированный gate темы, языка, прав и свежести NEWS-кандидата."""

from __future__ import annotations

import re
import os
import math
import time
from typing import Any

from news_events import MAX_TEXT_CHARS


INPUT_LANGUAGE_DIAGNOSTICS = (
    "LANGUAGE_NOT_ALLOWED_OR_UNKNOWN", "NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED",
    "NEWS_RU_MATERIAL_TOO_SHORT", "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN",
    "NEWS_RU_BODY_LANGUAGE_UNCERTAIN", "NEWS_RU_LANGUAGE_TEXT_UNCONFIRMED",
    "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN", "NEWS_RU_TITLE_NOT_RUSSIAN",
)


def input_language_diagnostic(profile):
    """Apply the VM113 exception only to source text, never to the final draft."""
    return (os.environ.get("NEWS_RU_INPUT_DIAGNOSTIC") == "1"
            and profile.get("profile") == "news"
            and profile.get("instance_id") == "news-ru-production-vm113"
            and profile.get("topics", {}).get("languages") == ["ru"]
            and profile.get("pipeline", {}).get("translation") == "none")


def _terms(value: Any, field: str) -> list[str]:
    """Проверить список непустых строк и вернуть нормализованные термы."""
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"PROFILE_{field.upper()}_INVALID")
    return [_normalize(item) for item in value]


def _normalize(value: str) -> str:
    """Свести регистр, знаки препинания и пробелы к форме сравнения термов."""
    return " ".join(re.sub(r"[^\w]+", " ", value.casefold(), flags=re.UNICODE).split())


def _matches(text: str, term: str) -> bool:
    """Сопоставить целый нормализованный терм, не принимая совпадение подстроки."""
    return f" {term} " in f" {text} "


def _finite_number(value: Any) -> bool:
    """Проверить конечное числовое значение; ``bool`` намеренно не считается числом."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def evaluate_news_candidate(profile: dict[str, Any], candidate: dict[str, Any], *, now: float | None = None) -> dict[str, Any]:
    """Проверить NEWS-кандидата и вернуть решение с устойчивыми кодами причин.

    Проверяются только заявленные права источника, целые термы включения/исключения,
    разрешённый язык и timestamp публикации/обновления. ``now`` задаёт время для
    повторяемой проверки; без него используется системное время. Возвращаемое
    ``accepted`` означает прохождение этого gate, но не разрешение на подготовку
    или публикацию. Функция не меняет входы и не загружает данные из сети.
    """
    if profile.get("profile") not in ("news", "finance", "trend-media", "recipes"):
        raise ValueError("PROFILE_KIND_NOT_NEWS")
    if profile.get("state") != "paused":
        raise ValueError("PROFILE_MUST_REMAIN_PAUSED")
    source_id = candidate.get("source_id")
    requested_use = candidate.get("requested_use", "summary")
    allowed_text_uses = {"link", "summary", "quote", "full_translation", "full_repost"}
    source = next((item for item in profile.get("sources", [])
                   if item.get("source_id") == source_id), None)
    reasons: list[str] = []
    valid_requested_use = isinstance(requested_use, str) and requested_use in allowed_text_uses
    if not valid_requested_use:
        reasons.append("SOURCE_USE_INVALID")
    if source is None:
        reasons.append("SOURCE_NOT_CONFIGURED")
    else:
        rights = source.get("rights", {})
        if rights.get("status") != "verified":
            reasons.append("SOURCE_RIGHTS_NOT_VERIFIED")
        if (not valid_requested_use
                or rights.get("status") != "verified"
                or requested_use not in set(rights.get("allowed_uses", ()))):
            reasons.append("SOURCE_USE_NOT_PERMITTED")

    body = str(candidate.get("text", ""))
    if profile["profile"] == "news" and len(body) > MAX_TEXT_CHARS:
        # A collected original may be larger than the existing model input limit.
        reasons.append("SOURCE_TEXT_PREPARATION_LIMIT")
    text = _normalize(f"{candidate.get('title', '')} {body}")
    include = _terms(profile.get("topics", {}).get("include"), "include_topics")
    exclude = _terms(profile.get("topics", {}).get("exclude"), "exclude_topics")
    matched_include = [term for term in include if _matches(text, term)]
    matched_exclude = [term for term in exclude if _matches(text, term)]
    mode = profile.get("profile_options", {}).get("topic_match_mode", "any")
    if mode == "any_token":
        if (
            profile.get("profile") != "news"
            or profile.get("topics", {}).get("languages") != ["ru"]
            or profile.get("pipeline", {}).get("translation") != "none"
        ):
            raise ValueError("TOPIC_MATCH_MODE_INVALID")
        # NEWS RU may collect a candidate when one configured topic word matches.
        # Rights, language, freshness and exclusion checks below remain unchanged.
        matched_include = [
            term for term in include
            if any(_matches(text, token) for token in term.split())
        ]
    elif mode not in {"any", "all"}:
        raise ValueError("TOPIC_MATCH_MODE_INVALID")
    if not include:
        reasons.append("NO_INCLUDE_TOPICS_CONFIGURED")
    elif mode in {"any", "any_token"} and not matched_include:
        reasons.append("INCLUDE_TOPICS_NOT_MATCHED")
    elif mode == "all" and len(matched_include) != len(include):
        reasons.append("INCLUDE_TOPICS_NOT_MATCHED")
    if matched_exclude:
        reasons.append("EXCLUDED_TOPIC_MATCHED")

    matched_metadata = {}
    topics = profile.get("topics", {})
    for group in ("entities", "places"):
        required = _terms(topics.get(group, []), group)
        if required:
            matched_metadata[group] = [term for term in required if term and _matches(text, term)]
            if not matched_metadata[group]:
                reasons.append(f"{group.upper()}_NOT_MATCHED")
    authors = _terms(topics.get("authors", []), "authors")
    if authors:
        byline = set(_terms(candidate.get("authors", []), "byline"))
        matched_metadata["authors"] = [author for author in authors if author and author in byline]
        if not matched_metadata["authors"]:
            reasons.append("AUTHOR_NOT_MATCHED")
    groups = topics.get("publisher_groups", [])
    if groups:
        publisher = source.get("publisher_group") if source and source.get("publisher_group_evidence_hash") else None
        matched_metadata["publisher_groups"] = [publisher] if publisher in groups else []
        if not matched_metadata["publisher_groups"]:
            reasons.append("PUBLISHER_GROUP_NOT_MATCHED")

    language_start = len(reasons)
    language = candidate.get("language")
    allowed_languages = profile.get("topics", {}).get("languages", [])
    if not isinstance(language, str) or language == "auto" or language not in allowed_languages:
        reasons.append("LANGUAGE_NOT_ALLOWED_OR_UNKNOWN")
    language_reason = candidate.get("language_gate_reason")
    if language_reason in {"NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED", "NEWS_RU_MATERIAL_TOO_SHORT",
                           "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN", "NEWS_RU_BODY_LANGUAGE_UNCERTAIN",
                           "NEWS_RU_LANGUAGE_TEXT_INVALID",
                           "NEWS_RU_LANGUAGE_TEXT_UNCONFIRMED",
                           "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN", "NEWS_RU_TITLE_NOT_RUSSIAN"}:
        reasons.append(language_reason)

    diagnostics = []
    if input_language_diagnostic(profile):
        diagnostics = [x for x in reasons[language_start:] if x in INPUT_LANGUAGE_DIAGNOSTICS]
        reasons[language_start:] = [x for x in reasons[language_start:] if x not in diagnostics]
    published_at = candidate.get("published_at")
    current_time = time.time() if now is None else now
    if not _finite_number(current_time):
        raise ValueError("CURRENT_TIME_INVALID")
    age_seconds = None
    freshness_timestamp = published_at
    freshness_timestamp_field = "published_at"
    if not _finite_number(published_at):
        reasons.append("PUBLISHED_AT_MISSING_OR_INVALID")
    else:
        updated_at = candidate.get("updated_at")
        if updated_at is not None:
            if not _finite_number(updated_at) or updated_at <= 0:
                reasons.append("UPDATED_AT_INVALID")
            elif updated_at < published_at:
                reasons.append("UPDATED_AT_BEFORE_PUBLISHED_AT")
            else:
                freshness_timestamp = updated_at
                freshness_timestamp_field = "updated_at"
        try:
            age_seconds = current_time - freshness_timestamp
        except OverflowError:
            age_seconds = None
        if age_seconds is None or not _finite_number(age_seconds):
            reasons.append("PUBLISHED_AT_MISSING_OR_INVALID")
        elif age_seconds < 0:
            reasons.append("PUBLISHED_AT_IN_FUTURE")
        elif age_seconds > profile.get("freshness", {}).get("max_publish_age_seconds", 0):
            reasons.append("CANDIDATE_STALE")

    return {
        "accepted": not reasons,
        "reason_codes": reasons,
        **({"language_diagnostics": diagnostics} if diagnostics else {}),
        "requested_use": requested_use if valid_requested_use else "invalid",
        **({"matched_metadata": matched_metadata} if matched_metadata else {}),
        "matched_include_terms": matched_include,
        "matched_exclude_terms": matched_exclude,
        "topic_match_mode": mode,
        "age_seconds": age_seconds,
        "freshness_timestamp": freshness_timestamp,
        "freshness_timestamp_field": freshness_timestamp_field,
    }
