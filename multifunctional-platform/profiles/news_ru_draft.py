"""Deterministically project one NEWS RU draft from bounded native segments."""

from __future__ import annotations

import json
import math
import re
from typing import Any
from unicodedata import category

from max_postiz_agent.browser_worker import MAX_BROWSER_TEXT_MAX_CHARS
from max_postiz_agent.config import AgentError
from max_postiz_agent.editorial import numbers
from max_postiz_agent.network import validate_url
from max_postiz_agent.telegram_publisher import (
    TELEGRAM_TEXT_MAX_UTF16_UNITS,
    telegram_message_text,
    telegram_utf16_length,
)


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
RAW_CONTRACT_VERSION_V6 = "news-ru-draft-segments-v6"
RAW_PROMPT_SHA256_V6 = "f1f93065de0a87cea6dc05ecd6509827c65fb2cfbf808dacec4b676adb64b558"
RAW_CONTRACT_VERSION_V7 = "news-ru-draft-segments-v7"
RAW_PROMPT_SHA256_V7 = "61103b07e23acb802e6452453b0c450b6b72890e2d968409883a4354493bd29c"
RAW_CONTRACT_VERSION_V8 = "news-ru-draft-segments-v8"
RAW_PROMPT_SHA256_V8 = "8266467c0f38a3b645e83e044d59765439e62e2adf3c6955d89d6300fa8d8416"
RAW_CONTRACT_VERSION_V9 = "news-ru-draft-segments-v9"
RAW_VERIFY_PROMPT_SHA256_V9 = "78b7580d2629108f8ee73c73484b02d08e60febf12f3831e7662342854ab10eb"
RAW_PROMPT_SHA256_V9 = "8e351c3b8889a6dd195bd8d69658ff163d56d84ef0e84f105771d4137d03fbe7"
RAW_CONTRACT_VERSION_V10 = "news-ru-draft-segments-v10"
RAW_PROMPT_SHA256_V10 = "16ac5f97c065ab301472f536282c14d68f48f6e6ad26d5af82f47a459c8ed6e3"
RAW_CONTRACT_VERSION_V11 = "news-ru-draft-segments-v11"
RAW_PROMPT_SHA256_V11 = "71ea492e9eeb69f7de87f98b9aade21870921cb6a9b105d0c087f2b33611e7be"
RAW_CONTRACT_VERSION_V18 = "news-ru-draft-segments-v18"
RAW_PROMPT_SHA256_V18 = "464101075b2146a546e3d06e8bbcc39f0462c2bb26f30ed41111883028465680"
RAW_VERIFY_PROMPT_SHA256_V18 = "1909bcadaeb619bb98c555ac2be2120f4d35dd1fb3f32f7b5e0045d3bb34d4fc"
RAW_CONTRACT_VERSION_V17 = "news-ru-draft-segments-v17"
RAW_PROMPT_SHA256_V17 = "eead0c4c8ebf84a91282f281f4b85283927c71f194699c2fbebb6cdb4916c16d"
RAW_VERIFY_PROMPT_SHA256_V17 = "18e91e0261bde7cd3f8d018631eb79e65281836f67d4eaebfc38371a6cde0612"
RAW_CONTRACT_VERSION_V16 = "news-ru-draft-segments-v16"
RAW_PROMPT_SHA256_V16 = "513a8068d91d17d077ab1cca2024e6271ab0767cdfa3e76ed6de088b9cac810b"
RAW_CONTRACT_VERSION_V15 = "news-ru-draft-segments-v15"
RAW_VERIFY_PROMPT_SHA256_V15 = "659b376514e9de96ec8c3a3d4e7ddfa951d9c04eb3e3ec341033b0e4ef57373a"
RAW_CONTRACT_VERSION_V14 = "news-ru-draft-segments-v14"
RAW_PROMPT_SHA256_V14 = "f5ccec3710499cb70058883518f975e55787a641f2350d1b2e5cc6725e74844d"
RAW_CONTRACT_VERSION_V13 = "news-ru-draft-segments-v13"
RAW_CONTRACT_VERSION_V12 = "news-ru-draft-segments-v12"
RAW_VERIFY_PROMPT_SHA256_V12 = "e1fc0504ff14e758234eda298443ff158c61c8b0183cd42cc245a665982ca103"
NUMBERED_CONTRACTS = (RAW_CONTRACT_VERSION_V10, RAW_CONTRACT_VERSION_V11, RAW_CONTRACT_VERSION_V12, RAW_CONTRACT_VERSION_V13, RAW_CONTRACT_VERSION_V14, RAW_CONTRACT_VERSION_V15, RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18)
SHORT_CONTRACTS = (RAW_CONTRACT_VERSION_V8, RAW_CONTRACT_VERSION_V9, *NUMBERED_CONTRACTS)
FULL_DRAFT_CONTRACTS = (RAW_CONTRACT_VERSION_V6, RAW_CONTRACT_VERSION_V7, *SHORT_CONTRACTS)
VERSION_BOUND_CONTRACTS = (RAW_CONTRACT_VERSION_V5, *FULL_DRAFT_CONTRACTS)
RAW_PROMPT_SHA256_BY_VERSION = {
    RAW_CONTRACT_VERSION_V1: RAW_PROMPT_SHA256_V1,
    RAW_CONTRACT_VERSION_V2: RAW_PROMPT_SHA256_V2,
    RAW_CONTRACT_VERSION_V3: RAW_PROMPT_SHA256_V3,
    RAW_CONTRACT_VERSION_V4: RAW_PROMPT_SHA256_V4,
    RAW_CONTRACT_VERSION_V5: RAW_PROMPT_SHA256_V5,
    RAW_CONTRACT_VERSION_V6: RAW_PROMPT_SHA256_V6,
    RAW_CONTRACT_VERSION_V7: RAW_PROMPT_SHA256_V7,
    RAW_CONTRACT_VERSION_V8: RAW_PROMPT_SHA256_V8,
    RAW_CONTRACT_VERSION_V9: RAW_PROMPT_SHA256_V9,
    RAW_CONTRACT_VERSION_V10: RAW_PROMPT_SHA256_V10,
    RAW_CONTRACT_VERSION_V11: RAW_PROMPT_SHA256_V11,
    RAW_CONTRACT_VERSION_V12: RAW_PROMPT_SHA256_V11,
    RAW_CONTRACT_VERSION_V13: RAW_PROMPT_SHA256_V11,
    RAW_CONTRACT_VERSION_V14: RAW_PROMPT_SHA256_V14,
    RAW_CONTRACT_VERSION_V15: RAW_PROMPT_SHA256_V14,
    RAW_CONTRACT_VERSION_V17: RAW_PROMPT_SHA256_V17,
    RAW_CONTRACT_VERSION_V18: RAW_PROMPT_SHA256_V18,
    RAW_CONTRACT_VERSION_V16: RAW_PROMPT_SHA256_V16,
}
# Unqualified constants refer only to the active path for new generations.
RAW_CONTRACT_VERSION = RAW_CONTRACT_VERSION_V7
RAW_PROMPT_SHA256 = RAW_PROMPT_SHA256_V7
RAW_VERIFY_PROMPT_SHA256 = "e7fd9af3fa7a66bcf6ec370b3cee69dfebcaaa2dc90c8fe914e82bf0b3d1cb0e"
RAW_VERIFY_PROMPT_SHA256_V6 = "9e17cc542a5880e70b5e1f0c051194ff90dc5d93f620c0ffa28afea924cb1a56"
NEWS_RU_CONTRACT_MARKER = "news_ru_draft_contract_version"
V3_MAX_SEGMENTS = 4
V4_MAX_LEAD_CHARS = 180
V4_AIM_LEAD_CHARS = 130
V5_MAX_LEAD_CHARS = 300
BUDGETED_CONTRACT_VERSIONS = (
    RAW_CONTRACT_VERSION_V3, RAW_CONTRACT_VERSION_V4, RAW_CONTRACT_VERSION_V5, *FULL_DRAFT_CONTRACTS,
)
V6_MAX_SEGMENTS = 16
V6_MAX_SEGMENT_CHARS = 40000
V6_OPTIONAL_TAIL = "optional_trailing_segments"
V6_FULL_DRAFT = "news_ru_full_draft"
_SENTENCE_END = re.compile(r"[.!?…][»”’\")\]]*\Z")
_CODE = re.compile(r"[A-Z][A-Z0-9_]{0,63}\Z")
_URL = re.compile(r"(?:https?://|ftp://|www\.)", re.IGNORECASE)
_SOURCE_LINE = re.compile(r"Источник\s*:", re.IGNORECASE)
_EMPTY_SOURCE_REASON = "INSUFFICIENT_SOURCE_FOR_SAFE_SUMMARY"


