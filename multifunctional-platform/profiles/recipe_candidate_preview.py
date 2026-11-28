"""Build an unverified C02 candidate preview from parser output and supplied refs."""

from __future__ import annotations

from hashlib import sha256
import json
import re
from typing import Any
from datetime import datetime
from urllib.parse import urlsplit

from recipe_jsonld_parser import (
    LEGACY_PARSER_VERSION,
    MAX_MEDIA,
    PARSER_VERSION,
    RecipeParseError,
    parse_recipe_jsonld,
)


_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_UTC = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z$")
_CONTENT_FIELDS = {
    "language", "title", "cuisine", "category", "ingredients", "steps", "equipment",
    "servings", "duration_seconds",
}
MAX_ORIGINAL_BYTES = 2_000_000
MAX_EXTRACTION_BYTES = 8 * 1024 * 1024
MAX_TERMS_BYTES = 8 * 1024 * 1024
_DECIMAL = re.compile(r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$")


def _digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode("utf-8")).hexdigest()


def _asset_ref(value: Any) -> dict[str, Any]:
    if (not isinstance(value, dict) or set(value) != {"asset_id", "revision", "sha256"}
            or not isinstance(value["asset_id"], str) or not _ID.fullmatch(value["asset_id"])
            or type(value["revision"]) is not int or not 1 <= value["revision"] <= 9_007_199_254_740_991
            or not isinstance(value["sha256"], str) or not _SHA256.fullmatch(value["sha256"])):
        raise ValueError("RECIPE_PREVIEW_ASSET_REF_INVALID")
    return dict(value)


def _https_url(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 2048:
        raise ValueError("RECIPE_PREVIEW_URL_INVALID")
    parsed = urlsplit(value)
    try:
        port = parsed.port
    except ValueError:
        raise ValueError("RECIPE_PREVIEW_URL_INVALID") from None
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.fragment):
        raise ValueError("RECIPE_PREVIEW_URL_INVALID")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("RECIPE_PREVIEW_URL_INVALID")
    return value


def _parse_time(value: Any) -> str:
    if not isinstance(value, str) or not _UTC.fullmatch(value):
        raise ValueError("RECIPE_PREVIEW_FETCH_TIME_INVALID")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("RECIPE_PREVIEW_FETCH_TIME_INVALID") from None
    return value


def _bind_ref_bytes(ref: dict[str, Any], content: bytes, *, max_bytes: int,
                    too_large_code: str, mismatch_code: str) -> None:
    if not isinstance(content, bytes) or not content:
        raise ValueError(mismatch_code)
    if len(content) > max_bytes:
        raise ValueError(too_large_code)
    if sha256(content).hexdigest() != ref["sha256"]:
        raise ValueError(mismatch_code)


def _validate_content(content: dict[str, Any]) -> None:
    if (set(content) - _CONTENT_FIELDS or content.get("language") not in {"en", "ru"}
            or any(not isinstance(content.get(name), str) or not content[name].strip()
                   or len(content[name]) > limit
                   for name, limit in (("title", 2000), ("cuisine", 128), ("category", 128)))):
        raise ValueError("RECIPE_PREVIEW_CONTENT_INVALID")
    ingredients, steps, equipment = content.get("ingredients"), content.get("steps"), content.get("equipment")
    if not isinstance(ingredients, list) or not 1 <= len(ingredients) <= 1000:
        raise ValueError("RECIPE_PREVIEW_CONTENT_INVALID")
    for item in ingredients:
        if (not isinstance(item, dict) or set(item) != {"ingredient_id", "name", "amount"}
                or not isinstance(item["ingredient_id"], str) or not _ID.fullmatch(item["ingredient_id"])
                or not isinstance(item["name"], str) or not item["name"].strip() or len(item["name"]) > 1000
                or not isinstance(item["amount"], dict) or "lexeme" not in item["amount"]
                or set(item["amount"]) - {"quantity", "unit", "lexeme"}
                or not isinstance(item["amount"]["lexeme"], str) or not item["amount"]["lexeme"].strip()
                or len(item["amount"]["lexeme"]) > 256
                or ("quantity" in item["amount"] and (not isinstance(item["amount"]["quantity"], str)
                    or not _DECIMAL.fullmatch(item["amount"]["quantity"])
                    or len(item["amount"]["quantity"]) > 44))
                or ("unit" in item["amount"] and (not isinstance(item["amount"]["unit"], str)
                    or not item["amount"]["unit"] or len(item["amount"]["unit"]) > 64))):
            raise ValueError("RECIPE_PREVIEW_CONTENT_INVALID")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 1000:
        raise ValueError("RECIPE_PREVIEW_CONTENT_INVALID")
    for index, item in enumerate(steps, 1):
        if (not isinstance(item, dict) or set(item) != {"step_id", "position", "text"}
                or not isinstance(item["step_id"], str) or not _ID.fullmatch(item["step_id"])
                or type(item["position"]) is not int or item["position"] != index
                or not isinstance(item["text"], str) or not item["text"].strip() or len(item["text"]) > 100_000):
            raise ValueError("RECIPE_PREVIEW_CONTENT_INVALID")
    if (not isinstance(equipment, list) or len(equipment) > 100
            or any(not isinstance(item, str) or not item.strip() or len(item) > 256 for item in equipment)):
        raise ValueError("RECIPE_PREVIEW_CONTENT_INVALID")
    if "servings" in content and (not isinstance(content["servings"], str)
            or not _DECIMAL.fullmatch(content["servings"]) or len(content["servings"]) > 44):
        raise ValueError("RECIPE_PREVIEW_CONTENT_INVALID")
    if "duration_seconds" in content and (
            type(content["duration_seconds"]) is not int or not 0 <= content["duration_seconds"] <= 31_536_000):
        raise ValueError("RECIPE_PREVIEW_CONTENT_INVALID")


