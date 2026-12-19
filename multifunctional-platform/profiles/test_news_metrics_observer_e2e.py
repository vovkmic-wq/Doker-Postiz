"""Opt-in loopback PostgreSQL integration for the complete NEWS D12 metrics path.

This test is skipped unless two separately guarded disposable PostgreSQL
databases are explicitly configured. It never contacts source URLs or external
publishing targets.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import stat
import sys
import uuid

import pytest

from news_metrics_role_provision import _read_dsn as _read_news_dsn, provision as provision_news_metrics
from news_prepare_schema import migrate as migrate_news_schema, news_metrics_role_name
from registry import (
    apply_profile_command,
    initialize as initialize_control_schema,
    metrics_role_name,
    provision_instance_metrics_role,
    set_source_polling_activation,
    validate_database_conninfo,
)


_OPT_IN = "EDITORIAL_D12_NEWS_METRICS_E2E_DISPOSABLE"
_OPT_IN_VALUE = "I_UNDERSTAND_DISPOSABLE_LOOPBACK_POSTGRES"
_DB_MARKER = "d12-news-metrics-e2e-disposable-v1"
_CONTROL_DATABASE = "editorial_control"
_NEWS_BOOTSTRAP_DATABASE = "news_metrics_fixture_editorial"
_LOOPBACK = "127.0.0.1"
_E8 = Path(__file__).parents[1] / "deployment" / "e8"
if str(_E8) not in sys.path:
    sys.path.insert(0, str(_E8))

import application_metrics_observer as observer  # noqa: E402


def _required_environment(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"required opt-in setting {name} is missing")
    return value


def _private_dsn_file(path_value: str) -> str:
    """Read a private DSN file without following links or exposing its contents."""
    try:
        path = Path(path_value)
        before = path.lstat()
        if (not stat.S_ISREG(before.st_mode) or before.st_size > 8192
                or stat.S_IMODE(before.st_mode) & 0o077):
            raise ValueError
        value = _read_news_dsn(path_value)
    except (OSError, ValueError):
        pytest.fail("private PostgreSQL DSN file is invalid [value redacted]")
    return value


def _write_private(path: Path, value: bytes) -> None:
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        offset = 0
        while offset < len(value):
            written = os.write(descriptor, value[offset:])
            if written <= 0:
                raise OSError("private test file write made no progress")
            offset += written
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


@contextmanager
def _connect(psycopg, dsn: str, **kwargs):
    try:
        connection = psycopg.connect(dsn, connect_timeout=5, **kwargs)
    except Exception:
        raise RuntimeError("D12_METRICS_E2E_DATABASE_CONNECT_FAILED") from None
    try:
        yield connection
    finally:
        connection.close()


def _server_identity(connection, *, database: str, user: str, marker: str = _DB_MARKER) -> None:
    with connection.transaction(), connection.cursor() as cursor:
        # Role provisioners must place a random password in CREATE/ALTER ROLE
        # SQL. On this disposable cluster, disable every PostgreSQL statement
        # logging path that could retain that ephemeral credential first.
        cursor.execute("SET log_statement = 'none'")
        cursor.execute("SET log_min_duration_statement = -1")
        cursor.execute("SET log_min_duration_sample = -1")
        cursor.execute("SET log_min_error_statement = 'panic'")
        cursor.execute("SET log_parameter_max_length = 0")
        cursor.execute("SET log_parameter_max_length_on_error = 0")
        cursor.execute(
            "SELECT current_setting('log_statement'),"
            "current_setting('log_min_duration_statement'),"
            "current_setting('log_min_duration_sample'),"
            "current_setting('log_min_error_statement'),"
            "current_setting('log_parameter_max_length'),"
            "current_setting('log_parameter_max_length_on_error'),"
            "COALESCE((SELECT setting FROM pg_settings WHERE name='pgaudit.log'),'none'),"
            "COALESCE((SELECT setting FROM pg_settings WHERE name='shared_preload_libraries'),''),"
            "current_setting('session_preload_libraries'),"
            "current_setting('local_preload_libraries')"
        )
        logging = cursor.fetchone()
        if (logging[:6] != ("none", "-1", "-1", "panic", "0", "0")
                or (logging[6] != "none")
                or any(entry.strip() for entry in logging[7:])):
            pytest.fail("database logging/preload policy cannot safely contain disposable role passwords")
        cursor.execute(
            "SELECT current_database(),current_user,host(inet_server_addr()),"
            "inet_server_port(),rolsuper,shobj_description(d.oid,'pg_database') "
            "FROM pg_roles r CROSS JOIN pg_database d "
            "WHERE r.rolname=current_user AND d.datname=current_database()"
        )
        identity = cursor.fetchone()
    if identity != (database, user, _LOOPBACK, 5432, True, marker):
        pytest.fail("PostgreSQL disposable database identity/marker mismatch")


def _role_identity(connection, role: str) -> tuple[int, str] | None:
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            "SELECT oid,shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname=%s",
            (role,),
        )
        return cursor.fetchone()


def _drop_marked_role(connection, psycopg, role: str, marker: str,
                      expected_oid: int | None, *, control_instance: str | None = None) -> None:
    """Drop only a role whose creation marker and captured OID still match."""
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            "SELECT oid,shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname=%s",
            (role,),
        )
        row = cursor.fetchone()
        if row is None:
            return
        role_oid, comment = row
        if comment != marker or (expected_oid is not None and role_oid != expected_oid):
            raise RuntimeError("D12_METRICS_E2E_ROLE_IDENTITY_CHANGED")
        if control_instance is not None:
            cursor.execute(
                "DELETE FROM editorial_control.metrics_role_instances "
                "WHERE role_name=%s AND instance_id=%s", (role, control_instance),
            )
        cursor.execute(psycopg.sql.SQL("DROP OWNED BY {}").format(psycopg.sql.Identifier(role)))
        cursor.execute(
            "SELECT oid,shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname=%s",
            (role,),
        )
        if cursor.fetchone() != (role_oid, marker):
            raise RuntimeError("D12_METRICS_E2E_ROLE_IDENTITY_CHANGED")
        cursor.execute(psycopg.sql.SQL("DROP ROLE {}").format(psycopg.sql.Identifier(role)))


def _profile(instance_id: str, source_id: str) -> dict:
    value = json.loads((Path(__file__).with_name("examples") / "news.json").read_text(
        encoding="utf-8"))
    value["instance_id"] = instance_id
    value["topics"]["include"] = ["synthetic D12 metrics check"]
    value["topics"]["languages"] = ["ru"]
    value["pipeline"]["translation"] = "none"
    value["sources"] = [{
        "source_id": source_id,
        "kind": "rss",
        "url": "https://metrics-fixture.invalid/feed.xml",
        "enabled": False,
        "collector": {"max_items_per_run": 1, "language_hint": "ru", "full_text": False},
        "rights": {
            "status": "verified", "basis": "synthetic test fixture",
            "evidence_hashes": [secrets.token_hex(32)], "allowed_uses": ["summary"],
        },
    }]
    return value


def test_news_metrics_roles_real_probe_and_observer_on_disposable_loopback_postgres(tmp_path):
    if os.environ.get(_OPT_IN) != _OPT_IN_VALUE:
        pytest.skip(f"set {_OPT_IN} to the exact documented disposable value")
    if os.name != "posix":
        pytest.skip("the real metrics probe requires POSIX private-file permissions")
    psycopg = pytest.importorskip("psycopg")

    control_user = _required_environment("EDITORIAL_D12_METRICS_E2E_CONTROL_SUPERUSER")
    news_user = _required_environment("EDITORIAL_D12_METRICS_E2E_NEWS_SUPERUSER")
    control_admin_dsn = _private_dsn_file(
        _required_environment("EDITORIAL_D12_METRICS_E2E_CONTROL_DSN_FILE"))
    news_bootstrap_dsn = _private_dsn_file(
        _required_environment("EDITORIAL_D12_METRICS_E2E_NEWS_DSN_FILE"))
    try:
        validate_database_conninfo(
            control_admin_dsn, expected_db=_CONTROL_DATABASE,
            expected_host=_LOOPBACK, expected_user=control_user,
        )
        validate_database_conninfo(
            news_bootstrap_dsn, expected_db=_NEWS_BOOTSTRAP_DATABASE,
            expected_host=_LOOPBACK, expected_user=news_user,
        )
    except Exception:
        pytest.fail("PostgreSQL DSN must identify the exact loopback disposable fixture")

    fixture_nonce = secrets.token_hex(8)
    instance_id = "news-metrics-e2e-" + fixture_nonce
    database_name = instance_id.replace("-", "_") + "_editorial"
    source_id = "fixture-" + fixture_nonce
    control_role = metrics_role_name(instance_id)
    news_role = news_metrics_role_name(instance_id)
    runtime_role = "poll_" + instance_id.replace("-", "_")
    control_marker = "metrics-role-test:" + secrets.token_hex(16)
    news_marker = "news-metrics-test:" + secrets.token_hex(16)
    runtime_marker = "news-metrics-test:" + secrets.token_hex(16)
    database_marker = "news-metrics-e2e-db:" + secrets.token_hex(16)
    control_password = secrets.token_urlsafe(36)
    news_password = secrets.token_urlsafe(36)
    runtime_password = secrets.token_urlsafe(36)
    new_database_oid: int | None = None
    database_creation_attempted = False
    control_role_attempted = False
    news_roles_attempted = False
    control_role_oid: int | None = None
    news_role_oid: int | None = None
    runtime_role_oid: int | None = None
    observer_output = tmp_path / "observation.jsonl"
    observer_lock_dir = tmp_path / "locks"
    observer_lock_dir.mkdir(mode=0o700)
    control_metrics_file = tmp_path / "control-metrics.dsn"
    news_metrics_file = tmp_path / "news-metrics.dsn"
    token_file = tmp_path / "source-token.key"
    wrapper = tmp_path / "run_probe.py"

    try:
        with _connect(psycopg, control_admin_dsn) as control_admin:
            _server_identity(control_admin, database=_CONTROL_DATABASE, user=control_user)
            initialize_control_schema(control_admin)
            with control_admin.transaction(), control_admin.cursor() as cursor:
                cursor.execute("SELECT 1 FROM editorial_control.instances WHERE instance_id=%s",
                               (instance_id,))
                if cursor.fetchone() is not None:
                    pytest.fail("random synthetic control instance collision; refusing mutation")
                cursor.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (control_role,))
                if cursor.fetchone() is not None:
                    pytest.fail("random synthetic control role collision; refusing mutation")
            config = _profile(instance_id, source_id)
            profile_created = apply_profile_command(
                control_admin, command_id=str(uuid.uuid4()), actor="d12-metrics-e2e",
                config=config, expected_revision=None,
            )
            set_source_polling_activation(
                control_admin, command_id=str(uuid.uuid4()), actor="d12-metrics-e2e",
                instance_id=instance_id, expected_profile_revision=profile_created["revision"],
                expected_activation_revision=0, state="polling", source_ids=[source_id],
            )
            control_role_attempted = True
            provision_instance_metrics_role(
                control_admin, instance_id=instance_id, password=control_password,
                require_new=True, creation_marker=control_marker,
            )
            control_role_oid = _role_identity(control_admin, control_role)[0]

        control_metrics_dsn = psycopg.conninfo.make_conninfo(
            control_admin_dsn, user=control_role, password=control_password)
        news_admin_dsn = psycopg.conninfo.make_conninfo(
            news_bootstrap_dsn, dbname=database_name)
        with _connect(psycopg, news_bootstrap_dsn) as news_bootstrap:
            _server_identity(news_bootstrap, database=_NEWS_BOOTSTRAP_DATABASE, user=news_user)
            with news_bootstrap.transaction(), news_bootstrap.cursor() as cursor:
                cursor.execute("SELECT 1 FROM pg_database WHERE datname=%s", (database_name,))
                if cursor.fetchone() is not None:
                    pytest.fail("random synthetic NEWS database collision; refusing mutation")
                cursor.execute("SELECT 1 FROM pg_roles WHERE rolname IN (%s,%s)",
                               (news_role, runtime_role))
                if cursor.fetchone() is not None:
                    pytest.fail("random synthetic NEWS role collision; refusing mutation")
        with _connect(psycopg, news_bootstrap_dsn, autocommit=True) as news_bootstrap:
            with news_bootstrap.cursor() as cursor:
                # Set before issuing CREATE DATABASE so a lost acknowledgement is
                # reconciled by marker/OID read-back in the finally block.
                database_creation_attempted = True
                cursor.execute(psycopg.sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(
                    psycopg.sql.Identifier(database_name)))

        with _connect(psycopg, news_admin_dsn) as news_admin:
            with news_admin.transaction(), news_admin.cursor() as cursor:
                cursor.execute(psycopg.sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                    psycopg.sql.Identifier(database_name), psycopg.sql.Literal(database_marker)))
                cursor.execute("SELECT oid,shobj_description(oid,'pg_database') "
                               "FROM pg_database WHERE datname=current_database()")
                database_identity = cursor.fetchone()
            if database_identity is None or database_identity[1] != database_marker:
                raise RuntimeError("D12_METRICS_E2E_DATABASE_MARKER_FAILED")
            new_database_oid = database_identity[0]
            _server_identity(news_admin, database=database_name, user=news_user, marker=database_marker)
            runtime_dsn = psycopg.conninfo.make_conninfo(
                news_admin_dsn, user=runtime_role, password=runtime_password)
            news_metrics_dsn = psycopg.conninfo.make_conninfo(
                news_admin_dsn, user=news_role, password=news_password)
            news_roles_attempted = True
            with news_admin.transaction(), news_admin.cursor() as cursor:
                cursor.execute(psycopg.sql.SQL(
                    "CREATE ROLE {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER NOCREATEDB "
                    "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                ).format(psycopg.sql.Identifier(runtime_role), psycopg.sql.Literal(runtime_password)))
                cursor.execute(psycopg.sql.SQL("COMMENT ON ROLE {} IS {}").format(
                    psycopg.sql.Identifier(runtime_role), psycopg.sql.Literal(runtime_marker)))
                cursor.execute("SELECT oid FROM pg_roles WHERE rolname=%s", (runtime_role,))
                runtime_role_oid = cursor.fetchone()[0]
            provision_news_metrics(
                news_admin, instance_id=instance_id, password=news_password,
                require_new=True, creation_marker=news_marker,
            )
            news_role_oid = _role_identity(news_admin, news_role)[0]
            with news_admin.transaction():
                migrate_news_schema(
                    news_admin, runtime_dsn, news_metrics_dsn, instance_id=instance_id,
                    connect_factory=psycopg.connect,
                )
            now = datetime.now(timezone.utc).timestamp()
            poll_state = {
                "consecutive_failures": 0,
                "last_attempt_at": now - 300,
                "last_success_at": now - 300,
                "next_poll_at": now - 300,
                "last_error_code": None,
                "last_outcome": "success",
            }
            with news_admin.transaction(), news_admin.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO editorial_news.source_poll_state "
                    "(instance_id,source_id,state,revision) VALUES (%s,%s,%s::jsonb,1)",
                    (instance_id, source_id, json.dumps(poll_state, separators=(",", ":"))),
                )
                cursor.executemany(
                    "INSERT INTO editorial_news.prepare_claims "
                    "(instance_id,observation_id,claim_id,profile_revision,evidence_sha256,state,updated_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,to_timestamp(%s))",
                    [
                        (scope, f"fixture-{index}", str(uuid.uuid4()), profile_created["revision"],
                         "a" * 64, state, now - 120)
                        for index, (scope, state) in enumerate((
                            (instance_id, "bound"),
                            (instance_id, "model_started"),
                            (instance_id, "blocked_unknown"),
                            (instance_id, "completed"),
                            (f"{instance_id}-other", "blocked_unknown"),
                        ))
                    ],
                )

        _write_private(control_metrics_file, control_metrics_dsn.encode("utf-8"))
        _write_private(news_metrics_file, news_metrics_dsn.encode("utf-8"))
        _write_private(token_file, secrets.token_bytes(32))
        probe_arguments = [
            "--instance", instance_id,
            "--control-dsn-file", str(control_metrics_file),
            "--news-metrics-dsn-file", str(news_metrics_file),
            "--source-token-key-file", str(token_file),
        ]
        wrapper.write_text(
            "import sys\n"
            f"sys.path.insert(0, {str(Path(__file__).parent)!r})\n"
            f"sys.path.insert(0, {str(_E8)!r})\n"
            "from probe_news_application_metrics import main\n"
            f"raise SystemExit(main({probe_arguments!r}))\n",
            encoding="utf-8",
        )
        os.chmod(wrapper, 0o600)
        observer.observe(
            [sys.executable, str(wrapper)],
            type("ObserverArgs", (), {
                "count": 1, "period": 6, "timeout": 5, "max_age": 90,
                "lock_dir": observer_lock_dir, "output": observer_output,
                "instance": instance_id, "profile": "news", "window_id": "e2e-" + fixture_nonce,
            })(),
        )
        rows = [json.loads(line) for line in observer_output.read_text(encoding="utf-8").splitlines()]
        assert len(rows) == 1
        row = rows[0]
        assert row["schema"] == "editorial-application-observation-v2"
        assert row["instance_id"] == instance_id and row["profile"] == "news"
        assert row["state"] == "observed"
        assert row["coverage"] == "partial"  # backup/restore and quarantine are intentionally unavailable
        assert row["metrics"]["source_lag"]["state"] == "observed"
        assert row["metrics"]["source_lag"]["value"][0]["source_key"].startswith("src-")
        assert row["metrics"]["pending_count"]["value"] == 2
        assert row["metrics"]["unknown_count"]["value"] == 1
        assert row["metrics"]["model_queue_count"]["value"] == 1
        assert row["metrics"]["model_queue_oldest_age_seconds"]["value"] >= 120
        assert "metrics-fixture.invalid" not in observer_output.read_text(encoding="utf-8")
        assert control_password not in observer_output.read_text(encoding="utf-8")
        assert news_password not in observer_output.read_text(encoding="utf-8")
    finally:
        cleanup_failures: list[str] = []

        def attempt_cleanup(code: str, operation) -> None:
            try:
                operation()
            except Exception:
                cleanup_failures.append(code)

        for secret_file in (control_metrics_file, news_metrics_file, token_file, wrapper):
            attempt_cleanup(
                "D12_METRICS_E2E_SECRET_FILE_CLEANUP_UNKNOWN",
                lambda path=secret_file: path.unlink(missing_ok=True),
            )
        if database_creation_attempted:
            def drop_marked_database() -> None:
                with _connect(psycopg, news_bootstrap_dsn, autocommit=True) as cleanup_bootstrap:
                    with cleanup_bootstrap.transaction(), cleanup_bootstrap.cursor() as cursor:
                        cursor.execute(
                            "SELECT oid,shobj_description(oid,'pg_database') FROM pg_database "
                            "WHERE datname=%s", (database_name,),
                        )
                        database_identity = cursor.fetchone()
                        if database_identity is not None:
                            if (database_identity[1] != database_marker
                                    or (new_database_oid is not None
                                        and database_identity[0] != new_database_oid)):
                                raise RuntimeError("database identity mismatch")
                            cursor.execute("SELECT 1 FROM pg_stat_activity WHERE datname=%s",
                                           (database_name,))
                            if cursor.fetchone() is not None:
                                raise RuntimeError("database still has active sessions")
                    if database_identity is not None:
                        with cleanup_bootstrap.cursor() as cursor:
                            cursor.execute(psycopg.sql.SQL("DROP DATABASE {}").format(
                                psycopg.sql.Identifier(database_name)))
            attempt_cleanup("D12_METRICS_E2E_DATABASE_CLEANUP_UNKNOWN", drop_marked_database)
            if news_roles_attempted:
                def drop_news_roles() -> None:
                    with _connect(psycopg, news_bootstrap_dsn) as cleanup_news_roles:
                        _drop_marked_role(cleanup_news_roles, psycopg, news_role,
                                          news_marker, news_role_oid)
                        _drop_marked_role(cleanup_news_roles, psycopg, runtime_role,
                                          runtime_marker, runtime_role_oid)
                attempt_cleanup("D12_METRICS_E2E_NEWS_ROLE_CLEANUP_UNKNOWN", drop_news_roles)
        if control_role_attempted:
            def drop_control_role() -> None:
                with _connect(psycopg, control_admin_dsn) as cleanup_control:
                    _drop_marked_role(cleanup_control, psycopg, control_role,
                                      control_marker, control_role_oid,
                                      control_instance=instance_id)
            attempt_cleanup("D12_METRICS_E2E_CONTROL_ROLE_CLEANUP_UNKNOWN", drop_control_role)
        if cleanup_failures:
            raise RuntimeError("D12_METRICS_E2E_CLEANUP_UNKNOWN:" + ",".join(cleanup_failures)) from None