def _contains_source_marker(value: str) -> bool:
    return bool(_URL.search(value) or _SOURCE_LINE.search(value))


def _has_controls(value: str) -> bool:
    return any(category(char) in {"Cc", "Cf"} for char in value)


def news_ru_draft_v3_budget(trusted_context: Any, *, allow_footer_overflow: bool = False) -> dict[str, int]:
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
    if content_chars < 0 and not allow_footer_overflow:
        raise ValueError("NEWS_RU_DRAFT_BUDGET_INVALID")
    return {"max_body_chars": max_chars, "max_segments": V3_MAX_SEGMENTS,
            "footer_chars": footer_chars, "paragraph_separator_chars": 2,
            "max_content_chars": max(0, content_chars)}


def news_source_footer(url: str, contract_version: str | None) -> str:
    """Ссылки задаёт редакция по проверенному адресу статьи, а не модель."""
    prefix = ""
    if contract_version in (RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18) and url.lower().startswith("https://spb.aif.ru/"):
        prefix = "АиФ Петербург — https://www.aif.ru/\n"
    if contract_version in (RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18) and re.fullmatch(
            r"https://(?:47|78)\.mchs\.gov\.ru/deyatelnost/press-centr/novosti/[0-9]+/?", url):
        prefix = "МЧС России, сокращено и адаптировано. CC BY 4.0 — https://creativecommons.org/licenses/by/4.0/deed.ru\n"
    return prefix + "Источник: " + url


