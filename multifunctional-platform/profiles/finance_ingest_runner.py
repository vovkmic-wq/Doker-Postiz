"""One-shot importer for an owner-staged, hash-checked finance batch."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from finance_batch import FinanceBatchError, validate_batch
from finance_preview import FinancePreviewError, build_persisted_preview
from finance_store import (
    FinanceStoreError,
    assert_instance_access,
    initialize,
    provision_runtime_roles,
    record_fact,
)


MAX_BATCH_BYTES = 16 * 1024 * 1024


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate JSON object key")
        value[key] = item
    return value


def _read_dsn(env_name: str) -> str:
    path = os.environ.get(env_name)
    if not path:
        raise FinanceStoreError("FINANCE_DSN_FILE_REQUIRED")
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(4097)
        value = raw.decode("utf-8").strip()
    except (OSError, UnicodeError):
        raise FinanceStoreError("FINANCE_DSN_INVALID") from None
    if not value or len(raw) > 4096:
        raise FinanceStoreError("FINANCE_DSN_INVALID")
    return value


def load_staged_batch(batch_path: Path, expected_instance: str | None) -> dict:
    """Validate the exact owner-staged bytes before selecting a database."""
    try:
        with batch_path.open("rb") as stream:
            payload = stream.read(MAX_BATCH_BYTES + 1)
        if not payload or len(payload) > MAX_BATCH_BYTES:
            raise FinanceBatchError("FINANCE_BATCH_SIZE_INVALID")
        raw = json.loads(payload.decode("utf-8"), object_pairs_hook=_unique_object)
    except FinanceBatchError:
        raise
    except (OSError, UnicodeError, ValueError):
        raise FinanceBatchError("FINANCE_BATCH_READ_INVALID") from None
    batch = validate_batch(raw)
    if not expected_instance:
        raise FinanceBatchError("FINANCE_INSTANCE_REQUIRED")
    if batch["instance_id"] != expected_instance:
        raise FinanceBatchError("FINANCE_INSTANCE_MISMATCH")
    return batch


def run(batch_path: Path, *, dsn: str | None = None, review: bool = False) -> dict[str, object]:
    batch = load_staged_batch(batch_path, os.environ.get("EDITORIAL_INSTANCE_ID"))
    if dsn is None:
        dsn = _read_dsn("EDITORIAL_FINANCE_READ_DSN_FILE" if review
                        else "EDITORIAL_FINANCE_WRITE_DSN_FILE")
    import psycopg

    counts: dict[str, int] = {"inserted": 0, "duplicate": 0, "conflict": 0}
    with psycopg.connect(dsn) as connection:
        assert_instance_access(connection, instance_id=batch["instance_id"],
                                mode="read" if review else "write")
        if review:
            return build_persisted_preview(connection, batch, now=datetime.now(timezone.utc))
        # One staged batch is one commit, including all conflict snapshots.
        with connection.transaction():
            for fact in batch["facts"]:
                receipt = record_fact(
                    connection,
                    instance_id=batch["instance_id"],
                    fact=fact,
                    now=batch["checked_at"],
                    ttl_seconds=batch["ttl_seconds"],
                )
                state = receipt["state"]
                if receipt["persisted"]:
                    counts["inserted"] += 1
                if state in {"duplicate", "conflict"}:
                    counts[state] += 1
    return {"state": "ingested", "fact_count": len(batch["facts"]), "counts": counts}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path, nargs="?")
    parser.add_argument("--initialize-schema", action="store_true",
                        help="Initialize the bound schema using only the migration DSN")
    parser.add_argument("--review", action="store_true",
                        help="Read a historical bulletin from committed facts and related observations")
    args = parser.parse_args()
    try:
        if args.initialize_schema:
            if args.batch is not None or args.review:
                raise FinanceStoreError("FINANCE_SCHEMA_COMMAND_ARGUMENTS_INVALID")
            instance_id = os.environ.get("EDITORIAL_INSTANCE_ID", "")
            dsn = _read_dsn("EDITORIAL_FINANCE_MIGRATION_DSN_FILE")
            import psycopg
            with psycopg.connect(dsn) as connection:
                initialize(connection, instance_id=instance_id)
                provision_runtime_roles(connection, instance_id=instance_id)
            print(json.dumps({"state": "schema_ready", "instance_id": instance_id,
                              "schema_version": 2}, sort_keys=True, separators=(",", ":")))
            return 0
        if args.batch is None:
            raise FinanceStoreError("FINANCE_BATCH_REQUIRED")
        result = run(args.batch, review=args.review)
    except (FinanceBatchError, FinanceStoreError, FinancePreviewError) as exc:
        print(json.dumps({"state": "rejected", "code": exc.code}, separators=(",", ":")))
        return 2
    except Exception:
        # Do not print DSNs, SQL parameters, source payloads, or exception strings.
        print('{"state":"failed","code":"FINANCE_INGEST_FAILED"}')
        return 1
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
