"""API-only adapter that extends the existing 0.15.28 Postiz API app."""

from __future__ import annotations

import os
import json
from pathlib import Path
import re

from fastapi import FastAPI
from fastapi.routing import APIRoute

from profiles_api import attach_profile_api
from registry import api_role_name, validate_database_conninfo


def validate_database_dsn(dsn: str, *, expected_db: str, expected_host: str,
                          expected_user: str = "editorial") -> None:
    """Refuse a DSN that crosses the Compose instance boundary."""
    validate_database_conninfo(
        dsn, expected_db=expected_db, expected_host=expected_host, expected_user=expected_user,
    )


def load_owner_credentials(environment: dict[str, str] | None = None) -> None:
    """Load required API owner identity/key from mounted secret files without logging values."""
    values = os.environ if environment is None else environment
    fields = (
        ("EDITORIAL_INTERNAL_KEY", "EDITORIAL_INTERNAL_KEY_FILE", 32),
        ("EDITORIAL_OWNER_USER_ID", "EDITORIAL_OWNER_USER_ID_FILE", 1),
        ("EDITORIAL_OWNER_ORGANIZATION_ID", "EDITORIAL_OWNER_ORGANIZATION_ID_FILE", 1),
    )
    for name, path_key, minimum in fields:
        secret_path = Path(values[path_key])
        value = secret_path.read_text(encoding="utf-8").strip()
        if len(value) < minimum or "\n" in value or "\r" in value:
            raise ValueError("EDITORIAL_OWNER_CREDENTIAL_INVALID")
        values[name] = value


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


def create_app(core, *, control_connection_factory, store=None,
               scope_instance_id: str | None = None, recipe_schedule_reader=None, finance_reader=None) -> FastAPI:
    """Extend existing internal API while keeping its auth and API-only behavior."""
    from max_postiz_agent.server_api import editorial_app

    app = editorial_app(core, store)
    attach_profile_api(app, connection_factory=control_connection_factory,
                       owner_dependency=owner_dependency_for(app),
                       scope_instance_id=scope_instance_id, recipe_schedule_reader=recipe_schedule_reader, finance_reader=finance_reader)
    return app


def _database_environment(root: Path) -> str:
    app = json.loads((root / "config" / "app.json").read_text(encoding="utf-8-sig"))
    for key, expected in (("state_dir", "data/state"), ("media_dir", "data/media"),
                          ("logs_dir", "data/logs")):
        if app.get(key) != expected:
            raise ValueError("EDITORIAL_INSTANCE_LAYOUT_UNSUPPORTED")
    database_env = app.get("database_url_env")
    if database_env != "DATABASE_URL":
        raise ValueError("EDITORIAL_DATABASE_ENV_INVALID")
    return database_env


def _sqlalchemy_url(dsn: str) -> str:
    """Передать проверенный libpq DSN движку агента через драйвер psycopg 3."""
    from psycopg.conninfo import conninfo_to_dict
    from sqlalchemy.engine import URL

    fields = conninfo_to_dict(dsn)
    return URL.create(
        "postgresql+psycopg", username=fields.pop("user"), password=fields.pop("password", None),
        host=fields.pop("host"), port=int(fields.pop("port", "5432")),
        database=fields.pop("dbname"), query=fields,
    ).render_as_string(hide_password=False)


def build_core(root: Path, *, database_url: str, initialize: bool = False):
    """Use only the existing 0.15.28 builder; initialization is a one-shot migration role."""
    database_env = _database_environment(root)
    from max_postiz_agent.server_cli import build

    previous = os.environ.get(database_env)
    os.environ[database_env] = _sqlalchemy_url(database_url)
    try:
        return build(root.resolve(strict=True), activate=False, initialize=initialize)
    finally:
        if previous is None:
            os.environ.pop(database_env, None)
        else:
            os.environ[database_env] = previous


def main() -> int:
    import psycopg
    import uvicorn
    from max_postiz_agent.server_state import ServerState

    root = Path(os.environ["EDITORIAL_ROOT"])
    instance_id = os.environ["EDITORIAL_INSTANCE_ID"]
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise ValueError("EDITORIAL_INSTANCE_ID_INVALID")
    local_dsn = Path(os.environ["EDITORIAL_DATABASE_URL_FILE"]).read_text(encoding="utf-8").strip()
    control_dsn = Path(os.environ["PROFILE_CONTROL_DATABASE_URL_FILE"]).read_text(encoding="utf-8").strip()
    for dsn in (local_dsn, control_dsn):
        if not dsn or "\n" in dsn or "\r" in dsn:
            raise ValueError("EDITORIAL_DATABASE_SECRET_INVALID")
    validate_database_dsn(local_dsn,
                          expected_db=os.environ["EDITORIAL_DATABASE_NAME"],
                          expected_host="postgres")
    control_user = os.environ["PROFILE_CONTROL_DATABASE_USER"]
    if control_user != api_role_name(instance_id):
        raise ValueError("PROFILE_CONTROL_DATABASE_USER_MISMATCH")
    validate_database_dsn(control_dsn,
                          expected_db=os.environ["PROFILE_CONTROL_DATABASE_NAME"],
                          expected_host=os.environ["PROFILE_CONTROL_DATABASE_HOST"],
                          expected_user=control_user)
    load_owner_credentials()
    host = os.environ.get("PROFILE_API_HOST", "127.0.0.1")
    port = int(os.environ.get("PROFILE_API_PORT", "18092"))
    if not 1024 <= port <= 65535:
        raise ValueError("PROFILE_API_PORT_INVALID")
    core = build_core(root, database_url=local_dsn)
    try:
        store = ServerState(core)
        store.read()
        from finance_profile_view import configured_finance_reader
        from recipe_schedule_reader import configured_reader
        reader = configured_reader(os.environ)
        app = create_app(core, store=store, scope_instance_id=instance_id, recipe_schedule_reader=reader,
                         finance_reader=configured_finance_reader(os.environ),
                         control_connection_factory=lambda: psycopg.connect(control_dsn))
        uvicorn.run(app, host=host, port=port, access_log=False, log_level="warning")
    finally:
        core.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
