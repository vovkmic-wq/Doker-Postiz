"""Deterministic, evidence-gated selection of current topics for trend media."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from trend_scoring import TrendScoringError, profile_window


_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_SCORE_ID = re.compile(r"^score-[a-f0-9]{40}$")


class TrendSelectionError(ValueError):
    """Stable selection error without embedding evidence or source payloads."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _decimal(value: Any, code: str) -> Decimal:
    if not isinstance(value, str) or not value or len(value) > 64 or value.strip() != value:
        raise TrendSelectionError(code)
    try:
        result = Decimal(value)
    except InvalidOperation:
        raise TrendSelectionError(code) from None
    if not result.is_finite():
        raise TrendSelectionError(code)
    return result


def _time(value: Any, code: str) -> datetime:
    if not isinstance(value, str) or len(value) > 64:
        raise TrendSelectionError(code)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise TrendSelectionError(code) from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise TrendSelectionError(code)
    return parsed.astimezone(timezone.utc)


def select_trends(
    score_receipts: list[dict[str, Any]],
    *,
    now: datetime,
    policy: dict[str, Any],
    recent_selections: list[dict[str, Any]],
) -> dict[str, Any]:
    """Select current topics from persisted score receipts under profile policy.

    Category assignments and recent selection history are supplied by the
    profile/store. This function never infers popularity or categories with an
    LLM and never fetches, generates or publishes media.
    """
    policy_keys = {
        "version",
        "region",
        "language",
        "max_topics",
        "max_score_age_seconds",
        "cooldown_seconds",
        "min_score",
        "min_confidence",
        "max_per_category",
        "topic_categories",
    }
    registered = isinstance(policy, dict) and policy.get("version") == "trend-selection-v2"
    if registered:
        policy_keys.update(("profile_revision", "window_end"))
    if not isinstance(policy, dict) or set(policy) != policy_keys:
        raise TrendSelectionError("TREND_SELECTION_POLICY_INVALID")
    if registered:
        if not isinstance(policy["profile_revision"], str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", policy["profile_revision"]):
            raise TrendSelectionError("TREND_SELECTION_POLICY_INVALID")
        window_end = _time(policy["window_end"], "TREND_SELECTION_POLICY_INVALID")
    elif policy["version"] != "trend-selection-v1":
        raise TrendSelectionError("TREND_SELECTION_VERSION_UNSUPPORTED")
    if (
        not isinstance(policy["region"], str)
        or not re.fullmatch(r"(?:global|[A-Z]{2})", policy["region"])
        or not isinstance(policy["language"], str)
        or not re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", policy["language"])
    ):
        raise TrendSelectionError("TREND_SELECTION_POLICY_INVALID")
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise TrendSelectionError("TREND_SELECTION_TIME_INVALID")
    if (
        type(policy["max_topics"]) is not int
        or not 1 <= policy["max_topics"] <= 20
        or type(policy["max_score_age_seconds"]) is not int
        or not 60 <= policy["max_score_age_seconds"] <= 604800
        or type(policy["cooldown_seconds"]) is not int
        or not 0 <= policy["cooldown_seconds"] <= 30 * 86400
        or type(policy["max_per_category"]) is not int
        or not 1 <= policy["max_per_category"] <= 20
    ):
        raise TrendSelectionError("TREND_SELECTION_POLICY_INVALID")
    minimum_score = _decimal(policy["min_score"], "TREND_SELECTION_POLICY_INVALID")
    minimum_confidence = _decimal(policy["min_confidence"], "TREND_SELECTION_POLICY_INVALID")
    if not Decimal(0) <= minimum_score <= 1 or not Decimal(0) <= minimum_confidence <= 1:
        raise TrendSelectionError("TREND_SELECTION_POLICY_INVALID")
    categories = policy["topic_categories"]
    if (
        not isinstance(categories, dict)
        or len(categories) > 1000
        or any(
            not isinstance(topic_id, str)
            or not topic_id.strip()
            or len(topic_id) > 256
            or not isinstance(category, str)
            or not category.strip()
            or len(category) > 128
            for topic_id, category in categories.items()
        )
    ):
        raise TrendSelectionError("TREND_SELECTION_POLICY_INVALID")
    if not isinstance(score_receipts, list) or len(score_receipts) > 10000:
        raise TrendSelectionError("TREND_SCORE_RECEIPTS_INVALID")
    if not isinstance(recent_selections, list) or len(recent_selections) > 100000:
        raise TrendSelectionError("TREND_SELECTION_HISTORY_INVALID")

    current_time = now.astimezone(timezone.utc)
    recent_by_topic: dict[str, datetime] = {}
    for entry in recent_selections:
        if not isinstance(entry, dict) or set(entry) != {"topic_id", "selected_at"}:
            raise TrendSelectionError("TREND_SELECTION_HISTORY_INVALID")
        topic_id = entry["topic_id"]
        if not isinstance(topic_id, str) or not topic_id.strip():
            raise TrendSelectionError("TREND_SELECTION_HISTORY_INVALID")
        selected_at = _time(entry["selected_at"], "TREND_SELECTION_HISTORY_INVALID")
        if selected_at > current_time:
            raise TrendSelectionError("TREND_SELECTION_HISTORY_INVALID")
        recent_by_topic[topic_id] = max(recent_by_topic.get(topic_id, selected_at), selected_at)

    rejected: list[dict[str, str]] = []
    eligible: dict[str, dict[str, Any]] = {}
    seen_receipt_ids: set[str] = set()
    for receipt in score_receipts:
        receipt_keys = {
            "snapshot_id",
            "score",
            "policy",
            "policy_sha256",
            "score_at",
            "input_observation_ids",
            "input_fingerprints",
        }
        if (
            not isinstance(receipt, dict)
            or set(receipt) != receipt_keys
            or not isinstance(receipt.get("snapshot_id"), str)
            or not _SCORE_ID.fullmatch(receipt["snapshot_id"])
            or receipt["snapshot_id"] in seen_receipt_ids
        ):
            raise TrendSelectionError("TREND_SCORE_RECEIPT_INVALID")
        seen_receipt_ids.add(receipt["snapshot_id"])
        result = receipt.get("score")
        receipt_policy = receipt.get("policy")
        input_ids = receipt.get("input_observation_ids")
        fingerprints = receipt.get("input_fingerprints")
        if (
            not isinstance(result, dict)
            or not isinstance(receipt_policy, dict)
            or not isinstance(input_ids, list)
            or not input_ids
            or len(input_ids) > 10000
            or any(not isinstance(item, str) or not item for item in input_ids)
            or len(set(input_ids)) != len(input_ids)
            or not isinstance(fingerprints, list)
            or len(fingerprints) != len(input_ids)
            or any(
                not isinstance(item, str) or not _SHA256.fullmatch(item) for item in fingerprints
            )
            or not isinstance(receipt.get("policy_sha256"), str)
        ):
            raise TrendSelectionError("TREND_SCORE_RECEIPT_INVALID")
        policy_hash = hashlib.sha256(_canonical(receipt_policy).encode("utf-8")).hexdigest()
        if policy_hash != receipt["policy_sha256"]:
            raise TrendSelectionError("TREND_SCORE_RECEIPT_INVALID")
        basis = _canonical(
            {
                "score_at": receipt.get("score_at"),
                "policy_sha256": policy_hash,
                "input_observation_ids": input_ids,
                "input_fingerprints": fingerprints,
                "score": result,
            }
        )
        snapshot_hash = hashlib.sha256(basis.encode("utf-8")).hexdigest()
        if receipt["snapshot_id"] != "score-" + snapshot_hash[:40]:
            raise TrendSelectionError("TREND_SCORE_RECEIPT_INVALID")
        if (
            receipt_policy.get("region") != policy["region"]
            or receipt_policy.get("language") != policy["language"]
            or result.get("region_scope") != policy["region"]
            or result.get("score_version") != receipt_policy.get("version")
        ):
            raise TrendSelectionError("TREND_SCORE_SCOPE_MISMATCH")
        expired_window = False
        if registered:
            if (receipt_policy.get("version") != "trend-score-v2"
                    or receipt_policy.get("profile_revision") != policy["profile_revision"]
                    or _time(receipt_policy.get("window_end"), "TREND_WINDOW_INVALID") != window_end):
                raise TrendSelectionError("TREND_SCORE_SCOPE_MISMATCH")
            try:
                profile_window(receipt_policy["window_kind"], receipt_policy["timezone"],
                               receipt_policy["window_end"], current_time)
            except TrendScoringError as exc:
                if exc.code != "TREND_WINDOW_EXPIRED":
                    raise TrendSelectionError(exc.code) from None
                expired_window = True
            ttl = receipt_policy.get("ttl_seconds")
            if type(ttl) is not int or not 1 <= ttl <= 604800:
                raise TrendSelectionError("TREND_SCORE_RECEIPT_INVALID")
            expired_window = expired_window or current_time - window_end >= timedelta(seconds=ttl)
        topic_id = result.get("topic_id")
        if (
            not isinstance(topic_id, str)
            or not topic_id.strip()
            or not isinstance(result.get("topic_label"), str)
            or not result["topic_label"].strip()
        ):
            raise TrendSelectionError("TREND_SCORE_RECEIPT_INVALID")
        score_at = _time(receipt.get("score_at"), "TREND_SCORE_RECEIPT_INVALID")
        age = current_time - score_at
        reason = None
        if age < timedelta(0):
            reason = "SCORE_TIME_IN_FUTURE"
        elif expired_window or age.total_seconds() > policy["max_score_age_seconds"]:
            reason = "SCORE_EXPIRED"
        elif result.get("state") != "scored" or result.get("score") is None:
            reason = "SCORE_NOT_ELIGIBLE"
        elif topic_id not in categories:
            reason = "TOPIC_CATEGORY_UNMAPPED"
        elif (
            topic_id in recent_by_topic
            and (current_time - recent_by_topic[topic_id]).total_seconds()
            < policy["cooldown_seconds"]
        ):
            reason = "TOPIC_COOLDOWN"
        else:
            score = _decimal(result.get("score"), "TREND_SCORE_RECEIPT_INVALID")
            confidence = _decimal(result.get("confidence"), "TREND_SCORE_RECEIPT_INVALID")
            if not Decimal(0) <= score <= 1 or not Decimal(0) <= confidence <= 1:
                raise TrendSelectionError("TREND_SCORE_RECEIPT_INVALID")
            if score < minimum_score:
                reason = "SCORE_BELOW_POLICY"
            elif confidence < minimum_confidence:
                reason = "CONFIDENCE_BELOW_POLICY"
        if reason:
            rejected.append(
                {"snapshot_id": receipt["snapshot_id"], "topic_id": topic_id, "reason": reason}
            )
            continue
        previous = eligible.get(topic_id)
        if previous is None or (score_at, receipt["snapshot_id"]) > (
            previous["score_at"],
            previous["snapshot_id"],
        ):
            eligible[topic_id] = {
                "snapshot_id": receipt["snapshot_id"],
                "topic_id": topic_id,
                "topic_label": result.get("topic_label"),
                "score": result["score"],
                "confidence": result["confidence"],
                "score_at": score_at,
                "category": categories[topic_id],
            }

    ranked = sorted(
        eligible.values(),
        key=lambda item: (
            -Decimal(item["score"]),
            -Decimal(item["confidence"]),
            -item["score_at"].timestamp(),
            item["topic_id"],
        ),
    )
    selected = []
    category_counts: dict[str, int] = {}
    for item in ranked:
        if len(selected) >= policy["max_topics"]:
            rejected.append(
                {
                    "snapshot_id": item["snapshot_id"],
                    "topic_id": item["topic_id"],
                    "reason": "MAX_TOPICS_REACHED",
                }
            )
            continue
        category = item["category"]
        if category_counts.get(category, 0) >= policy["max_per_category"]:
            rejected.append(
                {
                    "snapshot_id": item["snapshot_id"],
                    "topic_id": item["topic_id"],
                    "reason": "CATEGORY_DIVERSITY_LIMIT",
                }
            )
            continue
        selected.append(
            {
                "snapshot_id": item["snapshot_id"],
                "topic_id": item["topic_id"],
                "topic_label": item["topic_label"],
                "category": category,
                "score": item["score"],
                "confidence": item["confidence"],
            }
        )
        category_counts[category] = category_counts.get(category, 0) + 1
    policy_hash = hashlib.sha256(_canonical(policy).encode("utf-8")).hexdigest()
    payload = {
        "version": policy["version"],
        "selected_at": current_time.isoformat().replace("+00:00", "Z"),
        "policy_sha256": policy_hash,
        "selected": selected,
        "rejected": sorted(
            rejected, key=lambda item: (item["topic_id"], item["snapshot_id"], item["reason"])
        ),
    }
    payload["selection_sha256"] = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
    return payload
