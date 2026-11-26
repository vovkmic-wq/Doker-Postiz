"""One-shot safe bootstrap for an isolated 0.15.28 application database."""

from __future__ import annotations

import os
from pathlib import Path

from profiles_api_entry import build_core, validate_database_dsn


def main() -> int:
    root = Path(os.environ["EDITORIAL_ROOT"])
    database_name = os.environ["EDITORIAL_DATABASE_NAME"]
    dsn = Path(os.environ["EDITORIAL_DATABASE_URL_FILE"]).read_text(encoding="utf-8").strip()
    if not dsn or "\n" in dsn or "\r" in dsn:
        raise ValueError("EDITORIAL_DATABASE_SECRET_INVALID")
    validate_database_dsn(dsn, expected_db=database_name, expected_host="postgres")
    core = build_core(root, database_url=dsn, initialize=True)
    try:
        from max_postiz_agent.article_cycle import HourlyArticleCycle
        from max_postiz_agent.server_state import DatabaseArticleLedger, ServerState

        ServerState(core).initialize()
        DatabaseArticleLedger(HourlyArticleCycle(core)).migrate()
    finally:
        core.close()
    print("EDITORIAL_INSTANCE_DATABASE_READY")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
