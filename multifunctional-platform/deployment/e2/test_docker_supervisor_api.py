"""The recovery controller may call only pinned container lifecycle APIs."""

import pytest

import docker_supervisor as supervisor


ID = "a" * 64


def test_engine_allowlist_maps_only_inspect_and_lifecycle(monkeypatch):
    calls = []

    def engine(method, path, **kwargs):
        calls.append((method, path))
        if method == "GET":
            return 200, '{"Id":"' + ID + '"}'
        if path.endswith("/wait?condition=not-running"):
            return 200, '{"StatusCode":137}'
        return 204, ""

    monkeypatch.setattr(supervisor, "_engine", engine)
    assert '"Id"' in supervisor.docker("inspect", ID)
    assert supervisor.docker("stop", "--time", "3", ID) == ""
    assert supervisor.docker("start", ID) == ""
    assert supervisor.docker("kill", "--signal", "KILL", ID) == ""
    assert supervisor.docker("wait", ID) == "137"
    assert calls == [
        ("GET", f"/containers/{ID}/json"),
        ("POST", f"/containers/{ID}/stop?t=3"),
        ("POST", f"/containers/{ID}/start"),
        ("POST", f"/containers/{ID}/kill?signal=KILL"),
        ("POST", f"/containers/{ID}/wait?condition=not-running"),
    ]


@pytest.mark.parametrize("args", [
    ("exec", ID, "sh"), ("create", "image"), ("rm", ID),
    ("inspect", "short-id"), ("start", "short-id"),
    ("stop", "--time", "99", ID), ("kill", "--signal", "TERM", ID),
])
def test_engine_refuses_unapproved_operations_before_socket(args):
    with pytest.raises(ValueError):
        supervisor.docker(*args)
