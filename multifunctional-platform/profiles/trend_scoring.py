"""Deterministic and explainable E7 trend scoring from verified observations."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from urllib.parse import urlsplit


_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_LANGUAGE = re.compile(r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
_REGION = re.compile(r"^(?:global|[A-Z]{2})$")
_SIGNALS = ("level", "growth", "freshness", "relevance")
_WEIGHT_KEYS = set(_SIGNALS)
_OBSERVATION_KEYS = {
    "observation_id",
    "topic_id",
    "topic_label",
    "source_id",
    "publisher_group",
    "region",
    "language",
    "window_start",
    "window_end",
    "observed_at",
    "source_url",
    "rights_status",
    "rights_evidence_sha256",
    "terms_sha256",
    "content_sha256",
    "publisher_group_evidence_sha256",
    "current_count",
    "previous_count",
    "source_max_count",
    "relevance",
}


class TrendScoringError(ValueError):
    """Stable trend validation error without embedding source data."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _decimal(value: Any, code: str) -> Decimal:
    if not isinstance(value, str) or not value or len(value) > 64 or value.strip() != value:
        raise TrendScoringError(code)
    try:
        parsed = Decimal(value)
    except InvalidOperation:
        raise TrendScoringError(code) from None
    if not parsed.is_finite():
        raise TrendScoringError(code)
    return parsed


def _decimal_text(value: Decimal) -> str:
    return format(value.normalize(), "f") if value else "0"


def _time(value: Any, code: str) -> datetime:
    if not isinstance(value, str) or not value or len(value) > 64:
        raise TrendScoringError(code)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise TrendScoringError(code) from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise TrendScoringError(code)
    return parsed.astimezone(timezone.utc)


def _text(value: Any, code: str, *, max_length: int = 256) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        raise TrendScoringError(code)
    return value


def _count(value: Any, code: str) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 0 or value > 10**18:
        raise TrendScoringError(code)
    return value


def _validate_observation(
    raw: Any, *, now: datetime, window_seconds: int, ttl_seconds: int
) -> dict[str, Any]:
    if not isinstance(raw, dict) or set(raw) != _OBSERVATION_KEYS:
        raise TrendScoringError("TREND_OBSERVATION_SHAPE_INVALID")
    if raw["rights_status"] != "verified":
        raise TrendScoringError("TREND_RIGHTS_UNVERIFIED")
    for key in (
        "rights_evidence_sha256",
        "terms_sha256",
        "content_sha256",
        "publisher_group_evidence_sha256",
    ):
        if not isinstance(raw[key], str) or not _SHA256.fullmatch(raw[key]):
            raise TrendScoringError("TREND_RIGHTS_EVIDENCE_INVALID")
    source_url = _text(raw["source_url"], "TREND_SOURCE_URL_INVALID", max_length=2048)
    parts = urlsplit(source_url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
    ):
        raise TrendScoringError("TREND_SOURCE_URL_INVALID")
    current = _count(raw["current_count"], "TREND_COUNT_INVALID")
    previous = _count(raw["previous_count"], "TREND_COUNT_INVALID")
    maximum = _count(raw["source_max_count"], "TREND_COUNT_INVALID")
    if current is None:
        if previous is not None or maximum is not None:
            raise TrendScoringError("TREND_SIGNAL_PAIR_INVALID")
        level = growth = None
    else:
        if maximum is None or maximum <= 0:
            raise TrendScoringError("TREND_NORMALIZATION_BASE_INVALID")
        level = min(Decimal(1), Decimal(current) / Decimal(maximum))
        growth = None
        if previous is not None and previous > 0:
            relative_growth = (Decimal(current) - Decimal(previous)) / Decimal(previous)
            growth = min(Decimal(1), max(Decimal(-1), relative_growth))
            growth = (growth + Decimal(1)) / Decimal(2)
    relevance = _decimal(raw["relevance"], "TREND_RELEVANCE_INVALID")
    if not Decimal(0) <= relevance <= Decimal(1):
        raise TrendScoringError("TREND_RELEVANCE_INVALID")
    start = _time(raw["window_start"], "TREND_WINDOW_INVALID")
    end = _time(raw["window_end"], "TREND_WINDOW_INVALID")
    observed_at = _time(raw["observed_at"], "TREND_OBSERVED_TIME_INVALID")
    current_time = now.astimezone(timezone.utc)
    window_length = end - start
    age = current_time - observed_at
    if (
        window_length <= timedelta(0)
        or window_length > timedelta(seconds=window_seconds)
        or end > current_time
        or observed_at > current_time
        or age < timedelta(0)
    ):
        raise TrendScoringError("TREND_WINDOW_INVALID")
    age_micros = age.days * 86_400_000_000 + age.seconds * 1_000_000 + age.microseconds
    age_decimal = Decimal(age_micros) / Decimal(1_000_000)
    freshness = max(Decimal(0), Decimal(1) - age_decimal / Decimal(ttl_seconds))
    return {
        **{
            key: _text(raw[key], "TREND_OBSERVATION_INVALID")
            for key in (
                "observation_id",
                "topic_id",
                "topic_label",
                "source_id",
                "publisher_group",
                "region",
                "language",
            )
        },
        "source_url": source_url,
        "rights_evidence_sha256": raw["rights_evidence_sha256"],
        "terms_sha256": raw["terms_sha256"],
        "content_sha256": raw["content_sha256"],
        "publisher_group_evidence_sha256": raw["publisher_group_evidence_sha256"],
        "window_start": start,
        "window_end": end,
        "observed_at": observed_at,
        "age_seconds": age.days * 86_400 + age.seconds,
        "level": level,
        "growth": growth,
        "freshness": freshness,
        "relevance": relevance,
    }


