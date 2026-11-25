"""One-shot, non-upgrading initializer for the isolated profile-control DB."""

from __future__ import annotations

import os

from registry import initialize


def main() -> int:
    import psycopg

    dsn = os.environ["PROFILE_CONTROL_DATABASE_URL"]
    with psycopg.connect(dsn) as connection:
        initialize(connection)
    print("PROFILE_CONTROL_SCHEMA_READY:v1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
