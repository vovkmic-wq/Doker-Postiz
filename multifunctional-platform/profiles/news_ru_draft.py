"""Deterministically project one NEWS RU draft from bounded native segments."""

from __future__ import annotations

import json
import math
import re
from typing import Any
from unicodedata import category

from max_postiz_agent.config import AgentError
from max_postiz_agent.network import validate_url


RAW_FIELDS = {"title", "segments", "decision", "reason_codes", "confidence", "payload"}
SEGMENT_FIELDS = {"text", "quote"}
RAW_CONTRACT_VERSION_V1 = "news-ru-draft-segments-v1"
RAW_PROMPT_SHA256_V1 = "b17184bb72be2ec3c860b19b1d5fccb8f54ffc9d35e3c77cb80d938f05c037fb"
RAW_CONTRACT_VERSION_V2 = "news-ru-draft-segments-v2"
RAW_PROMPT_SHA256_V2 = "2c5b89e3d07e13c165a079c102201fe811e6ea742fb56accd290a5aef5ca0ea5"
RAW_CONTRACT_VERSION_V3 = "news-ru-draft-segments-v3"
RAW_PROMPT_SHA256_V3 = "29e0548ff901f5dfded5952d0d2f9ddbd789c891ac62e8c77412bce66a306266"
RAW_CONTRACT_VERSION_V4 = "news-ru-draft-segments-v4"
RAW_PROMPT_SHA256_V4 = "8b7805e5bc26aaa4936519d3d7cb17d36e79a7d9598b31ed7bc87b3d3741df53"
RAW_CONTRACT_VERSION_V5 = "news-ru-draft-segments-v5"
# The v4 instruction already reads the trusted, versioned budget from JSON.
RAW_PROMPT_SHA256_V5 = RAW_PROMPT_SHA256_V4
RAW_PROMPT_SHA256_BY_VERSION = {
    RAW_CONTRACT_VERSION_V1: RAW_PROMPT_SHA256_V1,
    RAW_CONTRACT_VERSION_V2: RAW_PROMPT_SHA256_V2,
    RAW_CONTRACT_VERSION_V3: RAW_PROMPT_SHA256_V3,
    RAW_CONTRACT_VERSION_V4: RAW_PROMPT_SHA256_V4,
    RAW_CONTRACT_VERSION_V5: RAW_PROMPT_SHA256_V5,
}
# Unqualified constants refer only to the active path for new generations.
RAW_CONTRACT_VERSION = RAW_CONTRACT_VERSION_V5
RAW_PROMPT_SHA256 = RAW_PROMPT_SHA256_V5
RAW_VERIFY_PROMPT_SHA256 = "e7fd9af3fa7a66bcf6ec370b3cee69dfebcaaa2dc90c8fe914e82bf0b3d1cb0e"
NEWS_RU_CONTRACT_MARKER = "news_ru_draft_contract_version"
V3_MAX_SEGMENTS = 4
V4_MAX_LEAD_CHARS = 180
V4_AIM_LEAD_CHARS = 130
V5_MAX_LEAD_CHARS = 300
BUDGETED_CONTRACT_VERSIONS = (RAW_CONTRACT_VERSION_V3, RAW_CONTRACT_VERSION_V4, RAW_CONTRACT_VERSION_V5)
_CODE = re.compile(r"[A-Z][A-Z0-9_]{0,63}\Z")
_URL = re.compile(r"(?:https?://|ftp://|www\.)", re.IGNORECASE)
_SOURCE_LINE = re.compile(r"Источник\s*:", re.IGNORECASE)
_EMPTY_SOURCE_REASON = "INSUFFICIENT_SOURCE_FOR_SAFE_SUMMARY"


def _contains_source_marker(value: str) -> bool:
    return bool(_URL.search(value) or _SOURCE_LINE.search(value))


def _has_controls(value: str) -> bool:
    return any(category(char) in {"Cc", "Cf"} for char in value)