def validate_trend_observation(
    observation: dict[str, Any],
    *,
    now: datetime,
    window_seconds: int,
    ttl_seconds: int,
) -> dict[str, Any]:
    """Validate one immutable input row before it enters the durable trend store."""
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise TrendScoringError("TREND_CHECK_TIME_INVALID")
    if (
        type(window_seconds) is not int
        or not 60 <= window_seconds <= 604800
        or type(ttl_seconds) is not int
        or not 1 <= ttl_seconds <= 604800
    ):
        raise TrendScoringError("TREND_POLICY_INVALID")
    return _validate_observation(
        observation,
        now=now,
        window_seconds=window_seconds,
        ttl_seconds=ttl_seconds,
    )


def profile_window(kind: str, timezone_name: str, cutoff: str, now: datetime) -> tuple[datetime, datetime]:
    """Resolve the exact UTC bounds used by both storage queries and scoring."""
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise TrendScoringError("TREND_CHECK_TIME_INVALID")
    zone_name = _text(timezone_name, "TREND_TIMEZONE_INVALID")
    try:
        zone = ZoneInfo(zone_name)
    except (ValueError, ZoneInfoNotFoundError):
        raise TrendScoringError("TREND_TIMEZONE_INVALID") from None
    end = _time(cutoff, "TREND_WINDOW_INVALID")
    if end > now:
        raise TrendScoringError("TREND_WINDOW_INVALID")
    if kind == "rolling_hour":
        start = end - timedelta(hours=1)
    elif kind == "today":
        if end.astimezone(zone).date() != now.astimezone(zone).date():
            raise TrendScoringError("TREND_WINDOW_EXPIRED")
        midnight = datetime.combine(end.astimezone(zone).date(), datetime.min.time(), tzinfo=zone)
        start = midnight.astimezone(timezone.utc)
    else:
        raise TrendScoringError("TREND_WINDOW_KIND_INVALID")
    return start, end


