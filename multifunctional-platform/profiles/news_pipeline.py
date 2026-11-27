"""Чистые решения NEWS: проверка кандидатов, кластеризация и review обновлений.

Модуль не сохраняет наблюдения, не создаёт черновики и не инициирует публикации;
вызвавшее хранилище отвечает за транзакционную фиксацию результата.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from news_events import plan_news_observation
from news_filter import evaluate_news_candidate
from validate_profiles import validate_profile


NEWS_UPDATE_REVIEW_VERSION = "news-update-review-v1"


def _canonical_json(value: Any) -> bytes:
    """Сериализовать значение детерминированно для content-addressed ID."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def _build_news_update_review(profile: dict[str, Any], history: list[dict[str, Any]],
                              plan: dict[str, Any], gate: dict[str, Any]) -> dict[str, Any] | None:
    """Собрать неизменяемое предложение на review при обнаруженном обновлении.

    Возвращает ``None`` для решений, отличных от ``possible_update``. Связанные
    observations должны присутствовать в истории и повторно проходить проверку
    ID/hash/URL; повреждённый lineage или пустой changeset вызывает ``ValueError``.
    Просроченное обновление доступно только для ретроспективной проверки, а
    предложение никогда не делает запись пригодной к подготовке или отправке.
    """
    if plan["decision"] != "possible_update":
        return None

    event_id = plan.get("event_id")
    observation = plan.get("observation")
    related_ids = plan.get("related_observation_ids")
    if (not isinstance(event_id, str) or not event_id
            or not isinstance(observation, dict)
            or not isinstance(related_ids, list) or not related_ids
            or any(not isinstance(item, str) or not item for item in related_ids)
            or len(set(related_ids)) != len(related_ids)):
        raise ValueError("NEWS_UPDATE_LINEAGE_INVALID")

    by_id: dict[str, dict[str, Any]] = {}
    for row in history:
        observation_id = row.get("observation_id") if isinstance(row, dict) else None
        if observation_id in related_ids:
            if observation_id in by_id:
                raise ValueError("NEWS_UPDATE_LINEAGE_INVALID")
            by_id[observation_id] = row
    if set(by_id) != set(related_ids):
        raise ValueError("NEWS_UPDATE_LINEAGE_INVALID")

    prior_rows = [by_id[key] for key in sorted(related_ids)]
    for row in prior_rows:
        if (row.get("event_id") != event_id
                or not isinstance(row.get("text_hash"), str)
                or len(row["text_hash"]) != 64
                or any(char not in "0123456789abcdef" for char in row["text_hash"])):
            raise ValueError("NEWS_UPDATE_LINEAGE_INVALID")
        try:
            recomputed = plan_news_observation(profile, [], row)["observation"]
        except (KeyError, TypeError, ValueError):
            raise ValueError("NEWS_UPDATE_LINEAGE_INVALID") from None
        if (recomputed["observation_id"] != row.get("observation_id")
                or recomputed["text_hash"] != row.get("text_hash")
                or recomputed["url"] != row.get("url")):
            raise ValueError("NEWS_UPDATE_LINEAGE_INVALID")

    comparison_fields = (
        "source_id", "external_id", "url", "title", "text", "published_at", "updated_at",
    )
    changed_fields = sorted(
        field for field in comparison_fields
        if any(row.get(field) != observation.get(field) for row in prior_rows)
    )
    if not changed_fields:
        raise ValueError("NEWS_UPDATE_CHANGESET_EMPTY")

    gate_reasons = list(gate.get("reason_codes", []))
    if "CANDIDATE_STALE" in gate_reasons:
        status, route = "retrospective_review", "retrospective_only"
    elif gate.get("accepted") is True:
        status, route = "current_review", "standard"
    else:
        status, route = "blocked", "blocked"

    profile_sha256 = hashlib.sha256(_canonical_json(profile)).hexdigest()
    previous_ids = sorted(related_ids)
    identity = {
        "version": NEWS_UPDATE_REVIEW_VERSION,
        "profile_sha256": profile_sha256,
        "event_id": event_id,
        "previous_observation_ids": previous_ids,
        "current_observation_id": observation.get("observation_id"),
        "changed_fields": changed_fields,
        "status": status,
        "blockers": sorted(set(gate_reasons)),
    }
    proposal_id = "sha256:" + hashlib.sha256(_canonical_json(identity)).hexdigest()

    old_snapshots = [{
        "observation_id": row["observation_id"],
        "source_id": row.get("source_id"),
        "external_id": row.get("external_id"),
        "url": row.get("url"),
        "title": row.get("title"),
        "text": row.get("text"),
        "text_hash": row["text_hash"],
        "published_at": row.get("published_at"),
        "updated_at": row.get("updated_at"),
    } for row in prior_rows]
    current_snapshot = {key: observation.get(key) for key in (
        "observation_id", "source_id", "external_id", "url", "title", "text",
        "text_hash", "published_at", "updated_at",
    )}
    max_age = profile.get("freshness", {}).get("max_publish_age_seconds")
    return {
        "proposal_version": NEWS_UPDATE_REVIEW_VERSION,
        "proposal_id": proposal_id,
        "status": status,
        "review_route": route,
        "event_id": event_id,
        "previous_observations": old_snapshots,
        "current_observation": current_snapshot,
        "changed_fields": changed_fields,
        "freshness": {
            "status": "expired" if status == "retrospective_review"
                      else "current" if gate.get("accepted") is True else "blocked",
            "timestamp_field": gate.get("freshness_timestamp_field"),
            "timestamp": gate.get("freshness_timestamp"),
            "age_seconds": gate.get("age_seconds"),
            "max_age_seconds": max_age,
        },
        "blockers": gate_reasons,
        "requires_editor_explanation": True,
        "requires_editor_review": True,
        "eligible_for_review": status == "current_review",
        "eligible_for_preparation": False,
        "publish_as_fresh": False,
    }


