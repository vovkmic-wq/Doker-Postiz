from contextlib import nullcontext
import json
from pathlib import Path
import stat
import sys
from types import SimpleNamespace

import pytest

import storage_snapshot_publish as publisher


def _pinned_directory_env(monkeypatch, inputs):
    import storage_admission

    metadata = inputs.stat()
    device = f"{publisher.os.major(metadata.st_dev)}:{publisher.os.minor(metadata.st_dev)}"
    expected_device, expected_root = device, "/"
    env = {
        "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(inputs),
        "STORAGE_ADMISSION_DEVICE": device,
        "STORAGE_ADMISSION_MOUNT_ROOT": "/",
        "STORAGE_ADMISSION_DIRECTORY_INODE": str(metadata.st_ino),
    }
    real_mount_id = storage_admission._mount_id_for_fd

    # This seam fakes only mountinfo rows for a private tmpdir. The code still
    # opens paths with Linux dir_fd/O_NOFOLLOW and takes the real flock.
    monkeypatch.setattr(
        storage_admission, "_mount_info_for_fd",
        lambda descriptor, directory, pin: (
            real_mount_id(descriptor), expected_device, expected_root, str(directory)),
    )
    return env


def test_publisher_lock_contract_matches_consumer_owner_mode_and_inode():
    mode = stat.S_IFREG | stat.S_IRUSR | stat.S_IWUSR
    metadata = SimpleNamespace(st_mode=mode, st_uid=10001, st_dev=8, st_ino=42)
    publisher._validate_publication_lock(metadata, owner_uid=10001, expected_identity=(8, 42))

    for candidate in (
        SimpleNamespace(st_mode=mode, st_uid=10002, st_dev=8, st_ino=42),
        SimpleNamespace(st_mode=mode | stat.S_IWGRP, st_uid=10001, st_dev=8, st_ino=42),
        SimpleNamespace(st_mode=stat.S_IFLNK | stat.S_IRUSR | stat.S_IWUSR,
                        st_uid=10001, st_dev=8, st_ino=42),
        SimpleNamespace(st_mode=mode, st_uid=10001, st_dev=8, st_ino=43),
    ):
        with pytest.raises(ValueError, match="STORAGE_PUBLISH_LOCK_INVALID"):
            publisher._validate_publication_lock(candidate, owner_uid=10001, expected_identity=(8, 42))


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="publisher flock lifecycle is Linux-only")
def test_publisher_creates_private_lock_for_first_snapshot(tmp_path, monkeypatch):
    pytest.importorskip("fcntl")
    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o700)
    inputs.chmod(0o700)
    lock_path = inputs / ".snapshot.lock"
    assert not lock_path.exists()

    env = _pinned_directory_env(monkeypatch, inputs)
    with publisher._publication_lock(inputs, env):
        metadata = lock_path.stat()
        assert stat.S_ISREG(metadata.st_mode)
        assert metadata.st_uid == publisher.os.geteuid()
        assert stat.S_IMODE(metadata.st_mode) == 0o600

    with publisher._publication_lock(inputs, env):
        assert lock_path.stat().st_ino


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="publisher flock lifecycle is Linux-only")
def test_publisher_rejects_unsafe_preexisting_lock(tmp_path, monkeypatch):
    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o700)
    inputs.chmod(0o700)
    lock_path = inputs / ".snapshot.lock"
    lock_path.write_bytes(b"")
    lock_path.chmod(0o640)

    env = _pinned_directory_env(monkeypatch, inputs)
    with pytest.raises(ValueError, match="STORAGE_PUBLISH_LOCK_INVALID"):
        with publisher._publication_lock(inputs, env):
            pytest.fail("unsafe publication lock was accepted")


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="descriptor cleanup check is Linux-only")
def test_publisher_closes_admission_dirfd_when_lock_open_fails(monkeypatch, tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o700)
    inputs.chmod(0o700)
    env = _pinned_directory_env(monkeypatch, inputs)
    real_open = publisher.os.open
    before = len(list(Path("/proc/self/fd").iterdir()))

    def fail_lock_open(path, flags, *args, **kwargs):
        if path == ".snapshot.lock":
            raise PermissionError("synthetic lock open failure")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(publisher.os, "open", fail_lock_open)
    with pytest.raises(ValueError, match="STORAGE_PUBLISH_LOCK_INVALID"):
        with publisher._publication_lock(inputs, env):
            pytest.fail("publisher yielded after lock open failed")
    assert len(list(Path("/proc/self/fd").iterdir())) == before
    assert not (inputs / ".snapshot.lock").exists()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="private directory contract is Linux-only")
