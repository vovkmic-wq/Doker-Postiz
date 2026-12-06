"""Loopback-only HTTP CONNECT relay to the pinned VM113 Telegram Unix socket."""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
import stat
import sys


LISTEN_HOST = "127.0.0.1"
LISTEN_PORT = 17809
UPSTREAM_SOCKET = Path("/run/happ-telegram/proxy.sock")
ALLOWED_AUTHORITY = b"api.telegram.org:443"
MAX_HEADER_BYTES = 8192
MAX_ACTIVE_CONNECTIONS = 8
ACCEPT_BACKLOG = 16
HEADER_TIMEOUT_SECONDS = 5
CONNECT_TIMEOUT_SECONDS = 8
IDLE_TIMEOUT_SECONDS = 60
WRITE_TIMEOUT_SECONDS = 5
CLOSE_TIMEOUT_SECONDS = 2
READ_CHUNK_BYTES = 65536


class RelayError(Exception):
    """Safe protocol failure; callers must not log request content."""


def validate_socket_path(path: Path = UPSTREAM_SOCKET, *, expected_uid: int | None = None) -> None:
    """Fail closed unless the mounted path is the expected private UDS."""
    path = Path(path)
    directory = path.parent
    try:
        directory_stat = directory.lstat()
        socket_stat = path.lstat()
    except OSError:
        raise RelayError("HAPP_RELAY_SOCKET_UNAVAILABLE") from None
    if (stat.S_ISLNK(directory_stat.st_mode) or not stat.S_ISDIR(directory_stat.st_mode)
            or stat.S_ISLNK(socket_stat.st_mode) or not stat.S_ISSOCK(socket_stat.st_mode)
            or stat.S_IMODE(socket_stat.st_mode) != 0o600):
        raise RelayError("HAPP_RELAY_SOCKET_UNSAFE")
    uid = os.getuid() if expected_uid is None and hasattr(os, "getuid") else expected_uid
    if uid is None or socket_stat.st_uid != uid:
        raise RelayError("HAPP_RELAY_SOCKET_OWNER_MISMATCH")


def parse_connect_header(raw: bytes) -> bytes:
    """Accept only a bounded, header-only CONNECT to Telegram's exact origin."""
    if not isinstance(raw, bytes) or len(raw) > MAX_HEADER_BYTES or not raw.endswith(b"\r\n\r\n"):
        raise RelayError("HAPP_RELAY_REQUEST_INVALID")
    try:
        lines = raw[:-4].split(b"\r\n")
        request = lines[0].split(b" ")
        if (len(request) != 3 or request[0] != b"CONNECT"
                or request[1] != ALLOWED_AUTHORITY or request[2] not in {b"HTTP/1.0", b"HTTP/1.1"}):
            raise RelayError("HAPP_RELAY_DESTINATION_DENIED")
        seen_host = seen_accept = False
        for line in lines[1:]:
            if not line or line[:1] in {b" ", b"\t"} or b":" not in line:
                raise RelayError("HAPP_RELAY_REQUEST_INVALID")
            name, value = line.split(b":", 1)
            lowered = name.lower()
            if lowered == b"host" and not seen_host and value.strip() == ALLOWED_AUTHORITY:
                seen_host = True
                continue
            if lowered == b"accept" and not seen_accept and value.strip() == b"*/*":
                seen_accept = True
                continue
            else:
                raise RelayError("HAPP_RELAY_REQUEST_INVALID")
        if not seen_host:
            raise RelayError("HAPP_RELAY_REQUEST_INVALID")
    except (IndexError, UnicodeError):
        raise RelayError("HAPP_RELAY_REQUEST_INVALID") from None
    return b"CONNECT api.telegram.org:443 HTTP/1.1\r\nHost: api.telegram.org:443\r\n\r\n"


async def _read_header(reader: asyncio.StreamReader, *, timeout: float) -> bytes:
    try:
        raw = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout)
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError):
        raise RelayError("HAPP_RELAY_HEADER_TIMEOUT_OR_INVALID") from None
    if len(raw) > MAX_HEADER_BYTES:
        raise RelayError("HAPP_RELAY_HEADER_TOO_LARGE")
    return raw