def news_ru_draft_v3_budget(trusted_context: Any) -> dict[str, int]:
    """Derive conservative segment budget from trusted channel and source URL."""
    if (not isinstance(trusted_context, dict) or not isinstance(trusted_context.get("channel"), dict)
            or not isinstance(trusted_context.get("materials"), list)
            or len(trusted_context["materials"]) != 1):
        raise ValueError("NEWS_RU_DRAFT_BUDGET_INVALID")
    publication = trusted_context["channel"].get("publication")
    material = trusted_context["materials"][0]
    max_chars = publication.get("max_chars") if isinstance(publication, dict) else None
    url = material.get("url") if isinstance(material, dict) else None
    if (type(max_chars) is not int or not 100 <= max_chars <= 40000
            or not isinstance(url, str) or not url or url != url.strip()
            or any(char.isspace() or category(char) in {"Cc", "Cf"} for char in url)):
        raise ValueError("NEWS_RU_DRAFT_BUDGET_INVALID")
    try:
        validate_url(url, resolve=False)
    except AgentError:
        raise ValueError("NEWS_RU_DRAFT_BUDGET_INVALID") from None
    footer_chars = len("Источник: " + url)
    content_chars = max_chars - footer_chars
    if content_chars < 0:
        raise ValueError("NEWS_RU_DRAFT_BUDGET_INVALID")
    return {"max_body_chars": max_chars, "max_segments": V3_MAX_SEGMENTS,
            "footer_chars": footer_chars, "paragraph_separator_chars": 2,
            "max_content_chars": content_chars}


def news_ru_draft_budget(context: Any, contract_version: str) -> dict[str, int]:
    budget = news_ru_draft_v3_budget(context)
    if contract_version == RAW_CONTRACT_VERSION_V3:
        return budget
    lead_limit = {
        RAW_CONTRACT_VERSION_V4: V4_MAX_LEAD_CHARS,
        RAW_CONTRACT_VERSION_V5: V5_MAX_LEAD_CHARS,
    }.get(contract_version)
    if lead_limit is None:
        raise ValueError("NEWS_RU_DRAFT_BUDGET_INVALID")
    available = budget["max_content_chars"]
    separator = budget["paragraph_separator_chars"]
    max_lead_chars = max(0, min(lead_limit, available - separator))
    return {**budget, "max_segments": 1,
            "max_content_chars": min(available, max_lead_chars + separator),
            "max_lead_chars": max_lead_chars,
            "aim_lead_chars": min(V4_AIM_LEAD_CHARS, max_lead_chars)}


def news_ru_draft_model_context(context: Any, contract_version: str) -> dict[str, Any]:
    from news_model_editor import news_ru_model_context

    budget = news_ru_draft_budget(context, contract_version)
    try:
        base = news_ru_model_context(context, contract_version=contract_version)
    except ValueError:
        raise ValueError("NEWS_RU_DRAFT_BUDGET_INVALID") from None
    return {**base, "news_ru_draft_budget": budget}


def project_versioned_news_ru_draft(raw: Any, context: Any, contract_version: str) -> dict[str, Any]:
    if contract_version not in BUDGETED_CONTRACT_VERSIONS:
        return project_news_ru_draft(raw, context)
    budget = news_ru_draft_budget(context, contract_version)
    return project_news_ru_draft(
        raw, context, max_body_chars=budget["max_body_chars"],
        max_segments=budget["max_segments"], max_content_chars=budget["max_content_chars"],
    )


