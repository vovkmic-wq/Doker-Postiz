import subprocess

import pytest

from news113_health import CHECKS, classify, review


def healthy(name):
    if name.endswith(".timer"):
        return {"LoadState": "loaded", "ActiveState": "active"}
    return {
        "LoadState": "loaded", "ActiveState": "inactive", "Result": "success",
        "ExecMainExitTimestampMonotonic": "4999000000",
    }


@pytest.mark.parametrize("host", ["omv", "vm113"])
def test_failed_job_and_recovery(host):
    key = next(iter(CHECKS[host]))

    def failed(name):
        unit = healthy(name)
        if name == key + ".service":
            unit.update(ActiveState="failed", Result="exit-code")
        return unit

    def busy(name):
        unit = healthy(name)
        if name == key + ".service":
            unit.update(ActiveState="activating", ExecMainStartTimestampMonotonic="4999000000")
        return unit

    opened, messages = review(host, {}, failed, lambda: 5000)
    assert opened == {key: "RUN_FAILED"} and len(messages) == 1
    assert review(host, opened, failed, lambda: 5000) == (opened, [])
    assert review(host, opened, busy, lambda: 5000) == (opened, [])
    closed, messages = review(host, opened, healthy, lambda: 5000)
    assert not closed and len(messages) == 1 and "RECOVERED" in messages[0]
    assert review(host, closed, healthy, lambda: 5000) == ({}, [])


def test_age_and_disabled_timer():
    timer, service = healthy("a.timer"), healthy("a.service")
    assert classify(timer, service, 5179, 180) == "OK"
    assert classify(timer, service, 5180, 180) == "STALE"
    assert classify(timer, {}, 5180, 180) == "UNIT_MISSING"
    assert classify(dict(timer, ActiveState="inactive"), service, 5000, 180) == "TIMER_OFF"
    service["ExecMainExitTimestampMonotonic"] = "0"
    assert classify(timer, service, 60, 180) is None
    assert classify(timer, service, 5180, 180) == "NO_COMPLETION"


def test_no_stderr_forwarded():
    def failed(name):
        raise subprocess.CalledProcessError(1, name, stderr="private content")

    alerts, messages = review("vm113", {}, failed)
    assert set(alerts) == set(CHECKS["vm113"])
    assert all("PROBE_FAILED" in msg and "private content" not in msg for msg in messages)


def test_back_to_back_observer():
    timer = healthy("a.timer")
    running = dict(healthy("a.service"), ActiveState="activating", LastCompletion="4999000000")
    assert classify(timer, running, 5000, 180) == "OK"
    assert classify(timer, running, 5180, 180) == "STALE"
    assert classify(timer, dict(running, Result="failed"), 5000, 180) == "RUN_FAILED"
