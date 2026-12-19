from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path

import pytest
import yaml

import news_metrics_role_provision as role_provision
from news_metrics_role_provision import _read_dsn, provision


class Cursor:
    def __init__(self, *, existing=None, owned=False, cross_database=False,
                 memberships=(), admin_flags=(True, True)):
        self.query = None
        self.statements = []
        self.existing = existing
        self.owned = owned
        self.cross_database = cross_database
        self.memberships = memberships
        self.admin_flags = admin_flags

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params=None):
        self.query = query
        self.statements.append((query, params))

    def fetchone(self):
        if self.query == "SELECT current_database(),current_user":
            return ("news_fixture_editorial", "news_admin")
        if self.query == "SELECT rolsuper FROM pg_roles WHERE rolname=%s":
            return (self.admin_flags[0],)
        if self.query.startswith("SELECT rolsuper,rolcreatedb"):
            return self.existing
        if self.query.startswith("SELECT EXISTS"):
            return (self.owned if "deptype='o'" in self.query else self.cross_database,)
        if self.query == "SELECT current_database()":
            return ("news_fixture_editorial",)
        raise AssertionError("unexpected SQL fetch")

    def fetchall(self):
        if self.query.startswith("SELECT granted.rolname,member.rolname"):
            return self.memberships
        return []


class Connection:
    def __init__(self):
        self._cursor = Cursor()

    def transaction(self):
        return nullcontext()

    def cursor(self):
        return self._cursor

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def test_provision_creates_exact_nonprivileged_instance_login():
    connection = Connection()
    role = provision(connection, instance_id="news-fixture", password="m" * 40)
    assert role == "nmetrics_news_fixture"
    rendered = "\n".join(str(statement) for statement, _ in connection._cursor.statements)
    assert "NOINHERIT" in rendered
    assert "NOSUPERUSER" in rendered
    assert "NOCREATEDB" in rendered
    assert "NOCREATEROLE" in rendered
    assert "NOREPLICATION" in rendered
    assert "NOBYPASSRLS" in rendered
    assert "GRANT CONNECT" in rendered


@pytest.mark.parametrize("instance_id,password", [
    ("News-Fixture", "m" * 40),
    ("news-fixture", "short"),
])
def test_provision_rejects_untrusted_identity_or_short_password(instance_id, password):
    with pytest.raises(ValueError):
        provision(Connection(), instance_id=instance_id, password=password)


def test_provision_rejects_database_mismatch_before_role_mutation():
    connection = Connection()
    with pytest.raises(ValueError, match="NEWS_METRICS_DATABASE_SCOPE_INVALID"):
        provision(connection, instance_id="news-other", password="m" * 40)
    assert connection._cursor.statements == [("SELECT current_database(),current_user", None)]


def test_provision_requires_superuser():
    connection = Connection()
    connection._cursor.admin_flags = (False, False)
    with pytest.raises(ValueError, match="NEWS_METRICS_SUPERUSER_REQUIRED"):
        provision(connection, instance_id="news-fixture", password="m" * 40)
    assert len(connection._cursor.statements) == 2


def test_provision_rejects_createrole_without_superuser():
    connection = Connection()
    connection._cursor.admin_flags = (False, True)
    with pytest.raises(ValueError, match="NEWS_METRICS_SUPERUSER_REQUIRED"):
        provision(connection, instance_id="news-fixture", password="m" * 40)
    assert connection._cursor.statements == [
        ("SELECT current_database(),current_user", None),
        ("SELECT rolsuper FROM pg_roles WHERE rolname=%s", ("news_admin",)),
    ]


def test_provision_resets_existing_role_and_revokes_membership():
    role_name = "nmetrics_news_fixture"
    connection = Connection()
    connection._cursor.existing = (False, True, False, False, False)
    connection._cursor.memberships = [("editorial_admin", role_name)]
    assert provision(connection, instance_id="news-fixture", password="m" * 40) == role_name
    rendered = "\n".join(str(query) for query, _ in connection._cursor.statements)
    assert "ALTER ROLE" in rendered and "NOINHERIT" in rendered
    assert "REVOKE" in rendered and "DROP OWNED BY" in rendered


