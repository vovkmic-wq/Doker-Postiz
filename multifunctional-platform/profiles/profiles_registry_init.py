"""One-shot, non-upgrading initializer for the isolated profile-control DB."""

from __future__ import annotations

import os
import argparse

from registry import initialize, migrate_v1_to_v2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--migrate-v1-to-v2", action="store_true",
                        help="explicitly migrate the verified v1 registry to v2 activation tables")
    args = parser.parse_args()
    import psycopg

    dsn = os.environ["PROFILE_CONTROL_DATABASE_URL"]
    with psycopg.connect(dsn) as connection:
        if args.migrate_v1_to_v2:
            migrate_v1_to_v2(connection)
        else:
            initialize(connection)
    print("PROFILE_CONTROL_SCHEMA_READY:v2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