def project_news_ru_draft(raw: Any, trusted_context: Any, *, max_body_chars: int | None = None,
                          max_segments: int = 16, max_content_chars: int | None = None) -> dict[str, Any]:
    """Build the final draft from raw segments and one trusted RU source context."""
    if not isinstance(raw, dict) or set(raw) != RAW_FIELDS:
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
    if (not isinstance(trusted_context, dict) or set(trusted_context) != {"channel", "materials"}
            or not isinstance(trusted_context["channel"], dict)
            or not isinstance(trusted_context["materials"], list)
            or len(trusted_context["materials"]) != 1):
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
    material = trusted_context["materials"][0]
    if (not isinstance(material, dict) or material.get("language") != "ru"
            or not isinstance(material.get("id"), str) or not material["id"].strip()
            or not isinstance(material.get("url"), str) or not material["url"].strip()
            or not isinstance(material.get("text"), str) or not material["text"].strip()):
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
    source_url = material["url"]
    if source_url != source_url.strip() or any(char.isspace() or category(char) in {"Cc", "Cf"}
                                               for char in source_url):
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
    try:
        validate_url(source_url, resolve=False)
    except AgentError:
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID") from None

    title = raw["title"]
    segments = raw["segments"]
    decision = raw["decision"]
    reason_codes = raw["reason_codes"]
    confidence = raw["confidence"]
    payload = raw["payload"]
    if (not isinstance(title, str) or not title.strip() or title != title.strip() or len(title) > 300
            or _has_controls(title) or _contains_source_marker(title)):
        if isinstance(title, str) and _contains_source_marker(title):
            raise ValueError("NEWS_RU_DRAFT_SOURCE_MARKER_FORBIDDEN")
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
    if (not isinstance(segments, list) or type(max_segments) is not int
            or not 0 <= max_segments <= 16 or len(segments) > max_segments):
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
    if (not isinstance(decision, str) or decision not in {"accept", "review", "reject"}
            or not isinstance(reason_codes, list) or len(reason_codes) > 16
            or any(not isinstance(code, str) or not _CODE.fullmatch(code) for code in reason_codes)
            or len(set(reason_codes)) != len(reason_codes)
            or decision == "accept" and reason_codes
            or decision in {"review", "reject"} and not reason_codes
            or type(confidence) not in (int, float) or not 0 <= confidence <= 1
            or not math.isfinite(confidence) or not isinstance(payload, dict)):
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
    try:
        if len(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")) > 8192:
            raise ValueError
    except (TypeError, ValueError, UnicodeError):
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID") from None

    body_segments = []
    claims = []
    for segment in segments:
        if not isinstance(segment, dict) or set(segment) != SEGMENT_FIELDS:
            raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
        text, quote = segment["text"], segment["quote"]
        if (not isinstance(text, str) or not text.strip() or text != text.strip()
                or _has_controls(text) or len(text) > 1200):
            if isinstance(text, str) and _contains_source_marker(text):
                raise ValueError("NEWS_RU_DRAFT_SOURCE_MARKER_FORBIDDEN")
            raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
        if _contains_source_marker(text):
            raise ValueError("NEWS_RU_DRAFT_SOURCE_MARKER_FORBIDDEN")
        if (not isinstance(quote, str) or not quote.strip() or quote != quote.strip()
                or _has_controls(quote) or len(quote) > 240 or len(quote) >= len(material["text"])
                or quote not in material["text"]):
            raise ValueError("NEWS_RU_DRAFT_QUOTE_INVALID")
        body_segments.append(text)
        claims.append({"text": text, "material_id": material["id"], "quote": quote})

    content_chars = sum(len(text) for text in body_segments) + 2 * len(body_segments)
    if (max_content_chars is not None
            and (type(max_content_chars) is not int or max_content_chars < 0
                 or content_chars > max_content_chars)):
        raise ValueError("NEWS_RU_DRAFT_BUDGET_EXCEEDED")

    if not segments and (decision != "review" or reason_codes != [_EMPTY_SOURCE_REASON]):
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")

    body = "\n\n".join(body_segments) + ("\n\n" if body_segments else "")
    body += f"Источник: {source_url}"
    if max_body_chars is not None and (type(max_body_chars) is not int
                                       or max_body_chars < 0 or len(body) > max_body_chars):
        raise ValueError("NEWS_RU_DRAFT_BUDGET_EXCEEDED")
    return {
        "title": title,
        "body": body,
        "language": "ru",
        "source_ids": [material["id"]],
        "decision": decision,
        "reason_codes": list(reason_codes),
        "claims": claims,
        "confidence": confidence,
        "payload": payload,
    }