async def _copy(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    while True:
        try:
            payload = await asyncio.wait_for(reader.read(READ_CHUNK_BYTES), IDLE_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            raise RelayError("HAPP_RELAY_IDLE_TIMEOUT") from None
        if not payload:
            try:
                writer.write_eof()
                await asyncio.wait_for(writer.drain(), WRITE_TIMEOUT_SECONDS)
            except (AttributeError, OSError, RuntimeError):
                pass
            return
        writer.write(payload)
        try:
            await asyncio.wait_for(writer.drain(), WRITE_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            raise RelayError("HAPP_RELAY_WRITE_TIMEOUT") from None


async def _close_writer(writer: asyncio.StreamWriter) -> None:
    if writer.is_closing():
        return
    writer.close()
    try:
        await asyncio.wait_for(writer.wait_closed(), CLOSE_TIMEOUT_SECONDS)
    except (OSError, asyncio.TimeoutError):
        pass


async def _handle_client(client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter,
                         *, socket_path: Path, semaphore: asyncio.Semaphore) -> None:
    upstream_writer = None
    tunnel_established = False
    if semaphore.locked():
        await _close_writer(client_writer)
        return
    await semaphore.acquire()
    try:
        request = parse_connect_header(await _read_header(client_reader, timeout=HEADER_TIMEOUT_SECONDS))
        try:
            upstream_reader, upstream_writer = await asyncio.wait_for(
                asyncio.open_unix_connection(str(socket_path), limit=MAX_HEADER_BYTES),
                CONNECT_TIMEOUT_SECONDS,
            )
        except (OSError, asyncio.TimeoutError):
            raise RelayError("HAPP_RELAY_UPSTREAM_UNAVAILABLE") from None
        upstream_writer.write(request)
        try:
            await asyncio.wait_for(upstream_writer.drain(), WRITE_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            raise RelayError("HAPP_RELAY_WRITE_TIMEOUT") from None
        response = await _read_header(upstream_reader, timeout=CONNECT_TIMEOUT_SECONDS)
        first_line = response.split(b"\r\n", 1)[0].split(b" ", 2)
        if (len(first_line) != 3 or first_line[0] not in {b"HTTP/1.0", b"HTTP/1.1"}
                or len(first_line[1]) != 3 or not first_line[1].isdigit()):
            raise RelayError("HAPP_RELAY_UPSTREAM_RESPONSE_INVALID")
        if first_line[1] != b"200":
            client_writer.write(response)
            await asyncio.wait_for(client_writer.drain(), WRITE_TIMEOUT_SECONDS)
            return
        client_writer.write(response)
        await asyncio.wait_for(client_writer.drain(), WRITE_TIMEOUT_SECONDS)
        tunnel_established = True
        outbound = asyncio.create_task(_copy(client_reader, upstream_writer))
        inbound = asyncio.create_task(_copy(upstream_reader, client_writer))
        tasks = {outbound, inbound}
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    except RelayError as exc:
        if not tunnel_established and not client_writer.is_closing():
            status = b"403 Forbidden" if exc.args and exc.args[0] == "HAPP_RELAY_DESTINATION_DENIED" else b"400 Bad Request"
            client_writer.write(b"HTTP/1.1 " + status + b"\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
            try:
                await asyncio.wait_for(client_writer.drain(), WRITE_TIMEOUT_SECONDS)
            except (OSError, asyncio.TimeoutError):
                pass
    except (ConnectionError, OSError, asyncio.TimeoutError, asyncio.CancelledError):
        pass
    finally:
        semaphore.release()
        for writer in (upstream_writer, client_writer):
            if writer is not None:
                await _close_writer(writer)


async def create_server(*, socket_path: Path = UPSTREAM_SOCKET, port: int = LISTEN_PORT):
    """Create the fixed loopback listener; port override exists only for tests."""
    validate_socket_path(socket_path)
    semaphore = asyncio.Semaphore(MAX_ACTIVE_CONNECTIONS)

    async def client_handler(reader, writer):
        await _handle_client(reader, writer, socket_path=socket_path, semaphore=semaphore)

    return await asyncio.start_server(
        client_handler, LISTEN_HOST, port, limit=MAX_HEADER_BYTES,
        backlog=ACCEPT_BACKLOG,
    )


async def serve(*, socket_path: Path = UPSTREAM_SOCKET, port: int = LISTEN_PORT) -> None:
    """Serve the fixed loopback endpoint; port override exists only for tests."""
    server = await create_server(socket_path=socket_path, port=port)
    async with server:
        await server.serve_forever()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    try:
        import max_postiz_agent
        from importlib.metadata import version

        if max_postiz_agent.__version__ != "0.15.28" or version("max-postiz-agent") != "0.15.28":
            raise RelayError("PLATFORM_BASE_VERSION_MISMATCH")
        asyncio.run(serve())
    except KeyboardInterrupt:
        return 0
    except RelayError as exc:
        print(str(exc), file=sys.stderr)
        return 78
    except Exception:
        print("HAPP_RELAY_START_FAILED", file=sys.stderr)
        return 70
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
