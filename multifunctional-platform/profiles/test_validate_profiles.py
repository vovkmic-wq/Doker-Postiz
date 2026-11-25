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
    rows = plan["instances"]
    projects = [row["compose_project"] for row in rows]
    networks = [row["network"] for row in rows]
    volumes = [name for row in rows for name in row["volumes"].values()]
    assert len(set(projects)) == len(projects) == 5
    assert len(set(networks)) == len(networks) == 5
    assert len(set(volumes)) == len(volumes) == 35
    assert not (set(networks) & set(volumes))
    assert all(not row["target_bindings"] and row["state"] == "paused" for row in rows)


@pytest.mark.parametrize("mutate", [
    lambda p: p.update(state="active"),
    lambda p: p["approval"].update(mode="automatic"),
    lambda p: p["publication"].update(targets=[{"platform": "telegram", "target_id": "real-channel"}]),
    lambda p: p.update(sources=[{"url": "https://example.test"}]),
    lambda p: p["publication"].update(min_delivery_interval_seconds=59),
    lambda p: p["profile_options"].update(api_token="secret"),
    lambda p: p.update(timezone="Not/AZone"),
])
def test_unsafe_template_changes_are_rejected(mutate):
    profile = json.loads((ROOT / "examples" / "news.json").read_text(encoding="utf-8"))
    candidate = copy.deepcopy(profile)
    mutate(candidate)
    with pytest.raises(ValueError):
        validate_profile(candidate)
