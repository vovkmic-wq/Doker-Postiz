"""Container-cycle tests using synthetic authorization and source dependencies."""

from contextlib import nullcontext
from pathlib import Path

import pytest

from news_poll_runner import _validate_runtime, run_cycle


def test_poll_runner_leaves_paused_instance_idle():
    touched = []
    outcomes = run_cycle(
        instance_id="news-channel",
        control_connect=lambda: nullcontext(object()),
        news_connect=lambda: touched.append("news") or nullcontext(object()),
        http_factory=lambda: touched.append("http"),
        raw_store=object(), source_root=Path("."),
        authorization_loader=lambda connection, instance_id: (
            {"config": {}, "revision": "unused"},
            {"state": "paused", "source_ids": []},
        ),
        poll=lambda **kwargs: touched.append("poll"),
    )
    assert outcomes == [{"status": "paused", "instance_id": "news-channel"}]
    assert touched == []


def test_poll_runner_reads_activation_between_calls_and_closes_http():
    activation = {"state": "polling", "source_ids": ["source-one"]}
    touched = []

    class HTTP:
        def close(self):
            touched.append("http-closed")

    def loader(connection, instance_id):
        touched.append(("authorization", instance_id))
        return {"config": {}, "revision": "pinned"}, activation

    def poll(**kwargs):
        assert kwargs["activation_reader"]() == activation
        touched.append(("poll", kwargs["source_id"]))
        return {"status": "not_due", "source_id": kwargs["source_id"]}

    outcomes = run_cycle(
        instance_id="news-channel",
        control_connect=lambda: nullcontext(object()),
        news_connect=lambda: nullcontext(object()),
        http_factory=HTTP, raw_store=object(), source_root=Path("."),
        authorization_loader=loader, poll=poll,
    )
    assert outcomes == [{"status": "not_due", "source_id": "source-one"}]
    assert touched == [("authorization", "news-channel"),
                       ("authorization", "news-channel"),
                       ("poll", "source-one"), "http-closed"]


@pytest.mark.parametrize("instance_id,tick", [("UPPER", 30), ("valid-id", 4), ("valid-id", 301)])
def test_poll_runner_rejects_invalid_instance_or_tick(instance_id, tick):
    with pytest.raises(ValueError):
        _validate_runtime(instance_id, tick)
