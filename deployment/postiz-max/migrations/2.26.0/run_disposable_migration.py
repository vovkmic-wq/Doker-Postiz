"""Apply and verify the pinned Postiz 2.26.0 additive migration on a disposable DB."""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import sys
from typing import Any


POSTIZ_VERSION = "2.26.0"
POSTIZ_COMMIT = "132859f32d854830ce44b509da87409c3ec10a77"
POSTIZ_IMAGE = (
    "ghcr.io/gitroomhq/postiz-app@sha256:"
    "2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395"
)
MIGRATION_PATH = Path(__file__).with_name("001_add_timezone_name.sql")
VERIFIER_PATH = Path(__file__).with_name("verify_timezone_and_indexes.sql")
RECEIPT_SCHEMA_PATH = Path(__file__).with_name("disposable-migration-receipt.schema.json")
TARGET_IDENTITY_SCHEMA_PATH = Path(__file__).with_name("disposable-target-identity.schema.json")
MIGRATION_SHA256 = "f2b5d65d2e7f1460978802044db2fecb133923dc05a62de52617892b436a57c8"
VERIFIER_SHA256 = "4420f35a2f59625994eb6c41dea2c8cd9601509cd9be742aa1379e81a26b35ec"
RECEIPT_SCHEMA_SHA256 = "4fe7056e4582af53342468301cbdb5d9d7e4c22022d174280e0b8712bbdf2322"
TARGET_IDENTITY_SCHEMA_SHA256 = "4b7e518119d592db4b7ea3a75d69067f79ee86286fd40e6d4a0f4e4bd614bece"
_RECEIPT_KEYS = {
    "schema", "project_head", "postiz_version", "postiz_source_commit", "postiz_amd64_image",
    "adapter_files", "runtime_eligible", "private_runtime_files_included", "archive_file",
    "archive_bytes", "archive_sha256",
}
_MANIFEST_KEYS = {
    "schema", "project_head", "postiz_version", "postiz_source_commit", "postiz_amd64_image",
    "adapter_files", "runtime_eligible", "private_runtime_files_included",
}
_INDEXES = {
    ("User", "User_providerId_providerName_idx"): ("providerId", "providerName"),
    ("Post", "Post_publishDate_state_deletedAt_parentPostId_integrationId_idx"):
        ("publishDate", "state", "deletedAt", "parentPostId", "integrationId", "organizationId", "creationMethod"),
    ("Post", "Post_organizationId_publishDate_idx"): ("organizationId", "publishDate"),
    ("Notifications", "Notifications_organizationId_createdAt_deletedAt_idx"):
        ("organizationId", "createdAt", "deletedAt"),
    ("Errors", "Errors_createdAt_platform_idx"): ("createdAt", "platform"),
}
_REQUIRED_COLUMNS = {
    "User": {"providerId", "providerName"},
    "Post": {"publishDate", "state", "deletedAt", "parentPostId", "integrationId",
             "organizationId", "creationMethod"},
    "Notifications": {"organizationId", "createdAt", "deletedAt"},
    "Errors": {"createdAt", "platform"},
}


def _digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def _read_pinned_sql(path: Path, expected_sha256: str) -> str:
    """Hash and decode the exact file-descriptor bytes that will be executed."""
    _regular_file(path, "POSTIZ_MIGRATION_SQL_FILE_INVALID", max_bytes=1024 * 1024)
    before = path.lstat()
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as stream:
            opened = os.fstat(stream.fileno())
            if (not stat.S_ISREG(opened.st_mode)
                    or (before.st_ino and opened.st_ino != before.st_ino)
                    or (before.st_dev and opened.st_dev != before.st_dev)):
                raise ValueError("POSTIZ_MIGRATION_SQL_FILE_INVALID")
            raw = stream.read(1024 * 1024 + 1)
    except OSError:
        raise ValueError("POSTIZ_MIGRATION_SQL_FILE_INVALID") from None
    if len(raw) > 1024 * 1024 or hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("POSTIZ_MIGRATION_SQL_PIN_MISMATCH")
    try:
        return raw.decode("utf-8")
    except UnicodeError:
        raise ValueError("POSTIZ_MIGRATION_SQL_FILE_INVALID") from None