def news_ru_draft_budget(context: Any, contract_version: str) -> dict[str, int]:
    budget = news_ru_draft_v3_budget(context, allow_footer_overflow=contract_version in FULL_DRAFT_CONTRACTS)
    if contract_version in (RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18):
        budget["footer_chars"] = len(news_source_footer(context["materials"][0]["url"], contract_version))
        budget["max_content_chars"] = max(0, budget["max_body_chars"] - budget["footer_chars"])
    if contract_version == RAW_CONTRACT_VERSION_V3:
        return budget
    if contract_version in FULL_DRAFT_CONTRACTS:
        limit = 4 if contract_version in SHORT_CONTRACTS else V6_MAX_SEGMENTS
        return {**budget, "max_segments": 2 if contract_version in (RAW_CONTRACT_VERSION_V14, RAW_CONTRACT_VERSION_V15, RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18) else limit, "aim_lead_chars": V4_AIM_LEAD_CHARS,
                "max_max_body_chars": MAX_BROWSER_TEXT_MAX_CHARS,
                "max_telegram_utf16_units": TELEGRAM_TEXT_MAX_UTF16_UNITS}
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


def numbered_evidence(source: str, *, balance=False) -> dict[str, str]:
    """Preserve even the whitespace so replay recovers the original input exactly."""
    if not isinstance(source, str) or not source.strip():
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
    fragments = []
    start = 0
    for m in re.finditer(r"\S+\s*", source):
        word = m.group().rstrip()
        if len(word) > 240:
            raise ValueError("NEWS_RU_DRAFT_QUOTE_INVALID")
        if m.start() > start and len(source[start:m.start()].strip()) and m.start() + len(word) - start > 240:
            cut = m.start()
            if balance:
                # Leave context for the next chunk instead of orphaning a surname.
                words = list(re.finditer(r"\S+", source[start:cut]))
                for token in words[-6:]:
                    candidate = start + token.start()
                    if candidate - start >= 120 and m.start() + len(word) - candidate <= 240:
                        cut = candidate
                        break
            fragments.append(source[start:cut])
            start = cut
        if _SENTENCE_END.search(word) or "\n" in m.group() or "\r" in m.group():
            fragments.append(source[start:m.end()])
            start = m.end()
    if start < len(source):
        fragments.append(source[start:])
    if len(fragments) == 1 and fragments[0] == source.strip():
        # A complete one-sentence copy cannot serve as a short quotation.
        cuts = [i.start() for i in re.finditer(r"\S+", source) if i.start()]
        if cuts:
            mid = min(cuts, key=lambda x: abs(len(source) - 2 * x))
            fragments = [source[:mid], source[mid:]]
    return {str(i): part for i, part in enumerate(fragments, 1)}


