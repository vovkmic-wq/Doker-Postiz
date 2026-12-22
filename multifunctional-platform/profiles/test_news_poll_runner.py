"""Container-cycle tests using synthetic authorization and source dependencies."""

from contextlib import contextmanager, nullcontext
import hashlib
import json
from pathlib import Path
from threading import Barrier, Lock

import pytest

from news_poll_runner import _source_http, _validate_runtime, main, reconcile_poll_once, run_cycle


def test_relay_tls_only_for_requested_route(monkeypatch):
    import gc
    import weakref
    import httpx
    import news_poll_runner as runner
    from max_postiz_agent.config import AgentError

    opened = []

    def transport(**kwargs):
        opened.append(kwargs["uds"])
        return httpx.MockTransport(lambda request: httpx.Response(200, content=b"ok"))

    monkeypatch.setattr(httpx, "HTTPTransport", transport)
    url = "https://feed.example.org/rss"
    route = dict(host="feed.example.org", urls={url}, address="93.184.216.34", socket_path="/run/first")
    monkeypatch.setattr(runner, "_parse_relay_policy", lambda _: [
        dict(route, fallback=dict(route, socket_path="/run/second")),
    ])
    for _ in range(66):
        runner._RelaySourceRoutes(b"policy").close()
    client = runner._RelaySourceRoutes(b"policy")
    with pytest.raises(AgentError):
        client.get(url + "?other")
    assert not opened
    enabled = gc.isenabled()
    gc.disable()
    try:
        ref = weakref.ref(client.relays[0])
        assert client.get(url)[1] == client.get(url)[1] == b"ok"
        assert opened == ["/run/first"]
        client.close()
        with pytest.raises(AgentError, match="NEWS_SOURCE_RELAY_URL_DENIED"):
            client.get(url)
        assert opened == ["/run/first"]
        del client
        assert ref() is None
    finally:
        if enabled:
            gc.enable()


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
    policy_bytes = json.dumps(configs[layout]).encode("utf-8")
    policy_path.write_bytes(policy_bytes)
    monkeypatch.setenv("EDITORIAL_SOURCE_HTTPS_RELAY_CONFIG_FILE", str(policy_path))
    monkeypatch.setenv("EDITORIAL_SOURCE_HTTPS_RELAY_POLICY_SHA256", hashlib.sha256(policy_bytes).hexdigest())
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


@pytest.mark.parametrize("pin", [None, "not-a-sha256", "0" * 64])
def test_source_relay_fails_closed_when_runtime_policy_pin_is_missing_or_wrong(
    tmp_path, monkeypatch, pin,
):
    import news_poll_runner

    policy_path = tmp_path / "policy.json"
    policy_bytes = b'{"routes": []}'
    policy_path.write_bytes(policy_bytes)
    monkeypatch.setenv("EDITORIAL_SOURCE_HTTPS_RELAY_CONFIG_FILE", str(policy_path))
    if pin is None:
        monkeypatch.delenv("EDITORIAL_SOURCE_HTTPS_RELAY_POLICY_SHA256", raising=False)
        expected_error = "NEWS_SOURCE_RELAY_POLICY_PIN_INVALID"
    else:
        monkeypatch.setenv("EDITORIAL_SOURCE_HTTPS_RELAY_POLICY_SHA256", pin)
        expected_error = (
            "NEWS_SOURCE_RELAY_POLICY_PIN_INVALID" if pin == "not-a-sha256"
            else "NEWS_SOURCE_RELAY_POLICY_SHA256_MISMATCH"
        )

    with pytest.raises(RuntimeError, match=expected_error):
        news_poll_runner._read_pinned_relay_policy()


def test_relay_policy_sha_is_checked_before_healthcheck(monkeypatch, tmp_path):
    import news_poll_runner

    policy_path = tmp_path / "policy.json"
    policy_path.write_bytes(b'{"routes": []}')
    monkeypatch.setenv("EDITORIAL_SOURCE_HTTPS_RELAY_CONFIG_FILE", str(policy_path))
    monkeypatch.setenv("EDITORIAL_SOURCE_HTTPS_RELAY_POLICY_SHA256", "0" * 64)
    monkeypatch.setattr(news_poll_runner, "_pinned_runtime", lambda: None)
    issuer_calls = []
    monkeypatch.setattr("news_poll_admission_client.issuer_ready", lambda *_args, **_kwargs: issuer_calls.append(1))

    assert news_poll_runner.main(["--healthcheck"]) == 1
    assert issuer_calls == []


