import hashlib
import json

import pytest

import news_ru_production_runtime_registry as registry_check


def _encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _inputs():
    holds = sorted(registry_check._PROTECTED_HOLDS)
    keep = {"decision": "preserve", "auto_archive": False, "auto_expire": False}
    registry = {
        "schema": "news-ru-production-runtime-data-registry-v1",
        "state": "candidate",
        "instance_id": "news-ru-production-fixture",
        "profile": "news",
        "coverage_scope": "pinned-postgres-tables-and-declared-filesystem-anchors-v1",
        "volumes": [
            {
                "volume_id": "fixture-volume",
                "mount_path": "/srv/fixture",
                "mount_root": "/",
                "device": "8:32",
                "filesystem_type": "ext4",
                "filesystem_uuid": "11111111-2222-3333-4444-555555555555",
            }
        ],
        "database_bindings": [
            {
                "cluster_id": "fixture-cluster",
                "database": "fixture_db",
                "container_id": "fixture-db-1",
                "host_path": "/srv/fixture/postgres",
                "volume_id": "fixture-volume",
            }
        ],
        "data_classes": [
            {
                "class_id": "news.editorial-state",
                "owner": "news-editorial-owner",
                "volume_id": "fixture-volume",
                "retention": keep,
                "holds": holds,
            }
        ],
        "table_groups": [
            {
                "cluster_id": "fixture-cluster",
                "database": "fixture_db",
                "class_id": "news.editorial-state",
                "references": ["editorial_news.observations", "public.drafts"],
            }
        ],
        "filesystem_anchors": [
            {
                "reference": "fixture-assets",
                "container_id": "fixture-api-1",
                "container_path": "/var/lib/editorial/assets",
                "host_path": "/srv/fixture/assets",
                "volume_id": "fixture-volume",
                "class_id": "news.editorial-state",
                "retention": keep,
                "holds": holds,
            }
        ],
    }
    runtime_tables = {
        "schema": "storage-class-tables-v1",
        "tables": [
            {
                "cluster_id": "fixture-cluster",
                "database": "fixture_db",
                "reference": "editorial_news.observations",
            },
            {
                "cluster_id": "fixture-cluster",
                "database": "fixture_db",
                "reference": "public.drafts",
            },
        ],
    }
    source_inventory = (
        "fixture_db|editorial_news|observations|128\nfixture_db|public|drafts|256\n"
    ).encode()
    classification = {
        "instance_id": "news-ru-production-fixture",
        "profile": "news",
        "state": "candidate",
        "table_inventory_sha256": hashlib.sha256(source_inventory).hexdigest(),
        "tables": [
            {
                "database": "fixture_db",
                "schema": "editorial_news",
                "table": "observations",
                "proposed_class_id": "news.editorial-state",
                "retention": "preserve",
                "measured_total_relation_bytes": 128,
            },
            {
                "database": "fixture_db",
                "schema": "public",
                "table": "drafts",
                "proposed_class_id": "news.editorial-state",
                "retention": "preserve",
                "measured_total_relation_bytes": 256,
            },
        ],
    }
    anchor_inventory = {
        "schema": "news-ru-runtime-anchor-mount-inventory-v1",
        "anchors": [
            {
                "reference": "fixture-assets",
                "container_id": "fixture-api-1",
                "container_path": "/var/lib/editorial/assets",
                "host_path": "/srv/fixture/assets",
                "volume_id": "fixture-volume",
                "device": "8:32",
            }
        ],
    }
    database_mount_readback = {
        "schema": "news-ru-postgres-container-mount-inventory-v1",
        "state": "candidate",
        "instance_id": "news-ru-production-fixture",
        "observed_at": "2026-12-08T10:00:00Z",
        "mounts": [
            {
                "container_id": "fixture-db-1",
                "container_path": "/var/lib/postgresql/data",
                "host_path": "/srv/fixture/postgres",
                "source_kind": "bind",
            }
        ],
    }
    raw = {
        "registry_bytes": _encoded(registry),
        "runtime_tables_bytes": _encoded(runtime_tables),
        "classification_bytes": _encoded(classification),
        "source_inventory_bytes": source_inventory,
        "postgres_mounts_bytes": (
            "fixture-db-1 /var/lib/postgresql/data /var/lib/postgresql/data/pg_wal\n"
        ).encode(),
        "database_mount_readback_bytes": _encoded(database_mount_readback),
        "volume_mount_identity_bytes": (
            "/srv/fixture / 8:32 ext4 11111111-2222-3333-4444-555555555555\n"
            "/srv/fixture 755 10001:10001\n"
        ).encode(),
        "filesystem_readback_bytes": b"2026-12-08T10:00:00Z\nfixture-assets 1024\n",
        "anchor_mount_inventory_bytes": _encoded(anchor_inventory),
    }
    return raw


def _verify(raw):
    pins = {
        name.removesuffix("_bytes"): hashlib.sha256(content).hexdigest()
        for name, content in raw.items()
    }
    return registry_check.verify_news_ru_production_runtime_registry(
        **raw,
        expected_reference_sha256=pins,
    )


def test_exact_synthetic_inventory_is_cross_referenced_without_authority():
    result = _verify(_inputs())
    assert result["inventory_cross_reference"] == "exact_match"
    assert result["database_cluster_mount_binding"] == "registry_declared_only"
    assert result["table_count"] == 2
    assert result["filesystem_anchor_count"] == 1
    assert result["production_approval"] == "not_provided"
    assert result["inventory_evidence_provenance"] == "not_authenticated_by_this_check"
    assert result["authorization"] == "none"
    assert "containerd" in result["scope_exclusions"]


