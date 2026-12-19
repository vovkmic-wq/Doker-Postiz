"""Read-only aggregate PostgreSQL quiescence probe over exact Docker IDs."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
import subprocess
from typing import Callable

from checkpoint_docker_binding import build_local_docker_cli


_CONTAINER_ID = re.compile(r"^[0-9a-f]{64}$")
_DOCKER_ALIAS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_SQL_NAME = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_$]{0,62}$")
_PROBE_FIELDS = {
    "role", "database", "backend_pid", "system_identifier", "stats_visible",
    "transaction_read_only", "client_session_count", "prepared_transaction_count",
}
_AGGREGATE_SQL = """BEGIN READ ONLY;
SELECT json_build_object(
  'role', current_user,
  'database', current_database(),
  'backend_pid', pg_backend_pid(),
  'system_identifier', (pg_control_system()).system_identifier::text,
  'stats_visible', (pg_has_role(current_user, 'pg_read_all_stats', 'MEMBER')
                    OR pg_has_role(current_user, 'pg_monitor', 'MEMBER')),
  'transaction_read_only', current_setting('transaction_read_only'),
  'client_session_count', (SELECT count(*) FROM pg_catalog.pg_stat_activity
                           WHERE backend_type = 'client backend' AND pid <> pg_backend_pid()),
  'prepared_transaction_count', (SELECT count(*) FROM pg_catalog.pg_prepared_xacts)
)::text;
COMMIT;"""


@dataclass(frozen=True)
class DockerPostgreSQLTargetPin:
    """Exact caller-pinned Docker/PostgreSQL identities for one cluster."""

    container_alias: str
    container_id: str
    role: str
    database: str
    system_identifier: str


@dataclass(frozen=True)
class PostgreSQLTarget:
    """Probe callbacks bound to one exact pinned database container."""

    container_id: str
    role: str
    database: str
    system_identifier: str
    read_container_id: Callable[[], str]
    probe: Callable[[], dict]


class PostgreSQLQuiescenceProbe:
    """Callable boolean check accepted by `capture_checkpoint_components`."""

    def __init__(self, targets: tuple[PostgreSQLTarget, ...]):
        if not isinstance(targets, tuple) or not 1 <= len(targets) <= 64:
            raise ValueError("POSTGRES_QUIESCENCE_TARGETS_INVALID")
        seen_ids = set()
        for target in targets:
            if (not isinstance(target, PostgreSQLTarget)
                    or not isinstance(target.container_id, str)
                    or not _CONTAINER_ID.fullmatch(target.container_id)
                    or not isinstance(target.role, str) or not _SQL_NAME.fullmatch(target.role)
                    or not isinstance(target.database, str) or not _SQL_NAME.fullmatch(target.database)
                    or not isinstance(target.system_identifier, str)
                    or not target.system_identifier.isdecimal() or int(target.system_identifier) <= 0
                    or not callable(target.read_container_id) or not callable(target.probe)
                    or target.container_id in seen_ids):
                raise ValueError("POSTGRES_QUIESCENCE_TARGETS_INVALID")
            seen_ids.add(target.container_id)
        self._targets = targets
        self.observations = []
        self.last_summary = {
            "status": "not_observed", "target_count": len(targets),
            "client_session_count": 0, "prepared_transaction_count": 0,
            "reason_code": "NOT_OBSERVED",
        }

    def __call__(self) -> bool:
        totals = {"client_session_count": 0, "prepared_transaction_count": 0}
        try:
            for target in self._targets:
                if target.read_container_id() != target.container_id:
                    self._record(False, totals, "DATABASE_CONTAINER_ID_MISMATCH")
                    return False
                row = target.probe()
                if (not isinstance(row, dict) or set(row) != _PROBE_FIELDS
                        or row["role"] != target.role or row["database"] != target.database
                        or type(row["backend_pid"]) is not int or row["backend_pid"] <= 0
                        or row["system_identifier"] != target.system_identifier
                        or row["stats_visible"] is not True
                        or row["transaction_read_only"] != "on"
                        or type(row["client_session_count"]) is not int
                        or row["client_session_count"] < 0
                        or type(row["prepared_transaction_count"]) is not int
                        or row["prepared_transaction_count"] < 0):
                    self._record(False, totals, "DATABASE_PROBE_IDENTITY_INVALID")
                    return False
                totals["client_session_count"] += row["client_session_count"]
                totals["prepared_transaction_count"] += row["prepared_transaction_count"]
                if target.read_container_id() != target.container_id:
                    self._record(False, totals, "DATABASE_CONTAINER_ID_CHANGED")
                    return False
        except Exception:
            self._record(False, totals, "DATABASE_PROBE_UNAVAILABLE")
            return False
        if totals["client_session_count"]:
            self._record(False, totals, "CLIENT_SESSIONS_PRESENT")
            return False
        if totals["prepared_transaction_count"]:
            self._record(False, totals, "PREPARED_TRANSACTIONS_PRESENT")
            return False
        self._record(True, totals, "QUIESCENT")
        return True

    def _record(self, okay: bool, totals: dict[str, int], reason: str) -> None:
        summary = {
            "status": "quiescent" if okay else "not_quiescent",
            "target_count": len(self._targets),
            "client_session_count": totals["client_session_count"],
            "prepared_transaction_count": totals["prepared_transaction_count"],
            "reason_code": reason,
        }
        self.last_summary = summary
        self.observations.append(dict(summary))


def build_docker_exec_psql_quiescence_probe(
    *, targets: tuple[DockerPostgreSQLTargetPin, ...], run: Callable = subprocess.run,
    timeout_seconds: int = 10, environment: dict[str, str] | None = None,
) -> PostgreSQLQuiescenceProbe:
    """Build the coordinator callback using one local-socket psql transaction per cluster.

    `run` must have subprocess.run semantics. Docker IDs, aliases, role, database,
    and system identifier are caller-supplied independent pins. No shell is
    involved and stderr is discarded to prevent diagnostics from exposing
    private endpoint or credential details.
    """
    if (environment is not None and not isinstance(environment, dict)
            or environment is not None and any(
                not isinstance(key, str) or not isinstance(value, str) for key, value in environment.items()
            )):
        raise ValueError("POSTGRES_QUIESCENCE_ENVIRONMENT_INVALID")
    if (not isinstance(targets, tuple) or not 1 <= len(targets) <= 64
            or type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 60
            or not callable(run)):
        raise ValueError("POSTGRES_QUIESCENCE_TARGETS_INVALID")
    docker = build_local_docker_cli(run=run, environment=environment)
    built = []
    seen_ids = set()
    for pin in targets:
        if (not isinstance(pin, DockerPostgreSQLTargetPin)
                or not isinstance(pin.container_alias, str) or not _DOCKER_ALIAS.fullmatch(pin.container_alias)
                or not isinstance(pin.container_id, str) or not _CONTAINER_ID.fullmatch(pin.container_id)
                or not isinstance(pin.role, str) or not _SQL_NAME.fullmatch(pin.role)
                or not isinstance(pin.database, str) or not _SQL_NAME.fullmatch(pin.database)
                or not isinstance(pin.system_identifier, str)
                or not pin.system_identifier.isdecimal() or int(pin.system_identifier) <= 0
                or pin.container_id in seen_ids):
            raise ValueError("POSTGRES_QUIESCENCE_TARGETS_INVALID")
        seen_ids.add(pin.container_id)

        def invoke(argv: list[str]):
            return docker(
                argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="strict", timeout=timeout_seconds, check=False,
            )

        def read_container_id(alias=pin.container_alias):
            result = invoke([
                "docker", "inspect", "--format={{.Id}}", alias,
            ])
            if result.returncode != 0:
                raise RuntimeError("DATABASE_CONTAINER_READBACK_FAILED")
            value = result.stdout.strip()
            if not _CONTAINER_ID.fullmatch(value):
                raise RuntimeError("DATABASE_CONTAINER_READBACK_INVALID")
            return value

        def probe(container_id=pin.container_id, role=pin.role, database=pin.database):
            result = invoke([
                "docker", "exec", container_id, "psql",
                "--host=/var/run/postgresql", "--no-password", "--no-psqlrc", "--quiet",
                "--tuples-only", "--no-align", "--set=ON_ERROR_STOP=1",
                f"--username={role}", f"--dbname={database}", f"--command={_AGGREGATE_SQL}",
            ])
            if result.returncode != 0 or len(result.stdout) > 16 * 1024:
                raise RuntimeError("DATABASE_QUIESCENCE_QUERY_FAILED")
            lines = result.stdout.splitlines()
            if len(lines) != 1:
                raise RuntimeError("DATABASE_QUIESCENCE_RESULT_INVALID")
            row = json.loads(lines[0])
            if not isinstance(row, dict) or set(row) != _PROBE_FIELDS:
                raise RuntimeError("DATABASE_QUIESCENCE_RESULT_INVALID")
            return row

        built.append(PostgreSQLTarget(
            container_id=pin.container_id, role=pin.role, database=pin.database,
            system_identifier=pin.system_identifier, read_container_id=read_container_id, probe=probe,
        ))
    return PostgreSQLQuiescenceProbe(tuple(built))
