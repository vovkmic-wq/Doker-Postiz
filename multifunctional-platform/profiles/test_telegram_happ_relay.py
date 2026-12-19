"""Synthetic protocol tests for the loopback Telegram-only UDS relay."""

from __future__ import annotations

import asyncio
import os

import httpx
import pytest

from telegram_happ_relay import (
    IDLE_TIMEOUT_SECONDS,
    LISTEN_HOST,
    LISTEN_PORT,
    MAX_ACTIVE_CONNECTIONS,
    MAX_HEADER_BYTES,
    RelayError,
    create_server,
    parse_connect_header,
    validate_socket_path,
)


def test_httpx_connect_header_is_accepted_and_normalized_without_forwarding_other_headers():
    header = (b"CONNECT api.telegram.org:443 HTTP/1.1\r\n"
              b"Host: api.telegram.org:443\r\nAccept: */*\r\n\r\n")
    assert parse_connect_header(header) == (
        b"CONNECT api.telegram.org:443 HTTP/1.1\r\nHost: api.telegram.org:443\r\n\r\n"
    )


@pytest.mark.parametrize("header", [
    b"CONNECT example.org:443 HTTP/1.1\r\nHost: example.org:443\r\n\r\n",
    b"CONNECT api.telegram.org:80 HTTP/1.1\r\nHost: api.telegram.org:80\r\n\r\n",
    b"GET / HTTP/1.1\r\nHost: api.telegram.org\r\n\r\n",
    b"CONNECT user@api.telegram.org:443 HTTP/1.1\r\nHost: api.telegram.org:443\r\n\r\n",
    b"CONNECT api.telegram.org:443 HTTP/1.1\r\nHost: api.telegram.org:443\r\n"
    b"Proxy-Authorization: Basic abc\r\n\r\n",
    b"CONNECT api.telegram.org:443 HTTP/1.1\r\nHost: api.telegram.org:443\r\n"
    b"Host: api.telegram.org:443\r\n\r\n",
    b"CONNECT api.telegram.org:443 HTTP/1.1\r\nHost: api.telegram.org:443\r\n"
    b"Accept: text/html\r\n\r\n",
])
def test_connect_rejects_any_non_exact_destination_or_extra_authority(header):
    with pytest.raises(RelayError):
        parse_connect_header(header)


def test_relay_listener_and_resource_limits_are_fixed():
    assert LISTEN_HOST == "127.0.0.1"
    assert LISTEN_PORT == 17809
    assert MAX_ACTIVE_CONNECTIONS == 8
    assert MAX_HEADER_BYTES == 8192
    assert IDLE_TIMEOUT_SECONDS <= 60


@pytest.mark.skipif(os.name != "posix" or not hasattr(os, "getuid"),
                    reason="UDS owner/mode and local proxy integration require Linux/POSIX")
def test_actual_httpx_connect_uses_only_the_fake_unix_upstream(tmp_path):
    async def scenario():
        socket_path = tmp_path / "proxy.sock"
        received = []

        async def fake_happ(reader, writer):
            try:
                received.append(await reader.readuntil(b"\r\n\r\n"))
                writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        upstream = await asyncio.start_unix_server(fake_happ, path=str(socket_path))
        os.chmod(socket_path, 0o600)
        validate_socket_path(socket_path, expected_uid=os.getuid())
        relay = await create_server(socket_path=socket_path, port=0)
        address = relay.sockets[0].getsockname()
        assert address[0] == "127.0.0.1"

        def issue_local_proxy_request():
            with httpx.Client(proxy=f"http://127.0.0.1:{address[1]}", trust_env=False,
                              timeout=3) as client:
                with pytest.raises(httpx.ProxyError):
                    client.get("https://api.telegram.org/")

        try:
            await asyncio.wait_for(asyncio.to_thread(issue_local_proxy_request), timeout=6)
            assert received == [
                b"CONNECT api.telegram.org:443 HTTP/1.1\r\n"
                b"Host: api.telegram.org:443\r\n\r\n"
            ]
        finally:
            relay.close()
            upstream.close()
            await relay.wait_closed()
            await upstream.wait_closed()

    asyncio.run(scenario())


@pytest.mark.skipif(os.name != "posix", reason="Unix socket filesystem contract requires POSIX")
def test_socket_path_requires_real_uid_owned_mode_0600_socket(tmp_path):
    socket_path = tmp_path / "proxy.sock"

    async def create_socket():
        server = await asyncio.start_unix_server(lambda _r, _w: None, path=str(socket_path))
        os.chmod(socket_path, 0o600)
        return server

    server = asyncio.run(create_socket())
    try:
        validate_socket_path(socket_path, expected_uid=socket_path.stat().st_uid)
        socket_path.chmod(0o644)
        with pytest.raises(RelayError, match="HAPP_RELAY_SOCKET_UNSAFE"):
            validate_socket_path(socket_path, expected_uid=socket_path.stat().st_uid)
    finally:
        server.close()
        asyncio.run(server.wait_closed())
