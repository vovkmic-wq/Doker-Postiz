"""Read publisher and preparation job backlog from one private synthetic Hub database."""

import argparse
from collections import Counter
import hashlib
import json
import re
from pathlib import Path

import psycopg


def bindings_digest(rows):
    """Identify the two target bindings created by the pinned Hub bootstrap."""
    pairs = list(rows)
    values = dict(pairs)
    if (len(pairs) != 2 or set(values) != {"max", "telegram"}
            or any(not isinstance(v, str) or not re.fullmatch("[a-f0-9]{64}", v) for v in values.values())):
        raise ValueError("SOAK_TARGET_BINDINGS_REQUIRED")
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def expected_bindings(settings, targets, profile=None):
    from max_postiz_agent.config import fingerprint

    if profile is not None:
        from soak_feed import PROFILES, SOURCES, SOURCE_ORIGIN

        sources = settings.sources["sources"]
        expected = {f"feed-{n:02}": f"{SOURCE_ORIGIN}/{profile}/replay/{n:02}" for n in range(SOURCES)}
        if (profile not in PROFILES or len(sources) != len(expected)
                or {s["id"]: s["endpoint"] for s in sources} != expected):
            raise ValueError("SOAK_HUB_SOURCE_PROFILE_MISMATCH")
    return bindings_digest([
        (target["id"], fingerprint({"target": target, "editorial_config": settings.hash})) for target in targets
    ])


# The postmaster start instant distinguishes separately running physical clones.
DATABASE_IDENTITY_SQL = """SELECT current_database(), oid::bigint, extract(epoch from pg_postmaster_start_time())::text
                           FROM pg_catalog.pg_database WHERE datname=current_database()"""


def database_scope(row):
    if not row or not row[0].endswith(("_fixture", "_test")):
        raise ValueError("SOAK_DATABASE_NOT_DISPOSABLE")
    return hashlib.sha256(json.dumps(list(row), separators=(",", ":")).encode()).hexdigest()


def read_backlog(db, expected=None, expected_database=None):
    with db.transaction(), db.cursor() as cur:
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        cur.execute(DATABASE_IDENTITY_SQL)
        database = database_scope(cur.fetchone())
        if expected_database is not None and database != expected_database:
            raise ValueError("SOAK_FOREIGN_HUB_DATABASE")
        cur.execute("SELECT id,binding_hash FROM hub_targets ORDER BY id")
        binding = bindings_digest(cur.fetchall())
        if expected is not None and binding != expected:
            raise ValueError("SOAK_FOREIGN_HUB_DATABASE")
        cur.execute("SELECT state,count(*) FROM jobs GROUP BY state")
        jobs = Counter(dict(cur.fetchall()))
        cur.execute("SELECT state,count(*) FROM hub_dispatches GROUP BY state")
        routes = Counter(dict(cur.fetchall()))
        cur.execute("SELECT count(*) FROM hub_dispatches WHERE attempts>1")
        repeats = cur.fetchone()[0]
    return {"database_scope": database, "bindings_sha256": binding, "jobs_by_state": dict(jobs), "routes_by_state": dict(routes),
            "job_backlog": sum(jobs[k] for k in ("queued", "retry_wait", "leased")),
            "route_backlog": sum(n for k,n in routes.items() if k not in ("published", "cancelled")),
            "unknown_routes": routes["unknown"], "repeated_dispatch_attempts": repeats}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn-file", type=Path, required=True)
    parser.add_argument("--bindings-sha256")
    parser.add_argument("--database-scope")
    parser.add_argument("--settings-root", type=Path)
    parser.add_argument("--profile")
    args = parser.parse_args()
    expected = args.bindings_sha256
    if args.settings_root or args.profile:
        from max_postiz_agent.config import Settings

        if not (args.settings_root and args.profile) or expected:
            parser.error("provide either settings root and profile together, or a binding digest")
        settings = Settings.load(args.settings_root)
        targets = json.loads((settings.root / "config/publishing.json").read_bytes())["targets"]
        expected = expected_bindings(settings, targets, args.profile)
    dsn = args.dsn_file.read_text().strip()
    if dsn.startswith("postgresql+psycopg://"):
        dsn = dsn.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(dsn, connect_timeout=5, options="-c default_transaction_read_only=on") as db:
        print(json.dumps(read_backlog(db, expected, args.database_scope), sort_keys=True))
