"""Read publisher and preparation job backlog from one private synthetic Hub database."""

import argparse
from collections import Counter
import json
from pathlib import Path

import psycopg


def read_backlog(db):
    with db.transaction(), db.cursor() as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute("SELECT current_database()")
        if not cur.fetchone()[0].endswith(("_fixture", "_test")):
            raise ValueError("SOAK_DATABASE_NOT_DISPOSABLE")
        cur.execute("SELECT state,count(*) FROM jobs GROUP BY state")
        jobs = Counter(dict(cur.fetchall()))
        cur.execute("SELECT state,count(*) FROM hub_dispatches GROUP BY state")
        routes = Counter(dict(cur.fetchall()))
        cur.execute("SELECT count(*) FROM hub_dispatches WHERE attempts>1")
        repeats = cur.fetchone()[0]
    return {"jobs_by_state": dict(jobs), "routes_by_state": dict(routes),
            "job_backlog": sum(jobs[k] for k in ("queued", "retry_wait", "leased")),
            "route_backlog": sum(n for k,n in routes.items() if k not in ("published", "cancelled")),
            "unknown_routes": routes["unknown"], "repeated_dispatch_attempts": repeats}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn-file", type=Path, required=True)
    args = parser.parse_args()
    with psycopg.connect(args.dsn_file.read_text().strip(), connect_timeout=5) as db:
        print(json.dumps(read_backlog(db), sort_keys=True))
