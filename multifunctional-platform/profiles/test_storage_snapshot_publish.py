from contextlib import nullcontext
from pathlib import Path

import pytest

import storage_snapshot_publish as publisher


def test_publisher_refuses_replaced_support_before_collecting(monkeypatch, tmp_path):
    ready = tmp_path / publisher.SNAPSHOT_READY_FILE
    ready.write_bytes(b"old readiness")
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_bytes(b"old snapshot")
    config = {name: None for name in publisher._CONFIG_FIELDS}
    config["schema"] = "storage-collector-config-v1"
    monkeypatch.setattr(publisher, "_publication_lock", lambda _inputs: nullcontext())
    monkeypatch.setattr(publisher, "_sync_directory", lambda _directory: None)
    monkeypatch.setattr(publisher, "_read_only_json", lambda _dir, name: (
        (config, "1" * 64) if name == "collector.json" else ({"schema": "storage-support-evidence-v2"}, "2" * 64)
    ))
    monkeypatch.setattr(publisher, "_read_bytes", lambda *_args, **_kwargs: pytest.fail("unexpected key read"))

    with pytest.raises(ValueError, match="STORAGE_PUBLISH_SUPPORT_PIN_MISMATCH"):
        publisher.publish_snapshot(inputs=tmp_path, evidence=tmp_path, keys=tmp_path, policy_pin="3" * 64,
                                   image_digest="sha256:" + "4" * 64, boundary_pin="5" * 64, support_pin="6" * 64)
    assert snapshot.read_bytes() == b"old snapshot"
    assert not ready.exists()


def test_publisher_connects_all_three_collectors_and_binds_passfile(monkeypatch, tmp_path):
    layout = {"schema": "storage-component-layout-v1", "volumes": [{"volume_id": "one"}], "components": []}
    target = {"cluster_id": "pg-a", "system_identifier": 42, "role": "observer", "databases": ["editorial"],
              "host": "pg-service", "port": 5432, "passfile": "pg-a.pass"}
    config = {"components": layout, "postgres": [target], "max_entries": 100, "budget_seconds": 5}
    volumes, components, rows = [{"volume_id": "one"}], [{"component_id": "postiz"}], [{"database": "editorial"}]
    monkeypatch.setattr(publisher, "collect_volume_metrics", lambda value: value["volumes"])
    monkeypatch.setattr(publisher, "collect_component_metrics", lambda *_args, **_kwargs: components)
    monkeypatch.setattr(publisher, "_read_bytes", lambda *_args, **_kwargs: b"")
    connections = []
    monkeypatch.setattr(publisher, "connect_postgres_observer",
                        lambda database, **settings: connections.append((database, settings)))

    def collect_postgres(*, cluster_id, system_identifier, role, databases, connect):
        assert (cluster_id, system_identifier, role, databases) == ("pg-a", 42, "observer", ["editorial"])
        connect(databases[0])
        return rows

    monkeypatch.setattr(publisher, "collect_postgres_metrics", collect_postgres)
    assert publisher._collect(config, tmp_path) == {"volumes": volumes, "components": components, "postgres": rows}
    assert connections == [("editorial", {"host": "pg-service", "port": 5432, "role": "observer",
                                           "passfile": str(tmp_path / "pg-a.pass")})]
    target["passfile"] = "../foreign.pass"
    with pytest.raises(ValueError, match="STORAGE_PUBLISH_CONFIG_INVALID"):
        publisher._collect(config, tmp_path)


def test_failed_atomic_replace_keeps_previous_bytes_and_cleans_temp(monkeypatch, tmp_path):
    final = tmp_path / "snapshot.json"
    final.write_bytes(b"previous")
    candidate = {"snapshot_id": "fixture-next"}

    def fail(source, destination):
        assert source.parent == destination.parent == tmp_path
        assert source.read_bytes() == publisher.canonical_json(candidate)
        assert destination == final and final.read_bytes() == b"previous"
        raise OSError("fixture failure before rename")

    monkeypatch.setattr(publisher.os, "replace", fail)
    with pytest.raises(OSError, match="fixture failure before rename"):
        publisher._replace_document(tmp_path, "snapshot.json", publisher.canonical_json(candidate))
    assert final.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [final]


def test_storage_observer_compose_uses_news_consumer_lock_identity():
    compose = Path(__file__).with_name("compose.storage-observer.yaml").read_text(encoding="utf-8")
    assert 'user: "10001:10001"' in compose
    assert "STORAGE_OBSERVER_UID_GID" not in compose
