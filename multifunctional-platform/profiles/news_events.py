"""Детерминированная кластеризация NEWS-событий с неизменяемыми observations."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


CLUSTER_WINDOW_SECONDS = 48 * 60 * 60
SIMILARITY_THRESHOLD = 0.86
MESSENGER_MIRROR_WINDOW_SECONDS = 30 * 60
MAX_HISTORY = 500
MAX_TITLE_CHARS = 2_000
MAX_TEXT_CHARS = 20_000
MAX_NEWS_RU_RSS_ORIGINAL_CHARS = 32_000


def _normalize(value: str) -> str:
    """Нормализовать текст перед вычислением хеша и сходства."""
    return " ".join(re.sub(r"[^\w]+", " ", value.casefold(), flags=re.UNICODE).split())


def _sha256(value: str) -> str:
    """Вернуть lowercase SHA-256 для детерминированных идентификаторов."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _finite_number(value: Any) -> bool:
    """Проверить конечное число и исключить булевы значения из timestamp."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def canonical_news_url(value: str) -> str:
    """Канонизировать HTTPS URL для дедупликации, удалив tracking query и fragment.

    Требуется HTTPS и hostname; userinfo отклоняется, нестандартный порт
    сохраняется в canonical host. Ошибочный адрес вызывает
    ``ValueError("CANDIDATE_URL_INVALID")``.
    """
    try:
        parts = urlsplit(value)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            raise ValueError
        host = parts.hostname.lower()
        port = parts.port
    except ValueError as exc:
        raise ValueError("CANDIDATE_URL_INVALID") from exc
    if port not in (None, 443):
        host = f"{host}:{port}"
    query = [(key, item) for key, item in parse_qsl(parts.query, keep_blank_values=True)
             if not key.casefold().startswith("utm_") and key.casefold() not in {"fbclid", "gclid"}]
    return urlunsplit(("https", host, parts.path or "/", urlencode(sorted(query)), ""))


def _facts(value: str) -> set[str]:
    """Выделить числовые токены для fail-closed сравнения фактов обновления."""
    return set(re.findall(r"(?<!\w)[+-]?\d+(?:[.,]\d+)?%?(?!\w)", value))


def _similarity(left: dict[str, str], right: dict[str, str]) -> float:
    """Сравнить normalized title/body с весами 0.7/0.3 для кластера события."""
    def jaccard(a: str, b: str) -> float:
        left_tokens, right_tokens = set(a.split()), set(b.split())
        union = left_tokens | right_tokens
        return len(left_tokens & right_tokens) / len(union) if union else 0.0

    title = jaccard(left["title"], right["title"])
    body = jaccard(left["text"], right["text"])
    return 0.7 * title + 0.3 * body


def _messenger_lead(title: str, text: str) -> str:
    """Вернуть содержательный абзац после строки заголовка, сохраняя знаки и числа."""
    header, _, body = text.partition("\n")
    if header.strip() != title.strip() or len(set(_normalize(title).split())) < 5:
        return ""
    lead = body.strip().partition("\n")[0].strip()
    if len(lead) < 80 or len(set(_normalize(lead).split())) < 10:
        return ""
    return lead


def _fire_brief_key(title: str, body: str) -> tuple[str, bool, str] | None:
    """Flag a possible short bulletin, never assert identity from a district alone."""
    if "пожар" not in title or "пострадал" not in title:
        return None
    areas = re.findall(r"\bв ([а-яё]+) районе\b", title)
    if len(areas) != 1 or not re.search(r"\bпожар(?:е|а)?\b", title):
        return None
    text = title + " " + body
    if (not re.search(r"\bподвал(?:е|а|ьном|ьного)?\b", body)
            or not re.search(r"\b(?:пострадал (?:один )?мужчина|мужчина пострадал)\b", text)
            or re.search(r"\b(?:не пострадал|без|никто|повтор\w*|другой|второй|женщин\w*|"
                         r"реб[её]нок|погиб\w*|пострадали|вчера|завчера)\b", text)):
        return None
    # One side must be a short, address-free alert. Never infer that two
    # explicitly located incidents match merely because their district does.
    brief = (len(body) <= 100 and not re.search(
        r"\d|\b(?:ул|улиц\w*|д|дом\w*|проспект\w*|переул\w*|шоссе|набережн\w*|"
        r"ночью|утром|вечером|дн[её]м)\b", text))
    places = set(re.findall(r"\bв (зеленогорске|сестрорецке|репино|комарово|песочном|солнечном)\b", text))
    if len(places) > 1:
        return None
    return areas[0], brief, next(iter(places), "")


def plan_news_observation(
    profile: dict[str, Any], history: list[dict[str, Any]], candidate: dict[str, Any], *,
    cluster_window_seconds: int = CLUSTER_WINDOW_SECONDS,
    similarity_threshold: float = SIMILARITY_THRESHOLD,
) -> dict[str, Any]:
    """Классифицировать observation как новое, повтор, связанное событие или update.

    Возвращает детерминированный ID и снимок observation; историю хранит вызывающий
    код, записи здесь не перезаписываются. Сходство ограничено окном и порогом;
    конфликт числовых фактов, несколько event IDs или сомнительный lineage ведут
    к review вместо автоматического объединения. Невалидный вход вызывает
    ``ValueError`` с кодом причины.
    """
    if profile.get("profile") not in ("news", "finance", "trend-media", "recipes"):
        raise ValueError("PROFILE_KIND_NOT_NEWS")
    if not isinstance(history, list) or len(history) > MAX_HISTORY:
        raise ValueError("NEWS_HISTORY_LIMIT_EXCEEDED")
    if not 0.5 <= similarity_threshold <= 1 or not 60 <= cluster_window_seconds <= 30 * 86400:
        raise ValueError("NEWS_CLUSTER_POLICY_INVALID")

    source_id = candidate.get("source_id")
    source = next((row for row in profile.get("sources", [])
                   if row.get("source_id") == source_id), None)
    if source is None:
        raise ValueError("SOURCE_NOT_CONFIGURED")
    title, text = candidate.get("title"), candidate.get("text")
    long_original_allowed = (
        profile["profile"] == "news"
        and profile.get("pipeline") == {"translation": "none", "independent_review": "required"}
        and profile.get("topics", {}).get("languages") == ["ru"]
        and source.get("kind") == "rss"
        and source.get("rights", {}).get("status") == "verified"
        and "summary" in source["rights"].get("allowed_uses", [])
    )
    text_limit = MAX_NEWS_RU_RSS_ORIGINAL_CHARS if long_original_allowed else MAX_TEXT_CHARS
    if (not isinstance(title, str) or not title.strip() or len(title) > MAX_TITLE_CHARS
            or not isinstance(text, str) or not text.strip() or len(text) > text_limit):
        raise ValueError("NEWS_CANDIDATE_TEXT_INVALID")
    external_id = candidate.get("external_id")
    if not isinstance(external_id, str) or not external_id.strip():
        raise ValueError("NEWS_EXTERNAL_ID_REQUIRED")
    url = canonical_news_url(candidate.get("url", ""))
    published_at = candidate.get("published_at")
    if not _finite_number(published_at) or published_at <= 0:
        raise ValueError("PUBLISHED_AT_REQUIRED")
    updated_at = candidate.get("updated_at")
    if updated_at is not None and (not _finite_number(updated_at) or updated_at <= 0):
        raise ValueError("UPDATED_AT_INVALID")

    normalized = {"title": _normalize(title), "text": _normalize(text)}
    text_hash = _sha256(normalized["title"] + "\n" + normalized["text"])
    publisher_group = source.get("publisher_group")
    group_evidence = source.get("publisher_group_evidence_hash")
    group_is_verified = bool(publisher_group and group_evidence)
    observation_id = _sha256("\0".join((
        source_id, external_id, url, text_hash, format(float(published_at), ".6f"),
        "" if updated_at is None else format(float(updated_at), ".6f"),
    )))
    observation = {
        "observation_id": observation_id,
        "source_id": source_id,
        "external_id": external_id,
        "url": url,
        "title": title,
        "text": text,
        "text_hash": text_hash,
        "published_at": published_at,
        "updated_at": updated_at,
        "publisher_group": publisher_group if group_is_verified else None,
        "publisher_group_evidence_hash": group_evidence if group_is_verified else None,
    }

    matches: list[tuple[dict[str, Any], str, float]] = []
    possible_incidents = []
    incident_key = None
    incident_peers = set()
    kind = source.get("kind")
    if (profile["profile"] == "news" and kind in ("rss", "max", "telegram")
            and similarity_threshold <= SIMILARITY_THRESHOLD):
        incident_key = _fire_brief_key(normalized["title"], normalized["text"])
        if incident_key:
            peer_kinds = ("max", "telegram") if kind == "rss" else ("rss",)
            incident_peers = {row["source_id"] for row in profile["sources"]
                              if row.get("kind") in peer_kinds}
    # У зеркал Telegram и MAX длинное продолжение может снизить сходство
    # полного текста. Совпадение начала связывает события, но не издателей.
    other_kind = {"telegram": "max", "max": "telegram"}.get(source.get("kind"))
    mirror_sources = set()
    lead = ""
    if profile["profile"] == "news" and other_kind and similarity_threshold <= SIMILARITY_THRESHOLD:
        lead = _messenger_lead(title, text)
        mirror_sources = {row["source_id"] for row in profile["sources"]
                          if row.get("kind") == other_kind}
    history_text_limit = MAX_NEWS_RU_RSS_ORIGINAL_CHARS if profile["profile"] == "news" else MAX_TEXT_CHARS
    for prior in history:
        if not isinstance(prior, dict) or "event_id" not in prior:
            raise ValueError("NEWS_HISTORY_RECORD_INVALID")
        prior_title, prior_text = prior.get("title"), prior.get("text")
        if (not isinstance(prior_title, str) or len(prior_title) > MAX_TITLE_CHARS
                or not isinstance(prior_text, str) or len(prior_text) > history_text_limit):
            raise ValueError("NEWS_HISTORY_RECORD_INVALID")
        try:
            prior_url = canonical_news_url(prior.get("url", ""))
        except ValueError:
            raise ValueError("NEWS_HISTORY_RECORD_INVALID") from None
        exact_identity = (prior_url == url or
                          (prior.get("source_id") == source_id
                           and prior.get("external_id") == external_id))
        prior_norm = {"title": _normalize(prior_title), "text": _normalize(prior_text)}
        similarity = _similarity(normalized, prior_norm)
        same_content = (normalized["title"] == prior_norm["title"]
                        and normalized["text"] == prior_norm["text"])
        same_published_window = (
            _finite_number(prior.get("published_at"))
            and abs(published_at - prior["published_at"]) <= cluster_window_seconds
        )
        if exact_identity:
            matches.append((prior, "exact_identity", similarity))
        elif same_content or (same_published_window and similarity >= similarity_threshold):
            matches.append((prior, "content_similarity", similarity))
        elif (lead and same_published_window and prior.get("source_id") in mirror_sources
              and abs(published_at - prior["published_at"]) <= MESSENGER_MIRROR_WINDOW_SECONDS
              and title.strip() == prior_title.strip()
              and lead == _messenger_lead(prior_title, prior_text)):
            matches.append((prior, "messenger_mirror", similarity))
        elif (incident_key and same_published_window and prior.get("source_id") in incident_peers
              and prior.get("event_id") and prior.get("observation_id")
              and prior.get("gate_accepted") is True and prior.get("decision") == "new_event"
              and abs(published_at - prior["published_at"]) <= 1800):
            other = _fire_brief_key(prior_norm["title"], prior_norm["text"])
            if (other and incident_key[0] == other[0] and (incident_key[1] or other[1])
                    and not (incident_key[2] and other[2] and incident_key[2] != other[2])):
                possible_incidents.append(prior["observation_id"])

    event_ids = {row[0]["event_id"] for row in matches if row[0]["event_id"] is not None}
    if len(event_ids) > 1 or any(row[0]["event_id"] is None for row in matches):
        return {"decision": "ambiguous_cluster_review", "reason_codes": ["MULTIPLE_EVENT_MATCHES"],
                "event_id": None, "observation": observation, "related_observation_ids":
                sorted(row[0].get("observation_id", "") for row in matches)}

    if not matches and possible_incidents:
        return {"decision": "ambiguous_cluster_review",
                "reason_codes": ["POSSIBLE_CROSS_PLATFORM_INCIDENT"],
                "event_id": None, "observation": observation,
                "related_observation_ids": sorted(set(possible_incidents))}
    if not matches:
        event_id = "event-" + _sha256(url + "\0" + text_hash)[:32]
        return {"decision": "new_event", "reason_codes": ["NO_EXISTING_EVENT_MATCH"],
                "event_id": event_id, "observation": observation,
                "related_observation_ids": [], "independent_publisher_groups":
                [publisher_group] if group_is_verified else []}

    event_id = next(iter(event_ids))
    related = [row[0] for row in matches]
    related_ids = sorted(row.get("observation_id", "") for row in related)
    prior_hashes = {row.get("text_hash") for row in related}
    facts = _facts(text)
    fact_conflict = any(_facts(row["text"]) != facts for row in related)
    groups = {
        row["publisher_group"] for row in related
        if row.get("publisher_group") and row.get("publisher_group_evidence_hash")
    }
    independent_groups = sorted(groups | ({publisher_group} if group_is_verified else set()))
    exact_duplicate = text_hash in prior_hashes

    if fact_conflict:
        decision, reasons = "conflict_review", ["NUMERIC_FACTS_DIFFER"]
    elif exact_duplicate and any(row.get("source_id") == source_id for row in related):
        decision, reasons = "duplicate", ["SAME_SOURCE_CONTENT_ALREADY_SEEN"]
    elif exact_duplicate and any(canonical_news_url(row["url"]) == url for row in related):
        decision, reasons = "duplicate", ["SAME_CANONICAL_URL_ALREADY_SEEN"]
    elif exact_duplicate and group_is_verified and publisher_group in groups:
        decision, reasons = "same_publisher_repost", ["PUBLISHER_GROUP_ALREADY_SEEN"]
    elif exact_duplicate and group_is_verified:
        decision, reasons = "independent_confirmation", ["NEW_VERIFIED_PUBLISHER_GROUP"]
    elif exact_duplicate:
        decision, reasons = "confirmation_unverified", ["PUBLISHER_GROUP_NOT_VERIFIED"]
    elif any(kind == "exact_identity" for _, kind, _ in matches):
        prior_updated_values = []
        for row, kind, _ in matches:
            if kind != "exact_identity":
                continue
            prior_published = row.get("published_at")
            prior_updated = row.get("updated_at")
            if (not _finite_number(prior_published) or prior_published <= 0
                    or (prior_updated is not None and
                        (not _finite_number(prior_updated) or prior_updated < prior_published))):
                raise ValueError("NEWS_HISTORY_RECORD_INVALID")
            prior_updated_values.append(prior_updated if prior_updated is not None else prior_published)
        prior_updated = max(prior_updated_values, default=0)
        current_updated = updated_at or published_at
        decision = "possible_update" if current_updated > prior_updated else "older_revision_seen"
        reasons = ["CHANGED_CONTENT_SAME_IDENTITY", "REVIEW_REQUIRED"]
    else:
        decision, reasons = "related_event_observation", ["SIMILAR_EVENT_DIFFERENT_URL"]

    return {"decision": decision, "reason_codes": reasons, "event_id": event_id,
            "observation": observation, "related_observation_ids": related_ids,
            "fact_conflict": fact_conflict,
            "independent_publisher_groups": independent_groups}
