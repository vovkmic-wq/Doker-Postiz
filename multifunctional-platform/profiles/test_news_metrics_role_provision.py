from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path

import pytest
import yaml

from news_metrics_role_provision import provision


class Cursor:
    def __init__(self):
        self.query = None
        self.statements = []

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
            return (True, True)
        if self.query.startswith("SELECT rolsuper,rolcreatedb"):
            return None
        raise AssertionError("unexpected SQL fetch")

    def fetchall(self):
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

