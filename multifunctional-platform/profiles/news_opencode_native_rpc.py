"""NEWS RU RPC-mode entrypoint; legacy loopback OpenCode remains untouched."""

from __future__ import annotations

import os
from pathlib import Path
import sys

from news_opencode_native import prepare_runtime_from_environment


def main() -> int:
    try:
        if os.environ.get("EDITORIAL_OPENCODE_TRANSPORT") != "service_dns":
            raise ValueError("NEWS_OPENCODE_TRANSPORT_INVALID")
        runtime = prepare_runtime_from_environment(rpc=True)
        if Path("/opt/opencode/serve_news_opencode.py").is_symlink():
            raise ValueError("NEWS_OPENCODE_RPC_WRAPPER_INVALID")
        os.execv("/opt/venv/bin/python", [  # noqa: S606 - exact fixed argv, no shell
            "/opt/venv/bin/python", "/opt/opencode/serve_news_opencode.py",
            "--root", str(runtime), "--binary", "/usr/local/bin/opencode",
        ])  # noqa: S606 - exact pinned wrapper and binary paths only.
    except (OSError, ValueError, KeyError):
        print("NEWS_OPENCODE_RPC_STARTUP_REJECTED", file=sys.stderr)
        return 78


if __name__ == "__main__":
    raise SystemExit(main())