def unnumber_draft_context(context, contract_version=None):
    materials = context.get("materials")
    if not isinstance(materials, list) or len(materials) != 1 or not isinstance(materials[0], dict):
        raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
    chunks = materials[0].get("text")
    if (not isinstance(chunks, dict) or not chunks or any(not isinstance(s, str) for s in chunks.values())
            or set(chunks) != {str(i) for i in range(1, len(chunks) + 1)}):
        raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
    text = "".join(chunks[str(i)] for i in range(1, len(chunks) + 1))
    if numbered_evidence(text, balance=contract_version in (RAW_CONTRACT_VERSION_V15, RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18)) != chunks:
        raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
    return {**context, "materials": [{**materials[0], "text": text}]}


def news_ru_draft_model_context(context: Any, contract_version: str) -> dict[str, Any]:
    from news_model_editor import news_ru_model_context

    budget = news_ru_draft_budget(context, contract_version)
    try:
        base = news_ru_model_context(context, contract_version=contract_version)
    except ValueError:
        raise ValueError("NEWS_RU_DRAFT_BUDGET_INVALID") from None
    if contract_version in (RAW_CONTRACT_VERSION_V7, *SHORT_CONTRACTS):
        # Keep the original channel in classification and review evidence.
        channel = {k: v for k, v in base["channel"].items() if k not in {"growth", "budget", "monetization"}}
        if isinstance(channel.get("include_topics"), list) and channel["include_topics"] == channel.get("geography"):
            channel.pop("include_topics")
        base["channel"] = channel
    if contract_version in NUMBERED_CONTRACTS:
        material = base["materials"][0]
        base["materials"] = [{**material, "text": numbered_evidence(
            material.get("text"), balance=contract_version in (RAW_CONTRACT_VERSION_V15, RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18))}]
    return {**base, "news_ru_draft_budget": budget}


def project_versioned_news_ru_draft(raw: Any, context: Any, contract_version: str) -> dict[str, Any]:
    if contract_version in SHORT_CONTRACTS:
        return _project_short_news(raw, context, contract_version)
    if contract_version in FULL_DRAFT_CONTRACTS:
        return _project_news_ru_v6(raw, context)
    if contract_version not in BUDGETED_CONTRACT_VERSIONS:
        return project_news_ru_draft(raw, context)
    budget = news_ru_draft_budget(context, contract_version)
    return project_news_ru_draft(
        raw, context, max_body_chars=budget["max_body_chars"],
        max_segments=budget["max_segments"], max_content_chars=budget["max_content_chars"],
    )


def _bounded_evidence(sentence: str, anchor: str, limit: int = 240) -> str:
    """Expand around the unique anchor, retaining only whole words from the source."""
    start = sentence.index(anchor)
    end = start + len(anchor)
    if (start and sentence[start - 1].isalnum() and anchor[0].isalnum()
            or end < len(sentence) and sentence[end].isalnum() and anchor[-1].isalnum()):
        raise ValueError("NEWS_RU_DRAFT_QUOTE_INVALID")
    left = [m.start() for m in re.finditer(r"\S+", sentence[:start])]
    right = [end + m.end() for m in re.finditer(r"\S+", sentence[end:])][::-1]
    while left or right:
        if left and end - left[-1] <= limit:
            start = left.pop()
        else:
            left.clear()
        if right and right[-1] - start <= limit:
            end = right.pop()
        else:
            right.clear()
    return sentence[start:end]


def _multiple_sentences(text: str, contract_version: str) -> bool:
    # Ignore initials for boundary detection only. Preserve the exact text for review.
    if contract_version in (RAW_CONTRACT_VERSION_V13, RAW_CONTRACT_VERSION_V14, RAW_CONTRACT_VERSION_V15, RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18):
        text = re.sub(r"(?<!\w)(?:[А-ЯЁ]\.[ \u00a0]*){2}(?=[А-ЯЁ][а-яё]{2,}\b)", " ", text)
    return bool(re.search(r"[.!?]\s+[А-ЯЁA-Z]", text))


