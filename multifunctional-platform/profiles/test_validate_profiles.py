"""Tests for the inert E3 profile templates."""

import copy
import json
from pathlib import Path

import pytest

from validate_profiles import validate_directory, validate_profile
from instance_plan import build_plan


ROOT = Path(__file__).parent


def test_all_profile_templates_are_unique_and_inert():
    result = validate_directory(ROOT / "examples")
    assert {row["profile"] for row in result} == {
        "science", "news", "recipes", "finance", "trend-media"
    }
    assert len({row["instance_id"] for row in result}) == 5


def test_dry_run_instance_plan_is_namespace_isolated():
    plan = build_plan(ROOT / "examples")
    assert plan["resources_created"] is False
    assert plan["plan_revision"].startswith("sha256:")
    rows = plan["instances"]
    projects = [row["compose_project"] for row in rows]
    networks = [row["network"] for row in rows]
    volumes = [name for row in rows for name in row["volumes"].values()]
    databases = [row["database"]["name"] for row in rows]
    assert len(set(projects)) == len(projects) == 5
    assert len(set(networks)) == len(networks) == 5
    assert len(set(volumes)) == len(volumes) == 35
    assert len(set(databases)) == len(databases) == 5
    assert all(row["database"]["volume"] == row["volumes"]["postgres"] for row in rows)
    assert not (set(networks) & set(volumes))
    assert all(not row["target_bindings"] and row["state"] == "paused" for row in rows)
    assert all(row["config_revision"].startswith("sha256:") for row in rows)


def test_instance_plan_revision_tracks_config_and_is_deterministic(tmp_path):
    source = ROOT / "examples"
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first_dir.mkdir()
    second_dir.mkdir()
    for path in source.glob("*.json"):
        content = path.read_bytes()
        (first_dir / path.name).write_bytes(content)
        (second_dir / path.name).write_bytes(content)

    first = build_plan(first_dir)
    same = build_plan(first_dir)
    assert first["plan_revision"] == same["plan_revision"]

    changed_path = second_dir / "news.json"
    changed = json.loads(changed_path.read_text(encoding="utf-8"))
    changed_path.write_text(json.dumps(changed, ensure_ascii=False, indent=2), encoding="utf-8")
    reformatted = build_plan(second_dir)
    assert first["plan_revision"] == reformatted["plan_revision"]

    changed["topics"]["include"].append("квантовые вычисления")
    changed_path.write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")
    second = build_plan(second_dir)
    assert first["plan_revision"] != second["plan_revision"]
    first_news = next(row for row in first["instances"] if row["profile"] == "news")
    second_news = next(row for row in second["instances"] if row["profile"] == "news")
    assert first_news["config_revision"] != second_news["config_revision"]


def _add_secret_like_option(profile):
    profile["profile_options"]["api_" + "token"] = "synthetic-test-value"


@pytest.mark.parametrize("mutate", [
    lambda p: p.update(state="active"),
    lambda p: p["approval"].update(mode="automatic"),
    lambda p: p["publication"].update(targets=[{"platform": "telegram", "target_id": "real-channel"}]),
    lambda p: p.update(sources=[{"url": "https://example.test"}]),
    lambda p: p["publication"].update(min_delivery_interval_seconds=59),
    lambda p: p["pipeline"].update(review_mode="bypass"),
    lambda p: p["media"].update(video_generation_enabled="yes"),
    lambda p: p["budgets"].update(max_repair_attempts=3),
    _add_secret_like_option,
    lambda p: p.update(timezone="Not/AZone"),
])
def test_unsafe_template_changes_are_rejected(mutate):
    profile = json.loads((ROOT / "examples" / "news.json").read_text(encoding="utf-8"))
    candidate = copy.deepcopy(profile)
    mutate(candidate)
    with pytest.raises(ValueError):
        validate_profile(candidate)