def _quote_pg_identifier(identifier: str) -> str:
    """Match PostgreSQL quote_ident output for the pinned column names."""
    if re.fullmatch(r"[a-z_][a-z0-9_$]*", identifier):
        return identifier
    return '"' + identifier.replace('"', '""') + '"'


def _regular_file(path: Path, code: str, *, max_bytes: int = 32 * 1024 * 1024) -> Path:
    try:
        info = path.lstat()
        if path.is_symlink() or not stat.S_ISREG(info.st_mode) or info.st_size > max_bytes:
            raise ValueError(code)
        resolved = path.resolve(strict=True)
        if resolved != path.absolute():
            raise ValueError(code)
        return path
    except (OSError, RuntimeError):
        raise ValueError(code) from None


def _load_json(path: Path, code: str) -> dict[str, Any]:
    _regular_file(path, code, max_bytes=1024 * 1024)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError(code) from None
    if not isinstance(value, dict):
        raise ValueError(code)
    return value


def verify_receipted_bundle(receipt_dir: Path, package_root: Path) -> dict[str, Any]:
    """Verify the transfer receipt, archive, extracted manifest and adapter file hashes."""
    if receipt_dir.is_symlink() or package_root.is_symlink():
        raise ValueError("POSTIZ_BUNDLE_PATH_INVALID")
    receipt_dir = receipt_dir.resolve(strict=True)
    package_root = package_root.resolve(strict=True)
    receipt_path = _regular_file(receipt_dir / "bundle-receipt.json", "POSTIZ_BUNDLE_RECEIPT_INVALID")
    ready_path = _regular_file(receipt_dir / "READY", "POSTIZ_BUNDLE_READY_INVALID", max_bytes=256)
    receipt_bytes = receipt_path.read_bytes()
    receipt_sha256 = hashlib.sha256(receipt_bytes).hexdigest()
    try:
        ready = ready_path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        raise ValueError("POSTIZ_BUNDLE_READY_INVALID") from None
    if not re.fullmatch(r"[a-f0-9]{64}", ready) or ready != receipt_sha256:
        raise ValueError("POSTIZ_BUNDLE_READY_INVALID")

    receipt = _load_json(receipt_path, "POSTIZ_BUNDLE_RECEIPT_INVALID")
    if set(receipt) != _RECEIPT_KEYS:
        raise ValueError("POSTIZ_BUNDLE_RECEIPT_INVALID")
    if (receipt["schema"] != "postiz-e3-vm113-build-bundle/v1"
            or receipt["postiz_version"] != POSTIZ_VERSION
            or receipt["postiz_source_commit"] != POSTIZ_COMMIT
            or receipt["postiz_amd64_image"] != POSTIZ_IMAGE
            or receipt["runtime_eligible"] is not False
            or receipt["private_runtime_files_included"] is not False
            or not isinstance(receipt["project_head"], str)
            or not re.fullmatch(r"[a-f0-9]{40}", receipt["project_head"])):
        raise ValueError("POSTIZ_BUNDLE_PIN_INVALID")
    archive_name = receipt["archive_file"]
    if (not isinstance(archive_name, str) or Path(archive_name).name != archive_name
            or not archive_name.endswith(".tar.xz")):
        raise ValueError("POSTIZ_BUNDLE_ARCHIVE_INVALID")
    archive = _regular_file(receipt_dir / archive_name, "POSTIZ_BUNDLE_ARCHIVE_INVALID")
    if (type(receipt["archive_bytes"]) is not int or receipt["archive_bytes"] != archive.stat().st_size
            or _digest(archive) != receipt["archive_sha256"]):
        raise ValueError("POSTIZ_BUNDLE_ARCHIVE_DIGEST_MISMATCH")

    manifest = _load_json(package_root / "bundle-manifest.json", "POSTIZ_BUNDLE_MANIFEST_INVALID")
    if set(manifest) != _MANIFEST_KEYS or any(manifest[key] != receipt[key] for key in _MANIFEST_KEYS):
        raise ValueError("POSTIZ_BUNDLE_MANIFEST_MISMATCH")
    adapter_files = receipt["adapter_files"]
    if not isinstance(adapter_files, dict) or not adapter_files:
        raise ValueError("POSTIZ_BUNDLE_ADAPTER_MANIFEST_INVALID")
    required = {
        "adapter/migrations/2.26.0/001_add_timezone_name.sql": MIGRATION_SHA256,
        "adapter/migrations/2.26.0/verify_timezone_and_indexes.sql": VERIFIER_SHA256,
        "adapter/migrations/2.26.0/disposable-migration-receipt.schema.json": RECEIPT_SCHEMA_SHA256,
        "adapter/migrations/2.26.0/disposable-target-identity.schema.json": TARGET_IDENTITY_SCHEMA_SHA256,
        "adapter/source-manifest.json": None,
    }
    for relative, expected in required.items():
        if relative not in adapter_files:
            raise ValueError("POSTIZ_BUNDLE_ADAPTER_MANIFEST_INVALID")
        path = package_root.joinpath(*Path(relative).parts)
        _regular_file(path, "POSTIZ_BUNDLE_ADAPTER_FILE_INVALID")
        actual = _digest(path)
        if adapter_files[relative] != actual or (expected is not None and actual != expected):
            raise ValueError("POSTIZ_BUNDLE_ADAPTER_DIGEST_MISMATCH")
    for relative, expected in adapter_files.items():
        if (not isinstance(relative, str) or not relative.startswith("adapter/")
                or ".." in Path(relative).parts or not isinstance(expected, str)
                or not re.fullmatch(r"[a-f0-9]{64}", expected)):
            raise ValueError("POSTIZ_BUNDLE_ADAPTER_MANIFEST_INVALID")
        path = package_root.joinpath(*Path(relative).parts)
        _regular_file(path, "POSTIZ_BUNDLE_ADAPTER_FILE_INVALID")
        if _digest(path) != expected:
            raise ValueError("POSTIZ_BUNDLE_ADAPTER_DIGEST_MISMATCH")
    source_manifest = _load_json(package_root / "adapter" / "source-manifest.json",
                                 "POSTIZ_BUNDLE_SOURCE_MANIFEST_INVALID")
    if (source_manifest.get("upstream_version") != POSTIZ_VERSION
            or source_manifest.get("upstream_commit") != POSTIZ_COMMIT
            or source_manifest.get("base_image") != POSTIZ_IMAGE):
        raise ValueError("POSTIZ_BUNDLE_SOURCE_PIN_INVALID")
    return {"bundle_receipt_sha256": receipt_sha256,
            "bundle_archive_sha256": receipt["archive_sha256"],
            "project_head": receipt["project_head"],
            "postiz_source_commit": POSTIZ_COMMIT}


