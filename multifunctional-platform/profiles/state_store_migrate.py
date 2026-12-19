"""Explicit S03 schema migration command; API startup never performs DDL."""

from __future__ import annotations

import os
from pathlib import Path


def main() -> int:
    import psycopg

    dsn = Path(os.environ["S03_DATABASE_DSN_FILE"]).read_text(encoding="utf-8").strip()
    if not dsn or "\x00" in dsn:
        raise RuntimeError("S03_DSN_INVALID")
    sql = Path(__file__).with_name("state_store_schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(dsn) as connection, connection.cursor() as cursor:
        cursor.execute(sql)
        cursor.execute("SELECT max(version) FROM s03.schema_version")
        version = cursor.fetchone()[0]
    if version != 4:
        raise RuntimeError("S03_SCHEMA_VERSION_MISMATCH")
    print("S03 schema migration v4 complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
