"""Deterministic synthetic inputs shared by E7 trend-score test paths."""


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
