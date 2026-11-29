"""Offline safety checks for the receipt-bound Postiz disposable migration runner."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys

import pytest
import jsonschema


SCRIPT = Path(__file__).with_name("run_disposable_migration.py")
SPEC = importlib.util.spec_from_file_location("postiz_e3_test_migration_runner", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
MIGRATION = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MIGRATION
SPEC.loader.exec_module(MIGRATION)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def bundle_fixture(tmp_path: Path) -> tuple[Path, Path]:
    receipt_dir = tmp_path / "transfer"
    package_root = tmp_path / "extracted" / "postiz-e3-2.26.0"
    receipt_dir.mkdir(parents=True)
    adapter = package_root / "adapter"
    migration_dir = adapter / "migrations" / "2.26.0"
    migration_dir.mkdir(parents=True)
    (migration_dir / "001_add_timezone_name.sql").write_bytes(MIGRATION.MIGRATION_PATH.read_bytes())
    (migration_dir / "verify_timezone_and_indexes.sql").write_bytes(MIGRATION.VERIFIER_PATH.read_bytes())
    (migration_dir / "disposable-migration-receipt.schema.json").write_bytes(
        MIGRATION.RECEIPT_SCHEMA_PATH.read_bytes())
    (migration_dir / "disposable-target-identity.schema.json").write_bytes(
        MIGRATION.TARGET_IDENTITY_SCHEMA_PATH.read_bytes())
    source_manifest = {
        "upstream_version": MIGRATION.POSTIZ_VERSION,
        "upstream_commit": MIGRATION.POSTIZ_COMMIT,
        "base_image": MIGRATION.POSTIZ_IMAGE,
    }
    (adapter / "source-manifest.json").write_text(json.dumps(source_manifest), encoding="utf-8")

    adapter_files = {}
    for path in adapter.rglob("*"):
        if path.is_file():
            adapter_files["adapter/" + path.relative_to(adapter).as_posix()] = _sha(path.read_bytes())
    manifest = {
        "schema": "postiz-e3-vm113-build-bundle/v1",
        "project_head": "1" * 40,
        "postiz_version": MIGRATION.POSTIZ_VERSION,
        "postiz_source_commit": MIGRATION.POSTIZ_COMMIT,
        "postiz_amd64_image": MIGRATION.POSTIZ_IMAGE,
        "adapter_files": adapter_files,
        "runtime_eligible": False,
        "private_runtime_files_included": False,
    }
    package_root.mkdir(parents=True, exist_ok=True)
    (package_root / "bundle-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    archive = receipt_dir / "candidate.tar.xz"
    archive.write_bytes(b"synthetic archive bytes for receipt verification")
    receipt = {
        **manifest, "archive_file": archive.name, "archive_bytes": archive.stat().st_size,
        "archive_sha256": _sha(archive.read_bytes()),
    }
    receipt_bytes = (json.dumps(receipt, indent=2) + "\n").encode("utf-8")
    (receipt_dir / "bundle-receipt.json").write_bytes(receipt_bytes)
    (receipt_dir / "READY").write_text(_sha(receipt_bytes) + "\n", encoding="ascii")
    return receipt_dir, package_root


def test_receipted_bundle_checks_ready_archive_source_and_adapter_pins(tmp_path):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    receipt = MIGRATION.verify_receipted_bundle(receipt_dir, package_root)
    assert receipt["postiz_source_commit"] == MIGRATION.POSTIZ_COMMIT
    assert receipt["bundle_archive_sha256"] == _sha((receipt_dir / "candidate.tar.xz").read_bytes())


def test_receipted_bundle_rejects_bad_ready_and_tampered_adapter(tmp_path):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    (receipt_dir / "READY").write_text("0" * 64 + "\n", encoding="ascii")
    with pytest.raises(ValueError, match="POSTIZ_BUNDLE_READY_INVALID"):
        MIGRATION.verify_receipted_bundle(receipt_dir, package_root)

    receipt_dir, package_root = bundle_fixture(tmp_path / "second")
    (package_root / "adapter" / "migrations" / "2.26.0" / "001_add_timezone_name.sql").write_text(
        "-- modified", encoding="utf-8")
    with pytest.raises(ValueError, match="POSTIZ_BUNDLE_ADAPTER_DIGEST_MISMATCH"):
        MIGRATION.verify_receipted_bundle(receipt_dir, package_root)


class FakeConnection:
    def __init__(self, database="postiz_e3_fixture", *, preexisting=False):
        self.database = database
        self.result = None
        self.rows = []
        self.statements = []
        self.applied = preexisting
        self.preexisting = preexisting

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=None):
        statement = str(query)
        self.statements.append(statement)
        if "DO $$" in statement:
            self.applied = True
            self.result = None
            self.rows = []
        elif "current_database(), current_schema()" in statement:
            self.result = (self.database, "public", 160000, "127.0.0.1", 55472, 16384)
            self.rows = []
        elif "information_schema.columns" in statement and 'column_name=\'timezoneName\'' in statement:
            self.result = ("text", "YES", None) if self.applied else None
            self.rows = []
        elif "information_schema.columns" in statement:
            self.result = None
            self.rows = [(table, column) for table, columns in MIGRATION._REQUIRED_COLUMNS.items()
                         for column in columns]
        elif "pg_get_indexdef" in statement and "index_info.relname" in statement:
            self.result = None
            definitions = [
                (table, name, f'CREATE INDEX {name} ON public."{table}" USING btree '
                 f'({", ".join(MIGRATION._quote_pg_identifier(column) for column in columns)})', columns)
                for (table, name), columns in MIGRATION._INDEXES.items()
            ]
            if "indnkeyatts" in statement:
                self.rows = ([(table, name, definition, len(columns), len(columns), True, True,
                               False, True, True, "btree")
                              for table, name, definition, columns in definitions]
                             if self.preexisting else [])
            else:
                self.rows = [(name, definition, True, True)
                             for _table, name, definition, _columns in definitions]
        else:
            self.result = None
            self.rows = []
        return self

    def fetchone(self):
        return self.result

    def fetchall(self):
        return self.rows


def target_identity_file(tmp_path: Path, **overrides) -> Path:
    provisioning_receipt = {
        "schema": "synthetic-disposable-provisioning-receipt/v1",
        "state": "synthetic_fixture_created",
        "database": "postiz_e3_fixture",
        "server_address": "127.0.0.1",
        "server_port": 55472,
        "database_oid": 16384,
    }
    receipt_path = tmp_path / "provisioning-receipt.json"
    receipt_bytes = (json.dumps(provisioning_receipt, sort_keys=True) + "\n").encode("utf-8")
    receipt_path.write_bytes(receipt_bytes)
    identity = {
        "schema": "postiz-disposable-target-identity/v1",
        "database": "postiz_e3_fixture",
        "server_address": "127.0.0.1",
        "server_port": 55472,
        "database_oid": 16384,
        "provisioning_receipt_sha256": hashlib.sha256(receipt_bytes).hexdigest(),
        "operator_attested_disposable_target": True,
    }
    identity.update(overrides)
    path = tmp_path / "disposable-target-identity.json"
    path.write_text(json.dumps(identity), encoding="utf-8")
    return path


def test_runner_requires_explicit_disposable_target_and_reads_back_migration(tmp_path):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    dsn_file = tmp_path / "runtime-dsn.secret"
    dsn_file.write_text("postgresql://synthetic:never-print@127.0.0.1:55472/postiz_e3_fixture\n", encoding="utf-8")
    identity_file = target_identity_file(tmp_path)
    connection = FakeConnection()
    connect_calls = []

    def connect_factory(dsn, **kwargs):
        connect_calls.append((dsn, kwargs))
        return connection

    with pytest.raises(ValueError, match="POSTIZ_MIGRATION_EXPLICIT_TEST_ACK_REQUIRED"):
        MIGRATION.run_migration(receipt_dir, package_root, dsn_file,
                                target_identity_file=identity_file,
                                provisioning_receipt_file=tmp_path / "provisioning-receipt.json",
                                allow_disposable_target=False,
                                connect_factory=connect_factory)
    assert connect_calls == []

    result = MIGRATION.run_migration(receipt_dir, package_root, dsn_file,
                                     target_identity_file=identity_file,
                                     provisioning_receipt_file=tmp_path / "provisioning-receipt.json",
                                     allow_disposable_target=True,
                                     connect_factory=connect_factory)
    assert result["state"] == "verified"
    assert result["database"] == "postiz_e3_fixture"
    assert result["production_eligible"] is False
    assert result["database_oid"] == 16384
    assert result["operator_attested_only"] is True
    assert result["disposable_target_cryptographically_verified"] is False
    assert result["target_identity_matched"] is True
    assert result["preexisting_indexes"] == 0
    assert len(result["verified_indexes"]) == 5
    schema = json.loads(Path(__file__).with_name("disposable-migration-receipt.schema.json").read_text(
        encoding="utf-8"))
    jsonschema.validate(result, schema)
    assert len(connect_calls) == 1
    assert connect_calls[0][1]["autocommit"] is True
    assert sum(statement.lstrip().startswith("CREATE INDEX CONCURRENTLY")
               for statement in connection.statements) == 5


def test_runner_refuses_database_without_disposable_suffix_before_migration(tmp_path):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    dsn_file = tmp_path / "runtime-dsn.secret"
    dsn_file.write_text("postgresql://synthetic:never-print@127.0.0.1:55472/postgres", encoding="utf-8")
    connection = FakeConnection(database="production")
    with pytest.raises(ValueError, match="POSTIZ_MIGRATION_TARGET_NOT_DISPOSABLE"):
        MIGRATION.run_migration(receipt_dir, package_root, dsn_file,
                                target_identity_file=target_identity_file(tmp_path),
                                provisioning_receipt_file=tmp_path / "provisioning-receipt.json",
                                allow_disposable_target=True,
                                connect_factory=lambda *_args, **_kwargs: connection)
    assert not any("ALTER TABLE" in statement for statement in connection.statements)


def test_runner_accepts_exact_preexisting_schema_as_idempotent_readback(tmp_path):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    dsn_file = tmp_path / "runtime-dsn.secret"
    dsn_file.write_text("postgresql://synthetic:never-print@127.0.0.1:55472/postiz_e3_fixture", encoding="utf-8")
    identity_file = target_identity_file(tmp_path)
    connection = FakeConnection(preexisting=True)
    result = MIGRATION.run_migration(
        receipt_dir, package_root, dsn_file, target_identity_file=identity_file,
        provisioning_receipt_file=tmp_path / "provisioning-receipt.json", allow_disposable_target=True,
        connect_factory=lambda *_args, **_kwargs: connection,
    )
    assert result["preexisting_indexes"] == 5
    assert len(result["verified_indexes"]) == 5
    assert sum("CREATE INDEX CONCURRENTLY IF NOT EXISTS" in statement
               for statement in connection.statements) == 5


def test_schema_preflight_rejects_existing_wrong_index_without_ddl():
    class WrongIndex(FakeConnection):
        def execute(self, query, params=None):
            result = super().execute(query, params)
            if "pg_get_indexdef" in str(query) and "indnkeyatts" in str(query):
                self.rows = [("User", "User_providerId_providerName_idx", "CREATE INDEX wrong",
                              1, 1, False, False, True, True, True, "hash")]
            return result

    connection = WrongIndex()
    with pytest.raises(ValueError, match="POSTIZ_MIGRATION_EXISTING_INDEX_MISMATCH"):
        MIGRATION._check_schema(connection)
    assert not any("ALTER TABLE" in statement or "CREATE INDEX" in statement
                   for statement in connection.statements)


def test_runner_rejects_target_identity_mismatch_before_ddl(tmp_path):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    dsn_file = tmp_path / "runtime-dsn.secret"
    dsn_file.write_text("host=127.0.0.1 port=55472 dbname=postiz_e3_fixture user=synthetic", encoding="utf-8")
    identity_file = target_identity_file(tmp_path, database_oid=16385)
    connection = FakeConnection()
    with pytest.raises(ValueError, match="POSTIZ_MIGRATION_TARGET_IDENTITY_MISMATCH"):
        MIGRATION.run_migration(receipt_dir, package_root, dsn_file,
                                target_identity_file=identity_file, allow_disposable_target=True,
                                provisioning_receipt_file=tmp_path / "provisioning-receipt.json",
                                connect_factory=lambda *_args, **_kwargs: connection)
    assert not any("ALTER TABLE" in statement or "CREATE INDEX" in statement
                   for statement in connection.statements)


def test_runner_rejects_dsn_database_name_mismatch_before_ddl(tmp_path):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    dsn_file = tmp_path / "runtime-dsn.secret"
    dsn_file.write_text(
        "host=127.0.0.1 port=55472 dbname=other_test user=synthetic", encoding="utf-8")
    identity_file = target_identity_file(tmp_path)
    connection = FakeConnection(database="other_test")
    with pytest.raises(ValueError, match="POSTIZ_MIGRATION_TARGET_IDENTITY_MISMATCH"):
        MIGRATION.run_migration(
            receipt_dir, package_root, dsn_file,
            target_identity_file=identity_file,
            provisioning_receipt_file=tmp_path / "provisioning-receipt.json",
            allow_disposable_target=True,
            connect_factory=lambda *_args, **_kwargs: connection,
        )
    assert not any("ALTER TABLE" in statement or "CREATE INDEX" in statement
                   for statement in connection.statements)


@pytest.mark.parametrize("identity_changes", [
    {"server_address": "127.0.0.2"},
    {"server_port": 55473},
])
def test_runner_rejects_target_endpoint_mismatch_before_ddl(tmp_path, identity_changes):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    dsn_file = tmp_path / "runtime-dsn.secret"
    dsn_file.write_text("host=127.0.0.1 port=55472 dbname=postiz_e3_fixture user=synthetic", encoding="utf-8")
    identity_file = target_identity_file(tmp_path, **identity_changes)
    connection = FakeConnection()
    with pytest.raises(ValueError, match="POSTIZ_MIGRATION_TARGET_IDENTITY_MISMATCH"):
        MIGRATION.run_migration(receipt_dir, package_root, dsn_file,
                                target_identity_file=identity_file,
                                provisioning_receipt_file=tmp_path / "provisioning-receipt.json",
                                allow_disposable_target=True,
                                connect_factory=lambda *_args, **_kwargs: connection)
    assert not any("ALTER TABLE" in statement or "CREATE INDEX" in statement
                   for statement in connection.statements)


@pytest.mark.parametrize("damage,reason", [
    ("malformed_identity", "POSTIZ_MIGRATION_TARGET_IDENTITY_INVALID"),
    ("receipt_hash_mismatch", "POSTIZ_MIGRATION_TARGET_IDENTITY_INVALID"),
])
def test_runner_rejects_malformed_target_attestation_before_connect(tmp_path, damage, reason):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    dsn_file = tmp_path / "runtime-dsn.secret"
    dsn_file.write_text("host=127.0.0.1 port=55472 dbname=postiz_e3_fixture user=synthetic", encoding="utf-8")
    identity_file = target_identity_file(tmp_path)
    if damage == "malformed_identity":
        identity_file.write_text("{not-json", encoding="utf-8")
    else:
        receipt_file = tmp_path / "provisioning-receipt.json"
        receipt_file.write_bytes(receipt_file.read_bytes() + b"changed")
    connect_calls = []
    with pytest.raises(ValueError, match=reason):
        MIGRATION.run_migration(receipt_dir, package_root, dsn_file,
                                target_identity_file=identity_file,
                                provisioning_receipt_file=tmp_path / "provisioning-receipt.json",
                                allow_disposable_target=True,
                                connect_factory=lambda *_args, **_kwargs: connect_calls.append(True))
    assert connect_calls == []


def test_runner_rejects_symlinked_target_identity_before_connect(tmp_path):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    dsn_file = tmp_path / "runtime-dsn.secret"
    dsn_file.write_text("host=127.0.0.1 port=55472 dbname=postiz_e3_fixture", encoding="utf-8")
    identity = target_identity_file(tmp_path)
    linked_identity = tmp_path / "linked-identity.json"
    try:
        linked_identity.symlink_to(identity)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation unavailable: {type(exc).__name__}")
    connect_calls = []
    with pytest.raises(ValueError, match="POSTIZ_MIGRATION_TARGET_IDENTITY_INVALID"):
        MIGRATION.run_migration(
            receipt_dir, package_root, dsn_file,
            target_identity_file=linked_identity,
            provisioning_receipt_file=tmp_path / "provisioning-receipt.json",
            allow_disposable_target=True,
            connect_factory=lambda *_args, **_kwargs: connect_calls.append(True),
        )
    assert connect_calls == []


def test_receipted_bundle_rejects_nested_symlink_escape(tmp_path):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    adapter = package_root / "adapter"
    external_adapter = tmp_path / "external-adapter"
    adapter.rename(external_adapter)
    try:
        adapter.symlink_to(external_adapter, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"directory symlink creation unavailable: {type(exc).__name__}")
    with pytest.raises(ValueError, match="POSTIZ_BUNDLE_ADAPTER_FILE_INVALID"):
        MIGRATION.verify_receipted_bundle(receipt_dir, package_root)


def test_runner_sanitizes_connection_failure(tmp_path):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    dsn_file = tmp_path / "runtime-dsn.secret"
    dsn_file.write_text("postgresql://do-not-disclose@127.0.0.1:55472/postiz_e3_fixture", encoding="utf-8")
    identity_file = target_identity_file(tmp_path)

    def failed_connect(*_args, **_kwargs):
        raise RuntimeError("do-not-disclose connection error")

    with pytest.raises(ValueError, match="POSTIZ_MIGRATION_APPLY_OR_READBACK_FAILED") as exc_info:
        MIGRATION.run_migration(receipt_dir, package_root, dsn_file,
                                target_identity_file=identity_file,
                                provisioning_receipt_file=tmp_path / "provisioning-receipt.json",
                                allow_disposable_target=True, connect_factory=failed_connect)
    assert "do-not-disclose" not in str(exc_info.value)


def test_runner_fails_closed_when_native_readback_is_wrong(tmp_path):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    dsn_file = tmp_path / "runtime-dsn.secret"
    dsn_file.write_text("postgresql://synthetic@127.0.0.1:55472/postiz_e3_fixture", encoding="utf-8")
    identity_file = target_identity_file(tmp_path)

    class WrongReadback(FakeConnection):
        def execute(self, query, params=None):
            cursor = super().execute(query, params)
            if self.applied and "column_name='timezoneName'" in str(query):
                self.result = ("character varying", "NO", None)
            return cursor

    with pytest.raises(ValueError, match="POSTIZ_MIGRATION_READBACK_FAILED"):
        MIGRATION.run_migration(receipt_dir, package_root, dsn_file,
                                target_identity_file=identity_file,
                                provisioning_receipt_file=tmp_path / "provisioning-receipt.json",
                                allow_disposable_target=True,
                                connect_factory=lambda *_args, **_kwargs: WrongReadback())


@pytest.mark.parametrize("fault,reason", [
    ("old_server", "POSTIZ_MIGRATION_TARGET_NOT_DISPOSABLE"),
    ("missing_column", "POSTIZ_MIGRATION_BASE_SCHEMA_MISMATCH"),
    ("wrong_timezone", "POSTIZ_MIGRATION_EXISTING_COLUMN_MISMATCH"),
])
def test_schema_preflight_rejects_unsafe_database_shapes_before_ddl(fault, reason):
    class UnsafeSchema(FakeConnection):
        def execute(self, query, params=None):
            cursor = super().execute(query, params)
            statement = str(query)
            if fault == "old_server" and "current_database(), current_schema()" in statement:
                self.result = (self.database, "public", 139999, "127.0.0.1", 55472, 16384)
            elif fault == "missing_column" and "information_schema.columns" in statement and "timezoneName" not in statement:
                self.rows = self.rows[:-1]
            elif fault == "wrong_timezone" and "column_name='timezoneName'" in statement:
                self.result = ("character varying", "NO", None)
            return cursor

    connection = UnsafeSchema()
    with pytest.raises(ValueError, match=reason):
        MIGRATION._check_schema(connection)
    assert not any("ALTER TABLE" in statement or "CREATE INDEX" in statement
                   for statement in connection.statements)


def test_receipted_bundle_rejects_tampered_archive_and_manifest(tmp_path):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    archive = receipt_dir / "candidate.tar.xz"
    archive.write_bytes(archive.read_bytes() + b"tampered")
    with pytest.raises(ValueError, match="POSTIZ_BUNDLE_ARCHIVE_DIGEST_MISMATCH"):
        MIGRATION.verify_receipted_bundle(receipt_dir, package_root)

    receipt_dir, package_root = bundle_fixture(tmp_path / "manifest-case")
    manifest_path = package_root / "bundle-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["postiz_source_commit"] = "2" * 40
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="POSTIZ_BUNDLE_MANIFEST_MISMATCH"):
        MIGRATION.verify_receipted_bundle(receipt_dir, package_root)


def test_partial_concurrent_index_failure_is_sanitized_and_not_retried(tmp_path):
    receipt_dir, package_root = bundle_fixture(tmp_path)
    dsn_file = tmp_path / "runtime-dsn.secret"
    dsn_file.write_text("postgresql://never-print@127.0.0.1:55472/postiz_e3_fixture", encoding="utf-8")
    identity_file = target_identity_file(tmp_path)

    class PartialIndexFailure(FakeConnection):
        def __init__(self):
            super().__init__()
            self.connect_attempts = 0
            self.index_attempts = 0

        def execute(self, query, params=None):
            if str(query).lstrip().startswith("CREATE INDEX CONCURRENTLY"):
                self.index_attempts += 1
                if self.index_attempts == 3:
                    self.statements.append(str(query))
                    raise RuntimeError("private DSN must not escape")
            return super().execute(query, params)

    connection = PartialIndexFailure()

    def connect_factory(*_args, **_kwargs):
        connection.connect_attempts += 1
        return connection

    with pytest.raises(ValueError, match="POSTIZ_MIGRATION_APPLY_OR_READBACK_FAILED") as exc_info:
        MIGRATION.run_migration(receipt_dir, package_root, dsn_file,
                                target_identity_file=identity_file,
                                provisioning_receipt_file=tmp_path / "provisioning-receipt.json",
                                allow_disposable_target=True,
                                connect_factory=connect_factory)
    assert "private DSN" not in str(exc_info.value)
    assert connection.connect_attempts == 1
    assert connection.index_attempts == 3