def score_trend(
    observations: list[dict[str, Any]],
    *,
    now: datetime,
    policy: dict[str, Any],
) -> dict[str, Any]:
    """Score one topic from a fixed observation window, exposing coverage/confidence.

    Counts are normalized by a per-source maximum. Repeated rows from a source
    use its latest observation; independent confirmation uses publisher groups.
    Missing level/growth signals are omitted from the weighted score and reduce
    coverage instead of being silently substituted with zero.
    """
    expected_policy = {
        "version",
        "topic_id",
        "region",
        "language",
        "window_seconds",
        "ttl_seconds",
        "min_independent_sources",
        "min_regions",
        "weights",
    }
    if not isinstance(policy, dict):
        raise TrendScoringError("TREND_POLICY_INVALID")
    exact_window = policy.get("version") == "trend-score-v2"
    if exact_window:
        expected_policy = (expected_policy - {"window_seconds"}) | {"window_kind", "timezone", "window_end"}
        if "profile_revision" in policy:
            expected_policy.add("profile_revision")
            if not isinstance(policy["profile_revision"], str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", policy["profile_revision"]):
                raise TrendScoringError("TREND_PROFILE_REVISION_INVALID")
    if set(policy) != expected_policy:
        raise TrendScoringError("TREND_POLICY_INVALID")
    if not exact_window and policy["version"] != "trend-score-v1":
        raise TrendScoringError("TREND_POLICY_VERSION_UNSUPPORTED")
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise TrendScoringError("TREND_CHECK_TIME_INVALID")
    if exact_window:
        zone_name = policy["timezone"]
        start, end = profile_window(policy["window_kind"], zone_name, policy["window_end"], now)
        # Generic row validation needs an integer ceiling, including the first minute of a day.
        span = end - start
        window_seconds = max(60, span.days * 86400 + span.seconds + bool(span.microseconds))
    else:
        window_seconds = policy["window_seconds"]
    ttl_seconds = policy["ttl_seconds"]
    minimum_sources = policy["min_independent_sources"]
    minimum_regions = policy["min_regions"]
    if (
        type(window_seconds) is not int
        or not 60 <= window_seconds <= 604800
        or type(ttl_seconds) is not int
        or not 1 <= ttl_seconds <= 604800
        or type(minimum_sources) is not int
        or not 1 <= minimum_sources <= 100
        or type(minimum_regions) is not int
        or not 1 <= minimum_regions <= 100
    ):
        raise TrendScoringError("TREND_POLICY_INVALID")
    if exact_window and now - end >= timedelta(seconds=ttl_seconds):
        raise TrendScoringError("TREND_WINDOW_EXPIRED")
    weights = policy["weights"]
    if not isinstance(weights, dict) or set(weights) != _WEIGHT_KEYS:
        raise TrendScoringError("TREND_WEIGHTS_INVALID")
    normalized_weights = {
        key: _decimal(value, "TREND_WEIGHTS_INVALID") for key, value in weights.items()
    }
    if any(weight < 0 for weight in normalized_weights.values()) or sum(
        normalized_weights.values()
    ) != Decimal(1):
        raise TrendScoringError("TREND_WEIGHTS_INVALID")
    topic_id = _text(policy["topic_id"], "TREND_POLICY_INVALID")
    region = _text(policy["region"], "TREND_POLICY_INVALID")
    language = _text(policy["language"], "TREND_POLICY_INVALID")
    if not _REGION.fullmatch(region) or not _LANGUAGE.fullmatch(language):
        raise TrendScoringError("TREND_POLICY_INVALID")
    policy_snapshot = {
        "region": region,
        "language": language,
        "window_seconds": window_seconds,
        "ttl_seconds": ttl_seconds,
        "min_independent_sources": minimum_sources,
        "min_regions": minimum_regions,
        "weights": {key: format(value, "f") for key, value in normalized_weights.items()},
    }
    if exact_window:
        if "profile_revision" in policy:
            policy_snapshot["profile_revision"] = policy["profile_revision"]
        policy_snapshot.update(window_kind=policy["window_kind"], timezone=zone_name,
                               window_start=start.isoformat(), window_end=end.isoformat())
    if not isinstance(observations, list) or (not observations and not exact_window) or len(observations) > 10000:
        raise TrendScoringError("TREND_OBSERVATIONS_INVALID")

    validated = [
        validate_trend_observation(
            item, now=now, window_seconds=window_seconds, ttl_seconds=ttl_seconds
        )
        for item in observations
    ]
    matching = [
        item
        for item in validated
        if item["topic_id"] == topic_id
        and item["language"] == language
        and (region == "global" or item["region"] == region)
    ]
    windows = {(item["window_start"], item["window_end"]) for item in matching}
    if exact_window and any(row["observed_at"] < end for row in matching):
        raise TrendScoringError("TREND_OBSERVATION_BEFORE_CUTOFF")
    if len(windows) > 1 or (exact_window and windows and windows != {(start, end)}):
        raise TrendScoringError("TREND_WINDOW_MISMATCH")
    if not matching:
        return {
            "score_version": policy["version"],
            "topic_id": topic_id,
            "region_scope": region,
            "policy_snapshot": policy_snapshot,
            "state": "insufficient_evidence",
            "score": None,
            "coverage": "0",
            "confidence": "0",
            "independent_sources": 0,
            "regions": [],
            "observation_ids": [],
            "stale_observation_ids": [],
            "ignored_observation_ids": sorted(item["observation_id"] for item in validated),
        }
    labels = {item["topic_label"] for item in matching}
    if len(labels) != 1:
        raise TrendScoringError("TREND_TOPIC_LABEL_CONFLICT")

    latest_by_source: dict[str, dict[str, Any]] = {}
    for item in matching:
        prior = latest_by_source.get(item["source_id"])
        if prior is None or (item["observed_at"], item["observation_id"]) > (
            prior["observed_at"],
            prior["observation_id"],
        ):
            latest_by_source[item["source_id"]] = item
    latest = list(latest_by_source.values())
    stale_observations = sorted(item["observation_id"] for item in latest if item["freshness"] <= 0)
    selected = [item for item in latest if item["freshness"] > 0]
    if not selected:
        window_start, window_end = next(iter(windows))
        return {
            "score_version": policy["version"],
            "topic_id": topic_id,
            "topic_label": next(iter(labels)),
            "region_scope": region,
            "policy_snapshot": policy_snapshot,
            "window_start": window_start.isoformat().replace("+00:00", "Z"),
            "window_end": window_end.isoformat().replace("+00:00", "Z"),
            "state": "stale_observations",
            "score": None,
            "coverage": "0",
            "confidence": "0",
            "independent_sources": 0,
            "regions": [],
            "observation_ids": [],
            "stale_observation_ids": stale_observations,
            "ignored_observation_ids": sorted(
                item["observation_id"]
                for item in validated
                if item["topic_id"] != topic_id
                or item["language"] != language
                or (region != "global" and item["region"] != region)
            ),
            "stale_provenance": [
                {
                    "observation_id": item["observation_id"],
                    "source_id": item["source_id"],
                    "publisher_group": item["publisher_group"],
                    "region": item["region"],
                    "source_url": item["source_url"],
                    "rights_evidence_sha256": item["rights_evidence_sha256"],
                    "terms_sha256": item["terms_sha256"],
                    "content_sha256": item["content_sha256"],
                    "publisher_group_evidence_sha256": item["publisher_group_evidence_sha256"],
                    "observed_at": item["observed_at"].isoformat().replace("+00:00", "Z"),
                    "age_seconds": item["age_seconds"],
                }
                for item in latest
                if item["freshness"] <= 0
            ],
        }
    source_groups: dict[str, list[dict[str, Any]]] = {}
    for item in selected:
        source_groups.setdefault(item["publisher_group"], []).append(item)
    independent_sources = len(source_groups)
    regions = sorted({item["region"] for item in selected})
    if region == "global" and len(regions) < minimum_regions:
        scope_state = "insufficient_region_coverage"
    else:
        scope_state = (
            "eligible" if independent_sources >= minimum_sources else "insufficient_sources"
        )

    required_weight = sum(normalized_weights.values())
    available_weight = Decimal(0)
    weighted = Decimal(0)
    source_signal_scores: dict[str, dict[str, Decimal]] = {}
    for publisher_group, items in source_groups.items():
        signal_values: dict[str, Decimal] = {}
        for signal in _SIGNALS:
            available = [item[signal] for item in items if item[signal] is not None]
            if available:
                signal_values[signal] = sum(available) / Decimal(len(available))
        source_signal_scores[publisher_group] = signal_values
    for signal, weight in normalized_weights.items():
        values = [scores[signal] for scores in source_signal_scores.values() if signal in scores]
        if values and weight:
            available_weight += weight
            weighted += weight * (sum(values) / Decimal(len(values)))
    coverage = available_weight / required_weight if required_weight else Decimal(0)
    score = weighted / available_weight if available_weight else None
    aggregate_signals = {
        signal: sum(values, Decimal(0)) / Decimal(len(values))
        for signal in _SIGNALS
        if (
            values := [
                scores[signal] for scores in source_signal_scores.values() if signal in scores
            ]
        )
    }
    source_coverage = min(Decimal(1), Decimal(independent_sources) / Decimal(minimum_sources))
    region_coverage = (
        min(Decimal(1), Decimal(len(regions)) / Decimal(minimum_regions))
        if region == "global"
        else Decimal(1)
    )
    freshness = sum((item["freshness"] for item in selected), Decimal(0)) / Decimal(len(selected))
    confidence = coverage * source_coverage * region_coverage * freshness
    if scope_state != "eligible" or score is None:
        state = scope_state if score is not None else "insufficient_signals"
    else:
        state = "scored"
    window_start, window_end = next(iter(windows))
    return {
        "score_version": policy["version"],
        "topic_id": topic_id,
        "topic_label": next(iter(labels)),
        "policy_snapshot": policy_snapshot,
        "region_scope": region,
        "window_start": window_start.isoformat().replace("+00:00", "Z"),
        "window_end": window_end.isoformat().replace("+00:00", "Z"),
        "state": state,
        "score": _decimal_text(score) if score is not None else None,
        "coverage": _decimal_text(coverage),
        "confidence": _decimal_text(confidence),
        "coverage_components": {
            "signal_weight": _decimal_text(coverage),
            "independent_source": _decimal_text(source_coverage),
            "region": _decimal_text(region_coverage),
            "freshness": _decimal_text(freshness),
        },
        "independent_sources": independent_sources,
        "publisher_groups": sorted(source_groups),
        "regions": regions,
        "signal_scores": {
            signal: _decimal_text(value) for signal, value in aggregate_signals.items()
        },
        "signals_missing": [
            signal
            for signal, weight in normalized_weights.items()
            if weight > 0 and signal not in aggregate_signals
        ],
        "observation_ids": sorted(item["observation_id"] for item in selected),
        "stale_observation_ids": stale_observations,
        "ignored_observation_ids": sorted(
            item["observation_id"]
            for item in validated
            if item["topic_id"] != topic_id
            or item["language"] != language
            or (region != "global" and item["region"] != region)
        ),
        "provenance": [
            {
                "observation_id": item["observation_id"],
                "source_id": item["source_id"],
                "publisher_group": item["publisher_group"],
                "region": item["region"],
                "source_url": item["source_url"],
                "rights_evidence_sha256": item["rights_evidence_sha256"],
                "terms_sha256": item["terms_sha256"],
                "content_sha256": item["content_sha256"],
                "publisher_group_evidence_sha256": item["publisher_group_evidence_sha256"],
                "observed_at": item["observed_at"].isoformat().replace("+00:00", "Z"),
                "age_seconds": item["age_seconds"],
            }
            for item in sorted(selected, key=lambda row: row["observation_id"])
        ],
        "formula": {
            "level": "min(current_count/source_max_count, 1)",
            "growth": "clamp((current_count-previous_count)/previous_count, -1, 1), then map to [0,1]",
            "freshness": "max(0, 1-age_seconds/ttl_seconds)",
            "relevance": "source-provided verified [0,1] signal",
            "aggregation": "latest per source; mean per publisher group; weighted mean over available signals",
        },
    }
