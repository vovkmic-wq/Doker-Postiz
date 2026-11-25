"""Tests for the inert E3 profile templates."""

import copy
import json
from pathlib import Path

import pytest

from validate_profiles import validate_directory, validate_profile


ROOT = Path(__file__).parent


def test_all_profile_templates_are_unique_and_inert():
    result = validate_directory(ROOT / "examples")
    assert {row["profile"] for row in result} == {
        "science", "news", "recipes", "finance", "trend-media"
    }
    assert len({row["instance_id"] for row in result}) == 5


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
