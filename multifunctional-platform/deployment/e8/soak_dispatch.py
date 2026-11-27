"""Run the native Hub publication path against two dedicated synthetic transport inboxes."""

import argparse
import json
import os
from sqlalchemy.engine import make_url
from pathlib import Path

from max_postiz_agent.config import Settings
from max_postiz_agent.db import Database
from max_postiz_agent.hub import HubService

from soak_inbox import FixtureMAX, FixtureTelegram, Inbox, dispatch_prepared


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft-id", required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--inbox-dir", required=True, type=Path)
    parser.add_argument("--dsn-file", required=True, type=Path)
    args = parser.parse_args()
    # Run only in a prepared disposable namespace. The configured Hub database,
    # settings, and its two synthetic target bindings belong to this profile.
    if os.environ.get("E8_SYNTHETIC_TRANSPORT") != "1":
        parser.error("E8_SYNTHETIC_TRANSPORT=1 required")
    if any(line.split()[1] == "00000000" for line in Path("/proc/net/route").read_text().splitlines()[1:]):
        parser.error("isolated namespace without a default route required")
    settings = Settings.load(args.root)
    targets = json.loads((settings.root / "config/publishing.json").read_bytes())["targets"]
    if ({t["id"] for t in targets} != {"max", "telegram"} or len(targets) != 2
            or any(t["destination"] != {"max": "-123", "telegram": "-1001234567890"}[t["id"]] for t in targets)):
        parser.error("dedicated synthetic destinations required")
    inboxes = {t["id"]: Inbox(args.inbox_dir / (t["id"] + ".sqlite3"), t["destination"]) for t in targets}
    uri = make_url(args.dsn_file.read_text().strip())
    if uri.get_backend_name() != "postgresql" or not (uri.database or "").endswith(("_fixture", "_test")):
        parser.error("dedicated synthetic Hub PostgreSQL required")
    database = Database(settings, uri.set(drivername="postgresql+psycopg").render_as_string(hide_password=False))
    hub = HubService(settings, database, publisher=FixtureMAX(inboxes["max"]),
                     route_publishers={"telegram": FixtureTelegram(inboxes["telegram"], settings.root)},
                     bootstrap_targets=False)
    try:
        print(json.dumps({"draft_id": args.draft_id, "routes": dispatch_prepared(hub, args.draft_id, inboxes)},
                         sort_keys=True, allow_nan=False))
    finally:
        hub.close()


if __name__ == "__main__":
    main()
