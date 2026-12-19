"""Run the native Hub publication path against two dedicated synthetic transport inboxes."""

import argparse
from contextlib import contextmanager
import json
import os
from sqlalchemy import text
from sqlalchemy.engine import make_url
from pathlib import Path

from max_postiz_agent.config import Settings, inside
from max_postiz_agent.db import Database
from max_postiz_agent.hub import HubService

from soak_backlog import DATABASE_IDENTITY_SQL, bindings_digest, database_scope, expected_bindings
from soak_inbox import FixtureMAX, FixtureTelegram, Inbox, dispatch_prepared


def require_isolated_routes(net):
    """Apply the controller's IPv4 and IPv6 isolation checks to direct fixture runs."""
    ipv4 = (net / "route").read_text().splitlines()[1:]
    ipv6 = (net / "ipv6_route").read_text().splitlines()
    if (any(row.split()[1] == "00000000" for row in ipv4)
            or any(fields[0] == "0" * 32 and fields[1] == "00" and fields[-1] != "lo"
                   for fields in (row.split() for row in ipv6))):
        raise ValueError("isolated namespace without a default route required")


def require_existing_state_dir(settings):
    """Prevent the native Database constructor from creating state during inspection."""
    relative = Path(settings.app["state_dir"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("SOAK_STATE_DIR_INVALID")
    state = inside(settings.root, settings.app["state_dir"])
    cursor = settings.root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("SOAK_STATE_DIR_INVALID")
    if not state.is_dir():
        raise ValueError("SOAK_EXISTING_STATE_DIR_REQUIRED")
    return state


@contextmanager
def open_fixture_hub(root, dsn_file, inbox_dir, *, editor_factory=None, profile=None, expected_database=None,
                     read_only=False):
    """Open only an existing initialized isolated test Hub and its independent inboxes."""
    # Run only in a prepared disposable namespace. The configured Hub database,
    # settings, and its two synthetic target bindings belong to this profile.
    if os.environ.get("E8_SYNTHETIC_TRANSPORT") != "1":
        raise ValueError("E8_SYNTHETIC_TRANSPORT=1 required")
    require_isolated_routes(Path("/proc/net"))
    settings = Settings.load(root)
    if read_only:
        require_existing_state_dir(settings)
    targets = json.loads((settings.root / "config/publishing.json").read_bytes())["targets"]
    if ({t["id"] for t in targets} != {"max", "telegram"} or len(targets) != 2
            or any(t["destination"] != {"max": "-123", "telegram": "-1001234567890"}[t["id"]] for t in targets)):
        raise ValueError("dedicated synthetic destinations required")
    inboxes = {t["id"]: Inbox(inbox_dir / (t["id"] + ".sqlite3"), t["destination"], existing=True) for t in targets}
    uri = make_url(dsn_file.read_text().strip())
    if uri.get_backend_name() != "postgresql" or not (uri.database or "").endswith(("_fixture", "_test")):
        raise ValueError("dedicated synthetic Hub PostgreSQL required")
    database = Database(settings, uri.set(drivername="postgresql+psycopg").render_as_string(hide_password=False))
    try:
        reference = expected_bindings(settings, targets, profile)
        with database.engine.begin() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            if expected_database is not None and database_scope(conn.execute(text(DATABASE_IDENTITY_SQL)).one()) != expected_database:
                raise ValueError("SOAK_FOREIGN_HUB_DATABASE")
            stored = bindings_digest(conn.execute(text("SELECT id,binding_hash FROM hub_targets")).all())
        if reference != stored:
            raise ValueError("SOAK_FOREIGN_HUB_DATABASE")
    except Exception:
        database.engine.dispose()
        raise
    editor = editor_factory(settings) if editor_factory is not None else None
    hub = HubService(settings, database, editor=editor, publisher=FixtureMAX(inboxes["max"]),
                     route_publishers={"telegram": FixtureTelegram(inboxes["telegram"], settings.root)},
                     bootstrap_targets=False)
    try:
        yield hub, inboxes
    finally:
        hub.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("news", "recipes", "finance", "trend-media"))
    parser.add_argument("--database-scope")
    parser.add_argument("--draft-id", required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--inbox-dir", required=True, type=Path)
    parser.add_argument("--dsn-file", required=True, type=Path)
    parser.add_argument("--draft-revision", type=int)
    parser.add_argument("--draft-sha256")
    parser.add_argument("--expected-media-sha256")
    args = parser.parse_args()
    with open_fixture_hub(args.root, args.dsn_file, args.inbox_dir, profile=args.profile, expected_database=args.database_scope) as (hub, inboxes):
        routes = dispatch_prepared(hub, args.draft_id, inboxes, expected_revision=args.draft_revision,
                                   expected_content_sha256=args.draft_sha256, expected_media_sha256=args.expected_media_sha256)
        print(json.dumps({"draft_id": args.draft_id, "routes": routes}, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
