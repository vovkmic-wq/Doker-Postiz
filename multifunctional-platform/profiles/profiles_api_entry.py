"""API-only adapter that extends the existing 0.15.28 Postiz API app."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.routing import APIRoute

from profiles_api import attach_profile_api


def validate_control_dsn(dsn: str, *, expected_db: str | None, expected_host: str | None) -> None:
    """Refuse a DSN that crosses the Compose instance boundary."""
    from psycopg.conninfo import conninfo_to_dict

    parsed = conninfo_to_dict(dsn)
    if expected_db and parsed.get("dbname") != expected_db:
        raise ValueError("PROFILE_CONTROL_DATABASE_NAME_MISMATCH")
    if expected_host and parsed.get("host") != expected_host:
        raise ValueError("PROFILE_CONTROL_DATABASE_HOST_MISMATCH")


def owner_dependency_for(app: FastAPI):
    """Reuse the exact owner auth dependency already mounted by 0.15.28."""
    routes = [route for route in app.routes
              if isinstance(route, APIRoute) and route.path == "/internal/editorial/state"]
    if len(routes) != 1:
        raise RuntimeError("POSTIZ_OWNER_ROUTE_NOT_FOUND")
    owners = [dependency.call for dependency in routes[0].dependant.dependencies
              if getattr(dependency.call, "__name__", None) == "owner"]
    if len(owners) != 1:
        raise RuntimeError("POSTIZ_OWNER_DEPENDENCY_NOT_UNIQUE")
    return owners[0]


def create_app(core, *, control_connection_factory, store=None) -> FastAPI:
    """Extend existing internal API while keeping its auth and API-only behavior."""
    from max_postiz_agent.server_api import editorial_app

    app = editorial_app(core, store)
    attach_profile_api(app, connection_factory=control_connection_factory,
                       owner_dependency=owner_dependency_for(app))
    return app


def build_core(root: Path):
    """Use the existing 0.15.28 non-activating, no-migration service builder."""
    from max_postiz_agent.server_cli import build

    return build(root.resolve(strict=True), activate=False, initialize=False)


def main() -> int:
    import psycopg
    import uvicorn
    from max_postiz_agent.server_state import ServerState

    root = Path(os.environ["EDITORIAL_ROOT"])
    secret_path = Path(os.environ["PROFILE_CONTROL_DATABASE_URL_FILE"])
    dsn = secret_path.read_text(encoding="utf-8").strip()
    if not dsn or "\n" in dsn or "\r" in dsn:
        raise ValueError("PROFILE_CONTROL_DATABASE_SECRET_INVALID")
    validate_control_dsn(dsn, expected_db=os.environ.get("PROFILE_CONTROL_DATABASE_NAME"),
                         expected_host=os.environ.get("PROFILE_CONTROL_DATABASE_HOST"))
    host = os.environ.get("PROFILE_API_HOST", "127.0.0.1")
    port = int(os.environ.get("PROFILE_API_PORT", "18092"))
    if not 1024 <= port <= 65535:
        raise ValueError("PROFILE_API_PORT_INVALID")
    core = build_core(root)
    try:
        store = ServerState(core)
        store.read()
        app = create_app(core, store=store, control_connection_factory=lambda: psycopg.connect(dsn))
        uvicorn.run(app, host=host, port=port, access_log=False, log_level="warning")
    finally:
        core.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
