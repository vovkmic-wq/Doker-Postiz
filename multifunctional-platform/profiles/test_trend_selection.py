"""Synthetic profile-policy tests for current trend topic selection."""

from datetime import datetime, timezone
import hashlib
import json

import pytest

from trend_selection import TrendSelectionError, select_trends


NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def policy(**changes):
    value = {
        "version": "trend-selection-v1",
        "region": "global",
        "language": "en",
        "max_topics": 3,
        "max_score_age_seconds": 3600,
        "cooldown_seconds": 86400,
        "min_score": "0.5",
        "min_confidence": "0.5",
        "max_per_category": 1,
        "topic_categories": {
            "topic-a": "science",
            "topic-b": "science",
            "topic-c": "culture",
            "topic-d": "finance",
        },
    }
    value.update(changes)
    return value


def receipt(
    topic_id,
    score,
    *,
    confidence="0.8",
    score_at="2026-11-26T11:59:00Z",
    state="scored",
    region="global",
    language="en",
    registered_window=None,
):
    score_policy = {
        "version": "trend-score-v1",
        "topic_id": topic_id,
        "region": region,
        "language": language,
        "window_seconds": 3600,
        "ttl_seconds": 300,
        "min_independent_sources": 2,
        "min_regions": 1,
        "weights": {
            "level": "0.35",
            "growth": "0.35",
            "freshness": "0.15",
            "relevance": "0.15",
        },
    }
    if registered_window:
        score_policy.pop("window_seconds")
        score_policy.update(version="trend-score-v2", profile_revision="sha256:" + "1" * 64,
                            timezone="Europe/Moscow", **registered_window)
    result = {
        "score_version": score_policy["version"],
        "topic_id": topic_id,
        "topic_label": topic_id.replace("-", " ").title(),
        "region_scope": region,
        "state": state,
        "score": score,
        "confidence": confidence,
    }
    policy_hash = hashlib.sha256(
        json.dumps(score_policy, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    value = {
        "score": result,
        "policy": score_policy,
        "policy_sha256": policy_hash,
        "score_at": score_at,
        "input_observation_ids": [f"observation-{topic_id}"],
        "input_fingerprints": [hashlib.sha256(topic_id.encode()).hexdigest()],
    }
    basis = {
        "score_at": value["score_at"],
        "policy_sha256": policy_hash,
        "input_observation_ids": value["input_observation_ids"],
        "input_fingerprints": value["input_fingerprints"],
        "score": result,
    }
    snapshot_hash = hashlib.sha256(
        json.dumps(basis, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {"snapshot_id": "score-" + snapshot_hash[:40], **value}


def test_selects_by_evidence_score_and_enforces_category_diversity():
    rows = [
        receipt("topic-a", "0.91"),
        receipt("topic-b", "0.83"),
        receipt("topic-c", "0.72"),
        receipt("topic-d", "0.61"),
    ]
    result = select_trends(rows, now=NOW, policy=policy(), recent_selections=[])

    assert [row["topic_id"] for row in result["selected"]] == ["topic-a", "topic-c", "topic-d"]
    assert result["rejected"] == [
        {
            "snapshot_id": rows[1]["snapshot_id"],
            "topic_id": "topic-b",
            "reason": "CATEGORY_DIVERSITY_LIMIT",
        }
    ]
    assert len(result["selection_sha256"]) == 64


def test_expired_low_confidence_and_recent_topics_are_explained():
    rows = [
        receipt("topic-a", "0.9", score_at="2026-11-26T10:00:00Z"),
        receipt("topic-b", "0.9", confidence="0.2"),
        receipt("topic-c", "0.9"),
    ]
    result = select_trends(
        rows,
        now=NOW,
        policy=policy(),
        recent_selections=[{"topic_id": "topic-c", "selected_at": "2026-11-26T11:59:30Z"}],
    )

    assert result["selected"] == []
    assert {row["reason"] for row in result["rejected"]} == {
        "SCORE_EXPIRED",
        "CONFIDENCE_BELOW_POLICY",
        "TOPIC_COOLDOWN",
    }


def test_non_scored_result_and_missing_category_cannot_be_selected():
    rows = [
        receipt("topic-a", None, state="insufficient_evidence"),
        receipt("unmapped-topic", "0.9"),
    ]
    result = select_trends(
        rows,
        now=NOW,
        policy=policy(),
        recent_selections=[],
    )

    assert result["selected"] == []
    assert {row["reason"] for row in result["rejected"]} == {
        "SCORE_NOT_ELIGIBLE",
        "TOPIC_CATEGORY_UNMAPPED",
    }


def test_selection_is_deterministic_for_receipt_order():
    rows = [receipt("topic-a", "0.9"), receipt("topic-c", "0.8")]
    first = select_trends(rows, now=NOW, policy=policy(), recent_selections=[])
    second = select_trends(list(reversed(rows)), now=NOW, policy=policy(), recent_selections=[])
    assert first == second


@pytest.mark.parametrize("mutation", ["snapshot_id", "policy", "scope"])
def test_tampered_receipt_or_scope_fails_closed(mutation):
    row = receipt("topic-a", "0.9")
    if mutation == "snapshot_id":
        row["snapshot_id"] = "score-" + "0" * 40
    elif mutation == "policy":
        row["policy"]["region"] = "US"
    else:
        row["score"]["region_scope"] = "US"
    with pytest.raises(TrendSelectionError):
        select_trends([row], now=NOW, policy=policy(), recent_selections=[])

@pytest.mark.parametrize(("kind", "end", "score_at", "now"), [
    ("rolling_hour", "2026-11-26T11:55:00Z", "2026-11-26T11:59:00Z", NOW),
    ("today", "2026-11-26T20:59:55Z", "2026-11-26T20:59:58Z",
     datetime(2026, 11, 26, 21, 0, tzinfo=timezone.utc)),
])
def test_fresh_score_cannot_extend_an_expired_registered_window(kind, end, score_at, now):
    row = receipt("topic-a", "0.91", score_at=score_at,
                  registered_window={"window_kind": kind, "window_end": end})
    rules = policy(version="trend-selection-v2", profile_revision="sha256:" + "1" * 64, window_end=end)
    result = select_trends([row], now=now, policy=rules, recent_selections=[])
    assert not result["selected"]
    assert result["rejected"][0]["reason"] == "SCORE_EXPIRED"
