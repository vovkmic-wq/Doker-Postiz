from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from contextlib import contextmanager, nullcontext
from copy import deepcopy
from types import SimpleNamespace

import pytest

import news_checkpoint_capture as capture


def _private(path: Path) -> Path:
    path.mkdir(mode=0o700)
    os.chmod(path, 0o700)
    return path


@pytest.mark.skipif(sys.platform != "linux", reason="D11 uses the native Linux filesystem lock")
def test_scheduled_capture_observer_lock_refuses_a_replaced_inode(tmp_path):
    directory = _private(tmp_path / "observer")
    path = directory / ".observation-cycle.lock"
    path.touch(mode=0o600)
    directory_stat, file_stat = directory.stat(), path.stat()
    pin = capture.ObserverLockPin(
        directory, (directory_stat.st_dev, directory_stat.st_ino),
        (file_stat.st_dev, file_stat.st_ino), os.geteuid(),
    )
    with capture._hold_observer_lock(pin, check_stop=lambda: None):
        assert path.stat().st_ino == file_stat.st_ino
    with pytest.raises(ValueError, match="OBSERVER_LOCK_BINDING_CHANGED"):
        with capture._hold_observer_lock(pin, check_stop=lambda: None):
            path.rename(directory / "prior.lock")
            path.touch(mode=0o600)


@pytest.mark.parametrize("case", ["success", "foreign_client", "bad_template"])
def test_scheduled_capture_releases_registry_fence_only_under_writer_fence(tmp_path, monkeypatch, case):
    import checkpoint_capture_coordinator as coordinator
    import checkpoint_capture_supervisor as supervisor
    import news_checkpoint_driver as driver
    import postgres_quiescence_probe as quiescence
    from test_news_checkpoint_driver import _plan

    template = _plan(tmp_path)
    template["instance_id"] = "news-ru-production-vm113"
    root = Path(template["archive_directory"])
    template["archive_directory"] = str(root / "old-checkpoint")
    postgres = []
    for group, container in zip(("news", "control", "postiz"), "abc", strict=True):
        for component in template["components"]:
            if component["component_id"].startswith(group + "-"):
                component["container_id"] = container * 64
                if "database" in component:
                    component["database"] = component["component_id"].replace("-", "_")
        postgres.append(quiescence.DockerPostgreSQLTargetPin(group, container * 64, group, group + "_0", "123"))
    approved = deepcopy(template["projects"])
    writer_id = approved[0]["writers"][0]["container_id"]
    actions = []

    @contextmanager
    def writer_fence(**_):
        actions.append("stopped")
        try:
            yield lambda: "2026-12-16T00:00:00Z"
        finally:
            actions.append("restarted")

    def probe():
        assert actions[:2] == ["stopped", "released"]
        assert actions[-1] != "restarted"
        actions.append("postgres")
        return case != "foreign_client"

    def release():
        assert actions == ["stopped"]
        actions.append("released")

    uuid = "00000000-0000-0000-0000-000000000001"

    def docker(command, target):
        assert command == "inspect" and target == writer_id
        return json.dumps([{"Id": target, "State": {"Running": True}}])

    backend = SimpleNamespace(
        docker=docker, _engine=lambda *_: None, cgroup=lambda *_: None, check_drained=lambda *_: None,
        DOCKER_HOST="unix:///var/run/docker.sock",
    )
    monkeypatch.setattr(capture, "_hold_observer_lock", lambda *_args, **_kwargs: nullcontext())
    monkeypatch.setattr(Path, "is_mount", lambda path: path == root)
    monkeypatch.setattr(capture.os, "statvfs", lambda _: SimpleNamespace(
        f_bavail=100, f_frsize=1024, f_favail=20,
    ), raising=False)
    monkeypatch.setattr(capture.subprocess, "run", lambda *_args, **_kwargs: SimpleNamespace(
        stdout=json.dumps({"filesystems": [{"target": str(root), "uuid": uuid, "fstype": "ext4"}]}).encode(),
    ))
    monkeypatch.setattr(supervisor, "read_linux_boot_id", lambda: "boot-fixture")
    monkeypatch.setattr(coordinator, "hold_cooperative_checkpoint_capture", writer_fence)
    monkeypatch.setattr(quiescence, "build_docker_exec_psql_quiescence_probe", lambda **_: probe)
    monkeypatch.setattr(driver, "build_callbacks", lambda _: {
        component: (lambda key=component: {"component_id": key}) for component in driver.REQUIRED_COMPONENTS
    })
    template_sha = hashlib.sha256(driver._json_bytes(template)).hexdigest()

    def prepare():
        return capture.build_scheduled_capture(
            template=template, template_sha256=template_sha, approved_projects=approved,
            postgres_targets=tuple(postgres), writer_backend=backend, archive_uuid=uuid, observer_lock=None,
            check_hold=lambda: True, check_stop=lambda: None, minimum_free_bytes=1024, minimum_free_inodes=10,
        )

    if case == "bad_template":
        template["fence_id"] = "wrong"
        with pytest.raises(ValueError, match="TEMPLATE_PIN_MISMATCH"):
            prepare()
        assert not actions
        return
    execute = prepare()
    identity = "a" * 64
    if case == "foreign_client":
        with pytest.raises(ValueError, match="WRITERS_NOT_QUIESCENT"):
            execute(identity, release_fence=release)
        assert actions == ["stopped", "released", "postgres", "restarted"]
        with pytest.raises(ValueError, match="RECOVERY_REQUIRED"):
            execute(identity, release_fence=release)
        return
    result = execute(identity, release_fence=release)
    assert actions == ["stopped", "released", *(["postgres"] * 28), "restarted"]
    assert result.archive.parent == root and result.checkpoint_id == "news-vm113-" + identity[:12]
    archive_receipt = (result.archive / "capture.json").read_bytes()
    assert result.capture_sha256 == hashlib.sha256(archive_receipt).hexdigest()
    assert json.loads(archive_receipt)["schema"] == "storage-checkpoint-capture-evidence-v2"
    assert execute(identity, release_fence=lambda: pytest.fail("completed ID must not take another capture")) == result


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