def _require_parser_result(value: Any) -> dict[str, Any]:
    fields = {"state", "parser_version", "canonical_url", "source_url", "author", "recipe_content",
              "candidate_ready", "rights_assessed", "media_assessed"}
    version = value.get("parser_version") if isinstance(value, dict) else None
    if not isinstance(version, str) or version not in {LEGACY_PARSER_VERSION, PARSER_VERSION}:
        raise ValueError("RECIPE_PREVIEW_PARSER_RESULT_INVALID")
    version_fields = fields | ({"source_media_urls"} if version == PARSER_VERSION else set())
    if (set(value) != version_fields or value.get("state") != "parsed_unverified"
            or value.get("candidate_ready") is not False or value.get("rights_assessed") is not False
            or value.get("media_assessed") is not False
            ):
        raise ValueError("RECIPE_PREVIEW_PARSER_RESULT_INVALID")
    if not isinstance(value.get("recipe_content"), dict):
        raise ValueError("RECIPE_PREVIEW_CONTENT_INVALID")
    _validate_content(value["recipe_content"])
    _https_url(value.get("canonical_url"))
    _https_url(value.get("source_url"))
    if not isinstance(value.get("author"), str) or not 0 < len(value["author"]) <= 512:
        raise ValueError("RECIPE_PREVIEW_AUTHOR_INVALID")
    if version == PARSER_VERSION:
        urls = value["source_media_urls"]
        if (not isinstance(urls, list) or len(urls) > MAX_MEDIA
                or any(not isinstance(url, str) for url in urls)
                or len(urls) != len(set(urls))):
            raise ValueError("RECIPE_PREVIEW_MEDIA_INVALID")
        for url in urls:
            _https_url(url)
    return value


