"""Regression for a start job queued behind the running checkpoint."""

import os

import pytest

from news_checkpoint_order import waiting_behind_checkpoint


def test_ordered_start():
    state = dict(LoadState="loaded", ActiveState="inactive", MainPID="0", ControlPID="0", Job="42")
    own = dict(Type="oneshot", ActiveState="activating", MainPID=str(os.getpid()))

    def allowed(
        st=state,
        deps="news113-full-checkpoint.service",
        unit=own,
        tab="42 foo.service start waiting",
    ):
        return waiting_behind_checkpoint("foo", st, deps, unit, tab)

    assert allowed()
    assert allowed(dict(state, ActiveState="failed"))
    assert allowed(dict(state, Job=""))
    assert not allowed(deps="")
    assert not allowed(unit=dict(own, MainPID="0"))
    for job in (
        "",
        "42 foo.service start running",
        "42 foo.service stop waiting",
        "41 foo.service start waiting",
        "42 foo.service start waiting\n43 foo.service start waiting",
    ):
        assert not allowed(tab=job)
    for field, value in (
        ("MainPID", "9"),
        ("ControlPID", "1"),
        ("LoadState", "missing"),
        ("ActiveState", "active"),
    ):
        assert not allowed(dict(state, **{field: value}))
    with pytest.raises(KeyError):
        allowed(st={})