@pytest.mark.parametrize("mutation", ["final_mode", "parent_mode", "parent_symlink"])
def test_reader_and_publisher_reject_untrusted_input_directory(tmp_path, monkeypatch, mutation):
    from storage_admission import SNAPSHOT_LOCK_FILE, SnapshotAdmissionLockError, snapshot_admission_lock

    parent = tmp_path / "parent"
    parent.mkdir(mode=0o700)
    parent.chmod(0o700)
    inputs = parent / "inputs"
    inputs.mkdir(mode=0o700)
    inputs.chmod(0o700)
    if mutation == "final_mode":
        inputs.chmod(0o750)
    elif mutation == "parent_mode":
        parent.chmod(0o770)
    else:
        alias = tmp_path / "parent-alias"
        alias.symlink_to(parent, target_is_directory=True)
        inputs = alias / "inputs"
    env = _pinned_directory_env(monkeypatch, inputs if mutation != "parent_symlink" else parent / "inputs")
    env["EDITORIAL_STORAGE_ADMISSION_INPUT_DIR"] = str(inputs)

    with pytest.raises(SnapshotAdmissionLockError) as reader_error:
        with snapshot_admission_lock(env):
            pytest.fail("reader accepted an untrusted input directory")
    assert reader_error.value.code == "STORAGE_ADMISSION_LOCK_UNSAFE"
    assert not (inputs / SNAPSHOT_LOCK_FILE).exists()

    with pytest.raises(ValueError, match="STORAGE_PUBLISH_INPUT_DIR_INVALID"):
        with publisher._publication_lock(inputs, env):
            pytest.fail("publisher accepted an untrusted input directory")
    assert not (inputs / SNAPSHOT_LOCK_FILE).exists()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="directory replacement race is Linux-only")
