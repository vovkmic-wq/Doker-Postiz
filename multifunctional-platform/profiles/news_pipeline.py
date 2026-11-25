"""Pure NEWS candidate decision flow shared by offline planning and PostgreSQL store."""

from __future__ import annotations

from typing import Any

from news_events import plan_news_observation
from news_filter import evaluate_news_candidate
from validate_profiles import validate_profile


def plan_news_candidate(profile: dict[str, Any], history: list[dict[str, Any]],
                        candidate: dict[str, Any], *, now: float | None = None) -> dict[str, Any]:
    """Combine policy, freshness, rights, cluster, and lifecycle gates without side effects."""
    validate_profile(profile)
    gate = evaluate_news_candidate(profile, candidate, now=now)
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
    if plan["decision"] != "new_event":
        blockers.append("EVENT_REQUIRES_REVIEW")
    return {**plan, "gate": gate, "preparation_blockers": blockers,
            "eligible_for_preparation": not blockers}
