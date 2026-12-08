from __future__ import annotations

import hashlib
import os
from pathlib import Path
import subprocess

import pytest

import news_checkpoint_capture as capture


def _private(path: Path) -> Path:
    path.mkdir(mode=0o700)
    os.chmod(path, 0o700)
    return path


def _separate_devices(monkeypatch, archive: Path):
    monkeypatch.setattr(capture, "_device_id", lambda path: 2 if path == archive else 1)


def test_file_volume_callback_archives_exact_inventory_and_refuses_reuse(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "state.json").write_text('{"fixture":"synthetic"}\n', encoding="utf-8")
    archive = _private(tmp_path / "archive")
    _separate_devices(monkeypatch, archive)
    target = capture.FileVolumeTarget("news-files", source, archive)
    callback = capture.build_capture_callbacks(
        checkpoint_id="checkpoint-001", file_targets=(target,),
        redis_target=capture.RedisRdbTarget(
            "redis", "a" * 64, "sha256:" + "b" * 64, "news-project", "redis", "news_internal",
            "news-redis-data", source, archive,
        ),
    )["news-files"]

    facts = callback()
    artifact = archive / facts["artifact"]
    assert facts["component_id"] == "news-files"
    assert facts["source_entry_count"] == 2
    assert facts["byte_length"] == artifact.stat().st_size
    assert facts["artifact_sha256"] == hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert len(facts["source_inventory_sha256"]) == 64
    with pytest.raises(ValueError, match="NEWS_CHECKPOINT_ARCHIVE_ALREADY_EXISTS"):
        callback()


def test_file_volume_callback_rejects_source_change_and_leaves_no_archive(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "state").write_text("before", encoding="utf-8")
    archive = _private(tmp_path / "archive")
    _separate_devices(monkeypatch, archive)
    real_inventory = capture.inventory
    calls = 0

    def changing_inventory(root):
        nonlocal calls
        calls += 1
        if calls == 2:
            (source / "state").write_text("after", encoding="utf-8")
        return real_inventory(root)

    monkeypatch.setattr(capture, "inventory", changing_inventory)
    target = capture.FileVolumeTarget("news-files", source, archive)
    with pytest.raises(ValueError, match="NEWS_CHECKPOINT_SOURCE_CHANGED"):
        capture._capture_file(target, "checkpoint-002")
    assert list(archive.iterdir()) == []