@pytest.mark.parametrize("policy_bytes", [
    b"{not-json",
    b'{"routes": []}',
    b'{"socket":"/tmp/source.sock","address":"192.0.2.1","urls":["https://feed.example.org/rss"]}',
])
def test_healthcheck_rejects_hash_pinned_invalid_relay_policy(monkeypatch, tmp_path, policy_bytes):
    import news_poll_runner

    policy_path = tmp_path / "policy.json"
    policy_path.write_bytes(policy_bytes)
    monkeypatch.setenv("EDITORIAL_SOURCE_HTTPS_RELAY_CONFIG_FILE", str(policy_path))
    monkeypatch.setenv("EDITORIAL_SOURCE_HTTPS_RELAY_POLICY_SHA256", hashlib.sha256(policy_bytes).hexdigest())
    monkeypatch.setattr(news_poll_runner, "_pinned_runtime", lambda: None)
    issuer_calls = []
    monkeypatch.setattr("news_poll_admission_client.issuer_ready", lambda *_args, **_kwargs: issuer_calls.append(1))

    assert news_poll_runner.main(["--healthcheck"]) == 1
    assert issuer_calls == []


def test_relay_policy_startup_rejects_a_sha_pin_without_policy_file(monkeypatch):
    import news_poll_runner

    monkeypatch.delenv("EDITORIAL_SOURCE_HTTPS_RELAY_CONFIG_FILE", raising=False)
    monkeypatch.setenv("EDITORIAL_SOURCE_HTTPS_RELAY_POLICY_SHA256", "0" * 64)
    with pytest.raises(RuntimeError, match="NEWS_SOURCE_RELAY_POLICY_PATH_MISSING"):
        news_poll_runner._validate_relay_policy_at_startup()
    with pytest.raises(RuntimeError, match="NEWS_SOURCE_RELAY_POLICY_PATH_MISSING"):
        news_poll_runner._source_http()


def test_poll_runner_leaves_paused_instance_idle():
    touched = []
    outcomes = run_cycle(
        instance_id="news-channel",
        control_connect=lambda: nullcontext(object()),
        news_connect=lambda: touched.append("news") or nullcontext(object()),
        http_factory=lambda: touched.append("http"),
        raw_store=object(), source_root=Path("."),
        launch_max_concurrency=1,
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
        authorization_loader=loader, poll=poll, launch_max_concurrency=1,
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
            launch_max_concurrency=1,
            authorization_loader=lambda _connection, _instance: (
                {"config": {}, "revision": "pinned"}, activation,
            ),
            poll=poll,
        )
    assert touched == ["http-closed"]


def test_http_runner_ignores_dedicated_inbox_sources():
    sources = [{"kind": kind, "source_id": kind} for kind in ("telegram", "rss", "max")]
    activation = {"state": "polling", "source_ids": ["telegram", "rss", "max"]}

    class HTTP:
        def close(self):
            pass

    outcomes = run_cycle(
        instance_id="news-channel", control_connect=lambda: nullcontext(object()),
        news_connect=lambda: nullcontext(object()), http_factory=HTTP,
        raw_store=object(), source_root=Path("."), launch_max_concurrency=1,
        authorization_loader=lambda *_: ({"config": {"sources": sources}}, activation),
        poll=lambda **kw: {"status": "success", "source_id": kw["source_id"]},
    )
    assert outcomes == [{"status": "success", "source_id": "rss"}]
    assert activation["source_ids"] == ["telegram", "rss", "max"]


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
        poll=poll, launch_max_concurrency=2,
    )
    assert peak == 2
    assert [outcome["source_id"] for outcome in outcomes] == activation["source_ids"]
    assert len(closed) == len(activation["source_ids"])


@pytest.mark.parametrize("instance_id,tick", [("UPPER", 30), ("valid-id", 4), ("valid-id", 301)])
def test_poll_runner_rejects_invalid_instance_or_tick(instance_id, tick):
    with pytest.raises(ValueError):
        _validate_runtime(instance_id, tick, 1)


def test_poll_runner_rejects_profile_concurrency_above_launch_lock():
    activation = {"state": "polling", "source_ids": ["one"]}
    with pytest.raises(ValueError, match="NEWS_POLL_CONCURRENCY_INVALID"):
        run_cycle(
            instance_id="news-channel", control_connect=lambda: nullcontext(object()),
            news_connect=lambda: nullcontext(object()), http_factory=lambda: object(),
            raw_store=object(), source_root=Path("."), launch_max_concurrency=1,
            authorization_loader=lambda *_: (
                {"config": {"freshness": {"poll_concurrency": 2}}, "revision": "pinned"}, activation,
            ), poll=lambda **_: pytest.fail("over-cap profile must not poll"),
        )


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
    monkeypatch.setenv("EDITORIAL_POLL_MAX_CONCURRENCY", "1")
    monkeypatch.setattr("news_poll_runner._read_secret", lambda name: name)
    monkeypatch.setattr("news_poll_runner.reconcile_poll_once", lambda **_kwargs: {"status": status})
    assert main([
        "--reconcile-poll", "source-one", "--poll-id", "f2fbd2b8-5b32-4891-bc3d-3f2778f0d849",
    ]) == expected
    output = capsys.readouterr().out
    assert json.loads(output) == {"status": status}


