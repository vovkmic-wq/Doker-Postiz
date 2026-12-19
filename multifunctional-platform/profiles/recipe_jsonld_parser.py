"""Bounded, network-free extraction of structured Recipe content from HTML."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
import re
import unicodedata
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup


LEGACY_PARSER_VERSION = "recipe-jsonld-v1"
PARSER_VERSION = "recipe-jsonld-v2"
_SUPPORTED_PARSER_VERSIONS = {LEGACY_PARSER_VERSION, PARSER_VERSION}
MAX_HTML_BYTES = 2_000_000
MAX_JSONLD_SCRIPTS = 32
MAX_INGREDIENTS = 500
MAX_STEPS = 500
MAX_EQUIPMENT = 100
MAX_MEDIA = 50
_DURATION = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?$"
)
_DECIMAL = re.compile(r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$")
_SERVINGS = re.compile(r"^(?P<count>(?:0|[1-9][0-9]*)(?:\.[0-9]+)?)\s*(?:servings?|portions?)$", re.I)
_SCHEMA_NAMES = {"Recipe", "HowToStep", "HowToDirection", "HowToSection"}
_SCHEMA_BASES = {"https://schema.org", "https://schema.org/", "http://schema.org", "http://schema.org/"}
_SCHEMA_TYPE_IRIS = {f"{base.rstrip('/')}/{name}" for base in _SCHEMA_BASES for name in _SCHEMA_NAMES}


@dataclass
class RecipeParseError(ValueError):
    """Stable error code for an invalid or incomplete structured recipe."""

    code: str

    def __str__(self) -> str:
        return self.code


def _clean_text(value: Any, *, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    if "<" in value and ">" in value:
        fragment = BeautifulSoup(value, "html.parser")
        for node in fragment(["script", "style", "iframe", "object"]):
            node.decompose()
        value = fragment.get_text(" ", strip=True)
    result = " ".join(value.split())
    return result if result and len(result) <= limit else None


def _json_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise RecipeParseError("JSONLD_INVALID")
        value[key] = item
    return value


def _canonical(value: str, base: str | None = None) -> str:
    absolute = urljoin(base, value) if base else value
    parsed = urlsplit(absolute)
    if (parsed.scheme.lower() != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.fragment):
        raise RecipeParseError("CANONICAL_URL_MISMATCH")
    try:
        port = parsed.port
    except ValueError:
        raise RecipeParseError("CANONICAL_URL_MISMATCH") from None
    netloc = parsed.hostname.lower() + (f":{port}" if port and port != 443 else "")
    return urlunsplit(("https", netloc, parsed.path or "/", parsed.query, ""))


def _schema_uri(value: Any) -> bool:
    return isinstance(value, str) and value in _SCHEMA_BASES


def _context_state(context: Any, state: dict[str, Any] | None = None) -> dict[str, Any]:
    """Resolve only local Schema.org vocabulary and prefixes; never fetch contexts."""
    current = {"vocab": None, "prefixes": {}, "terms": {}} if state is None else {
        "vocab": state["vocab"], "prefixes": dict(state["prefixes"]), "terms": dict(state["terms"])
    }
    if isinstance(context, list):
        for item in context:
            current = _context_state(item, current)
    elif isinstance(context, str):
        current = {"vocab": "schema" if _schema_uri(context) else None, "prefixes": {}, "terms": {}}
    elif isinstance(context, dict):
        if "@vocab" in context:
            current["vocab"] = "schema" if _schema_uri(context["@vocab"]) else None
        for key, value in context.items():
            if key.startswith("@"):
                continue
            identifier = value.get("@id") if isinstance(value, dict) else value
            if not isinstance(identifier, str):
                current["terms"][key] = None
            elif key == "Recipe" or key in {"HowToStep", "HowToDirection", "HowToSection"}:
                current["terms"][key] = identifier
            elif identifier.endswith(("/", "#")):
                current["prefixes"][key] = identifier
    return current


def _types(node: dict[str, Any], context: Any = None) -> set[str]:
    value = node.get("@type")
    values = value if isinstance(value, list) else [value]
    result = set()
    resolved = _context_state(context)
    for item in values:
        if not isinstance(item, str):
            continue
        if item in _SCHEMA_TYPE_IRIS:
            result.add(item.rsplit("/", 1)[-1])
        elif ":" in item:
            prefix, local = item.split(":", 1)
            namespace = resolved["prefixes"].get(prefix)
            if _schema_uri(namespace):
                result.add(local)
        elif item in resolved["terms"]:
            identifier = resolved["terms"][item]
            if identifier in {f"{scheme}://schema.org/{item}" for scheme in ("http", "https")}:
                result.add(item)
        elif resolved["vocab"] == "schema":
            result.add(item)
    return result


def _recipe_nodes(value: Any, depth: int = 0, inherited_context: Any = None):
    if depth > 16:
        raise RecipeParseError("JSONLD_INVALID")
    if isinstance(value, list):
        for item in value:
            yield from _recipe_nodes(item, depth + 1, inherited_context)
    elif isinstance(value, dict):
        context = value.get("@context", inherited_context)
        if "Recipe" in _types(value, context):
            yield value, context
        graph = value.get("@graph")
        if graph is not None:
            yield from _recipe_nodes(graph, depth + 1, context)


def _unique_scalar(value: Any, *, limit: int) -> str | None:
    if isinstance(value, list):
        normalized = {_clean_text(item, limit=limit) for item in value}
        normalized.discard(None)
        if len(normalized) > 1:
            raise RecipeParseError("RECIPE_INCOMPLETE")
        return next(iter(normalized), None)
    return _clean_text(value, limit=limit)


def _author(value: Any) -> str | None:
    if isinstance(value, dict):
        value = value.get("name")
    if isinstance(value, list):
        names = {_author(item) for item in value}
        names.discard(None)
        if len(names) > 1:
            raise RecipeParseError("RECIPE_INCOMPLETE")
        return next(iter(names), None)
    return _clean_text(value, limit=512)


def _instructions(value: Any, context: Any = None, depth: int = 0) -> list[str]:
    if depth > 16:
        raise RecipeParseError("RECIPE_INCOMPLETE")
    if not isinstance(value, list):
        value = [value]
    result: list[str] = []
    for item in value:
        if isinstance(item, str):
            text = _clean_text(item, limit=100_000)
            if text:
                result.append(text)
        elif isinstance(item, dict):
            item_context = item.get("@context", context)
            if "HowToSection" in _types(item, item_context):
                result.extend(_instructions(item.get("itemListElement"), item_context, depth + 1))
            elif _types(item, item_context).intersection({"HowToStep", "HowToDirection"}):
                text = _clean_text(item.get("text") or item.get("name"), limit=100_000)
                if text:
                    result.append(text)
    if not result or len(result) > MAX_STEPS:
        raise RecipeParseError("RECIPE_INCOMPLETE")
    return result


def _equipment(value: Any) -> list[str]:
    if value is None:
        return []
    values = value if isinstance(value, list) else [value]
    result = []
    for item in values:
        if isinstance(item, dict):
            item = item.get("name")
        text = _clean_text(item, limit=256)
        if text:
            result.append(text)
    if len(result) > MAX_EQUIPMENT:
        raise RecipeParseError("RECIPE_INCOMPLETE")
    return result


def _image_url(value: Any, page_url: str) -> str:
    """Resolve one Schema.org image reference without fetching it."""
    if isinstance(value, dict):
        candidates = []
        keys = ("url", "contentUrl") if any(key in value for key in ("url", "contentUrl")) else ("@id",)
        for key in keys:
            if key not in value:
                continue
            candidate = value[key]
            if isinstance(candidate, dict):
                candidate = candidate.get("@id")
            if not isinstance(candidate, str):
                raise RecipeParseError("RECIPE_MEDIA_INVALID")
            candidates.append(candidate)
        if not candidates or (keys == ("@id",) and "@id" not in value):
            raise RecipeParseError("RECIPE_MEDIA_INVALID")
        if len(set(candidates)) != 1:
            raise RecipeParseError("RECIPE_MEDIA_AMBIGUOUS")
        value = candidates[0]
    if (not isinstance(value, str) or not value or value != value.strip()
            or len(value) > 2048 or any(unicodedata.category(char) == "Cc" for char in value)):
        raise RecipeParseError("RECIPE_MEDIA_INVALID")
    try:
        return _canonical(value, page_url)
    except RecipeParseError:
        raise RecipeParseError("RECIPE_MEDIA_INVALID") from None


def _source_image_urls(value: Any, page_url: str) -> list[str]:
    """Return stable, bounded image URLs observed in JSON-LD; rights stay unverified."""
    if value is None:
        return []
    values = value if isinstance(value, list) else [value]
    if len(values) > MAX_MEDIA:
        raise RecipeParseError("RECIPE_MEDIA_LIMIT_EXCEEDED")
    result = []
    seen = set()
    for item in values:
        url = _image_url(item, page_url)
        if url not in seen:
            seen.add(url)
            result.append(url)
    return result


def _servings(value: Any) -> str | None:
    if value is None:
        return None
    raw = _unique_scalar(value, limit=256)
    if raw is None:
        raise RecipeParseError("RECIPE_INCOMPLETE")
    match = _SERVINGS.fullmatch(raw)
    result = match.group("count") if match else raw if _DECIMAL.fullmatch(raw) else None
    if result is None or len(result) > 44:
        raise RecipeParseError("RECIPE_INCOMPLETE")
    return result


def _duration_seconds(total: Any, prep: Any, cook: Any) -> int | None:
    def parse(value: Any) -> int | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise RecipeParseError("RECIPE_INCOMPLETE")
        match = _DURATION.fullmatch(value.strip())
        if not match or not any(match.groupdict().values()):
            raise RecipeParseError("RECIPE_INCOMPLETE")
        try:
            fractional = Decimal(match.group("seconds") or "0")
            if fractional != fractional.to_integral_value():
                raise RecipeParseError("RECIPE_INCOMPLETE")
            seconds = (int(match.group("days") or 0) * 86400 + int(match.group("hours") or 0) * 3600
                       + int(match.group("minutes") or 0) * 60 + int(fractional))
        except (InvalidOperation, ValueError):
            raise RecipeParseError("RECIPE_INCOMPLETE") from None
        if not 0 <= seconds <= 31_536_000:
            raise RecipeParseError("RECIPE_INCOMPLETE")
        return seconds

    total_value = parse(total)
    if total_value is not None:
        return total_value
    prep_value, cook_value = parse(prep), parse(cook)
    if prep_value is not None and cook_value is not None:
        combined = prep_value + cook_value
        if combined > 31_536_000:
            raise RecipeParseError("RECIPE_INCOMPLETE")
        return combined
    return prep_value if prep_value is not None else cook_value


def _canonical_page(html: bytes, page_url: str) -> tuple[str, list[dict[str, Any]]]:
    expected = _canonical(page_url)
    if len(html) > MAX_HTML_BYTES:
        raise RecipeParseError("HTML_TOO_LARGE")
    try:
        text = html.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise RecipeParseError("HTML_INVALID") from None
    soup = BeautifulSoup(text, "html.parser")
    links = []
    for link in soup.find_all("link", rel=lambda value: value and "canonical" in value):
        href = link.get("href")
        if isinstance(href, str):
            links.append(_canonical(href, expected))
    if links and set(links) != {expected}:
        raise RecipeParseError("CANONICAL_URL_MISMATCH")
    scripts = soup.find_all("script", attrs={"type": re.compile(r"^application/ld\+json(?:\s*;|$)", re.I)})
    if len(scripts) > MAX_JSONLD_SCRIPTS:
        raise RecipeParseError("JSONLD_INVALID")
    nodes = []
    for script in scripts:
        content = script.string if script.string is not None else script.get_text()
        try:
            decoded = json.loads(content, object_pairs_hook=_json_object)
        except (TypeError, json.JSONDecodeError, RecursionError):
            raise RecipeParseError("JSONLD_INVALID") from None
        except RecipeParseError:
            raise
        nodes.extend(_recipe_nodes(decoded))
    return expected, nodes


def _embedded_urls(node: dict[str, Any]) -> list[str]:
    result = []
    for key in ("url", "mainEntityOfPage"):
        value = node.get(key)
        if isinstance(value, dict):
            value = value.get("@id")
        if isinstance(value, str):
            result.append(value)
    return result


def parse_recipe_jsonld(html: bytes, canonical_url: str, *, parser_version: str = PARSER_VERSION) -> dict[str, Any]:
    """Return parsed content and v2 source-image references; no network or rights claims."""
    if not isinstance(html, bytes):
        raise RecipeParseError("HTML_INVALID")
    if parser_version not in _SUPPORTED_PARSER_VERSIONS:
        raise RecipeParseError("PARSER_VERSION_UNSUPPORTED")
    expected_url, nodes = _canonical_page(html, canonical_url)
    eligible = []
    for node, context in nodes:
        embedded = _embedded_urls(node)
        if embedded and any(_canonical(item, expected_url) != expected_url for item in embedded):
            raise RecipeParseError("CANONICAL_URL_MISMATCH")
        eligible.append((node, context))
    unique = {json.dumps({"node": node, "context": context}, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":")): (node, context) for node, context in eligible}
    if len(unique) != 1:
        raise RecipeParseError("RECIPE_INCOMPLETE")
    recipe, context = next(iter(unique.values()))

    title = _clean_text(recipe.get("name"), limit=2000)
    cuisine = _unique_scalar(recipe.get("recipeCuisine"), limit=128)
    category = _unique_scalar(recipe.get("recipeCategory"), limit=128)
    language_value = recipe.get("inLanguage")
    language = language_value.lower().split("-", 1)[0] if isinstance(language_value, str) else None
    if language not in {"en", "ru"}:
        raise RecipeParseError("RECIPE_INCOMPLETE")

    raw_ingredients = recipe.get("recipeIngredient")
    if (not isinstance(raw_ingredients, list) or not 1 <= len(raw_ingredients) <= MAX_INGREDIENTS
            or any(not _clean_text(item, limit=1000) for item in raw_ingredients)):
        raise RecipeParseError("RECIPE_INCOMPLETE")
    ingredients = [{"ingredient_id": f"ingredient-{index}", "name": _clean_text(item, limit=1000),
                    "amount": {"lexeme": _clean_text(item, limit=256)}}
                   for index, item in enumerate(raw_ingredients, 1)]
    if any(item["amount"]["lexeme"] is None for item in ingredients):
        raise RecipeParseError("RECIPE_INCOMPLETE")
    steps_text = _instructions(recipe.get("recipeInstructions"), context)
    steps = [{"step_id": f"step-{index}", "position": index, "text": value}
             for index, value in enumerate(steps_text, 1)]
    servings = _servings(recipe.get("recipeYield"))
    duration = _duration_seconds(recipe.get("totalTime"), recipe.get("prepTime"), recipe.get("cookTime"))
    author = _author(recipe.get("author"))
    if not title or not cuisine or not category or not author:
        raise RecipeParseError("RECIPE_INCOMPLETE")

    content = {
        "language": language,
        "title": title,
        "cuisine": cuisine,
        "category": category,
        "ingredients": ingredients,
        "steps": steps,
        "equipment": _equipment(recipe.get("tool")),
    }
    if servings is not None:
        content["servings"] = servings
    if duration is not None:
        content["duration_seconds"] = duration
    result = {
        "state": "parsed_unverified",
        "parser_version": parser_version,
        "canonical_url": expected_url,
        "source_url": expected_url,
        "author": author,
        "recipe_content": content,
        "candidate_ready": False,
        "rights_assessed": False,
        "media_assessed": False,
    }
    if parser_version == PARSER_VERSION:
        result["source_media_urls"] = _source_image_urls(recipe.get("image"), expected_url)
    return result