@pytest.mark.parametrize(("lock_side", "expected"), [
    ("reader", "STORAGE_ADMISSION_LOCK_UNSAFE"),
    ("publisher", "STORAGE_PUBLISH_INPUT_DIR_INVALID"),
])
def test_lock_boundaries_detect_directory_replacement_even_when_lock_inode_is_preserved(
        monkeypatch, tmp_path, lock_side, expected):
    import fcntl
    import os

    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o700)
    inputs.chmod(0o700)
    lock_path = inputs / ".snapshot.lock"
    if lock_side == "reader":
        lock_path.touch(mode=0o600)
        lock_path.chmod(0o600)
    backup = tmp_path / "old-inputs"
    env = _pinned_directory_env(monkeypatch, inputs)
    real_flock = fcntl.flock
    swapped = False

    def replace_directory_after_flock(descriptor, operation):
        nonlocal swapped
        result = real_flock(descriptor, operation)
        wanted = fcntl.LOCK_SH if lock_side == "reader" else fcntl.LOCK_EX
        if not swapped and operation & wanted:
            swapped = True
            inputs.rename(backup)
            inputs.mkdir(mode=0o700)
            inputs.chmod(0o700)
            os.link(backup / ".snapshot.lock", inputs / ".snapshot.lock")
        return result

    monkeypatch.setattr(fcntl, "flock", replace_directory_after_flock)
    if lock_side == "reader":
        from storage_admission import SnapshotAdmissionLockError, snapshot_admission_lock

        with pytest.raises(SnapshotAdmissionLockError) as error:
            with snapshot_admission_lock(env):
                pytest.fail("reader accepted a replaced input directory")
        assert error.value.code == expected
    else:
        with pytest.raises(ValueError, match=expected):
            with publisher._publication_lock(inputs, env):
                pytest.fail("publisher accepted a replaced input directory")
    assert swapped


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="lock inode replacement race is Linux-only")
@pytest.mark.parametrize(("lock_side", "expected"), [
    ("reader", "STORAGE_ADMISSION_LOCK_UNSAFE"),
    ("publisher", "STORAGE_PUBLISH_LOCK_INVALID"),
])
def test_lock_boundaries_detect_named_lock_inode_replacement_after_flock(
        monkeypatch, tmp_path, lock_side, expected):
    import fcntl

    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o700)
    inputs.chmod(0o700)
    lock_path = inputs / ".snapshot.lock"
    if lock_side == "reader":
        lock_path.touch(mode=0o600)
        lock_path.chmod(0o600)
    env = _pinned_directory_env(monkeypatch, inputs)
    old_lock = inputs / ".snapshot.lock.old"
    real_flock = fcntl.flock
    replaced = False

    def replace_named_lock_after_flock(descriptor, operation):
        nonlocal replaced
        result = real_flock(descriptor, operation)
        wanted = fcntl.LOCK_SH if lock_side == "reader" else fcntl.LOCK_EX
        if not replaced and operation & wanted:
            replaced = True
            lock_path.rename(old_lock)
            lock_path.touch(mode=0o600)
            lock_path.chmod(0o600)
        return result

    monkeypatch.setattr(fcntl, "flock", replace_named_lock_after_flock)
    if lock_side == "reader":
        from storage_admission import SnapshotAdmissionLockError, snapshot_admission_lock

        with pytest.raises(SnapshotAdmissionLockError) as error:
            with snapshot_admission_lock(env):
                pytest.fail("reader accepted a replaced lock inode")
        assert error.value.code == expected
    else:
        with pytest.raises(ValueError, match=expected):
            with publisher._publication_lock(inputs, env):
                pytest.fail("publisher accepted a replaced lock inode")
    assert replaced


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="pinned mount identity is Linux-only")
@pytest.mark.parametrize("bad_pin", ["device", "mount_root", "inode"])
def test_wrong_mount_pin_fails_before_reader_or_publisher_lock_side_effect(
        tmp_path, monkeypatch, bad_pin):
    from storage_admission import SNAPSHOT_LOCK_FILE, SnapshotAdmissionLockError, snapshot_admission_lock

    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o700)
    inputs.chmod(0o700)
    env = _pinned_directory_env(monkeypatch, inputs)
    if bad_pin == "device":
        env["STORAGE_ADMISSION_DEVICE"] = "0:0"
    elif bad_pin == "mount_root":
        env["STORAGE_ADMISSION_MOUNT_ROOT"] = "/wrong-root"
    else:
        env["STORAGE_ADMISSION_DIRECTORY_INODE"] = str(inputs.stat().st_ino + 1)

    with pytest.raises(SnapshotAdmissionLockError):
        with snapshot_admission_lock(env):
            pytest.fail("reader accepted an untrusted mount pin")
    with pytest.raises(ValueError, match="STORAGE_PUBLISH_INPUT_DIR_INVALID"):
        with publisher._publication_lock(inputs, env):
            pytest.fail("publisher accepted an untrusted mount pin")
    assert not (inputs / SNAPSHOT_LOCK_FILE).exists()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="mount generation is Linux-only")
