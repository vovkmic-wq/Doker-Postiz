"""Long CPU generations must outlive 600 seconds while keeping the original S02 deadline."""

from datetime import datetime, timedelta, timezone

import pytest

from recipe_native_review import native_timeout


def budget(seconds):
    return {
        "budget": {
            "deadline_at": (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()
        }
    }


def test_native_generation_uses_remaining_sealed_deadline():
    request = budget(1200)
    values = native_timeout(request, inference=True).as_dict()
    assert 1198 < values["read"] <= 1200
    assert {values[name] for name in ("connect", "write", "pool")} == {10}
    assert set(native_timeout(request, inference=False).as_dict().values()) == {10}
    assert 0 < native_timeout(budget(4), inference=True).read <= 4
    with pytest.raises(ValueError, match="RECIPE_REVIEW_DEADLINE_EXPIRED"):
        native_timeout(budget(-1), inference=True)