def _read_dsn(path: Path) -> str:
    _regular_file(path, "POSTIZ_MIGRATION_DSN_FILE_INVALID", max_bytes=16 * 1024)
    if os.name != "nt" and stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise ValueError("POSTIZ_MIGRATION_DSN_FILE_MODE_INVALID")
    try:
        dsn = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        raise ValueError("POSTIZ_MIGRATION_DSN_FILE_INVALID") from None
    if not dsn or "\n" in dsn or "\r" in dsn:
        raise ValueError("POSTIZ_MIGRATION_DSN_FILE_INVALID")
    return dsn


def _check_schema(connection) -> tuple[str, dict[str, Any], dict[tuple[str, str], bool]]:
    cursor = connection.execute(
        "SELECT current_database(), current_schema(), current_setting('server_version_num')::integer, "
        "host(inet_server_addr()), inet_server_port(), "
        "(SELECT oid::bigint FROM pg_database WHERE datname=current_database())"
    )
    database, schema, server_version, server_address, server_port, database_oid = cursor.fetchone()
    if (not isinstance(database, str) or not database.lower().endswith(("_test", "_fixture"))
            or schema != "public" or type(server_version) is not int or server_version < 140000):
        raise ValueError("POSTIZ_MIGRATION_TARGET_NOT_DISPOSABLE")
    live_identity = {"server_address": server_address, "server_port": server_port,
                     "database_oid": database_oid}

    cursor = connection.execute(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name=ANY(%s)",
        (list(_REQUIRED_COLUMNS),),
    )
    columns: dict[str, set[str]] = {}
    for table_name, column_name in cursor.fetchall():
        columns.setdefault(table_name, set()).add(column_name)
    if any(not required.issubset(columns.get(table, set()))
           for table, required in _REQUIRED_COLUMNS.items()):
        raise ValueError("POSTIZ_MIGRATION_BASE_SCHEMA_MISMATCH")

    cursor = connection.execute(
        "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name='User' AND column_name='timezoneName'"
    )
    timezone_row = cursor.fetchone()
    if timezone_row is not None and timezone_row != ("text", "YES", None):
        raise ValueError("POSTIZ_MIGRATION_EXISTING_COLUMN_MISMATCH")

    cursor = connection.execute(
        "SELECT table_info.relname, index_info.relname, pg_get_indexdef(index_info.oid), "
        "index_data.indnkeyatts, index_data.indnatts, index_data.indisvalid, index_data.indisready, "
        "index_data.indisunique, index_data.indpred IS NULL, index_data.indexprs IS NULL, access_method.amname "
        "FROM pg_class table_info JOIN pg_namespace table_namespace ON table_namespace.oid=table_info.relnamespace "
        "JOIN pg_index index_data ON index_data.indrelid=table_info.oid "
        "JOIN pg_class index_info ON index_info.oid=index_data.indexrelid "
        "JOIN pg_am access_method ON access_method.oid=index_info.relam "
        "WHERE table_namespace.nspname='public' AND index_info.relname=ANY(%s)",
        ([name for _, name in _INDEXES],),
    )
    existing: dict[tuple[str, str], bool] = {}
    for table_name, index_name, definition, key_count, total_count, valid, ready, unique, no_predicate, no_expr, method in cursor.fetchall():
        columns_for_index = _INDEXES.get((table_name, index_name))
        expected_clause = ("USING btree (" + ", ".join(_quote_pg_identifier(column)
                                                         for column in columns_for_index) + ")")
        okay = (columns_for_index is not None and key_count == len(columns_for_index)
                and total_count == key_count and valid and ready and not unique
                and no_predicate and no_expr and method == "btree"
                and expected_clause in definition)
        existing[(table_name, index_name)] = bool(okay)
        if not okay:
            raise ValueError("POSTIZ_MIGRATION_EXISTING_INDEX_MISMATCH")
    return database, live_identity, {key: key in existing for key in _INDEXES}