def copied_sentence(text: str, source: str) -> bool:
    """Compare complete sentences without altering the source or public copy."""
    def words(value):
        return tuple(re.findall(r"[^\W_]+", value.casefold()))

    # Proper names must be supported by the source and an explicit noun.
    def name(match):
        if match[2] not in source or (match[1], match[3]) not in {("«", "»"), ('"', '"')}:
            raise ValueError("NEWS_RU_DIRECT_QUOTE_FORBIDDEN")
        return match[2]

    plain = re.sub(
        r'\b(?i:компани[яиюей]|музе[йея]|театра?|парк[ае]?|завод[ае]?|проект[ае]?|'
        r'фестивал[ьяе]|станци[яию]|групп[аые]|ООО|АО|ПАО)\s+([«"])([А-ЯЁA-Z][\w -]{0,62})([»"])',
        name, text, flags=0,
    )
    if re.search(r'["«»“”„‟‹›‘’]|^\s*[-–—]|:\s*[-–—]', plain):
        raise ValueError("NEWS_RU_DIRECT_QUOTE_FORBIDDEN")
    target = words(text)
    if not target:
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
    return any(words(sentence) == target for sentence in re.split(r'(?<=[.!?])\s+|[\r\n]+', source))


def _project_short_news(raw, context, contract_version, *, copied=None):
    """Use only a unique verbatim locator. Never add the evidence to the public body."""
    trim = contract_version in (RAW_CONTRACT_VERSION_V11, RAW_CONTRACT_VERSION_V12, RAW_CONTRACT_VERSION_V13, RAW_CONTRACT_VERSION_V14, RAW_CONTRACT_VERSION_V15, RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18) and isinstance(raw, dict) and raw.get("decision") == "accept"
    numbered = contract_version in NUMBERED_CONTRACTS
    shorten = numbered or contract_version == RAW_CONTRACT_VERSION_V9
    if (not isinstance(raw, dict) or not isinstance(raw.get("payload"), dict)
            or set(raw["payload"]) - ({V6_OPTIONAL_TAIL} if shorten else set())
            or not isinstance(raw.get("segments"), list) or len(raw["segments"]) > (V6_MAX_SEGMENTS if trim else 4)
            or raw.get("decision") == "accept" and len(raw["segments"]) < 2):
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
    optional = raw["payload"].get(V6_OPTIONAL_TAIL, 0)
    if type(optional) is not int or not 0 <= optional <= max(0, len(raw["segments"]) - 2):
        raise ValueError("NEWS_RU_DRAFT_OPTIONAL_TAIL_INVALID")
    news_ru_draft_budget(context, contract_version)
    source = context["materials"][0].get("text")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")

    def check_copy(text):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
        if contract_version in (RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18):
            if copied_sentence(text, source):
                if copied is None:
                    raise ValueError("NEWS_RU_SENTENCE_COPIED")
                copied.append(text)
            return
        if (re.search(r'["«»“”„‟‹›‘’]|^[-–—]|:\s*[-–—]', text)
                or text.casefold().strip(" .!?") in source.casefold()):
            raise ValueError("NEWS_RU_DIRECT_QUOTE_FORBIDDEN")

    check_copy(raw.get("title"))
    segments = []
    fragments = numbered_evidence(source, balance=contract_version in (RAW_CONTRACT_VERSION_V15, RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18)) if numbered else {}
    for item in raw["segments"]:
        if not isinstance(item, dict) or set(item) != {"text", "evidence_id" if numbered else "anchor"}:
            raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
        # Only the first four can be public. Still validate all evidence and raw fields.
        if not trim or len(segments) < 4:
            check_copy(item["text"])
        elif not isinstance(item["text"], str):
            raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
        if _multiple_sentences(item["text"], contract_version):
            raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
        if numbered:
            key = item["evidence_id"]
            if type(key) is not int or str(key) not in fragments:
                raise ValueError("NEWS_RU_DRAFT_QUOTE_INVALID")
            quote = fragments[str(key)].strip()
            # A number elsewhere in the source cannot support this specific claim.
            if contract_version in (RAW_CONTRACT_VERSION_V14, RAW_CONTRACT_VERSION_V15, RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18) and numbers(item["text"]) - numbers(quote):
                raise ValueError("NEWS_RU_DRAFT_QUOTE_INVALID")
            if source.count(quote) != 1:
                raise ValueError("NEWS_RU_DRAFT_QUOTE_INVALID")
            segments.append({"text": item["text"], "quote": quote})
            continue
        anchor = item["anchor"]
        if (not isinstance(anchor, str) or not 3 <= len(anchor.split()) <= 6
                or len(anchor) > 240 or anchor != anchor.strip() or anchor not in source
                or source.find(anchor) != source.rfind(anchor)):
            raise ValueError("NEWS_RU_DRAFT_QUOTE_INVALID")
        evidence = next((part.strip() for part in re.split(r"(?<=[.!?])\s+|[\r\n]+", source)
                         if anchor in part), None)
        if not evidence:
            raise ValueError("NEWS_RU_DRAFT_QUOTE_INVALID")
        if shorten:
            evidence = _bounded_evidence(evidence, anchor, min(240, len(source) - 1))
        if len(evidence) > 240 or evidence == source:
            evidence = anchor
        segments.append({"text": item["text"], "quote": evidence})
    result = _project_news_ru_v6({**raw, "segments": segments}, context, short_limit=trim,
                                 footer_version=contract_version)
    if contract_version in (RAW_CONTRACT_VERSION_V14, RAW_CONTRACT_VERSION_V15, RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18) and result["decision"] == "accept":
        # The URL and omitted optional paragraphs cannot substantiate the headline.
        supported = set().union(*(numbers(claim["text"]) for claim in result["claims"]))
        if numbers(result["title"]) - supported:
            raise ValueError("NEWS_RU_DRAFT_QUOTE_INVALID")
    return result