def plan_news_update(profile: dict[str, Any], history: list[dict[str, Any]],
                     candidate: dict[str, Any], *, now: float) -> dict[str, Any]:
    """Классифицировать NEWS-обновление и вернуть точный снимок для ревью.

    Результат включает решение кластеризатора, gate и старый/новый snapshots;
    повреждённый профиль или candidate отклоняется проверками зависимых функций.
    Функция не меняет историю, не создаёт черновик и не разрешает подготовку.
    """
    validate_profile(profile)
    gate = evaluate_news_candidate(profile, candidate, now=now)
    plan = plan_news_observation(profile, history, candidate)
    proposal = _build_news_update_review(profile, history, plan, gate)
    return {
        "decision": plan["decision"],
        "reason_codes": plan["reason_codes"],
        "event_id": plan["event_id"],
        "observation": plan["observation"],
        "related_observation_ids": plan["related_observation_ids"],
        "gate": gate,
        "update_review": proposal,
        "eligible_for_update_review": bool(proposal and proposal["eligible_for_review"]),
        "eligible_for_preparation": False,
    }


def plan_news_candidate(profile: dict[str, Any], history: list[dict[str, Any]],
                        candidate: dict[str, Any], *, now: float | None = None) -> dict[str, Any]:
    """Рассчитать пригодность NEWS-кандидата к дальнейшей подготовке без побочных эффектов.

    Возвращает решение события, gate и список ``preparation_blockers``. Свежесть,
    права, включение источника, активность профиля и необходимость review являются
    отдельными ограничениями; даже ``eligible_for_preparation`` не означает
    сохранение, согласование или разрешение публикации.
    """
    validate_profile(profile)
    return _plan_validated_candidate(profile, history, candidate, now=now)


def _plan_validated_candidate(profile: dict[str, Any], history: list[dict[str, Any]],
                              candidate: dict[str, Any], *, now: float | None = None) -> dict[str, Any]:
    """The caller validates the profile. Every candidate still passes all editorial gates."""
    evaluated_at = time.time() if now is None else now
    gate = evaluate_news_candidate(profile, candidate, now=evaluated_at)
    plan = plan_news_observation(profile, history, candidate)
    configured_source = next(
        (row for row in profile["sources"] if row["source_id"] == candidate.get("source_id")),
        None,
    )
    blockers = []
    if profile["state"] != "active":
        blockers.append("PROFILE_NOT_ACTIVE")
    if configured_source is None or configured_source["enabled"] is not True:
        blockers.append("SOURCE_NOT_ENABLED")
    if not gate["accepted"]:
        blockers.extend(gate["reason_codes"])
    if (plan["decision"] == "new_event" and candidate.get("updated_at") is not None
            and gate.get("freshness_timestamp_field") == "updated_at"
            and gate.get("age_seconds") is not None
            and gate["age_seconds"] <= profile["freshness"]["max_publish_age_seconds"]
            and evaluated_at - candidate["published_at"]
            > profile["freshness"]["max_publish_age_seconds"]):
        blockers.append("FIRST_SEEN_OLD_ARTICLE_REQUIRES_REVIEW")
    if plan["decision"] != "new_event":
        blockers.append("EVENT_REQUIRES_REVIEW")
    update_review = _build_news_update_review(profile, history, plan, gate)
    return {**plan, "gate": gate, "preparation_blockers": blockers,
            "eligible_for_preparation": not blockers, "update_review": update_review}