def test_provision_require_new_refuses_existing_role_without_mutation():
    connection = Connection()
    connection._cursor.existing = (False, False, False, False, False)
    with pytest.raises(ValueError, match="NEWS_METRICS_ROLE_ALREADY_EXISTS"):
        provision(connection, instance_id="news-fixture", password="m" * 40, require_new=True)
    rendered = "\n".join(str(query) for query, _ in connection._cursor.statements)
    assert "ALTER ROLE" not in rendered
    assert "DROP OWNED BY" not in rendered
    assert "REVOKE" not in rendered


def test_provision_creation_marker_is_only_allowed_for_new_role():
    with pytest.raises(ValueError, match="NEWS_METRICS_CREATION_MARKER_INVALID"):
        provision(
            Connection(), instance_id="news-fixture", password="m" * 40,
            creation_marker="news-metrics-test:" + "a" * 32,
        )


def test_provision_writes_creation_marker_for_a_new_test_role():
    connection = Connection()
    marker = "news-metrics-test:" + "b" * 32
    provision(
        connection, instance_id="news-fixture", password="m" * 40,
        require_new=True, creation_marker=marker,
    )
    rendered = "\n".join(str(query) for query, _ in connection._cursor.statements)
    assert "COMMENT ON ROLE" in rendered
    assert marker in rendered


@pytest.mark.parametrize(("owned", "cross_database", "reason"), [
    (True, False, "NEWS_METRICS_ROLE_OWNS_OBJECTS"),
    (False, True, "NEWS_METRICS_ROLE_CROSS_DATABASE_PRIVILEGES"),
])
def test_provision_fails_closed_for_existing_role_dependencies(owned, cross_database, reason):
    connection = Connection()
    connection._cursor.existing = (False, False, False, False, False)
    connection._cursor.owned = owned
    connection._cursor.cross_database = cross_database
    with pytest.raises(ValueError, match=reason):
        provision(connection, instance_id="news-fixture", password="m" * 40)
    rendered = "\n".join(str(query) for query, _ in connection._cursor.statements)
    assert "ALTER ROLE" not in rendered and "DROP OWNED BY" not in rendered


def test_dsn_reader_accepts_bounded_regular_file_and_rejects_invalid_contents(tmp_path):
    secret = tmp_path / "metrics.dsn"
    secret.write_text("host=postgres dbname=news_fixture_editorial user=nmetrics_news_fixture\n",
                      encoding="utf-8")
    secret.chmod(0o600)
    assert _read_dsn(str(secret)) == (
        "host=postgres dbname=news_fixture_editorial user=nmetrics_news_fixture"
    )
    secret.write_bytes(b"host=\xff")
    with pytest.raises(ValueError, match="NEWS_METRICS_SECRET_INVALID"):
        _read_dsn(str(secret))
    secret.write_bytes(b"x" * 8193)
    with pytest.raises(ValueError, match="NEWS_METRICS_SECRET_INVALID"):
        _read_dsn(str(secret))


def test_dsn_reader_rejects_symlink(tmp_path):
    target = tmp_path / "target"
    target.write_text("host=postgres", encoding="utf-8")
    link = tmp_path / "linked-secret"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlink creation is unavailable")
    with pytest.raises(ValueError, match="NEWS_METRICS_SECRET_INVALID"):
        _read_dsn(str(link))


def _configure_main_env(monkeypatch, tmp_path, *, admin_dsn=None, metrics_dsn=None):
    admin_file = tmp_path / "superuser.dsn"
    metrics_file = tmp_path / "metrics.dsn"
    admin_file.write_text(admin_dsn or (
        "host=postgres dbname=news_fixture_editorial user=news_admin password=" + "a" * 40
    ), encoding="utf-8")
    metrics_file.write_text(metrics_dsn or (
        "host=postgres dbname=news_fixture_editorial "
        "user=nmetrics_news_fixture password=" + "m" * 40
    ), encoding="utf-8")
    admin_file.chmod(0o600)
    metrics_file.chmod(0o600)
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "news-fixture")
    monkeypatch.setenv("EDITORIAL_DATABASE_NAME", "news_fixture_editorial")
    monkeypatch.setenv("EDITORIAL_DATABASE_HOST", "postgres")
    monkeypatch.setenv("EDITORIAL_NEWS_METRICS_SUPERUSER_USER", "news_admin")
    monkeypatch.setenv("EDITORIAL_NEWS_METRICS_SUPERUSER_DSN_FILE", str(admin_file))
    monkeypatch.setenv("EDITORIAL_NEWS_METRICS_DSN_FILE", str(metrics_file))


