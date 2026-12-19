"""Static per-instance finance deployment isolation checks."""

from pathlib import Path

import yaml


ROOT = Path(__file__).parent


def test_finance_compose_separates_schema_writer_and_reader_secrets():
    document = yaml.safe_load((ROOT / "compose.finance-ingest.yaml").read_text(encoding="utf-8"))
    services = document["services"]
    schema = services["finance-schema"]
    writer = services["finance-ingest"]
    reader = services["finance-preview"]

    assert schema["command"] == ["--initialize-schema"]
    assert schema["environment"]["EDITORIAL_FINANCE_MIGRATION_DSN_FILE"].endswith(
        "/finance_migration_dsn"
    )
    assert "finance_migration_dsn" in schema["secrets"]
    assert "finance_migration_dsn" not in writer["secrets"]
    assert "finance_migration_dsn" not in reader["secrets"]
    assert writer["environment"]["EDITORIAL_FINANCE_WRITE_DSN_FILE"].endswith(
        "/finance_write_dsn"
    )
    assert writer["environment"]["EDITORIAL_FINANCE_SOURCE_POLICY_SHA256"]
    assert reader["environment"]["EDITORIAL_FINANCE_SOURCE_POLICY_SHA256"]
    assert writer["environment"]["EDITORIAL_FINANCE_SOURCE_POLICY_FILE"] == (
        "/etc/editorial/finance-source-policy/source-policy.json"
    )
    assert writer["environment"]["EDITORIAL_STORAGE_ADMISSION_MODE"] == "required"
    assert writer["environment"]["EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256"]
    assert {"storage_policy_public_key", "storage_snapshot_public_key"} <= set(writer["secrets"])
    assert any(isinstance(volume, dict) and volume.get("read_only") is True
               and volume.get("target") == "/etc/editorial/storage-admission"
               for volume in writer["volumes"])
    for service in (writer, reader):
        assert any(isinstance(volume, dict) and volume.get("read_only") is True
                   and volume.get("target") == "/etc/editorial/finance-source-policy"
                   and volume.get("bind", {}).get("create_host_path") is False
                   for volume in service["volumes"])
    assert "EDITORIAL_FINANCE_SOURCE_POLICY_SHA256" not in schema["environment"]
    assert "EDITORIAL_STORAGE_ADMISSION_MODE" not in reader["environment"]
    assert reader["environment"]["EDITORIAL_FINANCE_READ_DSN_FILE"].endswith(
        "/finance_read_dsn"
    )
    assert "finance_write_dsn" in writer["secrets"] and "finance_read_dsn" not in writer["secrets"]
    assert "finance_read_dsn" in reader["secrets"] and "finance_write_dsn" not in reader["secrets"]
    assert set(schema["networks"]) == set(writer["networks"]) == set(reader["networks"]) == {
        "finance_db"
    }
    assert all("ports" not in service for service in services.values())
    assert all(service["read_only"] is True for service in services.values())
    assert "docker.sock" not in repr(document).lower()


def test_finance_runtime_and_schema_commands_are_pinned_to_01528():
    text = (ROOT / "Dockerfile.finance-ingest").read_text(encoding="utf-8")
    assert "p.__version__ == '0.15.28'" in text
    assert "m.version('max-postiz-agent') == '0.15.28'" in text
    assert "ENTRYPOINT [\"/opt/venv/bin/python\", \"-m\", \"finance_ingest_runner\"]" in text
    platform_text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "finance_source_policy.py" in platform_text


def test_finance_digest_overlay_pins_read_only_source_policy():
    path = ROOT.parent / "deployment" / "e6" / "compose.finance-digest.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    service = document["services"]["profile-api"]
    assert service["environment"]["EDITORIAL_FINANCE_SOURCE_POLICY_SHA256"]
    assert service["environment"]["EDITORIAL_FINANCE_SOURCE_POLICY_FILE"].endswith(
        "/source-policy.json"
    )
    assert any(isinstance(volume, dict) and volume.get("read_only") is True
               and volume.get("target") == "/etc/editorial/finance-source-policy"
               and volume.get("bind", {}).get("create_host_path") is False
               for volume in service["volumes"])
