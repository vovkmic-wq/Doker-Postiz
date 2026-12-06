"""Exact-hash, no-egress synthetic trend source and selection tests."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from synthetic_trend_fixture import (
    FIXTURE_ROOT, G2_FIXTURE, ORIGINAL, PUBLISHERS, TERMS, build_observations, build_profile, fixture_hashes,
)
from trend_score_fixtures import policy
from trend_scoring import score_trend
from trend_selection import select_trends
from validate_profiles import validate_profile


NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)


def _rows():
    return build_observations(window_start=(NOW - timedelta(hours=1)).isoformat(),
                              window_end=NOW.isoformat(), observed_at=NOW.isoformat())


def _selection_receipt(result, rows, *, revision="sha256:" + "1" * 64):
    score_policy = dict(policy(version="trend-score-v2", topic_id=result["topic_id"], region="global",
                               language="en", timezone="Europe/Moscow", window_kind="rolling_hour",
                               window_end=NOW.isoformat(), profile_revision=revision))
    score_policy.pop("window_seconds")
    ids = sorted(row["observation_id"] for row in rows)
    fingerprints = [hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                    for row in sorted(rows, key=lambda item: item["observation_id"])]
    policy_sha = hashlib.sha256(json.dumps(score_policy, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    value = {"score": result, "policy": score_policy, "policy_sha256": policy_sha,
             "score_at": NOW.isoformat(), "input_observation_ids": ids, "input_fingerprints": fingerprints}
    basis = {"score_at": value["score_at"], "policy_sha256": policy_sha,
             "input_observation_ids": ids, "input_fingerprints": fingerprints, "score": result}
    snapshot = "score-" + hashlib.sha256(json.dumps(basis, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:40]
    return {"snapshot_id": snapshot, **value}


def test_fixture_profile_is_valid_paused_disabled_and_exactly_hash_bound():
    template = json.loads((Path(__file__).parent / "examples/trend-media.json").read_text(encoding="utf-8"))
    profile = build_profile(instance_id="trend-synthetic-unit", source_template=template)
    validate_profile(profile)
    hashes = fixture_hashes()
    assert profile["state"] == "paused" and profile["approval"] == {"mode": "manual"}
    assert profile["publication"]["targets"] == []
    assert profile["media"]["image_generation_enabled"] is False
    assert profile["media"]["video_generation_enabled"] is False
    assert "publisher_groups" not in profile["topics"]
    assert all(source["enabled"] is False for source in profile["sources"])
    assert profile["profile_options"]["synthetic_fixture_only"] is True
    assert profile["profile_options"]["synthetic_fixture_terms_sha256"] == hashes[TERMS.name]
    assert profile["profile_options"]["synthetic_fixture_original_sha256"] == hashes[ORIGINAL.name]
    for source in profile["sources"]:
        assert set(source["rights"]["evidence_hashes"]) >= {
            hashes[TERMS.name], hashes[ORIGINAL.name], source["publisher_group_evidence_hash"]
        }
        assert source["rights"]["allowed_uses"] == ["summary"]
        assert "external" in source["rights"]["basis"]


def test_observations_are_three_hash_bound_synthetic_publishers_not_real_trend_data():
    rows = _rows()
    manifest = json.loads(PUBLISHERS.read_text(encoding="utf-8"))
    assert manifest["fixture_only"] is True and manifest["claims_real_popularity"] is False
    assert len({row["publisher_group"] for row in rows}) == 3
    assert {row["region"] for row in rows} == {"US", "GB", "JP"}
    assert {row["content_sha256"] for row in rows} == {hashlib.sha256(ORIGINAL.read_bytes()).hexdigest()}
    assert {row["terms_sha256"] for row in rows} == {hashlib.sha256(TERMS.read_bytes()).hexdigest()}
    # Fixture hosts intentionally use the reserved .invalid namespace; no source request is made.
    assert all(".fixture.invalid/" in row["source_url"] for row in rows)


def test_g2_has_separate_pinned_signals_and_selection_only_profile():
    template = json.loads((Path(__file__).parent / "examples/trend-media.json").read_text(encoding="utf-8"))
    profile = build_profile(instance_id="trend-synthetic-unit", source_template=template, fixture=G2_FIXTURE)
    validate_profile(profile)
    hashes = fixture_hashes(G2_FIXTURE)
    historical = fixture_hashes()
    assert hashes.keys() == historical.keys()
    assert all(hashes[name] != historical[name] for name in hashes)
    assert profile["profile_options"]["synthetic_fixture_original_sha256"] == hashes["original.md"]
    assert profile["profile_options"]["synthetic_fixture_terms_sha256"] == hashes["terms.md"]
    assert profile["state"] == "paused" and profile["publication"]["targets"] == []
    assert profile["media"]["image_generation_enabled"] is False
    assert profile["media"]["video_generation_enabled"] is False
    rows = build_observations(
        window_start=(NOW - timedelta(hours=1)).isoformat(), window_end=NOW.isoformat(),
        observed_at=NOW.isoformat(), fixture=G2_FIXTURE)
    assert {row["topic_id"] for row in rows} == {"topic-paper-moon-lanterns-v2"}
    assert {row["content_sha256"] for row in rows} == {hashes["original.md"]}
    assert {row["terms_sha256"] for row in rows} == {hashes["terms.md"]}
    assert len({row["publisher_group_evidence_sha256"] for row in rows}) == 3
    assert {row["source_id"] for row in rows}.isdisjoint(row["source_id"] for row in _rows())
    assert all(not source["enabled"] and source["rights"]["allowed_uses"] == ["summary"]
               for source in profile["sources"])


@pytest.mark.parametrize("filename", ["original.md", "terms.md", "publishers.json", "publisher-us-a.json"])
def test_g2_rejects_modified_fixture_bytes(tmp_path, monkeypatch, filename):
    import synthetic_trend_fixture as fixture

    for name in fixture.G2_PINS:
        (tmp_path / name).write_bytes((fixture.G2_FIXTURE_ROOT / name).read_bytes())
    monkeypatch.setattr(fixture, "G2_FIXTURE_ROOT", tmp_path)
    with (tmp_path / filename).open("ab") as stream:
        stream.write(b"\n")
    with pytest.raises(ValueError, match="SYNTHETIC_FIXTURE_HASH_MISMATCH"):
        fixture_hashes(G2_FIXTURE)


def test_exact_score_selection_is_deterministic_and_never_publishable():
    rows = _rows()
    score_policy = policy(version="trend-score-v2", topic_id="topic-glass-gardens-v1", region="global",
                          language="en", timezone="Europe/Moscow", window_kind="rolling_hour",
                          window_end=NOW.isoformat(), profile_revision="sha256:" + "1" * 64)
    score_policy.pop("window_seconds")
    result = score_trend(rows, now=NOW, policy=score_policy)
    assert result["state"] == "scored"
    assert result["topic_label"] == "Fictional glass gardens"
    assert result["independent_sources"] == 3 and result["regions"] == ["GB", "JP", "US"]
    receipt = _selection_receipt(result, rows)
    selection_policy = {
        "version": "trend-selection-v2", "profile_revision": "sha256:" + "1" * 64,
        "window_end": NOW.isoformat(), "region": "global", "language": "en", "max_topics": 1,
        "max_score_age_seconds": 3600, "cooldown_seconds": 3600, "min_score": "0.5",
        "min_confidence": "0.5", "max_per_category": 1,
        "topic_categories": {"topic-glass-gardens-v1": "synthetic-test"},
    }
    chosen = select_trends([receipt], now=NOW, policy=selection_policy, recent_selections=[])
    replay = select_trends([deepcopy(receipt)], now=NOW, policy=selection_policy, recent_selections=[])
    assert chosen == replay
    assert chosen["selected"][0]["topic_id"] == "topic-glass-gardens-v1"
    assert chosen["selection_sha256"] == replay["selection_sha256"]
    envelope = {"fixture_only": True, "claims_real_popularity": False,
                "selection": chosen, "publishable": False, "external_sends": 0}
    assert envelope["publishable"] is False and envelope["external_sends"] == 0


def test_mutated_content_terms_or_publisher_identity_fails_closed(tmp_path, monkeypatch):
    import synthetic_trend_fixture as fixture

    copied = tmp_path / "fixture"
    copied.mkdir()
    for source in FIXTURE_ROOT.iterdir():
        (copied / source.name).write_bytes(source.read_bytes())
    monkeypatch.setattr(fixture, "FIXTURE_ROOT", copied)
    # Rebind module constants, as a caller cannot substitute a stale manifest path.
    monkeypatch.setattr(fixture, "ORIGINAL", copied / "original.md")
    monkeypatch.setattr(fixture, "TERMS", copied / "terms.md")
    monkeypatch.setattr(fixture, "PUBLISHERS", copied / "publishers.json")
    before = fixture.build_observations(window_start="2026-11-27T11:00:00Z",
                                        window_end="2026-11-27T12:00:00Z",
                                        observed_at="2026-11-27T12:00:00Z")
    (copied / "original.md").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="SYNTHETIC_FIXTURE_SCOPE_MISSING"):
        fixture.build_observations(window_start="2026-11-27T11:00:00Z",
                                   window_end="2026-11-27T12:00:00Z",
                                   observed_at="2026-11-27T12:00:00Z")
    assert before[0]["content_sha256"] != hashlib.sha256((copied / "original.md").read_bytes()).hexdigest()
    (copied / "original.md").write_bytes(ORIGINAL.read_bytes())
    original_terms = (copied / "terms.md").read_bytes()
    (copied / "terms.md").write_text("Changed terms without local-only restriction.", encoding="utf-8")
    with pytest.raises(ValueError, match="SYNTHETIC_FIXTURE_SCOPE_MISSING"):
        fixture.build_observations(window_start="2026-11-27T11:00:00Z",
                                   window_end="2026-11-27T12:00:00Z",
                                   observed_at="2026-11-27T12:00:00Z")
    (copied / "terms.md").write_bytes(original_terms)
    with pytest.raises(ValueError, match="SYNTHETIC_PUBLISHER_EVIDENCE_MISMATCH"):
        entry = json.loads((copied / "publisher-us-a.json").read_text())
        entry["publisher_group"] = "substituted-group"
        (copied / "publisher-us-a.json").write_text(json.dumps(entry), encoding="utf-8")
        fixture.build_observations(window_start="2026-11-27T11:00:00Z",
                                   window_end="2026-11-27T12:00:00Z",
                                   observed_at="2026-11-27T11:59:55Z")


def test_repeated_group_or_region_cannot_claim_independent_coverage(tmp_path, monkeypatch):
    import synthetic_trend_fixture as fixture

    copied = tmp_path / "fixture"
    copied.mkdir()
    for source in FIXTURE_ROOT.iterdir():
        (copied / source.name).write_bytes(source.read_bytes())
    monkeypatch.setattr(fixture, "FIXTURE_ROOT", copied)
    monkeypatch.setattr(fixture, "ORIGINAL", copied / "original.md")
    monkeypatch.setattr(fixture, "TERMS", copied / "terms.md")
    monkeypatch.setattr(fixture, "PUBLISHERS", copied / "publishers.json")
    manifest = json.loads((copied / "publishers.json").read_text(encoding="utf-8"))
    duplicate_group = manifest["publisher_records"][0]["publisher_group"]
    manifest["publisher_records"][1]["publisher_group"] = duplicate_group
    (copied / "publishers.json").write_text(json.dumps(manifest), encoding="utf-8")
    evidence_path = copied / manifest["publisher_records"][1]["record_file"]
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    evidence["publisher_group"] = duplicate_group
    evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
    with pytest.raises(ValueError, match="SYNTHETIC_PUBLISHERS_NOT_INDEPENDENT"):
        fixture.build_observations(window_start="2026-11-27T11:00:00Z",
                                   window_end="2026-11-27T12:00:00Z",
                                   observed_at="2026-11-27T12:00:00Z")


def test_acceptance_compose_uses_existing_private_networks_and_both_role_pairs():
    path = Path(__file__).parent / "compose.trend-selection-acceptance.yaml"
    compose = yaml.safe_load(path.read_text(encoding="utf-8"))
    service = compose["services"]["trend-score"]
    assert set(service["networks"]) == {"control-test", "trend-test"}
    assert service["environment"]["EDITORIAL_CONTROL_TEST_DSN_FILE"] == "/run/secrets/control_test_dsn"
    assert service["environment"]["EDITORIAL_TREND_TEST_DSN_FILE"] == "/run/secrets/trend_test_dsn"
    assert service["environment"]["EDITORIAL_CONTROL_DSN_FILE"] == "/run/secrets/control_runtime_dsn"
    assert service["environment"]["EDITORIAL_TREND_DSN_FILE"] == "/run/secrets/trend_runtime_dsn"
    assert all(compose["networks"][name]["external"] is True
               for name in ("control-test", "trend-test"))
    assert service["restart"] == "no" and not service.get("ports")
    assert service["command"][1:] == ["--fixture", "${TREND_SELECTION_TEST_FIXTURE:-glass-gardens-v1}"]
    assert "./synthetic_trend_fixture.py:/opt/trend-score/synthetic_trend_fixture.py:ro" in service["volumes"]
    assert ("../deployment/e7/trend-wan-candidate-fixture:/opt/deployment/e7/"
            "trend-wan-candidate-fixture:ro") in service["volumes"]
