from __future__ import annotations

import hashlib
import json

import pytest

import checkpoint_capture_coordinator as coordinator
import news_checkpoint_driver as driver


def _plan(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()
    paths = []
    for name in ("hourly", "logs", "media", "state", "uploads", "elastic"):
        path = tmp_path / name
        path.mkdir()
        paths.append(str(path))
    ids = sorted(driver.REQUIRED_COMPONENTS)
    components = []
    for component_id in ids:
        if component_id in {"news-roles", "control-roles", "postiz-roles"}:
            components.append({"component_id": component_id, "kind": "postgres_roles", "container_id": "a" * 64})
        elif component_id in {"news-0", "control-0", "postiz-0", "postiz-1"}:
            components.append({"component_id": component_id, "kind": "postgres_database",
                               "container_id": "a" * 64, "database": "db"})
        elif component_id in {"hourly-articles", "logs", "media", "state", "uploads"}:
            source = {"hourly-articles": paths[0], "logs": paths[1], "media": paths[2],
                      "state": paths[3], "uploads": paths[4]}[component_id]
            components.append({"component_id": component_id, "kind": "file_volume", "source": source})
        elif component_id == "redis":
            components.append({"component_id": component_id, "kind": "redis_rdb", "container_id": "b" * 64,
                               "image_id": "sha256:" + "c" * 64, "compose_project": "news",
                               "compose_service": "redis", "network_mode": "news_internal",
                               "volume_name": "news-redis-data", "source_path": str(tmp_path / "logs")})
        else:
            components.append({"component_id": component_id, "kind": "search_repository",
                               "container_id": "d" * 64, "repository": "temporal_repo",
                               "snapshot": "snapshot_1", "repository_source": paths[5]})
    return {
        "schema": driver.PLAN_SCHEMA, "instance_id": "vm113", "profile": "news",
        "checkpoint_id": "checkpoint-001", "fence_id": "fence-001",
        "maintenance_lock": str(tmp_path / "maintenance.lock"),
        "archive_directory": str(root),
        "projects": [{"project": "news", "expected_services": ["writer"],
                      "writers": [{"service": "writer", "container_id": "e" * 64,
                                   "image_id": "sha256:" + "f" * 64, "network_mode": "none"}]}],
        "components": components,
    }


def test_plan_builds_exact_14_native_callbacks_and_rejects_missing_writer(tmp_path):
    plan = _plan(tmp_path)
    driver.validate_plan(plan)
    callbacks = driver.build_callbacks(plan)
    assert set(callbacks) == driver.REQUIRED_COMPONENTS
    assert len(callbacks) == 14
    broken = json.loads(json.dumps(plan))
    broken["projects"][0]["writers"].clear()
    with pytest.raises(ValueError, match="NEWS_CHECKPOINT_WRITER_ROSTER_INCOMPLETE"):
        driver.validate_plan(broken)


def test_plan_rejects_component_omission_before_callback_construction(tmp_path):
    plan = _plan(tmp_path)
    plan["components"].pop()
    with pytest.raises(ValueError, match="NEWS_CHECKPOINT_COMPONENT_SET_INCOMPLETE"):
        driver.build_callbacks(plan)


def test_plan_accepts_exact_docker_anonymous_redis_volume_id(tmp_path):
    plan = _plan(tmp_path)
    redis = next(row for row in plan["components"] if row["component_id"] == "redis")
    redis["volume_name"] = "a" * 64
    assert "redis" in driver.build_callbacks(plan)


@pytest.mark.parametrize(('component_id', 'field', 'value'), [
    ('news-0', 'container_id', '1' * 64),
    ('postiz-1', 'database', 'foreign_db'),
    ('redis', 'volume_name', 'different-data'),
    ('elastic-repo', 'repository', 'different_repo'),
    ('uploads', 'source', None),
])
def test_capture_rejects_modified_target_before_any_runtime_read(tmp_path, component_id, field, value):
    plan = _plan(tmp_path)
    approved_plan_sha256 = hashlib.sha256(driver._json_bytes(plan)).hexdigest()
    row = next(item for item in plan['components'] if item['component_id'] == component_id)
    row[field] = value if value is not None else str(tmp_path / 'different-source')
    driver.validate_plan(plan)

    class Supervisor:
        def assert_projects(self, _projects):
            pytest.fail('A modified plan must be rejected before the runtime is consulted')

    with pytest.raises(ValueError, match='NEWS_CHECKPOINT_APPROVED_PLAN_PIN_MISMATCH'):
        driver.capture_from_plan(plan=plan, approved_plan_sha256=approved_plan_sha256,
                                 supervisor=Supervisor(), read_boot_id=lambda: 'unused',
                                 check_quiescence=lambda: True)


def test_integration_driver_runs_all_components_under_fenced_quiescence(tmp_path, monkeypatch):
    plan = _plan(tmp_path)
    fenced = {"active": False, "tick": 0}

    from contextlib import contextmanager

    @contextmanager
    def fake_fenced_capture(**kwargs):
        assert kwargs["projects"][0]["expected_services"] == {"writer"}
        fenced["active"] = True

        def check():
            assert fenced["active"]
            fenced["tick"] += 1
            return f"2026-12-08T10:00:{fenced['tick']:02d}Z"

        yield check
        fenced["active"] = False

    monkeypatch.setattr(coordinator, "hold_cooperative_checkpoint_capture", fake_fenced_capture)
    captured = []

    def quiescence():
        assert fenced["active"]
        return True

    callbacks = {
        component: (lambda component=component: (captured.append(component) or {
            "component_id": component, "fixture": "synthetic",
        })) for component in driver.REQUIRED_COMPONENTS
    }
    monkeypatch.setattr(driver, "build_callbacks", lambda checked: callbacks if checked == plan else {})

    class Supervisor:
        def assert_projects(self, projects):
            assert projects == plan["projects"]

    result = driver.capture_from_plan(
        plan=plan, supervisor=Supervisor(), read_boot_id=lambda: "boot-fixture",
        approved_plan_sha256=hashlib.sha256(driver._json_bytes(plan)).hexdigest(),
        check_quiescence=quiescence,
    )
    assert result["schema"] == "storage-checkpoint-capture-evidence-v2"
    assert result["state"] == "captured_unsigned"
    assert result["boundary_signature"] == "absent"
    assert result["owner_generation_evidence"] == "absent"
    assert result["fence_id"] == "fence-001"
    assert {row["component_id"] for row in result["captures"]} == driver.REQUIRED_COMPONENTS
    assert set(captured) == driver.REQUIRED_COMPONENTS
    assert len(result["quiescence_checks"]) == 28


def test_unsigned_evidence_is_no_overwrite(tmp_path):
    path = tmp_path / "evidence.json"
    digest = driver.write_unsigned_evidence(path, {"state": "captured_unsigned"})
    assert path.read_bytes() == b'{"state":"captured_unsigned"}'
    assert digest == __import__("hashlib").sha256(path.read_bytes()).hexdigest()
    with pytest.raises(FileExistsError):
        driver.write_unsigned_evidence(path, {"state": "different"})