def build_unverified_candidate_preview(
    parsed: dict[str, Any], *, source_id: str, source_url: str, fetched_at: str,
    original_ref: dict[str, Any], original_bytes: bytes, extraction_ref: dict[str, Any],
    extraction_bytes: bytes, terms_ref: dict[str, Any], terms_bytes: bytes,
) -> dict[str, Any]:
    """Shape parser content as C02 candidate while preserving all unresolved gates.

    Supplied bytes are hash-bound to their references, but asset-store receipts,
    source policy and rights are not verified. The output never commits cursor
    state or supplies positive source, text, or media rights evidence.
    """
    parsed = _require_parser_result(parsed)
    if not isinstance(source_id, str) or not _ID.fullmatch(source_id):
        raise ValueError("RECIPE_PREVIEW_SOURCE_ID_INVALID")
    source_url = _https_url(source_url)
    if source_url != parsed["source_url"]:
        raise ValueError("RECIPE_PREVIEW_SOURCE_URL_MISMATCH")
    fetched_at = _parse_time(fetched_at)
    original = _asset_ref(original_ref)
    extraction = _asset_ref(extraction_ref)
    terms = _asset_ref(terms_ref)
    _bind_ref_bytes(original, original_bytes, max_bytes=MAX_ORIGINAL_BYTES,
                    too_large_code="RECIPE_PREVIEW_ORIGINAL_TOO_LARGE",
                    mismatch_code="RECIPE_PREVIEW_ORIGINAL_HASH_MISMATCH")
    _bind_ref_bytes(extraction, extraction_bytes, max_bytes=MAX_EXTRACTION_BYTES,
                    too_large_code="RECIPE_PREVIEW_EXTRACTION_TOO_LARGE",
                    mismatch_code="RECIPE_PREVIEW_EXTRACTION_HASH_MISMATCH")
    _bind_ref_bytes(terms, terms_bytes, max_bytes=MAX_TERMS_BYTES,
                    too_large_code="RECIPE_PREVIEW_TERMS_TOO_LARGE",
                    mismatch_code="RECIPE_PREVIEW_TERMS_HASH_MISMATCH")
    try:
        replayed = parse_recipe_jsonld(original_bytes, parsed["canonical_url"],
                                        parser_version=parsed["parser_version"])
    except RecipeParseError:
        raise ValueError("RECIPE_PREVIEW_ORIGINAL_PARSE_FAILED") from None
    if replayed != parsed:
        raise ValueError("RECIPE_PREVIEW_ORIGINAL_EXTRACTION_MISMATCH")
    try:
        extraction_value = json.loads(extraction_bytes)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("RECIPE_PREVIEW_EXTRACTION_INVALID") from None
    if extraction_value != parsed:
        raise ValueError("RECIPE_PREVIEW_EXTRACTION_MISMATCH")
    content = parsed["recipe_content"]
    source_media_urls = parsed.get("source_media_urls", [])

    identity = {"source_id": source_id, "source_url": source_url, "canonical_url": parsed["canonical_url"]}
    recipe = {
        "recipe_id": "recipe-" + _digest(identity)[:32],
        "revision": 1,
        "language": content["language"],
        "title": content["title"],
        "cuisine": content["cuisine"],
        "category": content["category"],
        "ingredients": content["ingredients"],
        "steps": content["steps"],
        "equipment": content["equipment"],
        "source": {
            "source_id": source_id,
            "url": source_url,
            "author": parsed["author"],
            "original": original,
            "fetched_at": fetched_at,
            "extractor_version": parsed["parser_version"],
            "terms": terms,
            "rights_evidence": [],
        },
        "media": [],
    }
    if "servings" in content:
        recipe["servings"] = content["servings"]
    if "duration_seconds" in content:
        recipe["duration_seconds"] = content["duration_seconds"]

    dedup_value = {
        "language": recipe["language"],
        "title": " ".join(recipe["title"].casefold().split()),
        "ingredients": [" ".join(item["name"].casefold().split()) for item in recipe["ingredients"]],
        "steps": [" ".join(item["text"].casefold().split()) for item in recipe["steps"]],
    }
    candidate = {
        "recipe": recipe,
        "canonical_url": parsed["canonical_url"],
        "source_url": source_url,
        "author": parsed["author"],
        "fetched_at": fetched_at,
        "original": original,
        "text_rights": {
            "decision": "unverified",
            "subject": "text",
            "scope": [],
            "terms": terms,
            "restrictions": ["RIGHTS_REVIEW_REQUIRED"],
        },
        "media": [
            {
                "media_id": "recipe-media-" + _digest({
                    "source_id": source_id,
                    "canonical_url": parsed["canonical_url"],
                    "image_url": url,
                })[:32],
                "kind": "photo",
                "url": url,
                "observed_in_original": True,
                "rights": {
                    "decision": "unverified",
                    "subject": "photo",
                    "scope": [],
                    "terms": terms,
                    "restrictions": ["RIGHTS_REVIEW_REQUIRED"],
                },
            }
            for url in source_media_urls
        ],
        "extraction": extraction,
        "source_identity_hash": _digest(identity),
        "content_hash": _digest(content),
        "recipe_dedup_hash": _digest(dedup_value),
    }
    return {
        "state": "candidate_unverified",
        "candidate": candidate,
        "candidate_ready": False,
        "rights_assessed": False,
        "media_assessed": False,
        "c05_receipts_verified": False,
        "source_policy_verified": False,
        "cursor_committed": False,
    }