@pytest.mark.parametrize(("side", "expected"), [
    ("reader", "STORAGE_ADMISSION_LOCK_UNSAFE"),
    ("publisher", "STORAGE_PUBLISH_INPUT_DIR_CHANGED"),
])
def test_mount_generation_change_after_lock_is_rejected(monkeypatch, tmp_path, side, expected):
    import storage_admission
    from storage_admission import SnapshotAdmissionLockError, snapshot_admission_lock

    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o700)
    inputs.chmod(0o700)
    if side == "reader":
        lock_path = inputs / ".snapshot.lock"
        lock_path.touch(mode=0o600)
        lock_path.chmod(0o600)
    env = _pinned_directory_env(monkeypatch, inputs)
    actual = storage_admission._mount_info_for_fd
    calls = 0

    def drift_after_open(descriptor, directory, pin):
        nonlocal calls
        calls += 1
        mount = actual(descriptor, directory, pin)
        return (mount[0] if calls == 1 else str(int(mount[0]) + 1), *mount[1:])

    monkeypatch.setattr(storage_admission, "_mount_info_for_fd", drift_after_open)
    if side == "reader":
        with pytest.raises(SnapshotAdmissionLockError) as error:
            with snapshot_admission_lock(env):
                pytest.fail("reader accepted changed mount generation")
        assert error.value.code == expected
    else:
        with pytest.raises(ValueError, match=expected):
            with publisher._publication_lock(inputs, env):
                pytest.fail("publisher accepted changed mount generation")
    assert calls >= 2


def _install_publish_snapshot_fixture(monkeypatch, inputs, *, fail_ready=False):
    policy_bytes = b"synthetic signed policy bytes"
    (inputs / "policy.json").write_bytes(policy_bytes)
    config = {name: None for name in publisher._CONFIG_FIELDS}
    config["schema"] = "storage-collector-config-v1"
    support = {"schema": "storage-support-evidence-v2"}
    snapshot = {
        "snapshot_id": "snapshot-synthetic-first",
        "instance_id": "news-synthetic",
        "profile": "news",
        "policy_id": "policy-synthetic",
        "policy_revision": 1,
        "observed_at": "2026-12-06T12:00:00Z",
    }

    def read_json(directory, name):
        if name == "collector.json":
            return config, "1" * 64
        if name == "support.json":
            return support, "2" * 64
        if name == "snapshot.json":
            raise ValueError("STORAGE_PUBLISH_SNAPSHOT_MISSING")
        raise AssertionError(name)

    class _UnusedKey:
        def public_key(self):
            return object()

    monkeypatch.setattr(publisher, "_read_only_json", read_json)
    monkeypatch.setattr(publisher, "_read_bytes", lambda *_args, **_kwargs: policy_bytes)
    monkeypatch.setattr(publisher.serialization, "load_pem_private_key", lambda *_a, **_k: _UnusedKey())
    monkeypatch.setattr(publisher.serialization, "load_pem_public_key", lambda *_a, **_k: object())
    monkeypatch.setattr(publisher, "produce_storage_snapshot", lambda **_kwargs: snapshot)
    if fail_ready:
        replace_document = publisher._replace_document

        def fail_ready_write(directory, filename, payload, **kwargs):
            if filename == publisher.SNAPSHOT_READY_FILE:
                raise OSError("synthetic ready write failure")
            replace_document(directory, filename, payload, **kwargs)

        monkeypatch.setattr(publisher, "_replace_document", fail_ready_write)
    return policy_bytes, snapshot


def test_first_snapshot_publication_writes_snapshot_then_ready(monkeypatch, tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o700)
    inputs.chmod(0o700)
    evidence, keys = tmp_path / "evidence", tmp_path / "keys"
    evidence.mkdir()
    keys.mkdir()
    # Exercise the publisher transaction independently of Linux flock; its
    # real directory/lock contract has separate POSIX-only regressions above.
    monkeypatch.setattr(publisher, "_publication_lock", lambda _inputs: nullcontext())
    monkeypatch.setattr(publisher, "_sync_directory", lambda _directory: None)
    policy_bytes, snapshot = _install_publish_snapshot_fixture(monkeypatch, inputs)

    snapshot_id = publisher.publish_snapshot(
        inputs=inputs, evidence=evidence, keys=keys,
        policy_pin=publisher.hashlib.sha256(policy_bytes).hexdigest(), image_digest="sha256:" + "4" * 64,
        boundary_pin="5" * 64, support_pin="2" * 64,
    )

    snapshot_bytes = (inputs / "snapshot.json").read_bytes()
    ready = json.loads((inputs / publisher.SNAPSHOT_READY_FILE).read_bytes())
    assert snapshot_id == snapshot["snapshot_id"]
    assert json.loads(snapshot_bytes) == snapshot
    assert ready == {
        "schema": publisher.SNAPSHOT_READY_SCHEMA,
        "snapshot_sha256": publisher.hashlib.sha256(snapshot_bytes).hexdigest(),
    }


