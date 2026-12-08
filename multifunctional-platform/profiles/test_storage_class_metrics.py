from contextlib import nullcontext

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


def _v2_alias_inputs(inputs):
    policy, config, bindings, keys = inputs
    volume = policy["volumes"][0]
    volume.clear()
    volume.update({
        "volume_id": "vol", "mount_path": "/srv/news", "mount_root": "/",
        "device": "8:32", "consumers": ["postgres", "docker"],
    })
    policy["data_classes"][0]["locations"] = [
        {"kind": "table", "reference": "editorial_news.observations"},
        {"kind": "path", "reference": "/var/lib/docker/volumes/postiz/_data"},
        {"kind": "path", "reference": "/var/lib/docker/volumes/search/_data"},
    ]
    config["components"] = {
        "schema": "storage-component-layout-v2",
        "volumes": [volume],
        "components": [
            {
                "component_id": "postiz", "volume_id": "vol", "path": "/scan/postiz",
                "scan_mount": {
                    "mount_path": "/scan/postiz", "mount_root": "/var/lib/docker/volumes/postiz/_data",
                    "device": "8:32", "policy_root": "/var/lib/docker/volumes/postiz/_data",
                    "read_only": True,
                },
            },
            {
                "component_id": "search", "volume_id": "vol", "path": "/scan/search",
                "scan_mount": {
                    "mount_path": "/scan/search", "mount_root": "/var/lib/docker/volumes/search/_data",
                    "device": "8:32", "policy_root": "/var/lib/docker/volumes/search/_data",
                    "read_only": True,
                },
            },
        ],
    }
    return policy, config, bindings, keys


def test_v2_class_aliases_use_readonly_bind_and_keep_inode_dedup(inputs, monkeypatch):
    policy, config, bindings, keys = _v2_alias_inputs(inputs)
    events = []
    verified = []

    def verify_mount(target):
        verified.append(target.copy())
        if "read_only" in target:
            assert target["read_only"] is True
        return nullcontext()

    def relations(**kwargs):
        events.append("postgres")
        return {"editorial_news.observations": 100}

    def directory(path, target, _max_entries, _deadline, *, visited_inodes):
        events.append(path)
        assert target["read_only"] is True
        inode = (8, 320)
        if inode in visited_inodes:
            return 0, 0
        visited_inodes.add(inode)
        return 512, 1

    monkeypatch.setattr(metrics, "_verified_mount", verify_mount)
    monkeypatch.setattr(metrics, "_postgres_connector", lambda *_args: object())
    monkeypatch.setattr(metrics, "collect_relation_bytes", relations)
    monkeypatch.setattr(metrics, "_measure_component", directory)
    assert metrics.collect_class_bytes(policy, config, bindings, keys) == {"raw": 612}
    assert len(verified) == 4  # owner and read-only scan mount for each alias
    assert events[0] == "postgres"
    assert events[1:] == ["/scan/postiz", "/scan/search"]


@pytest.mark.parametrize("missing_path", [False, True])
def test_vm113_class_only_mounts_use_verified_physical_scope(inputs, monkeypatch, missing_path):
    policy, config, bindings, keys = _v2_alias_inputs(inputs)
    policy.update(instance_id="news-ru-production-vm113", profile="news")
    policy["volumes"] = [{**policy["volumes"][0], "mount_path": "/var/lib/docker"}]
    config["schema"] = "storage-collector-config-v2"
    bindings.update(schema="storage-class-tables-v2", path_aliases=[
        {key: value for key, value in row.items() if key != "component_id"}
        for row in config["components"]["components"]
    ])
    config["components"]["components"] = []
    monkeypatch.setattr(metrics, "_collect_policy_bound_volumes", lambda *_args, **_kw: policy["volumes"])
    monkeypatch.setattr(metrics, "_verified_mount", lambda _target: nullcontext())
    monkeypatch.setattr(metrics, "_postgres_connector", lambda *_args: object())
    monkeypatch.setattr(metrics, "collect_relation_bytes", lambda **_kwargs: {"editorial_news.observations": 1})
    monkeypatch.setattr(metrics, "_measure_component", lambda *_args, **_kwargs: (2, 1))
    if missing_path:
        bindings["path_aliases"].pop()
        with pytest.raises(ValueError, match="STORAGE_CLASS_SCAN_BINDING_INVALID"):
            metrics.collect_class_bytes(policy, config, bindings, keys)
    else:
        assert metrics.collect_class_bytes(policy, config, bindings, keys) == {"raw": 5}


