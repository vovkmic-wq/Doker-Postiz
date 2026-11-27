"""Deterministic per-source rate-limit and bounded backoff planning."""

from __future__ import annotations

import math
import re
from datetime import UTC
from email.utils import parsedate_to_datetime
from typing import Any


def source_poll_policy(profile: dict[str, Any], source: dict[str, Any]) -> dict[str, int]:
    """Resolve a source override against the profile polling interval."""
    if not any(row.get("source_id") == source.get("source_id") for row in profile["sources"]):
        raise ValueError("SOURCE_NOT_IN_PROFILE")
    polling = source.get("collector", {}).get("polling", {})
    policy = {
        "min_interval_seconds": polling.get(
            "min_interval_seconds", profile["freshness"]["poll_interval_seconds"]
        ),
        "backoff_base_seconds": polling.get("backoff_base_seconds", 30),
        "backoff_max_seconds": polling.get("backoff_max_seconds", 3600),
    }
    interval, base, maximum = policy.values()
    if (
        any(type(value) is not int for value in policy.values())
        or not 60 <= interval <= 86400
        or not 1 <= base <= 3600
        or not base <= maximum <= 86400
    ):
        raise ValueError("SOURCE_POLL_POLICY_INVALID")
    return policy


def _retry_after_seconds(value: str | None, *, now: float, maximum: int) -> int:
    if not value:
        return 0
    value = value.strip()[:128]
    if re.fullmatch(r"\d{1,10}", value):
        return min(int(value), maximum)
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return min(max(0, math.ceil(parsed.timestamp() - now)), maximum)
    except (TypeError, ValueError, OverflowError):
        return 0


def poll_due(state: dict[str, Any], *, now: float) -> dict[str, Any]:
    """Return due/lag metadata without mutating the supplied state."""
    if not isinstance(now, (int, float)) or isinstance(now, bool) or not math.isfinite(now):
        raise ValueError("POLL_TIME_INVALID")
    due_at = state.get("next_poll_at", 0)
    if (
        not isinstance(due_at, (int, float))
        or isinstance(due_at, bool)
        or not math.isfinite(due_at)
    ):
        raise ValueError("POLL_STATE_INVALID")
    delay = max(0, math.ceil(due_at - now))
    return {
        "due": delay == 0,
        "next_poll_at": due_at,
        "delay_seconds": delay,
        # Zero is the initial "due now" sentinel, before a poll has ever been scheduled.
        "lag_seconds": max(0, math.floor(now - due_at)) if due_at != 0 else 0,
    }


def record_poll_outcome(
    policy: dict[str, int],
    state: dict[str, Any],
    *,
    outcome: str,
    now: float,
    error_code: str | None = None,
    retry_after: str | None = None,
) -> dict[str, Any]:
    """Plan state after a completed poll; caller persists this with its cursor CAS."""
    if not isinstance(now, (int, float)) or isinstance(now, bool) or not math.isfinite(now):
        raise ValueError("POLL_TIME_INVALID")
    if outcome not in {"success", "not_modified", "failure"}:
        raise ValueError("POLL_OUTCOME_INVALID")
    interval = policy["min_interval_seconds"]
    base = policy["backoff_base_seconds"]
    maximum = policy["backoff_max_seconds"]
    if (
        set(policy) != {"min_interval_seconds", "backoff_base_seconds", "backoff_max_seconds"}
        or any(type(value) is not int for value in policy.values())
        or not 60 <= interval <= 86400
        or not 1 <= base <= maximum <= 86400
    ):
        raise ValueError("SOURCE_POLL_POLICY_INVALID")
    failures = state.get("consecutive_failures", 0)
    if type(failures) is not int or not 0 <= failures <= 32:
        raise ValueError("POLL_STATE_INVALID")
    if outcome in {"success", "not_modified"}:
        return {
            "consecutive_failures": 0,
            "last_attempt_at": now,
            "last_success_at": now,
            "next_poll_at": now + interval,
            "last_error_code": None,
            "last_outcome": outcome,
        }
    next_failures = min(failures + 1, 32)
    exponential = min(base * (2 ** (next_failures - 1)), maximum)
    retry_delay = _retry_after_seconds(retry_after, now=now, maximum=maximum)
    delay = max(interval, exponential, retry_delay)
    safe_code = (
        error_code
        if isinstance(error_code, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", error_code)
        else "SOURCE_POLL_FAILED"
    )
    return {
        "consecutive_failures": next_failures,
        "last_attempt_at": now,
        "last_success_at": state.get("last_success_at"),
        "next_poll_at": now + delay,
        "last_error_code": safe_code,
        "last_outcome": "failure",
        "backoff_seconds": delay,
    }
