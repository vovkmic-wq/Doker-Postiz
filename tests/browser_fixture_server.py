"""Loopback HTTP fixtures on ports accepted by Chromium, with no rebind race."""

import errno
import secrets
import socket
from http.server import ThreadingHTTPServer


class _ExclusiveFixtureServer(ThreadingHTTPServer):
    allow_reuse_address = False
    allow_reuse_port = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def browser_fixture_server(handler):
    # bind(0) can select Chromium-restricted low ports on Windows. Keep the actual
    # socket bound; this high range also avoids the host's reserved 50000-50059.
    # Windows may reserve dynamic blocks outside 50000-50059 (for example a
    # Hyper-V service range). Retry enough adjacent candidates to pass a reserved
    # block while keeping a strict upper bound on setup time.
    start = secrets.randbelow(10536)
    for attempt in range(512):
        port = 55000 + (start + attempt) % 10536
        try:
            return _ExclusiveFixtureServer(("127.0.0.1", port), handler)
        except OSError as exc:
            # Windows can report an exclusive or reserved port as WSAEACCES.
            if exc.errno != errno.EADDRINUSE and getattr(exc, "winerror", None) != 10013:
                raise
    raise RuntimeError("No available browser fixture port after 512 binds")
