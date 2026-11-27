"""Synthetic offline checks for deterministic E7 trend score evidence."""

from copy import deepcopy
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import json

import pytest

from trend_scoring import TrendScoringError, score_trend


NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def policy(**changes):
    value = {
        "version": "trend-score-v1",
        "topic_id": "topic-ai",
        "region": "global",
        "language": "en",
        "window_seconds": 3600,
        "ttl_seconds": 300,
        "min_independent_sources": 3,
        "min_regions": 2,
        "weights": {
            "level": "0.35",
            "growth": "0.35",
            "freshness": "0.15",
            "relevance": "0.15",
        },
    }
    value.update(changes)
    return value


def observation(
    observation_id="obs-a",
    source_id="source-a",
    publisher_group="publisher-a",
    region="US",
    **changes,
):
    value = {
        "observation_id": observation_id,
        "topic_id": "topic-ai",
        "topic_label": "AI research",
        "source_id": source_id,
        "publisher_group": publisher_group,
        "region": region,
        "language": "en",
        "window_start": "2026-11-26T11:00:00Z",
        "window_end": "2026-11-26T12:00:00Z",
        "observed_at": "2026-11-26T11:59:30Z",
        "source_url": f"https://source-{source_id}.example.test/trends",
        "rights_status": "verified",
        "rights_evidence_sha256": "a" * 64,
        "terms_sha256": "b" * 64,
        "content_sha256": "c" * 64,
        "publisher_group_evidence_sha256": "d" * 64,
        "current_count": 90,
        "previous_count": 60,
        "source_max_count": 100,
        "relevance": "0.8",
    }
    value.update(changes)
    return value


def global_observations():
    return [
        observation("obs-a", "source-a", "publisher-a", "US"),
        observation("obs-b", "source-b", "publisher-b", "GB", current_count=80, previous_count=40),
        observation("obs-c", "source-c", "publisher-c", "JP", current_count=50, previous_count=50),
    ]


def test_score_is_deterministic_scoped_and_explains_formula_and_coverage():
    rows = global_observations()
    result = score_trend(rows, now=NOW, policy=policy())
    replay = score_trend(deepcopy(rows), now=NOW, policy=policy())

    assert result == replay
    assert result["state"] == "scored"
    assert Decimal(result["score"]) == Decimal("0.7741666666666666666666666667")
    assert Decimal(result["coverage"]) == Decimal(1)
    assert Decimal(result["confidence"]) == Decimal("0.9")
    assert result["regions"] == ["GB", "JP", "US"]
    assert result["independent_sources"] == 3
    assert result["policy_snapshot"]["weights"]["level"] == "0.35"
    assert Decimal(result["signal_scores"]["growth"]) == Decimal("0.75")
    assert len(result["provenance"]) == 3
    assert all(len(row["terms_sha256"]) == 64 for row in result["provenance"])
    assert all(len(row["content_sha256"]) == 64 for row in result["provenance"])
    assert "weighted mean over available signals" in result["formula"]["aggregation"]
    json.dumps(result, allow_nan=False)


def test_one_local_source_cannot_support_a_global_trend_claim():
    result = score_trend([observation()], now=NOW, policy=policy())

    assert result["state"] == "insufficient_region_coverage"
    assert result["regions"] == ["US"]
    assert result["independent_sources"] == 1
    assert Decimal(result["confidence"]) < Decimal(1)


def test_missing_count_signals_reduce_coverage_instead_of_becoming_zero():
    row = observation(current_count=None, previous_count=None, source_max_count=None)
    result = score_trend(
        [row], now=NOW, policy=policy(region="US", min_regions=1, min_independent_sources=1)
    )

    assert result["state"] == "scored"
    assert Decimal(result["coverage"]) == Decimal("0.30")
    assert Decimal(result["score"]) == Decimal("0.85")


def test_zero_previous_count_marks_growth_missing_but_keeps_level():
    row = observation(previous_count=0)
    result = score_trend(
        [row], now=NOW, policy=policy(region="US", min_regions=1, min_independent_sources=1)
    )

    assert Decimal(result["coverage"]) == Decimal("0.65")
    assert Decimal(result["score"]) == Decimal("0.8769230769230769230769230769")


def test_latest_row_per_source_and_independent_publisher_count_are_used():
    rows = [
        observation("old", "source-a", "publisher-a", "US", observed_at="2026-11-26T11:59:00Z"),
        observation("new", "source-a", "publisher-a", "US", observed_at="2026-11-26T11:59:30Z"),
        observation("same-publisher", "source-b", "publisher-a", "GB"),
        observation("independent", "source-c", "publisher-c", "JP"),
    ]
    result = score_trend(rows, now=NOW, policy=policy())

    assert result["observation_ids"] == ["independent", "new", "same-publisher"]
    assert result["independent_sources"] == 2
    assert result["state"] == "insufficient_sources"


