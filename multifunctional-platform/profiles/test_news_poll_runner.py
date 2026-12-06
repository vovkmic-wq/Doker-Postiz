"""Container-cycle tests using synthetic authorization and source dependencies."""

from contextlib import contextmanager, nullcontext
import json
from pathlib import Path
from threading import Barrier, Lock

import pytest

from news_poll_runner import _source_http, _validate_runtime, main, reconcile_poll_once, run_cycle


def test_source_http_refuses_redirect_before_requesting_target(monkeypatch):
    import httpx
    from max_postiz_agent import network
    from max_postiz_agent.config import AgentError

    requests = []

    def redirect(request):
        requests.append(request.url.path)
        return httpx.Response(302, headers={"Location": "https://192.0.0.9/unapproved"})

    safe_http = network.SafeHTTP
    monkeypatch.setattr(network, "SafeHTTP", lambda **kwargs: safe_http(
        transport=httpx.MockTransport(redirect), **kwargs,
    ))
    client = _source_http()
    try:
        with pytest.raises(AgentError, match="SOURCE_REDIRECT_LIMIT"):
            client.get("https://192.0.0.9/feed")
    finally:
        client.close()
    assert requests == ["/feed"]


@pytest.mark.parametrize("layout", ["legacy", "multiple", "duplicate"])
def test_source_relay_keeps_origin_tls_identity_and_denies_other_urls(tmp_path, monkeypatch, layout):
    import httpx
    import news_poll_runner
    from max_postiz_agent.config import AgentError

    socket_path = tmp_path.resolve() / "source.sock"
    socket_path.touch()
    policy_path = tmp_path / "policy.json"
    url = "https://feed.example.org/rss"
    route = {
        "socket": str(socket_path), "address": "192.0.0.9", "urls": [url],
    }
    other_socket = tmp_path.resolve() / "other.sock"
    other_socket.touch()
    other_url = "https://district.example.org/feed"
    other_route = {"socket": str(other_socket), "address": "192.0.0.10", "urls": [other_url]}
    configs = {
        "legacy": route,
        "multiple": {"routes": [route, other_route]},
        "duplicate": {"routes": [route, route]},
    }
    policy_path.write_text(json.dumps(configs[layout]))
    monkeypatch.setenv("EDITORIAL_SOURCE_HTTPS_RELAY_CONFIG_FILE", str(policy_path))
    monkeypatch.setattr(news_poll_runner.stat, "S_ISSOCK", lambda _mode: True)
    requests = []

    def transport(**kwargs):
        assert kwargs["trust_env"] is False

        def fetch(request):
            requests.append((
                kwargs["uds"], request.url.host, request.headers["host"], request.extensions["sni_hostname"],
            ))
            return httpx.Response(200, content=b"feed")

        return httpx.MockTransport(fetch)

    monkeypatch.setattr(httpx, "HTTPTransport", transport)
    if layout == "duplicate":
        with pytest.raises(ValueError, match="NEWS_SOURCE_RELAY_URL_DUPLICATE"):
            _source_http()
        assert not requests
        return
    client = _source_http()
    try:
        with pytest.raises(AgentError, match="NEWS_SOURCE_RELAY_URL_DENIED"):
            client.get("https://feed.example.org/other")
        status, body, _, final_url = client.get(url)
        assert (status, body, final_url) == (200, b"feed", url)
        if layout == "multiple":
            assert client.get(other_url)[3] == other_url
    finally:
        client.close()
    expected = [(str(socket_path), "192.0.0.9", "feed.example.org", "feed.example.org")]
    if layout == "multiple":
        expected.append((str(other_socket), "192.0.0.10", "district.example.org", "district.example.org"))
    assert requests == expected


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


def test_poll_runner_reads_activation_and_passes_commit_fence(monkeypatch):
    activation = {"state": "polling", "source_ids": ["source-one"]}
    touched = []

    class HTTP:
        def close(self):
            touched.append("http-closed")

    def loader(connection, instance_id):
        touched.append(("authorization", instance_id))
        return {"config": {}, "revision": "pinned"}, activation

    @contextmanager
    def fence(_connection, instance_id):
        touched.append(("fence", instance_id))
        yield activation

    monkeypatch.setattr("registry.source_polling_commit_fence", fence)
    monkeypatch.setattr("registry.begin_source_poll_lease",
                        lambda _connection, **kwargs: {"status": "leased"})

    def finish(_connection, **kwargs):
        touched.append(("finish-lease", kwargs["outcome"]))
        return {"status": "committed"}

    monkeypatch.setattr("registry.finish_source_poll_lease", finish)

    @contextmanager
    def news_connect():
        yield object()
        touched.append("news-commit")

    def poll(**kwargs):
        assert kwargs["activation_reader"]() == activation
        assert callable(kwargs["poll_lease_begin"])
        assert kwargs["poll_lease_begin"](
            instance_id="news-channel", activation=activation,
            source_id="source-one", poll_id="poll-1",
        )["status"] == "leased"
        with kwargs["activation_fence"]() as fenced:
            assert fenced == activation
        touched.append(("poll", kwargs["source_id"]))
        return {"status": "success", "source_id": kwargs["source_id"],
                "_lease_outcome": "success", "_lease_poll_id": "poll-1"}

    outcomes = run_cycle(
        instance_id="news-channel",
        control_connect=lambda: nullcontext(object()),
        news_connect=news_connect,
        http_factory=HTTP, raw_store=object(), source_root=Path("."),
        authorization_loader=loader, poll=poll,
    )
    assert outcomes == [{"status": "success", "source_id": "source-one"}]
    assert touched == [("authorization", "news-channel"),
                       ("authorization", "news-channel"),
                       ("fence", "news-channel"),
                       ("poll", "source-one"), "news-commit",
                       ("finish-lease", "success"), "http-closed"]