def _fits_news_ru_targets(result, budget):
    body = result["body"]
    try:
        telegram_text = telegram_message_text(result["title"], body)
        telegram_units = telegram_utf16_length(telegram_text)
    except AgentError:
        raise ValueError("NEWS_RU_DRAFT_TARGET_TEXT_INVALID") from None
    return (len(body) <= min(budget["max_body_chars"], budget["max_max_body_chars"])
            and telegram_units <= budget["max_telegram_utf16_units"])


def _project_news_ru_v6(raw: Any, context: Any, *, short_limit: bool = False,
                        footer_version: str | None = None) -> dict[str, Any]:
    budget = news_ru_draft_budget(context, RAW_CONTRACT_VERSION_V6)
    result = project_news_ru_draft(raw, context, max_segments=V6_MAX_SEGMENTS,
                                   max_segment_chars=V6_MAX_SEGMENT_CHARS,
                                   allow_quote_wrappers=True, footer_version=footer_version)
    payload = result["payload"]
    optional = payload.get(V6_OPTIONAL_TAIL, 0)
    segments = raw["segments"]
    if (V6_FULL_DRAFT in payload or type(optional) is not int
            or not 0 <= optional <= max(0, len(segments) - 1)):
        raise ValueError("NEWS_RU_DRAFT_OPTIONAL_TAIL_INVALID")
    # V11 validates the full response before selecting the prefix for independent review.
    overflow = max(0, len(segments) - 4) if short_limit else 0
    if (not overflow and _fits_news_ru_targets(result, budget)) or result["decision"] != "accept":
        return result

    for cut in range(max(1, overflow), max(overflow, optional) + 1):
        kept = segments[:-cut]
        removed = segments[-cut:]
        if not all(_SENTENCE_END.search(segment["text"]) for segment in (kept[-1], *removed)):
            break
        shortened = project_news_ru_draft({**raw, "segments": kept}, context,
                                          max_segments=V6_MAX_SEGMENTS,
                                          max_segment_chars=V6_MAX_SEGMENT_CHARS,
                                          allow_quote_wrappers=True, footer_version=footer_version)
        if _fits_news_ru_targets(shortened, budget):
            shortened["payload"] = {**payload, V6_FULL_DRAFT: result}
            return shortened
    return {**result, "decision": "review", "reason_codes": ["LENGTH_EXCEEDED"]}