@pytest.mark.parametrize(("admin_dsn", "metrics_dsn", "reason"), [
    ("host=other dbname=news_fixture_editorial user=news_admin password=a",
     "host=postgres dbname=news_fixture_editorial user=nmetrics_news_fixture password=m",
     "NEWS_METRICS_DATABASE_HOST_MISMATCH"),
    ("host=postgres dbname=other user=news_admin password=a",
     "host=postgres dbname=news_fixture_editorial user=nmetrics_news_fixture password=m",
     "NEWS_METRICS_DATABASE_NAME_MISMATCH"),
    ("host=postgres dbname=news_fixture_editorial user=wrong password=a",
     "host=postgres dbname=news_fixture_editorial user=nmetrics_news_fixture password=m",
     "NEWS_METRICS_DATABASE_USER_MISMATCH"),
    ("host=postgres dbname=news_fixture_editorial user=news_admin password=a",
     "host=postgres dbname=news_fixture_editorial user=wrong password=m",
     "NEWS_METRICS_DATABASE_USER_MISMATCH"),
    ("host=postgres dbname=news_fixture_editorial user=news_admin password=" + "a" * 40,
     "host=postgres dbname=news_fixture_editorial user=nmetrics_news_fixture password=" + "a" * 40,
     "NEWS_METRICS_CREDENTIALS_NOT_DISTINCT"),
])
def test_main_rejects_dsn_scope_mismatches_before_connect(
    monkeypatch, tmp_path, admin_dsn, metrics_dsn, reason,
):
    _configure_main_env(monkeypatch, tmp_path, admin_dsn=admin_dsn, metrics_dsn=metrics_dsn)
    with pytest.raises(ValueError, match=reason):
        role_provision.main()


def test_main_provisions_only_after_exact_dsn_checks(monkeypatch, tmp_path, capsys):
    import psycopg

    _configure_main_env(monkeypatch, tmp_path)
    connection = Connection()
    calls = []
    monkeypatch.setattr(psycopg, "connect", lambda dsn, **kwargs: (calls.append((dsn, kwargs)), connection)[1])
    assert role_provision.main() == 0
    assert calls == [(
        "host=postgres dbname=news_fixture_editorial user=news_admin password=" + "a" * 40,
        {"connect_timeout": 5},
    )]
    assert capsys.readouterr().out == "NEWS_METRICS_ROLE_READY:nmetrics_news_fixture\n"


def test_compose_runs_role_provisioner_before_news_schema_and_keeps_admin_secret_one_shot():
    root = Path(__file__).parent
    compose = yaml.safe_load((root / "compose.news-prepare.yaml").read_text(encoding="utf-8"))
    role_init = compose["services"]["news-metrics-role-init"]
    schema = compose["services"]["news-prepare-schema"]
    assert role_init["entrypoint"] == [
        "/opt/venv/bin/python", "-m", "news_metrics_role_provision",
    ]
    assert role_init["secrets"] == ["news_metrics_superuser_dsn", "news_metrics_dsn"]
    assert role_init["environment"]["EDITORIAL_NEWS_METRICS_SUPERUSER_DSN_FILE"] == (
        "/run/secrets/news_metrics_superuser_dsn"
    )
    assert role_init["restart"] == "no" and role_init["read_only"] is True
    assert "ports" not in role_init and "docker.sock" not in str(role_init)
    assert schema["depends_on"]["news-metrics-role-init"]["condition"] == (
        "service_completed_successfully"
    )
    dockerfile = (root / "Dockerfile.news-prepare").read_text(encoding="utf-8")
    assert "news_metrics_role_provision.py" in dockerfile
    assert "USER 10001:10001" in dockerfile