def test_max_route_requires_pinned_opt_in_and_current_exact_preview(tmp_path, monkeypatch):
    import httpx
    import news_poll_runner as runner
    from max_postiz_agent.config import AgentError

    sock = tmp_path.resolve() / "max.sock"
    sock.touch()
    monkeypatch.setattr(runner.stat, "S_ISSOCK", lambda mode: True)
    root = "https://max.ru/daily"
    policy = {"socket": str(sock), "address": "192.0.0.9", "urls": [root]}
    detail = root + "/ABC123"
    calls = []

    def fetch(request):
        calls.append("https://" + request.headers["host"] + request.url.raw_path.decode())
        assert request.headers["host"] == "max.ru"
        if calls[-1] == root:
            post = "ABC123" if calls.count(root) == 1 else "DEF456"
            body = (f'<div class="channel-posts__item"><a class="channel-post" href="{root}/{post}">'
                    '<time datetime="2026-12-17T20:15:00Z"></time>'
                    '<p class="channel-post__content">News...</p></a></div>')
            return httpx.Response(200, text=body)
        return httpx.Response(404 if calls[-1].endswith("DEF456") else 200, text="detail")

    monkeypatch.setattr(httpx, "HTTPTransport", lambda **kw: httpx.MockTransport(fetch))
    for opt in (False, True):
        calls.clear()
        if opt:
            policy["max_preview_links"] = True
        client = runner._RelaySourceRoutes(json.dumps(policy).encode())
        try:
            with pytest.raises(AgentError, match="NEWS_SOURCE_RELAY_URL_DENIED"):
                client.get(detail)
            client.get(root)
            for url in (root + "/DEF456", detail + "?x", detail + "/more",
                        "https://max.ru/other/ABC123", "https://max.ru/daily/%41BC123"):
                with pytest.raises(AgentError, match="NEWS_SOURCE_RELAY_URL_DENIED"):
                    client.get(url)
            assert calls == [root]
            if opt:
                assert client.get(detail)[1] == b"detail"
            else:
                with pytest.raises(AgentError, match="NEWS_SOURCE_RELAY_URL_DENIED"):
                    client.get(detail)
            client.get(root)
            with pytest.raises(AgentError, match="NEWS_SOURCE_RELAY_URL_DENIED"):
                client.get(detail)
            if opt:
                with pytest.raises(AgentError, match="SOURCE_HTTP_404"):
                    client.get(root + "/DEF456")
        finally:
            client.close()
    for invalid in ({"max_preview_links": 1}, {"urls": ["https://t.me/s/daily"]},
                    {"urls": [detail]}, {"urls": [root + "?x"]}):
        with pytest.raises(ValueError, match="NEWS_SOURCE_RELAY_CONFIG_INVALID"):
            runner._parse_relay_policy(json.dumps({**policy, **invalid}).encode())


def test_runner_reconciliation_cli_requires_exact_poll_uuid_argument():
    with pytest.raises(SystemExit):
        main(["--reconcile-poll", "source-one"])


@pytest.mark.parametrize("status", [503, 403, 401, 429, 404, 302, 200, 502])
def test_pinned_fallback_only_for_technical_failures(tmp_path, monkeypatch, status):
    import httpx
    import news_poll_runner as runner
    from max_postiz_agent.config import AgentError

    url = "https://feed.example.org/rss"
    sockets = [tmp_path.resolve() / name for name in ("a.sock", "b.sock")]
    for path in sockets:
        path.touch()
    policy = {"socket": str(sockets[0]), "address": "192.0.0.9", "urls": [url],
              "fallback": {"socket": str(sockets[1]), "address": "192.0.0.10"}}
    monkeypatch.setattr(runner.stat, "S_ISSOCK", lambda mode: True)
    calls = []

    def transport(**kwargs):
        def fetch(request):
            calls.append(kwargs["uds"])
            assert request.headers["host"] == "feed.example.org"
            assert request.url.path == "/rss"
            if kwargs["uds"] == str(sockets[1]):
                return httpx.Response(200, content=b"feed")
            return httpx.Response(status, content=b"<title>captcha",
                                  headers={"Retry-After": "60"} if status == 502 else {})
        return httpx.MockTransport(fetch)

    monkeypatch.setattr(httpx, "HTTPTransport", transport)
    client = runner._RelaySourceRoutes(json.dumps(policy).encode())
    try:
        if status == 503:
            assert client.get(url)[1] == b"feed"
        else:
            with pytest.raises(AgentError):
                client.get(url)
        assert calls == list(map(str, sockets[:2 if status == 503 else 1]))
    finally:
        client.close()