def project_news_ru_draft(raw: Any, trusted_context: Any, *, max_body_chars: int | None = None,
                          max_segments: int = 16, max_content_chars: int | None = None,
                          max_segment_chars: int = 1200,
                          allow_quote_wrappers: bool = False, footer_version: str | None = None) -> dict[str, Any]:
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
                or _has_controls(text) or len(text) > max_segment_chars):
            if isinstance(text, str) and _contains_source_marker(text):
                raise ValueError("NEWS_RU_DRAFT_SOURCE_MARKER_FORBIDDEN")
            raise ValueError("NEWS_RU_DRAFT_RAW_INVALID")
        if _contains_source_marker(text):
            raise ValueError("NEWS_RU_DRAFT_SOURCE_MARKER_FORBIDDEN")
        source_text = material["text"]
        if (allow_quote_wrappers and isinstance(quote, str)
                and quote.startswith("«") and quote.endswith("»") and quote not in source_text):
            # The raw response keeps the formatting characters for audit. The
            # reviewer receives only the exact, unambiguous source excerpt.
            interior = quote[1:-1]
            first = source_text.find(interior)
            if interior and first >= 0 and first == source_text.rfind(interior):
                quote = interior
        if (not isinstance(quote, str) or not quote.strip() or quote != quote.strip()
                or _has_controls(quote) or len(quote) > 240 or len(quote) >= len(source_text)
                or quote not in source_text):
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
    body += news_source_footer(source_url, footer_version)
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


COPY_PROMPT_SHA256 = "d8d4bde085076a7879c23cdd20a701739dae763a41211fc3543172a1622faccc"


def copy_repair_request(raw, context):
    """Only a structurally valid original with confirmed copying qualifies."""
    copied = []
    result = _project_short_news(raw, context, RAW_CONTRACT_VERSION_V16, copied=copied)
    if not copied or result["decision"] != "accept" or len(raw["segments"]) != 2:
        raise ValueError("NEWS_RU_COPY_REPAIR_INVALID")
    fields = [i for i, line in enumerate([raw["title"], *(s["text"] for s in raw["segments"])])
              if line in copied]
    return {"previous": raw, "rewrite_only": fields, "index": "0=title,1=first,2=second"}


def validate_copy_repair(request, current):
    """Only the copied lines may change. Preserve evidence, numbers and polarity."""
    previous = request["previous"]
    if (not isinstance(current, dict) or set(current) != set(previous)
            or current.get("decision") != "accept" or current.get("payload") != previous["payload"]
            or current.get("reason_codes") != previous["reason_codes"]
            or not isinstance(current.get("segments"), list) or len(current["segments"]) != 2
            or any(not isinstance(b, dict) or b.get("evidence_id") != a["evidence_id"]
                   for a, b in zip(previous["segments"], current["segments"], strict=True))):
        raise ValueError("NEWS_RU_COPY_REPAIR_INVALID")

    def lines(value):
        return [value.get("title"), *(s.get("text") for s in value["segments"])]

    def anchors(text):
        return sorted(re.findall(r"\d+(?:[.,]\d+)?%?|\b(?:не|ни|нет|без|никогда|более|менее|около)\b",
                                 text.casefold()))

    for index, (before, after) in enumerate(zip(lines(previous), lines(current), strict=True)):
        if (not isinstance(after, str) or (index in request["rewrite_only"]) != (before != after)
                or anchors(before) != anchors(after)):
            raise ValueError("NEWS_RU_COPY_REPAIR_INVALID")


def repair_wire(request, context):
    """Expose just the copied fields and their original supporting fragments."""
    raw = request["previous"]
    fragments = numbered_evidence(context["materials"][0]["text"], balance=True)
    rewrite = {}
    for i in request["rewrite_only"]:
        if i == 0:
            rewrite["title"] = {"copy": raw["title"], "evidence": [s["text"] for s in raw["segments"]]}
        else:
            segment = raw["segments"][i - 1]
            key = "text" if len(request["rewrite_only"]) == 1 else f"text{i}"
            rewrite[key] = {"copy": segment["text"], "evidence": fragments[str(segment["evidence_id"])]}
    return {"rewrite": rewrite}


def merge_repair(request, context, replacement):
    from copy import deepcopy
    expected = repair_wire(request, context)["rewrite"]
    if (not isinstance(replacement, dict) or set(replacement) != set(expected)
            or any(not isinstance(line, str) or not 1 <= len(line) <= 160 for line in replacement.values())):
        raise ValueError("NEWS_RU_COPY_REPAIR_INVALID")
    current = deepcopy(request["previous"])
    for index, field in zip(request["rewrite_only"], expected, strict=True):
        if index:
            current["segments"][index - 1]["text"] = replacement[field]
        else:
            current["title"] = replacement[field]
    validate_copy_repair(request, current)
    return current
