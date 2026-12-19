"""A16 regression. Run alongside the fixtures from the pinned 0.15.28 source archive."""

from importlib.metadata import version

import pytest
from sqlalchemy import select

from max_postiz_agent.hub_models import Dispatch, DispatchAttempt
from test_hub import approve, variants

pytest_plugins = ('test_four_platform_hub',)


@pytest.mark.parametrize("platform", ["max", "telegram"])
@pytest.mark.parametrize("field", ["body", "media", "due_at"])
def test_changed_approved_dispatch_is_cancelled_before_attempt(four_hub, platform, field):
    assert version("max-postiz-agent") == "0.15.28"
    dispatch_id = approve(four_hub, variants(four_hub)[platform])
    with four_hub.db.session.begin() as session:
        dispatch = session.get(Dispatch, dispatch_id)
        if field == "due_at":
            # Both times are due, so only the approval comparison can reject the change.
            dispatch.due_at -= 60
        elif field == "media":
            dispatch.snapshot = {**dispatch.snapshot, "media": [{"sha256": "a" * 64}]}
        else:
            dispatch.snapshot = {**dispatch.snapshot, "body": "Изменённый тестовый текст."}

    assert four_hub.publish_due() == 0
    with four_hub.db.session() as session:
        dispatch = session.get(Dispatch, dispatch_id)
        assert (dispatch.state, dispatch.error, dispatch.external_id) == ("cancelled", "APPROVAL_STALE", None)
        assert session.scalar(select(DispatchAttempt.id).where(DispatchAttempt.dispatch_id == dispatch_id)) is None