def test_file_volume_callback_requires_archive_on_a_separate_device(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    archive = _private(tmp_path / "archive")
    target = capture.FileVolumeTarget("news-files", source, archive)
    with pytest.raises(ValueError, match="NEWS_CHECKPOINT_ARCHIVE_NOT_SEPARATE"):
        capture._capture_file(target, "checkpoint-same-device")
    assert list(archive.iterdir()) == []


def _redis_target(tmp_path):
    source_path = tmp_path / "redis-data"
    source_path.mkdir()
    archive = _private(tmp_path / "archive")
    target = capture.RedisRdbTarget(
        component_id="redis", container_id="a" * 64, image_id="sha256:" + "b" * 64,
        compose_project="news-project", compose_service="redis", network_mode="news_internal",
        volume_name="news-redis-data", source_path=source_path, archive_directory=archive,
        redis_cli="redis-cli", timeout_seconds=10,
    )
    inspected = {
        "Id": target.container_id, "Image": target.image_id,
        "Config": {"Labels": {
            "com.docker.compose.project": target.compose_project,
            "com.docker.compose.service": target.compose_service,
        }},
        "HostConfig": {"NetworkMode": target.network_mode},
        "State": {"Running": True},
        "Mounts": [{"Type": "volume", "Name": target.volume_name,
                    "Destination": "/data", "Source": str(source_path), "RW": True}],
    }
    return target, inspected


def test_redis_callback_pins_container_volume_clients_and_rdb_bytes(tmp_path, monkeypatch):
    target, inspected = _redis_target(tmp_path)
    _separate_devices(monkeypatch, target.archive_directory)
    monkeypatch.setattr(capture, "_docker_json", lambda *_args, **_kwargs: [inspected])
    monkeypatch.setattr(capture, "_redis_clients", lambda _target, *_args: 1)
    monkeypatch.setattr(capture, "_container_generation", lambda _row: ("started", 123, 0))

    def fake_run(args, **kwargs):
        assert args == ["docker", "--host=unix:///var/run/docker.sock", "exec",
                        target.container_id, target.redis_cli, "--rdb", "-"]
        assert kwargs["env"] == {}
        kwargs["stdout"].write(b"REDIS0011synthetic-rdb")
        return subprocess.CompletedProcess(args, 0)

    callback = capture.build_capture_callbacks(
        checkpoint_id="checkpoint-003", file_targets=(), redis_target=target,
        run=fake_run, environment={},
    )["redis"]
    facts = callback()
    artifact = target.archive_directory / facts["artifact"]
    assert facts["artifact_kind"] == "redis-rdb"
    assert artifact.read_bytes().startswith(b"REDIS0011")
    assert facts["artifact_sha256"] == hashlib.sha256(artifact.read_bytes()).hexdigest()


def test_redis_callback_fails_before_export_for_bad_mount_or_live_clients(tmp_path, monkeypatch):
    target, inspected = _redis_target(tmp_path)
    _separate_devices(monkeypatch, target.archive_directory)
    exports = []
    monkeypatch.setattr(capture, "_redis_clients", lambda _target, *_args: 1)
    monkeypatch.setattr(capture, "_container_generation", lambda _row: ("started", 123, 0))
    monkeypatch.setattr(capture.subprocess, "run", lambda *args, **kwargs: exports.append(args))
    bad = {**inspected, "Mounts": []}
    monkeypatch.setattr(capture, "_docker_json", lambda *_args, **_kwargs: [bad])
    with pytest.raises(ValueError, match="NEWS_CHECKPOINT_REDIS_IDENTITY_INVALID"):
        capture._capture_redis(target, "checkpoint-004")
    assert exports == []
    monkeypatch.setattr(capture, "_docker_json", lambda *_args, **_kwargs: [inspected])
    monkeypatch.setattr(capture, "_redis_clients", lambda _target, *_args: 2)
    with pytest.raises(ValueError, match="NEWS_CHECKPOINT_REDIS_CLIENTS_PRESENT"):
        capture._capture_redis(target, "checkpoint-004")
    assert exports == []


def test_redis_callback_rejects_container_restart_during_export(tmp_path, monkeypatch):
    target, inspected = _redis_target(tmp_path)
    _separate_devices(monkeypatch, target.archive_directory)
    calls = 0

    def inspect(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        row = dict(inspected)
        row["State"] = {"Running": True, "StartedAt": f"started-{calls}", "Pid": 100 + calls}
        row["RestartCount"] = 0
        return [row]

    monkeypatch.setattr(capture, "_docker_json", inspect)
    monkeypatch.setattr(capture, "_redis_clients", lambda _target, *_args: 1)

    def fake_run(args, **kwargs):
        kwargs["stdout"].write(b"REDIS0011synthetic-rdb")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(capture.subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="NEWS_CHECKPOINT_REDIS_GENERATION_CHANGED"):
        capture._capture_redis(target, "checkpoint-restarted")
    assert list(target.archive_directory.iterdir()) == []


def test_redis_callback_rejects_ambient_docker_host_before_inspect(tmp_path):
    target, _ = _redis_target(tmp_path)
    calls = []
    with pytest.raises(ValueError, match="DOCKER_LOCATOR_OVERRIDE_FORBIDDEN"):
        capture.build_capture_callbacks(
            checkpoint_id="checkpoint-ambient", file_targets=(), redis_target=target,
            run=lambda *args, **kwargs: calls.append((args, kwargs)),
            environment={"DOCKER_HOST": "tcp://remote:2375"},
        )
    assert calls == []


def test_callback_plan_rejects_duplicate_component_ids(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    archive = _private(tmp_path / "archive")
    file_target = capture.FileVolumeTarget("redis", source, archive)
    redis_target = capture.RedisRdbTarget(
        "redis", "a" * 64, "sha256:" + "b" * 64, "news-project", "redis", "news_internal",
        "news-redis-data", source, archive,
    )
    with pytest.raises(ValueError, match="NEWS_CHECKPOINT_COMPONENT_DUPLICATE"):
        capture.build_capture_callbacks(
            checkpoint_id="checkpoint-005", file_targets=(file_target,), redis_target=redis_target,
        )
