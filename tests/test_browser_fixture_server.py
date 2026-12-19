"""The real listening fixture remains bound; only collisions are retried."""

import errno
from http.server import BaseHTTPRequestHandler

import pytest

import browser_fixture_server as fixture_server


def test_bound_socket_is_retained_and_collision_chooses_another_port(monkeypatch):
    first = fixture_server.browser_fixture_server(BaseHTTPRequestHandler)
    monkeypatch.setattr(fixture_server.secrets, "randbelow", lambda limit: first.server_port - 55000)
    try:
        second = fixture_server.browser_fixture_server(BaseHTTPRequestHandler)
        try:
            assert 55000 <= first.server_port <= 65535
            assert 55000 <= second.server_port <= 65535
            assert first.server_port != second.server_port
            assert first.socket.fileno() >= 0
            assert first.allow_reuse_address is first.allow_reuse_port is False
            assert second.socket.getsockname() == ("127.0.0.1", second.server_port)
        finally:
            second.server_close()
    finally:
        first.server_close()


@pytest.mark.parametrize("error_code", [errno.EACCES, errno.EADDRNOTAVAIL])
def test_other_bind_errors_are_not_retried(monkeypatch, error_code):
    calls = []

    def fail(address, handler):
        calls.append(address)
        raise OSError(error_code, "fixture bind error")

    monkeypatch.setattr(fixture_server, "_ExclusiveFixtureServer", fail)
    with pytest.raises(OSError) as caught:
        fixture_server.browser_fixture_server(BaseHTTPRequestHandler)
    assert caught.value.errno == error_code
    assert len(calls) == 1


def test_collision_retries_are_bounded_and_wrap_within_safe_range(monkeypatch):
    addresses = []

    def occupied(address, handler):
        addresses.append(address)
        raise OSError(errno.EADDRINUSE, "fixture port occupied")

    monkeypatch.setattr(fixture_server, "_ExclusiveFixtureServer", occupied)
    monkeypatch.setattr(fixture_server.secrets, "randbelow", lambda limit: limit - 1)
    with pytest.raises(RuntimeError, match="after 512 binds"):
        fixture_server.browser_fixture_server(BaseHTTPRequestHandler)
    assert len(addresses) == len(set(addresses)) == 512
    assert all(address[0] == "127.0.0.1" and 55000 <= address[1] <= 65535
               for address in addresses)


def test_dynamic_reserved_block_is_skipped(monkeypatch):
    calls = []
    start = 62424 - 55000

    class FakeServer:
        def __init__(self, address, _handler):
            calls.append(address[1])
            if 62424 <= address[1] <= 62623:
                error = OSError(errno.EACCES, "reserved by host")
                error.winerror = 10013
                raise error
            self.server_port = address[1]

    monkeypatch.setattr(fixture_server, "_ExclusiveFixtureServer", FakeServer)
    monkeypatch.setattr(fixture_server.secrets, "randbelow", lambda _limit: start)
    server = fixture_server.browser_fixture_server(BaseHTTPRequestHandler)
    assert server.server_port == 62624
    assert len(calls) == 201
