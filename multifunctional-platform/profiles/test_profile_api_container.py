"""Static Docker isolation checks for the 0.15.28 profile API overlay."""

from pathlib import Path

import yaml


ROOT = Path(__file__).parent


def test_validated_libpq_secret_reaches_sqlalchemy_with_exact_credentials_and_options():
    from psycopg.conninfo import make_conninfo
    from sqlalchemy.engine import make_url
    from profiles_api_entry import _sqlalchemy_url, validate_database_dsn

    password = "synthetic :@%/ +"
    dsn = make_conninfo(user="editorial", host="postgres", dbname="news_editorial",
                        password=password, sslmode="require", connect_timeout="5")
    validate_database_dsn(dsn, expected_db="news_editorial", expected_host="postgres")
    url = make_url(_sqlalchemy_url(dsn))
    assert (url.drivername, url.host, url.port, url.database, url.username, url.password) == (
        "postgresql+psycopg", "postgres", 5432, "news_editorial", "editorial", password,
    )
    assert dict(url.query) == {"sslmode": "require", "connect_timeout": "5"}


def test_profile_api_image_is_exact_version_and_secret_file_only():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    entry = (ROOT / "profiles_api_entry.py").read_text(encoding="utf-8")
    assert "ARG EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28" in dockerfile
    assert "assert p.__version__ == '0.15.28'" in dockerfile
    assert "m.version('max-postiz-agent') == '0.15.28'" in dockerfile
    assert "PROFILE_CONTROL_DATABASE_URL_FILE" in entry
    assert 'os.environ["PROFILE_CONTROL_DATABASE_URL"]' not in entry


def test_profile_api_compose_has_no_host_ports_or_docker_socket():
    compose = yaml.safe_load((ROOT / "compose.profile-api.yaml").read_text(encoding="utf-8"))
    service = compose["services"]["profile-api"]
    assert service["image"] == "max-postiz-profile-api:0.15.28"
    assert service["environment"]["PROFILE_API_PORT"] == 18092
    assert service["environment"]["PROFILE_CONTROL_DATABASE_URL_FILE"] == "/run/secrets/control_dsn"
    assert "/var/lib/editorial:ro" in service["volumes"][0]
    assert service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert "ports" not in service and not any("docker.sock" in str(item) for item in service["volumes"])
    assert service["networks"] == ["profile_internal"]
    assert "control_dsn" in service["secrets"]