@pytest.mark.parametrize(("html", "code"), [
    (b"<title>Forbidden</title>CAPTCHA in ordinary prose", "SOURCE_HTTP_403"),
    (b'<iframe src="https://example.test/recaptcha"></iframe>', "SOURCE_CAPTCHA_REQUIRED"),
    (b'<div class="h-captcha"></div>', "SOURCE_CAPTCHA_REQUIRED"),
    (b'<input name="cf-turnstile-response">', "SOURCE_CAPTCHA_REQUIRED"),
    (b'<input type="password">', "SOURCE_AUTH_REQUIRED"),
    (b'<div class="paywall"></div>', "SOURCE_PAYWALL_SUSPECTED"),
    (b'<script type="application/ld+json">{"isAccessibleForFree":false}</script>',
     "SOURCE_PAYWALL_SUSPECTED"),
    (b'<div id="challenge-running"></div>', "SOURCE_CHALLENGE_UNRESOLVED"),
    pytest.param(b"X" * 262145, "SOURCE_PAGE_TOO_LARGE", id="oversized"),
])
def test_classifies_403_without_retrying_restricted_pages(monkeypatch, tmp_path, html, code):
    import httpx
    import news_poll_runner as runner
    from max_postiz_agent.config import AgentError

    paths = [tmp_path.resolve() / name for name in ("one", "two")]
    for path in paths:
        path.touch()
    url = "https://feed.example.org/rss"
    policy = {"socket": str(paths[0]), "address": "192.0.0.9", "urls": [url],
              "fallback": {"socket": str(paths[1]), "address": "192.0.0.10"}}
    monkeypatch.setattr(runner.stat, "S_ISSOCK", lambda mode: True)
    calls = []

    def transport(**kwargs):
        def fetch(request):
            calls.append(kwargs["uds"])
            assert request.headers["accept-encoding"] == "identity"
            return httpx.Response(403, stream=httpx.ByteStream(html))
        return httpx.MockTransport(fetch)

    monkeypatch.setattr(httpx, "HTTPTransport", transport)
    client = runner._RelaySourceRoutes(json.dumps(policy).encode())
    try:
        with pytest.raises(AgentError) as error:
            client.get(url)
        assert error.value.code == code
        assert calls == [str(paths[0])]
    finally:
        client.close()


@pytest.mark.parametrize("locked, rows, expected", [
    (False, [("old",)], "worker_active"),
    (True, [], "no_unique_lease"),
    (True, [("old",), ("other",)], "no_unique_lease"),
    (True, [("old",)], "reconciled"),
])
def test_busy_only_reconciles_one_durable_poll(monkeypatch, locked, rows, expected):
    calls = []

    class Control:
        def execute(self, query, args):
            assert "state='active'" in query and args == ("news-channel", "one")
            return self

        def fetchall(self):
            return rows

    def lock(db, **kw):
        calls.append("lock" if kw["acquire"] else "unlock")
        return locked

    def reconcile(control, news, **kw):
        assert kw["poll_id"] == "old" and kw["source_id"] == "one"
        calls.append("reconcile")
        return {"status": "reconciled", "reason": "lease_finish_confirmed"}

    def poll(**kwargs):
        calls.append("poll")
        return {"status": "storage_blocked", "source_id": "one", "error_code": "source_busy"}

    monkeypatch.setattr("news_poll_worker._poll_lock", lock)
    monkeypatch.setattr("news_poll_reconciliation.reconcile_poll_lease", reconcile)
    result, = run_cycle(
        instance_id="news-channel", launch_max_concurrency=1, control_connect=lambda: nullcontext(Control()),
        news_connect=lambda: nullcontext(object()), http_factory=lambda: type("HTTP", (), {"close": lambda self: None})(),
        raw_store=object(), source_root=Path("."), poll=poll,
        authorization_loader=lambda *_: ({"config": {}, "revision": "pinned"},
                                         {"state": "polling", "source_ids": ["one"]}),
    )
    assert result["reconciliation"]["status"] == expected
    assert result["status"] == "storage_blocked"
    assert calls == ["poll", "lock"] + (["reconcile"] if expected == "reconciled" else []) + (["unlock"] if locked else [])
