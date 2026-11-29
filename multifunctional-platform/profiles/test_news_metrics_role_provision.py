from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path

import pytest
import yaml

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
        if self.query.startswith("SELECT rolsuper,rolcreaterole"):
            return self.admin_flags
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


def test_provision_rejects_admin_without_create_role():
    connection = Connection()
    connection._cursor.admin_flags = (False, False)
    with pytest.raises(ValueError, match="NEWS_METRICS_PROVISIONER_PRIVILEGE_REQUIRED"):
        provision(connection, instance_id="news-fixture", password="m" * 40)
    assert len(connection._cursor.statements) == 2


def test_provision_resets_existing_role_and_revokes_membership():
    role_name = "nmetrics_news_fixture"
    connection = Connection()
    connection._cursor.existing = (False, True, False, False, False)
    connection._cursor.memberships = [("editorial_admin", role_name)]
    assert provision(connection, instance_id="news-fixture", password="m" * 40) == role_name
    rendered = "\n".join(str(query) for query, _ in connection._cursor.statements)
    assert "ALTER ROLE" in rendered and "NOINHERIT" in rendered
    assert "REVOKE" in rendered and "DROP OWNED BY" in rendered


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


def test_compose_runs_role_provisioner_before_news_schema_and_keeps_admin_secret_one_shot():
    root = Path(__file__).parent
    compose = yaml.safe_load((root / "compose.news-prepare.yaml").read_text(encoding="utf-8"))
    role_init = compose["services"]["news-metrics-role-init"]
    schema = compose["services"]["news-prepare-schema"]
    assert role_init["entrypoint"] == [
        "/opt/venv/bin/python", "-m", "news_metrics_role_provision",
    ]
    assert role_init["secrets"] == ["news_metrics_admin_dsn", "news_metrics_dsn"]
    assert role_init["restart"] == "no" and role_init["read_only"] is True
    assert "ports" not in role_init and "docker.sock" not in str(role_init)
    assert schema["depends_on"]["news-metrics-role-init"]["condition"] == (
        "service_completed_successfully"
    )
    dockerfile = (root / "Dockerfile.news-prepare").read_text(encoding="utf-8")
    assert "news_metrics_role_provision.py" in dockerfile
    assert "USER 10001:10001" in dockerfile