def test_v2_duplicate_alias_is_rejected_before_metrics(inputs, monkeypatch):
    policy, config, bindings, keys = _v2_alias_inputs(inputs)
    config["components"]["components"][1]["scan_mount"]["policy_root"] = \
        config["components"]["components"][0]["scan_mount"]["policy_root"]
    policy["data_classes"][0]["locations"] = [
        {"kind": "table", "reference": "editorial_news.observations"},
        {"kind": "path", "reference": "/var/lib/docker/volumes/postiz/_data"},
    ]
    calls = []
    monkeypatch.setattr(metrics, "collect_relation_bytes", lambda **_kwargs: calls.append("postgres"))
    monkeypatch.setattr(metrics, "_measure_component", lambda *_args, **_kwargs: calls.append("path"))
    with pytest.raises(ValueError, match="STORAGE_CLASS_SCAN_BINDING_AMBIGUOUS"):
        metrics.collect_class_bytes(policy, config, bindings, keys)
    assert calls == []


@pytest.mark.parametrize("change,reason", [
    ("missing_scan_binding", "STORAGE_CLASS_PATH_UNBOUND"),
    ("device", "STORAGE_CLASS_SCAN_BINDING_INVALID"),
    ("not_read_only", "STORAGE_CLASS_SCAN_BINDING_INVALID"),
])
def test_v2_missing_or_mismatched_bindings_fail_before_metrics(inputs, monkeypatch, change, reason):
    policy, config, bindings, keys = _v2_alias_inputs(inputs)
    calls = []
    if change == "missing_scan_binding":
        config["components"]["components"] = [config["components"]["components"][1]]
    elif change == "device":
        config["components"]["components"][0]["scan_mount"]["device"] = "8:48"
    else:
        config["components"]["components"][0]["scan_mount"]["read_only"] = False
    monkeypatch.setattr(metrics, "collect_relation_bytes", lambda **_kwargs: calls.append("postgres"))
    monkeypatch.setattr(metrics, "_measure_component", lambda *_args, **_kwargs: calls.append("path"))
    with pytest.raises(ValueError, match=reason):
        metrics.collect_class_bytes(policy, config, bindings, keys)
    assert calls == []


def test_v2_actual_writable_scan_mount_fails_before_postgres_metrics(inputs, monkeypatch):
    policy, config, bindings, keys = _v2_alias_inputs(inputs)
    calls = []

    def reject_writable(target):
        if target.get("read_only"):
            raise ValueError("STORAGE_MOUNT_READ_ONLY_REQUIRED")
        return nullcontext()

    monkeypatch.setattr(metrics, "_verified_mount", reject_writable)
    monkeypatch.setattr(metrics, "collect_relation_bytes", lambda **_kwargs: calls.append("postgres"))
    with pytest.raises(ValueError, match="STORAGE_MOUNT_READ_ONLY_REQUIRED"):
        metrics.collect_class_bytes(policy, config, bindings, keys)
    assert calls == []


def test_v1_component_layout_rejects_v2_scan_metadata(inputs):
    policy, config, bindings, keys = _v2_alias_inputs(inputs)
    config["components"]["schema"] = "storage-component-layout-v1"
    with pytest.raises(ValueError, match="STORAGE_CLASS_COMPONENT_LAYOUT_INVALID"):
        metrics.collect_class_bytes(policy, config, bindings, keys)
