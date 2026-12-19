"""Recheck one NEWS archive proposal with an isolated, read-only maintenance login."""

import json
import os
from pathlib import Path
import re
import sys

import psycopg
from psycopg.conninfo import conninfo_to_dict

from artifact_store import AssetError
from news_retention_references import preflight_news_archive_review
from soak_c05_reader import ReadOnlyVolumeAssetStore
from source_bundle import _json_without_duplicate_keys, _read_regular_bounded


_INPUT_FIELDS = {"proposal", "policy", "record", "archive_proof", "storage_report", "record_revision"}
_REFERENCE_COLUMNS = {"instance_id", "raw_asset_id", "raw_asset_revision", "raw_sha256",
                      "raw_size_bytes", "raw_receipt_id"}


def _verify_reader(connection, *, expected_database: str, expected_user: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT current_database(), session_user, current_user, "
            "rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls, "
            "EXISTS (SELECT 1 FROM pg_auth_members WHERE member=pg_roles.oid), "
            "has_table_privilege(current_user,'editorial_news.source_observations',"
            "'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') "
            "FROM pg_roles WHERE rolname=current_user"
        )
        if cursor.fetchone() != (expected_database, expected_user, expected_user, False, False, False):
            raise ValueError("NEWS_RAW_REFERENCE_READER_INVALID")
        cursor.execute(
            "SELECT attname, has_column_privilege(current_user,attrelid,attnum,'SELECT'), "
            "has_column_privilege(current_user,attrelid,attnum,'INSERT,UPDATE,REFERENCES') "
            "FROM pg_attribute WHERE attrelid='editorial_news.source_observations'::regclass "
            "AND attnum>0 AND NOT attisdropped"
        )
        privileges = cursor.fetchall()
        if (any(write for _, _, write in privileges)
                or {column for column, read, _ in privileges if read} != _REFERENCE_COLUMNS):
            raise ValueError("NEWS_RAW_REFERENCE_READER_INVALID")
        cursor.execute(
            "SELECT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname NOT IN ('pg_catalog','information_schema') "
            "AND n.nspname !~ '^pg_' AND c.relkind IN ('r','p','v','m','f') "
            "AND c.oid<>'editorial_news.source_observations'::regclass "
            "AND (has_table_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') "
            "OR has_any_column_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')))"
        )
        if cursor.fetchone() != (False,):
            raise ValueError("NEWS_RAW_REFERENCE_READER_INVALID")


def main() -> int:
    failure_code = "NEWS_PREFLIGHT_JOB_FAILED"
    try:
        instance = os.environ["NEWS_RETENTION_PREFLIGHT_INSTANCE"]
        expected_db = os.environ["NEWS_RETENTION_PREFLIGHT_DATABASE"]
        expected_user = os.environ["NEWS_RETENTION_PREFLIGHT_USER"]
        job = _json_without_duplicate_keys(_read_regular_bounded(
            Path("/run/inputs/preflight.json"), 4 * 1024 * 1024, too_large_code="NEWS_PREFLIGHT_JOB_TOO_LARGE",
        ))
        if (not isinstance(job, dict) or set(job) != _INPUT_FIELDS
                or any(not isinstance(job[key], dict) for key in _INPUT_FIELDS - {"record_revision"})
                or job["proposal"].get("instance_id") != instance
                or job["record"].get("instance_id") != instance
                or job["policy"].get("synthetic_only") is not True):
            raise ValueError("NEWS_PREFLIGHT_JOB_SCOPE_INVALID")
        failure_code = "NEWS_PREFLIGHT_DSN_FAILED"
        dsn = _read_regular_bounded(
            Path("/run/secrets/news_reader_dsn"), 8192, too_large_code="NEWS_PREFLIGHT_DSN_TOO_LARGE",
        ).decode("utf-8").strip()
        options = conninfo_to_dict(dsn)
        if (set(options) - {"host", "port", "dbname", "user", "password"}
                or options.get("dbname") != expected_db or options.get("user") != expected_user
                or not options.get("password") or not options.get("host")
                or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}", options["host"])):
            raise ValueError("NEWS_PREFLIGHT_DSN_INVALID")
        failure_code = "NEWS_PREFLIGHT_ARCHIVE_OPEN_FAILED"
        with ReadOnlyVolumeAssetStore(Path("/run/archive")) as store:
            failure_code = "NEWS_PREFLIGHT_DATABASE_FAILED"
            with psycopg.connect(dsn, connect_timeout=5) as connection:
                connection.read_only = True
                with connection.transaction():
                    connection.execute("SET LOCAL statement_timeout = '10s'")
                    _verify_reader(connection, expected_database=expected_db, expected_user=expected_user)
                    failure_code = "NEWS_PREFLIGHT_CHECK_FAILED"
                    result = preflight_news_archive_review(
                        job["proposal"], job["policy"], job["record"], job["archive_proof"], job["storage_report"],
                        current_record_revision=job["record_revision"], connection=connection,
                        expected_database=expected_db, archive_store=store,
                        archive_principal={"subject": "news-maintenance", "read_scopes": ["maintenance"]},
                    )
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
        return 0
    except (AssetError, OSError, UnicodeError, ValueError, TypeError, KeyError, psycopg.Error) as exc:
        code = str(exc)
        if not re.fullmatch(r"(?:NEWS_|RETENTION_|STORAGE_)[A-Z0-9_]+", code):
            code = exc.code if isinstance(exc, AssetError) else failure_code
        print(code, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