def test_ready_write_failure_after_snapshot_rename_leaves_admission_closed(monkeypatch, tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o700)
    inputs.chmod(0o700)
    evidence, keys = tmp_path / "evidence", tmp_path / "keys"
    evidence.mkdir()
    keys.mkdir()
    old_ready = b'{"schema":"storage-snapshot-ready-v1","snapshot_sha256":"old"}'
    (inputs / publisher.SNAPSHOT_READY_FILE).write_bytes(old_ready)
    monkeypatch.setattr(publisher, "_publication_lock", lambda _inputs: nullcontext())
    monkeypatch.setattr(publisher, "_sync_directory", lambda _directory: None)
    policy_bytes, snapshot = _install_publish_snapshot_fixture(monkeypatch, inputs, fail_ready=True)

    with pytest.raises(OSError, match="synthetic ready write failure"):
        publisher.publish_snapshot(
            inputs=inputs, evidence=evidence, keys=keys,
            policy_pin=publisher.hashlib.sha256(policy_bytes).hexdigest(), image_digest="sha256:" + "4" * 64,
            boundary_pin="5" * 64, support_pin="2" * 64,
        )

    assert json.loads((inputs / "snapshot.json").read_bytes()) == snapshot
    assert not (inputs / publisher.SNAPSHOT_READY_FILE).exists()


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


def test_host_v2_temporal_oid_guard_uses_scoped_read_only_target(monkeypatch):
    target = {"cluster_id": "postiz", "system_identifier": 42, "role": "storage_observer_postiz",
              "databases": ["postiz", "temporal"], "host": "news-ru-vm113-postiz-postiz-db-1",
              "port": 5432, "passfile": "storage-postiz.pgpass"}

    class Cursor:
        def __init__(self, oid):
            self.results = [("storage_observer", "storage_observer", "temporal", 42, False, False, False),
                            (oid,)]
            self.sql = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, sql):
            self.sql.append(sql)

        def fetchone(self):
            return self.results.pop(0)

    class Connection:
        def __init__(self, cursor):
            self.value = cursor

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self):
            return self.value

    cursor = Cursor(17775)
    monkeypatch.setattr(publisher, "_require_observer_session", lambda cur, **kwargs: (
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"), cur.fetchone()
    ))
    publisher._verify_temporal_database_oid(target, lambda database: Connection(cursor))
    assert cursor.sql[-1] == (
        "SELECT oid FROM pg_catalog.pg_database "
        "WHERE datname = pg_catalog.current_database()"
    )

    wrong = Cursor(17776)
    monkeypatch.setattr(publisher, "_require_observer_session", lambda cur, **kwargs: (
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"), cur.fetchone()
    ))
    with pytest.raises(ValueError, match="STORAGE_PUBLISH_TEMPORAL_DATABASE_OID_MISMATCH"):
        publisher._verify_temporal_database_oid(target, lambda database: Connection(wrong))


def test_host_v2_temporal_oid_guard_requires_exact_scoped_target():
    with pytest.raises(ValueError, match="STORAGE_PUBLISH_TEMPORAL_DATABASE_TARGET_MISSING"):
        publisher._verify_temporal_database_oid(
            {"cluster_id": "other", "system_identifier": 42, "role": "observer", "databases": ["temporal"]},
            lambda _database: pytest.fail("connected to an unpinned cluster"),
        )