def _load_target_identity(path: Path, provisioning_receipt_path: Path) -> tuple[dict[str, Any], str]:
    identity_path = _regular_file(path, "POSTIZ_MIGRATION_TARGET_IDENTITY_INVALID", max_bytes=16 * 1024)
    receipt_path = _regular_file(provisioning_receipt_path,
                                 "POSTIZ_MIGRATION_PROVISIONING_RECEIPT_INVALID", max_bytes=1024 * 1024)
    raw = identity_path.read_bytes()
    provisioning_receipt = receipt_path.read_bytes()
    if hashlib.sha256(TARGET_IDENTITY_SCHEMA_PATH.read_bytes()).hexdigest() != TARGET_IDENTITY_SCHEMA_SHA256:
        raise ValueError("POSTIZ_MIGRATION_TARGET_IDENTITY_SCHEMA_PIN_MISMATCH")
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        raise ValueError("POSTIZ_MIGRATION_TARGET_IDENTITY_INVALID") from None
    expected_keys = {"schema", "database", "server_address", "server_port", "database_oid",
                     "provisioning_receipt_sha256", "operator_attested_disposable_target"}
    if not isinstance(value, dict) or set(value) != expected_keys:
        raise ValueError("POSTIZ_MIGRATION_TARGET_IDENTITY_INVALID")
    try:
        address = str(ipaddress.ip_address(value["server_address"]))
    except (ValueError, TypeError):
        raise ValueError("POSTIZ_MIGRATION_TARGET_IDENTITY_INVALID") from None
    if (value["schema"] != "postiz-disposable-target-identity/v1"
            or not isinstance(value["database"], str)
            or not value["database"].lower().endswith(("_test", "_fixture"))
            or type(value["server_port"]) is not int or not 1 <= value["server_port"] <= 65535
            or type(value["database_oid"]) is not int or value["database_oid"] <= 0
            or not isinstance(value["provisioning_receipt_sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", value["provisioning_receipt_sha256"])
            or value["operator_attested_disposable_target"] is not True
            or hashlib.sha256(provisioning_receipt).hexdigest() != value["provisioning_receipt_sha256"]):
        raise ValueError("POSTIZ_MIGRATION_TARGET_IDENTITY_INVALID")
    value["server_address"] = address
    return value, hashlib.sha256(raw).hexdigest()


def _verify_target_identity(database: str, live: dict[str, Any], identity: dict[str, Any]) -> None:
    try:
        live_address = str(ipaddress.ip_address(live["server_address"]))
    except (ValueError, TypeError):
        raise ValueError("POSTIZ_MIGRATION_TARGET_IDENTITY_MISMATCH") from None
    if (identity["database"] != database or identity["server_address"] != live_address
            or identity["server_port"] != live["server_port"]
            or identity["database_oid"] != live["database_oid"]):
        raise ValueError("POSTIZ_MIGRATION_TARGET_IDENTITY_MISMATCH")


def _apply_and_verify(connection) -> dict[str, Any]:
    migration = _read_pinned_sql(MIGRATION_PATH, MIGRATION_SHA256)
    verifier = _read_pinned_sql(VERIFIER_PATH, VERIFIER_SHA256)
    receipt_schema = _regular_file(RECEIPT_SCHEMA_PATH, "POSTIZ_MIGRATION_RECEIPT_SCHEMA_PIN_MISMATCH",
                                   max_bytes=1024 * 1024).read_bytes()
    if hashlib.sha256(receipt_schema).hexdigest() != RECEIPT_SCHEMA_SHA256:
        raise ValueError("POSTIZ_MIGRATION_RECEIPT_SCHEMA_PIN_MISMATCH")
    for statement in migration.split(";"):
        if statement.strip():
            connection.execute(statement)
    connection.execute(verifier)
    cursor = connection.execute(
        "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name='User' AND column_name='timezoneName'"
    )
    timezone_row = cursor.fetchone()
    cursor = connection.execute(
        "SELECT index_info.relname, pg_get_indexdef(index_info.oid), index_data.indisvalid, "
        "index_data.indisready FROM pg_class table_info "
        "JOIN pg_namespace table_namespace ON table_namespace.oid=table_info.relnamespace "
        "JOIN pg_index index_data ON index_data.indrelid=table_info.oid "
        "JOIN pg_class index_info ON index_info.oid=index_data.indexrelid "
        "WHERE table_namespace.nspname='public' AND index_info.relname=ANY(%s)",
        ([name for _, name in _INDEXES],),
    )
    indexes = {name: {"definition": definition, "valid": valid, "ready": ready}
               for name, definition, valid, ready in cursor.fetchall()}
    if timezone_row != ("text", "YES", None) or set(indexes) != {name for _, name in _INDEXES}:
        raise ValueError("POSTIZ_MIGRATION_READBACK_FAILED")
    if any(value["valid"] is not True or value["ready"] is not True for value in indexes.values()):
        raise ValueError("POSTIZ_MIGRATION_READBACK_FAILED")
    return {"timezone_name": {"data_type": timezone_row[0], "nullable": timezone_row[1] == "YES",
                              "default": timezone_row[2]},
            "indexes": indexes}


def run_migration(receipt_dir: Path, package_root: Path, dsn_file: Path,
                  *, target_identity_file: Path, provisioning_receipt_file: Path,
                  allow_disposable_target: bool,
                  connect_factory=None) -> dict[str, Any]:
    if allow_disposable_target is not True:
        raise ValueError("POSTIZ_MIGRATION_EXPLICIT_TEST_ACK_REQUIRED")
    bundle = verify_receipted_bundle(receipt_dir, package_root)
    dsn = _read_dsn(dsn_file)
    target_identity, target_identity_sha256 = _load_target_identity(target_identity_file,
                                                                    provisioning_receipt_file)
    try:
        if connect_factory is None:
            import psycopg
            from psycopg.conninfo import conninfo_to_dict
            connect_factory = psycopg.connect
        else:
            from psycopg.conninfo import conninfo_to_dict
        parsed = conninfo_to_dict(dsn)
        database = parsed.get("dbname") or parsed.get("database")
        if not isinstance(database, str) or not database.lower().endswith(("_test", "_fixture")):
            raise ValueError("POSTIZ_MIGRATION_TARGET_NOT_DISPOSABLE")
        with connect_factory(dsn, connect_timeout=5, autocommit=True) as connection:
            actual_database, live_identity, indexes_before = _check_schema(connection)
            if actual_database != database:
                raise ValueError("POSTIZ_MIGRATION_TARGET_IDENTITY_MISMATCH")
            _verify_target_identity(actual_database, live_identity, target_identity)
            readback = _apply_and_verify(connection)
    except ValueError:
        raise
    except Exception:
        # Driver errors may contain connection details; emit only this stable code.
        raise ValueError("POSTIZ_MIGRATION_APPLY_OR_READBACK_FAILED") from None
    return {
        "schema": "postiz-disposable-migration-receipt/v1",
        "state": "verified",
        **bundle,
        "database": actual_database,
        "server_address": live_identity["server_address"],
        "server_port": live_identity["server_port"],
        "database_oid": live_identity["database_oid"],
        "target_identity_sha256": target_identity_sha256,
        "provisioning_receipt_sha256": target_identity["provisioning_receipt_sha256"],
        "schema_name": "public",
        "migration_sha256": MIGRATION_SHA256,
        "verifier_sha256": VERIFIER_SHA256,
        "preexisting_indexes": sum(indexes_before.values()),
        "verified_indexes": sorted(readback["indexes"]),
        "timezone_name": readback["timezone_name"],
        "target_identity_matched": True,
        "operator_attested_only": True,
        "disposable_target_cryptographically_verified": False,
        "production_eligible": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt-dir", required=True, type=Path)
    parser.add_argument("--package-root", required=True, type=Path)
    parser.add_argument("--dsn-file", required=True, type=Path)
    parser.add_argument("--target-identity-file", required=True, type=Path)
    parser.add_argument("--provisioning-receipt-file", required=True, type=Path)
    parser.add_argument("--allow-disposable-target", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = run_migration(args.receipt_dir, args.package_root, args.dsn_file,
                               target_identity_file=args.target_identity_file,
                               provisioning_receipt_file=args.provisioning_receipt_file,
                               allow_disposable_target=args.allow_disposable_target)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        return 0
    except (OSError, ValueError) as exc:
        code = str(exc) if str(exc).startswith("POSTIZ_") else "POSTIZ_MIGRATION_FAILED"
        print(json.dumps({"state": "blocked", "reason": code}, separators=(",", ":")), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