def test_poll_runner_keeps_lease_if_news_connection_commit_is_unknown(monkeypatch):
    activation = {"state": "polling", "source_ids": ["source-one"]}
    touched = []

    class HTTP:
        def close(self):
            touched.append("http-closed")

    @contextmanager
    def broken_news_connection():
        yield object()
        raise RuntimeError("synthetic NEWS commit unknown")

    monkeypatch.setattr("registry.begin_source_poll_lease",
                        lambda _connection, **_kwargs: {"status": "leased"})
    monkeypatch.setattr("registry.finish_source_poll_lease",
                        lambda *_args, **_kwargs: pytest.fail("unknown NEWS commit cannot close lease"))

    def poll(**kwargs):
        assert kwargs["poll_lease_begin"](
            instance_id="news-channel", activation=activation,
            source_id="source-one", poll_id="poll-1",
        )["status"] == "leased"
        return {"status": "success", "_lease_outcome": "success", "_lease_poll_id": "poll-1"}

    with pytest.raises(RuntimeError, match="synthetic NEWS commit unknown"):
        run_cycle(
            instance_id="news-channel", control_connect=lambda: nullcontext(object()),
            news_connect=broken_news_connection, http_factory=HTTP, raw_store=object(),
            source_root=Path("."),
            authorization_loader=lambda _connection, _instance: (
                {"config": {}, "revision": "pinned"}, activation,
            ),
            poll=poll,
        )
    assert touched == ["http-closed"]


def test_poll_runner_uses_bounded_parallelism_and_preserves_receipt_order():
    activation = {"state": "polling", "source_ids": ["one", "two", "three", "four"]}
    lock = Lock()
    overlap = Barrier(2, timeout=3)
    active = 0
    peak = 0
    closed = []
    closed_lock = Lock()

    class HTTP:
        def close(self):
            with closed_lock:
                closed.append(True)

    def poll(**kwargs):
        nonlocal active, peak
        kwargs["activation_reader"]()
        with lock:
            active += 1
            peak = max(peak, active)
        overlap.wait()
        with lock:
            active -= 1
        return {"status": "success", "source_id": kwargs["source_id"]}

    outcomes = run_cycle(
        instance_id="news-channel",
        control_connect=lambda: nullcontext(object()),
        news_connect=lambda: nullcontext(object()),
        http_factory=HTTP,
        raw_store=object(), source_root=Path("."),
        authorization_loader=lambda connection, instance_id: (
            {"config": {"freshness": {"poll_concurrency": 2}}, "revision": "pinned"},
            activation,
        ),
        poll=poll,
    )
    assert peak == 2
    assert [outcome["source_id"] for outcome in outcomes] == activation["source_ids"]
    assert len(closed) == len(activation["source_ids"])


@pytest.mark.parametrize("instance_id,tick", [("UPPER", 30), ("valid-id", 4), ("valid-id", 301)])
def test_poll_runner_rejects_invalid_instance_or_tick(instance_id, tick):
    with pytest.raises(ValueError):
        _validate_runtime(instance_id, tick)


def test_reconcile_poll_once_uses_a_separate_fresh_control_connection(monkeypatch):
    calls = []

    class Connection:
        def __init__(self, dsn):
            self.dsn = dsn

        def __enter__(self):
            calls.append(("enter", self.dsn))
            return self

        def __exit__(self, *_args):
            calls.append(("exit", self.dsn))
            return False

    def reconcile(control, news, **kwargs):
        finisher = kwargs["finish_connection_factory"]()
        assert control.dsn == "control-dsn" and news.dsn == "news-dsn"
        assert finisher.dsn == "control-dsn" and finisher is not control
        return {"status": "hold_unknown", "mutation_performed": False}

    monkeypatch.setattr("news_poll_reconciliation.reconcile_poll_lease", reconcile)
    result = reconcile_poll_once(
        instance_id="news-channel", source_id="source-one", poll_id="f2fbd2b8-5b32-4891-bc3d-3f2778f0d849",
        control_dsn="control-dsn", news_dsn="news-dsn", connection_factory=Connection,
    )
    assert result == {"status": "hold_unknown", "mutation_performed": False}
    assert calls == [("enter", "control-dsn"), ("enter", "news-dsn"),
                     ("exit", "news-dsn"), ("exit", "control-dsn")]


@pytest.mark.parametrize("status,expected", [
    ("reconciled", 0), ("already_reconciled", 0), ("hold_unknown", 2),
    ("conflict", 3), ("finish_unknown", 4), ("unexpected", 5),
])
def test_runner_reconciliation_cli_has_structured_single_shot_exit(status, expected, monkeypatch, capsys):
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "news-channel")
    monkeypatch.setenv("EDITORIAL_POLL_TICK_SECONDS", "30")
    monkeypatch.setattr("news_poll_runner._read_secret", lambda name: name)
    monkeypatch.setattr("news_poll_runner.reconcile_poll_once", lambda **_kwargs: {"status": status})
    assert main([
        "--reconcile-poll", "source-one", "--poll-id", "f2fbd2b8-5b32-4891-bc3d-3f2778f0d849",
    ]) == expected
    output = capsys.readouterr().out
    assert json.loads(output) == {"status": status}


def test_runner_reconciliation_cli_requires_exact_poll_uuid_argument():
    with pytest.raises(SystemExit):
        main(["--reconcile-poll", "source-one"])