def test_stale_latest_source_observations_are_excluded_and_reported():
    row = observation(observed_at="2026-11-26T11:50:00Z")
    result = score_trend(
        [row], now=NOW, policy=policy(region="US", min_regions=1, min_independent_sources=1)
    )

    assert result["state"] == "stale_observations"
    assert result["score"] is None
    assert result["stale_observation_ids"] == ["obs-a"]
    assert result["stale_provenance"][0]["content_sha256"] == "c" * 64
    assert result["policy_snapshot"]["ttl_seconds"] == 300


@pytest.mark.parametrize(
    ("mutator", "error"),
    [
        (lambda row: row.update(rights_status="unknown"), "TREND_RIGHTS_UNVERIFIED"),
        (
            lambda row: row.update(
                source_url="https://source.example.test/feed?tracking=synthetic"
            ),
            "TREND_SOURCE_URL_INVALID",
        ),
        (lambda row: row.update(source_max_count=0), "TREND_NORMALIZATION_BASE_INVALID"),
        (lambda row: row.update(window_start="2026-11-26T10:00:00"), "TREND_WINDOW_INVALID"),
    ],
)
def test_invalid_observations_fail_closed(mutator, error):
    row = observation()
    mutator(row)
    with pytest.raises(TrendScoringError, match=error):
        score_trend(
            [row], now=NOW, policy=policy(region="US", min_regions=1, min_independent_sources=1)
        )


def test_mismatched_windows_and_topic_labels_are_not_merged():
    rows = global_observations()
    rows[1]["window_start"] = "2026-11-26T11:01:00Z"
    with pytest.raises(TrendScoringError, match="TREND_WINDOW_MISMATCH"):
        score_trend(rows, now=NOW, policy=policy())

    rows = global_observations()
    rows[2]["topic_label"] = "different label"
    with pytest.raises(TrendScoringError, match="TREND_TOPIC_LABEL_CONFLICT"):
        score_trend(rows, now=NOW, policy=policy())


def test_invalid_weights_do_not_produce_unexplained_scores():
    invalid = policy(weights={"level": "1", "growth": "1", "freshness": "0", "relevance": "0"})
    with pytest.raises(TrendScoringError, match="TREND_WEIGHTS_INVALID"):
        score_trend(global_observations(), now=NOW, policy=invalid)

@pytest.mark.parametrize(("kind", "as_of", "start"), [
    ("rolling_hour", "2026-03-29T01:30:00Z", "2026-03-29T00:30:00Z"),
    ("today", "2026-03-29T21:00:00Z", "2026-03-28T23:00:00Z"),
    ("today", "2026-10-25T22:30:00Z", "2026-10-24T22:00:00Z"),
    ("today", "2026-11-26T23:00:03Z", "2026-11-26T23:00:00Z"),
])
def test_v2_requires_exact_local_day_or_rolling_hour(kind, as_of, start):
    now = datetime.fromisoformat(as_of)
    rules = policy(version="trend-score-v2", timezone="Europe/Berlin", window_kind=kind, window_end=as_of)
    del rules["window_seconds"]
    rows = [dict(row, window_start=start, window_end=as_of, observed_at=as_of)
            for row in global_observations()]
    result = score_trend(rows, now=now, policy=rules)
    assert result["policy_snapshot"]["window_kind"] == kind
    assert datetime.fromisoformat(result["policy_snapshot"]["window_start"]) == datetime.fromisoformat(start)
    assert score_trend(rows[::-1], now=now, policy=rules) == result
    rows[0]["window_start"] = rows[0]["window_start"].replace(":00Z", ":01Z")
    with pytest.raises(TrendScoringError, match="TREND_WINDOW_MISMATCH"):
        score_trend(rows, now=now, policy=rules)

def test_v2_accepts_delayed_observation_only_within_cutoff_ttl():
    rules = policy(version="trend-score-v2", window_kind="rolling_hour",
                   timezone="Europe/Moscow", window_end=NOW.isoformat())
    del rules["window_seconds"]
    rows = [dict(row, observed_at=(NOW + timedelta(seconds=5)).isoformat()) for row in global_observations()]
    assert score_trend(rows, now=NOW + timedelta(seconds=10), policy=rules)["state"] == "scored"
    with pytest.raises(TrendScoringError, match="TREND_WINDOW_EXPIRED"):
        score_trend(rows, now=NOW + timedelta(seconds=300), policy=rules)
    with pytest.raises(TrendScoringError, match="TREND_OBSERVATION_BEFORE_CUTOFF"):
        score_trend(global_observations(), now=NOW + timedelta(seconds=10), policy=rules)