@pytest.mark.parametrize(
    "mutation,reason",
    [
        ("missing_table_group", "NEWS_RUNTIME_REGISTRY_TABLE_COVERAGE_INCOMPLETE"),
        ("unknown_class", "NEWS_RUNTIME_REGISTRY_TABLE_CLASS_UNKNOWN_OR_MISMATCH"),
        ("owner_missing", "NEWS_RUNTIME_REGISTRY_SCHEMA_INVALID"),
        ("hold_missing", "NEWS_RUNTIME_REGISTRY_SCHEMA_INVALID"),
        ("wrong_db_volume", "NEWS_RUNTIME_REGISTRY_DATABASE_MOUNT_MISMATCH"),
        ("missing_anchor", "NEWS_RUNTIME_REGISTRY_FILESYSTEM_COVERAGE_INCOMPLETE"),
        ("wrong_anchor_device", "NEWS_RUNTIME_REGISTRY_ANCHOR_MOUNT_MISMATCH"),
    ],
)
def test_incomplete_or_unbound_inventory_fails_closed(mutation, reason):
    raw = _inputs()
    registry = json.loads(raw["registry_bytes"])
    if mutation == "missing_table_group":
        registry["table_groups"][0]["references"].pop()
    elif mutation == "unknown_class":
        classification = json.loads(raw["classification_bytes"])
        classification["tables"][0]["proposed_class_id"] = "news.unclassified"
        raw["classification_bytes"] = _encoded(classification)
    elif mutation == "owner_missing":
        del registry["data_classes"][0]["owner"]
    elif mutation == "hold_missing":
        registry["filesystem_anchors"][0]["holds"].pop()
    elif mutation == "wrong_db_volume":
        registry["database_bindings"][0]["host_path"] = "/srv/other/postgres"
    elif mutation == "missing_anchor":
        registry["filesystem_anchors"][0]["reference"] = "unobserved-anchor"
    elif mutation == "wrong_anchor_device":
        anchor_inventory = json.loads(raw["anchor_mount_inventory_bytes"])
        anchor_inventory["anchors"][0]["device"] = "8:48"
        raw["anchor_mount_inventory_bytes"] = _encoded(anchor_inventory)
    raw["registry_bytes"] = _encoded(registry)
    with pytest.raises(ValueError, match=reason):
        _verify(raw)


def test_duplicate_json_keys_and_reference_pin_mismatch_fail_closed():
    raw = _inputs()
    raw["registry_bytes"] = b'{"schema":"x","schema":"y"}'
    with pytest.raises(ValueError, match="NEWS_RUNTIME_REGISTRY_JSON_DUPLICATE_KEY"):
        _verify(raw)

    raw = _inputs()
    raw["runtime_tables_bytes"] = raw["runtime_tables_bytes"] + b" "
    pins = {
        name.removesuffix("_bytes"): hashlib.sha256(content).hexdigest()
        for name, content in raw.items()
    }
    pins["runtime_tables"] = "0" * 64
    with pytest.raises(ValueError, match="NEWS_RUNTIME_REGISTRY_REFERENCE_PIN_MISMATCH"):
        registry_check.verify_news_ru_production_runtime_registry(
            **raw, expected_reference_sha256=pins
        )


def test_database_source_inventory_and_volume_binding_are_exact():
    raw = _inputs()
    readback = json.loads(raw["database_mount_readback_bytes"])
    readback["mounts"][0]["container_path"] = "/var/lib/other"
    raw["database_mount_readback_bytes"] = _encoded(readback)
    with pytest.raises(ValueError, match="NEWS_RUNTIME_REGISTRY_DATABASE_MOUNT_MISMATCH"):
        _verify(raw)

    raw = _inputs()
    readback = json.loads(raw["database_mount_readback_bytes"])
    readback["mounts"][0]["source_kind"] = "volume"
    raw["database_mount_readback_bytes"] = _encoded(readback)
    with pytest.raises(ValueError, match="NEWS_RUNTIME_REGISTRY_DATABASE_MOUNT_MISMATCH"):
        _verify(raw)

    raw = _inputs()
    classification = json.loads(raw["classification_bytes"])
    classification["tables"].pop()
    raw["classification_bytes"] = _encoded(classification)
    with pytest.raises(ValueError, match="NEWS_RUNTIME_REGISTRY_CLASSIFICATION_INCOMPLETE"):
        _verify(raw)


def test_extra_unclassified_table_and_extra_anchor_are_not_counted_as_coverage():
    raw = _inputs()
    runtime = json.loads(raw["runtime_tables_bytes"])
    runtime["tables"].append(
        {
            "cluster_id": "fixture-cluster",
            "database": "fixture_db",
            "reference": "public.unlisted",
        }
    )
    raw["runtime_tables_bytes"] = _encoded(runtime)
    with pytest.raises(ValueError, match="NEWS_RUNTIME_REGISTRY_RUNTIME_SOURCE_INVENTORY_MISMATCH"):
        _verify(raw)

    raw = _inputs()
    anchors = json.loads(raw["anchor_mount_inventory_bytes"])
    anchors["anchors"].append(
        {
            "reference": "unlisted-anchor",
            "container_id": "fixture-api-1",
            "container_path": "/var/lib/editorial/extra",
            "host_path": "/srv/fixture/extra",
            "volume_id": "fixture-volume",
            "device": "8:32",
        }
    )
    raw["anchor_mount_inventory_bytes"] = _encoded(anchors)
    with pytest.raises(ValueError, match="NEWS_RUNTIME_REGISTRY_FILESYSTEM_COVERAGE_INCOMPLETE"):
        _verify(raw)
