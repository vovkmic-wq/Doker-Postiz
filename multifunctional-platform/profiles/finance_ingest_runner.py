"""One-shot importer for an owner-staged, hash-checked finance batch."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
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
    find_ingest_batch,
    initialize,
    provision_runtime_roles,
    record_ingest_batch,
    record_fact,
)
from storage_admission import check_storage_admission, valid_durable_admission_receipt


MAX_BATCH_BYTES = 16 * 1024 * 1024


@contextmanager
def _ingest_transaction(connection):
    """Keep commit uncertainty explicit so callers reconcile the exact batch."""
    try:
        with connection.transaction():
            yield
    except FinanceStoreError:
        raise
    except Exception:
        raise FinanceStoreError("FINANCE_COMMIT_UNKNOWN") from None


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

    with psycopg.connect(dsn) as connection:
        if review:
            assert_instance_access(connection, instance_id=batch["instance_id"], mode="read")
            return build_persisted_preview(connection, batch, now=datetime.now(timezone.utc))
        # Serialize by profile before checking for an exact committed replay. The
        # receipt and all facts are then recorded in this same transaction.
        with _ingest_transaction(connection):
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                               ("finance-ingest:" + batch["instance_id"],))
            assert_instance_access(connection, instance_id=batch["instance_id"], mode="write")
            previous = find_ingest_batch(connection, instance_id=batch["instance_id"],
                                         batch_sha256=batch["batch_sha256"])
            if previous:
                receipt, fact_count, prior_counts = previous
                if (type(fact_count) is not int or fact_count != len(batch["facts"])
                        or not isinstance(prior_counts, dict)
                        or set(prior_counts) != {"inserted", "duplicate", "conflict"}
                        or any(type(value) is not int or value < 0 for value in prior_counts.values())
                        or not valid_durable_admission_receipt(
                    receipt, operation="new_collection", instance_id=batch["instance_id"],
                    profile="finance")):
                    raise FinanceStoreError("FINANCE_INGEST_ADMISSION_RECORD_INVALID")
                return {"state": "ingested", "fact_count": fact_count, "counts": prior_counts,
                        "replayed": True, "storage_admission": receipt}
            decision = check_storage_admission(
                "new_collection", instance_id=batch["instance_id"], profile="finance"
            )
            if not isinstance(decision, dict) or not decision.get("allowed"):
                code = (decision.get("reason_code", "STORAGE_ADMISSION_BLOCKED")
                        if isinstance(decision, dict) else "STORAGE_ADMISSION_BLOCKED")
                raise FinanceStoreError(code)
            if not valid_durable_admission_receipt(
                decision, operation="new_collection", instance_id=batch["instance_id"],
                profile="finance",
            ):
                raise FinanceStoreError("FINANCE_STORAGE_ADMISSION_RECEIPT_INVALID")
            counts: dict[str, int] = {"inserted": 0, "duplicate": 0, "conflict": 0}
            for fact in batch["facts"]:
                fact_receipt = record_fact(
                    connection,
                    instance_id=batch["instance_id"],
                    fact=fact,
                    now=batch["checked_at"],
                    ttl_seconds=batch["ttl_seconds"],
                )
                state = fact_receipt["state"]
                if fact_receipt["persisted"]:
                    counts["inserted"] += 1
                if state in {"duplicate", "conflict"}:
                    counts[state] += 1
            record_ingest_batch(
                connection, instance_id=batch["instance_id"], batch_sha256=batch["batch_sha256"],
                admission_receipt=decision, fact_count=len(batch["facts"]), result_counts=counts,
            )
        return {"state": "ingested", "fact_count": len(batch["facts"]), "counts": counts,
                "replayed": False, "storage_admission": decision}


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
                              "schema_version": 4}, sort_keys=True, separators=(",", ":")))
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
