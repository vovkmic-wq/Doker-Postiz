import pytest

import storage_class_metrics as metrics


@pytest.fixture
def inputs(monkeypatch, tmp_path):
    volume = {"volume_id": "vol", "mount_path": "/srv/news", "consumers": ["postgres"]}
    monkeypatch.setattr(metrics, "_validated_targets", lambda _: {"vol": volume})
    policy = {"volumes": [volume], "data_classes": [{
        "class_id": "raw", "locations": [
            {"kind": "table", "reference": "editorial_news.observations"},
            {"kind": "path", "reference": "/srv/news/raw-a"},
            {"kind": "path", "reference": "/srv/news/raw-b"},
        ],
    }]}
    config = {"components": {"volumes": [volume]}, "max_entries": 1000, "budget_seconds": 5,
              "postgres": [{"cluster_id": "one", "system_identifier": 42, "role": "observer", "databases": ["news"]}]}
    binding = {"schema": "storage-class-tables-v1", "tables": [
        {"reference": "editorial_news.observations", "cluster_id": "one", "database": "news"},
    ]}
    return policy, config, binding, tmp_path


def test_class_uses_exact_table_and_shared_inode_set(inputs, monkeypatch):
    connection = object()
    monkeypatch.setattr(metrics, "_postgres_connector", lambda *_args: connection)

    def relations(**kwargs):
        assert kwargs["references"] == ["editorial_news.observations"]
        assert kwargs["connect"] is connection and kwargs["database"] == "news"
        return {"editorial_news.observations": 1024}

    def directory(reference, volume, max_entries, deadline, *, visited_inodes):
        if reference.endswith("raw-a"):
            assert not visited_inodes
            visited_inodes.add((1, 2))
            return (512, 1)
        assert visited_inodes == {(1, 2)}
        return (0, 0)

    monkeypatch.setattr(metrics, "collect_relation_bytes", relations)
    monkeypatch.setattr(metrics, "_measure_component", directory)
    assert metrics.collect_class_bytes(*inputs) == {"raw": 1536}


@pytest.mark.parametrize("changes,reason", [
    ([], "STORAGE_CLASS_TABLE_BINDINGS_INCOMPLETE"),
    ([{"reference": "editorial_news.observations", "cluster_id": "one", "database": "foreign"}],
     "STORAGE_CLASS_TABLE_BINDINGS_INVALID"),
])
def test_missing_or_foreign_relation_scope_refused(inputs, changes, reason):
    inputs[2]["tables"] = changes
    with pytest.raises(ValueError, match=reason):
        metrics.collect_class_bytes(*inputs)
