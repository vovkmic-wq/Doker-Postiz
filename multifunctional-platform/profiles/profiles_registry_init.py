"""One-shot, non-upgrading initializer for the isolated profile-control DB."""

from __future__ import annotations

import os
import argparse
from pathlib import Path

from registry import (RegistryError, initialize, migrate_v1_to_v2, migrate_v2_to_v3,
                      migrate_v3_to_v4, migrate_v4_to_v5, migrate_v5_to_v6,
                      migrate_v6_to_v7, migrate_v5_to_v8, migrate_v6_to_v8,
                      migrate_v7_to_v8, migrate_v8_to_v9, SCHEMA_VERSION,
                      validate_database_conninfo)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--migrate-v1-to-v2", action="store_true",
                        help="explicitly migrate the verified v1 registry to v2 activation tables")
    parser.add_argument("--migrate-v2-to-v3", action="store_true",
                        help="explicitly add the verified v3 instance RLS boundary")
    parser.add_argument("--migrate-v3-to-v4", action="store_true",
                        help="explicitly add durable source-poll leases to the verified v3 registry")
    parser.add_argument("--migrate-v4-to-v5", action="store_true",
                        help="explicitly add the isolated SELECT-only metrics identity mapping")
    parser.add_argument("--migrate-v5-to-v6", action="store_true",
                        help="explicitly bind new NEWS poll lease events to storage admission receipts")
    parser.add_argument("--migrate-v6-to-v7", action="store_true",
                        help="explicitly add private issuer assertions for NEWS poll admission")
    parser.add_argument("--migrate-v5-to-v8", action="store_true",
                        help="explicitly migrate a verified v5 registry directly to PostgreSQL-16-compatible v8")
    parser.add_argument("--migrate-v6-to-v8", action="store_true",
                        help="explicitly migrate a verified v6 registry directly to PostgreSQL-16-compatible v8")
    parser.add_argument("--migrate-v7-to-v8", action="store_true",
                        help="explicitly migrate a verified v7 registry to PostgreSQL-16-compatible v8")
    parser.add_argument("--migrate-v8-to-v9", action="store_true",
                        help="explicitly migrate the verified v8 issuer to retire orphan assertions")
    args = parser.parse_args()
    migrations = [args.migrate_v1_to_v2, args.migrate_v2_to_v3,
                  args.migrate_v3_to_v4, args.migrate_v4_to_v5, args.migrate_v5_to_v6,
                  args.migrate_v6_to_v7, args.migrate_v5_to_v8, args.migrate_v6_to_v8,
                  args.migrate_v7_to_v8, args.migrate_v8_to_v9]
    if sum(migrations) > 1:
        parser.error("select one explicit migration at a time")
    import psycopg

    secret_file = Path(os.environ["PROFILE_CONTROL_DATABASE_URL_FILE"])
    dsn = secret_file.read_text(encoding="utf-8").strip()
    if not dsn or "\n" in dsn or "\r" in dsn:
        raise ValueError("PROFILE_CONTROL_DATABASE_SECRET_INVALID")
    expected_db = os.environ["PROFILE_CONTROL_DATABASE_NAME"]
    expected_host = os.environ.get("PROFILE_CONTROL_DATABASE_HOST", "postgres")
    try:
        validate_database_conninfo(
            dsn, expected_db=expected_db, expected_host=expected_host,
            expected_user="profile_control",
        )
    except RegistryError as error:
        raise ValueError("PROFILE_CONTROL_" + error.code) from None
    with psycopg.connect(dsn) as connection:
        if args.migrate_v1_to_v2:
            migrate_v1_to_v2(connection)
            schema_version = 2
        elif args.migrate_v2_to_v3:
            migrate_v2_to_v3(connection)
            schema_version = 3
        elif args.migrate_v3_to_v4:
            migrate_v3_to_v4(connection)
            schema_version = 4
        elif args.migrate_v4_to_v5:
            migrate_v4_to_v5(connection)
            schema_version = 5
        elif args.migrate_v5_to_v6:
            migrate_v5_to_v6(connection)
            schema_version = 6
        elif args.migrate_v6_to_v7:
            migrate_v6_to_v7(connection)
            schema_version = 7
        elif args.migrate_v5_to_v8:
            migrate_v5_to_v8(connection)
            schema_version = 8
        elif args.migrate_v6_to_v8:
            migrate_v6_to_v8(connection)
            schema_version = 8
        elif args.migrate_v7_to_v8:
            migrate_v7_to_v8(connection)
            schema_version = 8
        elif args.migrate_v8_to_v9:
            migrate_v8_to_v9(connection)
            schema_version = 9
        else:
            initialize(connection)
            schema_version = SCHEMA_VERSION
    print(f"PROFILE_CONTROL_SCHEMA_READY:v{schema_version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