def test_host_v2_collect_uses_only_four_local_rows_and_rejects_host_overlap(monkeypatch, tmp_path):
    local = [
        {"component_id": component, "volume_id": volume, "path": f"/srv/{component}",
         "state": "measured", "bytes": 20, "inodes": 2}
        for component, volume in (("postiz", "news-project"), ("search", "docker-data"),
                                  ("c05_media_raw", "archive-data"), ("backup_archive", "archive-data"))
    ]
    config = {
        "components": {"schema": "storage-component-layout-v2", "volumes": [],
                       "components": [{"component_id": row["component_id"], "volume_id": row["volume_id"],
                                       "path": row["path"]} for row in local]},
        "host_docker_receipt": {"helper_config": {"schema": "storage-host-docker-config-v2"}},
        "postgres": [{"cluster_id": "postiz", "system_identifier": 42,
                      "role": "storage_observer", "databases": ["postiz", "temporal"],
                      "host": "db", "port": 5432, "passfile": "pg.pass"}],
        "max_entries": 100, "budget_seconds": 5,
    }
    monkeypatch.setattr(publisher, "_collect_policy_bound_volumes", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(publisher, "collect_component_metrics", lambda *_args, **_kwargs: list(local))
    monkeypatch.setattr(publisher, "_read_bytes", lambda *_args, **_kwargs: b"passfile")
    monkeypatch.setattr(publisher, "collect_postgres_metrics", lambda **_kwargs: [])
    oid_targets = []
    monkeypatch.setattr(publisher, "_verify_temporal_database_oid", lambda target, _connect: oid_targets.append(target))
    measured = publisher._collect(config, tmp_path, host_docker_enabled=True)
    assert measured["components"] == local
    assert len(oid_targets) == 1 and oid_targets[0]["cluster_id"] == "postiz"

    monkeypatch.setattr(publisher, "collect_component_metrics", lambda *_args, **_kwargs:
                        [*local, {"component_id": "temporal", "volume_id": "docker-data",
                                  "path": "/srv/temporal", "state": "measured", "bytes": 1, "inodes": 1}])
    with pytest.raises(ValueError, match="STORAGE_PUBLISH_HOST_COMPONENT_LOCAL_SOURCE_PRESENT"):
        publisher._collect(config, tmp_path, host_docker_enabled=True)


def test_v2_volume_aliases_verify_uuid_device_and_publish_policy_paths(monkeypatch):
    observer_rows = []
    aliases = []
    resolved_rows = []
    sampled_rows = []
    for index in range(4):
        volume_id = f"volume-{index}"
        observer = {"mount_path": f"/volume/{index}", "mount_root": f"/root/{index}",
                    "device": f"8:{index + 16}", "consumers": [f"consumer-{index}"]}
        observer_rows.append({"volume_id": volume_id, **observer})
        aliases.append({"volume_id": volume_id, "filesystem_uuid": f"0000000{index}-1111-2222-3333-44444444444{index}",
                        "policy_mount_path": f"/srv/policy/{index}", "observer": observer})
        resolved_rows.append({"volume_id": volume_id, **observer})
        sampled_rows.append({"volume_id": volume_id, "mount_path": observer["mount_path"],
                             "consumers": observer["consumers"], "mounted": True,
                             "total_bytes": 1000, "free_bytes": 500,
                             "total_inodes": 100, "free_inodes": 50})
    config = {"components": {"volumes": observer_rows}, "volume_aliases": aliases}
    pinned_layout = {}

    def resolve(layout):
        pinned_layout.update(layout)
        return {"schema": "storage-volume-layout-v1", "volumes": resolved_rows}

    monkeypatch.setattr(publisher, "resolve_pinned_ext4_layout", resolve)
    monkeypatch.setattr(publisher, "collect_volume_metrics", lambda layout: sampled_rows)
    measured = publisher._collect_policy_bound_volumes(config, host_docker_enabled=True)
    assert pinned_layout["schema"] == "storage-volume-ext4-uuid-layout-v1"
    assert {row["volume_id"] for row in pinned_layout["volumes"]} == {row["volume_id"] for row in aliases}
    assert [(row["volume_id"], row["mount_path"]) for row in measured] == [
        (f"volume-{index}", f"/srv/policy/{index}") for index in range(4)
    ]


def test_v2_volume_aliases_reject_device_mismatch_before_measurement(monkeypatch):
    observer = {"mount_path": "/volume/docker", "mount_root": "/", "device": "8:16",
                "consumers": ["docker"]}
    alias = {"volume_id": "docker-data", "filesystem_uuid": "aaaaaaaa-1111-2222-3333-bbbbbbbbbbbb",
             "policy_mount_path": "/srv/editorial-containers", "observer": observer}
    config = {"components": {"volumes": [{"volume_id": "docker-data", **observer}]},
              "volume_aliases": [alias]}

    def wrong_device(_layout):
        return {"schema": "storage-volume-layout-v1", "volumes": [{
            "volume_id": "docker-data", "mount_path": "/volume/docker", "mount_root": "/",
            "device": "8:17", "consumers": ["docker"],
        }]}

    monkeypatch.setattr(publisher, "resolve_pinned_ext4_layout", wrong_device)
    monkeypatch.setattr(publisher, "collect_volume_metrics", lambda _layout: pytest.fail("measured mismatched mount"))
    with pytest.raises(ValueError, match="STORAGE_PUBLISH_VOLUME_ALIAS_MISMATCH"):
        publisher._collect_policy_bound_volumes(config, host_docker_enabled=True)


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


def test_every_required_storage_consumer_requires_all_three_admission_mount_pins():
    import yaml

    root = Path(__file__).parent
    compose_files = (
        "compose.news-prepare.yaml", "compose.news-poll-worker.yaml", "compose.finance-ingest.yaml",
        "compose.job-api.yaml", "compose.media-generation.yaml", "compose.state-store.yaml",
    )
    required_pins = {
        "STORAGE_ADMISSION_DEVICE", "STORAGE_ADMISSION_MOUNT_ROOT",
        "STORAGE_ADMISSION_DIRECTORY_INODE",
    }
    consumers = set()
    for filename in compose_files:
        document = yaml.safe_load((root / filename).read_text(encoding="utf-8"))
        for service_name, service in document["services"].items():
            environment = service.get("environment", {})
            if isinstance(environment, list):
                environment = {entry.partition("=")[0]: entry for entry in environment}
            if environment.get("EDITORIAL_STORAGE_ADMISSION_MODE") == "required":
                assert required_pins <= environment.keys(), (filename, service_name)
                target = environment["EDITORIAL_STORAGE_ADMISSION_INPUT_DIR"]
                mount = next((entry for entry in service.get("volumes", [])
                              if isinstance(entry, dict) and entry.get("target") == target), None)
                assert mount is not None, (filename, service_name)
                assert mount.get("type") == "bind" and mount.get("bind") == {"create_host_path": False}
                assert mount.get("read_only") is True
                consumers.add((filename, service_name))
    assert consumers == {
        ("compose.news-prepare.yaml", "news-prepare"),
        ("compose.news-poll-worker.yaml", "news-poll-worker"),
        ("compose.finance-ingest.yaml", "finance-ingest"),
        ("compose.job-api.yaml", "job-api"),
        ("compose.media-generation.yaml", "media-generation-worker"),
        ("compose.media-generation.yaml", "media-video-generation-worker"),
        ("compose.state-store.yaml", "state-store"),
    }
    observer = yaml.safe_load((root / "compose.storage-observer.yaml").read_text(encoding="utf-8"))
    for service_name in ("storage-observation-suspend", "storage-observation-publish"):
        environment = observer["services"][service_name]["environment"]
        assert required_pins <= environment.keys()
        mount = next(entry for entry in observer["services"][service_name]["volumes"]
                     if isinstance(entry, dict) and entry.get("target") == "/run/admission")
        assert mount.get("bind") == {"create_host_path": False}
