"""PostgreSQL artifact callbacks for a coordinated D10 capture."""

import hashlib
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryFile

from checkpoint_docker_binding import build_local_docker_cli


_FINGERPRINT_OPTIONS = "--create --restrict-key=VM113CheckpointFingerprintV1"


def _ordered_copy_rows(sql: bytes) -> bytes:
    lines = sql.splitlines(keepends=True)
    start = None
    for index, line in enumerate(lines):
        body = line.rstrip(b"\r\n")
        if start is None:
            if body.startswith(b"COPY ") and body.endswith(b" FROM stdin;"):
                start = index + 1
        elif body == b"\\.":
            lines[start:index] = sorted(lines[start:index])
            start = None
    if start is not None:
        raise ValueError("STORAGE_RESTORE_POSTGRES_COPY_UNTERMINATED")
    return b"".join(lines)


def verify_postgres_logical_restore(
    *, archive_sql: bytes, restored_sql: bytes, source_fingerprint_sha256: str,
) -> dict:
    """Compare native SQL dumps, allowing only permutations inside COPY blocks."""
    archive_sha = hashlib.sha256(archive_sql).hexdigest()
    if not archive_sql.startswith(b"--") or archive_sha != source_fingerprint_sha256:
        raise ValueError("STORAGE_RESTORE_POSTGRES_SOURCE_FINGERPRINT_MISMATCH")
    canonical = _ordered_copy_rows(archive_sql)
    if canonical != _ordered_copy_rows(restored_sql):
        raise ValueError("STORAGE_RESTORE_POSTGRES_CONTENT_MISMATCH")
    return {
        "source_fingerprint_sha256": archive_sha,
        "restored_raw_sha256": hashlib.sha256(restored_sql).hexdigest(),
        "verified_content_sha256": hashlib.sha256(canonical).hexdigest(),
        "comparison": "postgres-copy-row-order-v1",
    }


def postgres_logical_fingerprint(
    *, container_id: str, database: str, scratch: Path, timeout_seconds: int = 30,
    docker_cli=None,
) -> str:
    """Hash a logical dump with ownership and ACL using the pinned PG toolchain."""
    if (re.fullmatch(r"[0-9a-f]{64}", container_id) is None
            or re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", database) is None
            or type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 300):
        raise ValueError("STORAGE_CAPTURE_POSTGRES_PLAN_INVALID")
    with TemporaryFile(dir=scratch) as sql:
        docker_cli = docker_cli or build_local_docker_cli()
        docker_cli(
            ["docker", "exec", container_id, "sh", "-ec",
             f'exec pg_dump -w --lock-wait-timeout=2000 {_FINGERPRINT_OPTIONS} '
             '-U "${POSTGRES_USER:-postgres}" -- "$1"', "fingerprint", database],
            stdout=sql, stderr=subprocess.DEVNULL, timeout=timeout_seconds, check=True,
        )
        sql.seek(0)
        if sql.read(2) != b"--":
            raise ValueError("STORAGE_CAPTURE_POSTGRES_BAD_HEADER")
        sql.seek(0)
        return hashlib.file_digest(sql, "sha256").hexdigest()


def postgres_capture_callback(
    *, component_id: str, container_id: str, archive: Path, database: str | None,
    timeout_seconds: int = 30, run=None, environment: dict[str, str] | None = None,
):
    """Capture one database, or definitions of cluster roles without passwords."""
    if (re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", component_id) is None
            or re.fullmatch(r"[0-9a-f]{64}", container_id) is None
            or (database is not None and re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", database) is None)
            or type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 300):
        raise ValueError("STORAGE_CAPTURE_POSTGRES_PLAN_INVALID")
    filename = component_id + (".sql" if database is None else ".dump")
    destination = archive / filename
    docker_cli = build_local_docker_cli(run=subprocess.run if run is None else run, environment=environment)
    command = ["docker", "exec", container_id, "sh", "-ec"]
    if database is None:
        command.extend([
            'exec pg_dumpall -w --roles-only --no-role-passwords -U "${POSTGRES_USER:-postgres}"',
            "capture",
        ])
    else:
        command.extend([
            'exec pg_dump -w --lock-wait-timeout=2000 -Fc -U "${POSTGRES_USER:-postgres}" -- "$1"',
            "capture", database,
        ])

    def capture() -> dict:
        # Exclusive creation preserves evidence from an earlier attempt.
        fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
        try:
            with os.fdopen(fd, "w+b") as output:
                docker_cli(
                    command, stdout=output, stderr=subprocess.DEVNULL,
                    timeout=timeout_seconds, check=True,
                )
                output.seek(0)
                expected_header = b"--" if database is None else b"PGDMP"
                if output.read(len(expected_header)) != expected_header:
                    raise ValueError("STORAGE_CAPTURE_POSTGRES_BAD_HEADER")
                output.seek(0)
                digest = hashlib.file_digest(output, "sha256").hexdigest()
                length = output.tell()
                os.fsync(output.fileno())
            fingerprint = (
                postgres_logical_fingerprint(
                    container_id=container_id, database=database, scratch=archive,
                    timeout_seconds=timeout_seconds, docker_cli=docker_cli,
                )
                if database is not None else None
            )
        except BaseException:
            destination.unlink()
            raise
        facts = {
            "component_id": component_id, "artifact": filename,
            "artifact_kind": "postgres-roles" if database is None else "postgres-custom-dump",
            "byte_length": length, "artifact_sha256": digest,
        }
        if fingerprint is not None:
            facts["source_fingerprint_sha256"] = fingerprint
        return facts

    return capture
