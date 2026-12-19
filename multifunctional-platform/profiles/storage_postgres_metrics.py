"""Export the PostgreSQL section of a D11 snapshot from a scoped read-only login."""

from __future__ import annotations

import argparse
import json
import re
import sys
import time

import psycopg

from storage_governance import _ID


_SESSION = """
SELECT session_user, current_user, pg_catalog.current_database(), control.system_identifier,
       pg_catalog.pg_is_in_recovery(), roles.rolsuper OR roles.rolcreatedb OR roles.rolcreaterole
          OR roles.rolreplication OR roles.rolbypassrls,
       EXISTS (SELECT 1 FROM pg_catalog.pg_auth_members WHERE member = roles.oid)
FROM pg_catalog.pg_control_system() AS control
JOIN pg_catalog.pg_roles AS roles ON roles.rolname = session_user
"""
_DATABASE = "SELECT pg_catalog.pg_database_size(pg_catalog.current_database())"
_WAL = "SELECT COALESCE(sum(size), 0)::bigint FROM pg_catalog.pg_ls_waldir()"
_RELATIONS = """
SELECT pg_catalog.format('%I.%I', namespace.nspname, relation.relname),
       pg_catalog.pg_total_relation_size(relation.oid) AS bytes
FROM pg_catalog.pg_class AS relation
JOIN pg_catalog.pg_namespace AS namespace ON namespace.oid = relation.relnamespace
WHERE relation.relkind IN ('r', 'm')
  AND relation.relpersistence <> 't'
  AND namespace.nspname !~ '^pg_' AND namespace.nspname <> 'information_schema'
ORDER BY bytes DESC NULLS FIRST, 1
LIMIT 10
"""
_NAME = re.compile(r"[a-zA-Z_][a-zA-Z0-9_-]{0,62}")
_EXACT_RELATION = """
SELECT pg_catalog.pg_total_relation_size(relation.oid)
FROM pg_catalog.pg_class AS relation
JOIN pg_catalog.pg_namespace AS namespace ON namespace.oid = relation.relnamespace
WHERE namespace.nspname = %s AND relation.relname = %s
  AND relation.relkind IN ('r', 'm') AND relation.relpersistence <> 't'
  AND namespace.nspname !~ '^pg_' AND namespace.nspname <> 'information_schema'
"""


def _require_observer_session(cursor, *, role: str, database: str, system_identifier: int) -> None:
    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    cursor.execute(_SESSION)
    if cursor.fetchone() != (role, role, database, system_identifier, False, False, False):
        raise ValueError("STORAGE_POSTGRES_SCOPE_MISMATCH")


def collect_postgres_metrics(
    *, cluster_id: str, system_identifier: int, role: str, databases: list[str], connect,
) -> list[dict]:
    """Measure each declared database and share the first database's WAL reading."""
    if (not _ID.fullmatch(cluster_id) or not 0 < system_identifier < 2**64
            or not _NAME.fullmatch(role) or not 1 <= len(databases) <= 64
            or len(set(databases)) != len(databases)
            or any(not _NAME.fullmatch(database) for database in databases)):
        raise ValueError("STORAGE_POSTGRES_TARGET_INVALID")

    collected = []
    wal_bytes = None
    for database in databases:
        with connect(database) as connection, connection.cursor() as cursor:
            _require_observer_session(cursor, role=role, database=database, system_identifier=system_identifier)
            if wal_bytes is None:
                cursor.execute(_WAL)
                wal_bytes = _byte_count(cursor.fetchone()[0])
            cursor.execute(_DATABASE)
            database_bytes = _byte_count(cursor.fetchone()[0])
            cursor.execute(_RELATIONS)
            relations = [{"name": name, "total_bytes": _byte_count(size)} for name, size in cursor.fetchall()]
            collected.append({
                "cluster_id": cluster_id, "database": database, "database_bytes": database_bytes,
                "wal_bytes": wal_bytes, "relation_size_method": "pg_total_relation_size",
                "relation_scope": "non_toast_user_tables", "relations": relations,
            })
    return collected


def collect_relation_bytes(
    *, system_identifier: int, role: str, database: str, references: list[str], connect, deadline: float,
) -> dict[str, int]:
    """Measure policy-named physical relations, including their indexes and TOAST."""
    if not 1 <= len(references) <= 256:
        raise ValueError("STORAGE_POSTGRES_RELATIONS_INVALID")
    measured = {}
    with connect(database) as connection, connection.cursor() as cursor:
        _require_observer_session(cursor, role=role, database=database, system_identifier=system_identifier)
        for reference in references:
            if time.monotonic() >= deadline:
                raise ValueError("STORAGE_CLASS_BUDGET_EXPIRED")
            parts = reference.split(".")
            if len(parts) != 2 or not all(_NAME.fullmatch(part) for part in parts):
                raise ValueError("STORAGE_POSTGRES_RELATION_REFERENCE_INVALID")
            cursor.execute(_EXACT_RELATION, parts)
            row = cursor.fetchone()
            if row is None:
                raise ValueError("STORAGE_POSTGRES_RELATION_UNAVAILABLE")
            measured[reference] = _byte_count(row[0])
    return measured


def _byte_count(value: int) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("STORAGE_POSTGRES_METRIC_UNAVAILABLE")
    return value


def connect_postgres_observer(database: str, *, host: str, port: int, role: str, passfile: str):
    """Open one connection with the collector's bounded read-only settings."""
    if not isinstance(host, str) or not host or "," in host or type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("STORAGE_POSTGRES_TARGET_INVALID")
    return psycopg.connect(
        host=host, port=port, user=role, dbname=database, passfile=passfile,
        connect_timeout=3, options="-c default_transaction_read_only=on -c statement_timeout=5s -c lock_timeout=2s",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--system-identifier", required=True, type=int)
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", default=5432, type=int)
    parser.add_argument("--role", required=True)
    parser.add_argument("--passfile", required=True)
    parser.add_argument("--database", action="append", required=True)
    args = parser.parse_args(argv)
    def connect(database: str):
        return connect_postgres_observer(database, host=args.host, port=args.port, role=args.role, passfile=args.passfile)

    try:
        collected = collect_postgres_metrics(
            cluster_id=args.cluster_id, system_identifier=args.system_identifier, role=args.role,
            databases=args.database, connect=connect,
        )
    except psycopg.Error:
        print("STORAGE_POSTGRES_METRIC_UNAVAILABLE", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps({"postgres": collected}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
