"""One-shot, non-upgrading initializer for the isolated profile-control DB."""

from __future__ import annotations

import os
import argparse
from pathlib import Path
from psycopg.conninfo import conninfo_to_dict

from registry import initialize, migrate_v1_to_v2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--migrate-v1-to-v2", action="store_true",
                        help="explicitly migrate the verified v1 registry to v2 activation tables")
    args = parser.parse_args()
    import psycopg

    secret_file = Path(os.environ["PROFILE_CONTROL_DATABASE_URL_FILE"])
    dsn = secret_file.read_text(encoding="utf-8").strip()
    if not dsn or "\n" in dsn or "\r" in dsn:
        raise ValueError("PROFILE_CONTROL_DATABASE_SECRET_INVALID")
    parsed_dsn = conninfo_to_dict(dsn)
    expected_db = os.environ["PROFILE_CONTROL_DATABASE_NAME"]
    expected_host = os.environ.get("PROFILE_CONTROL_DATABASE_HOST", "postgres")
    if parsed_dsn.get("dbname") != expected_db:
        raise ValueError("PROFILE_CONTROL_DATABASE_NAME_MISMATCH")
    if parsed_dsn.get("host") != expected_host:
        raise ValueError("PROFILE_CONTROL_DATABASE_HOST_MISMATCH")
    if parsed_dsn.get("user") != "profile_control":
        raise ValueError("PROFILE_CONTROL_DATABASE_USER_MISMATCH")
    with psycopg.connect(dsn) as connection:
        if args.migrate_v1_to_v2:
            migrate_v1_to_v2(connection)
        else:
            initialize(connection)
    print("PROFILE_CONTROL_SCHEMA_READY:v2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
