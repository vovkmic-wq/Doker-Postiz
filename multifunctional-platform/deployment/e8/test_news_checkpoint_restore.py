import hashlib
import json
from pathlib import Path

import pytest

import news_checkpoint_restore as restore


def test_postgres_restore_reserves_index_build_space(monkeypatch):
    class Inspected(Exception):
        pass

    def inspect_container(docker, image, flags, command, *, memory):
        assert flags[flags.index("--tmpfs") + 1] == "/var/lib/postgresql/data:rw,size=768m"
        assert memory == "1024m"
        assert "listen_addresses=" in command
        raise Inspected

    monkeypatch.setattr(restore, "_container", inspect_container)
    target = type("Target", (), {"admin": "fixture", "image": "fixture"})()
    with pytest.raises(Inspected):
        restore._restore_postgres(None, target, "news", {}, {}, {})


def test_capture_rejects_modified_and_missing_artifacts(tmp_path):
    archive = tmp_path / "news-checkpoint"
    archive.mkdir()
    captures = []
    for key in sorted(restore.COMPONENTS):
        artifact = archive / (key + ".fixture")
        artifact.write_bytes(key.encode())
        captures.append({"component_id": key, "started_at": "2026-12-16T00:00:00Z",
                         "finished_at": "2026-12-16T00:00:01Z", "facts": {"facts": {
            "artifact": artifact.name, "byte_length": len(key),
            "artifact_sha256": hashlib.sha256(key.encode()).hexdigest(),
        }}})
    checks = [
        dict(component_id=row["component_id"], phase=phase, checked_at=row[key])
        for row in captures
        for phase, key in (("before", "started_at"), ("after", "finished_at"))
    ]
    capture = dict(schema="storage-checkpoint-capture-evidence-v2", state="captured_unsigned", fence_id="fixture-fence",
                   checkpoint_id=archive.name, instance_id="news-fixture", profile="news", captures=captures,
                   quiescence_checks=checks)
    receipt = restore._encoded(capture)
    (archive / "capture.json").write_bytes(receipt)
    digest = hashlib.sha256(receipt).hexdigest()
    _, facts, paths = restore._read_capture(archive, digest, "news-fixture")
    assert set(facts) == set(paths) == restore.COMPONENTS
    with pytest.raises(ValueError, match="CAPTURE_PIN_MISMATCH"):
        restore._read_capture(archive, "0" * 64, "news-fixture")
    capture["quiescence_checks"] = checks[:-1]
    changed = restore._encoded(capture)
    (archive / "capture.json").write_bytes(changed)
    with pytest.raises(ValueError, match="CAPTURE_FENCE_MISMATCH"):
        restore._read_capture(archive, hashlib.sha256(changed).hexdigest(), "news-fixture")
    capture["quiescence_checks"] = checks
    (archive / "capture.json").write_bytes(receipt)
    paths["redis"].write_bytes(b"other")
    with pytest.raises(ValueError, match="ARTIFACT_MISMATCH"):
        restore._read_capture(archive, digest, "news-fixture")
    capture["captures"].pop()
    receipt = restore._encoded(capture)
    (archive / "capture.json").write_bytes(receipt)
    with pytest.raises(ValueError, match="COMPONENT_SCOPE_MISMATCH"):
        restore._read_capture(archive, hashlib.sha256(receipt).hexdigest(), "news-fixture")


def test_cleanup_after_docker_run_error_checks_only_own_label():
    commands = []
    cid = "a" * 64

    def docker(*args):
        commands.append(args)
        if args[0] == "run":
            raise RuntimeError("fixture failure")
        if args[0] == "ps":
            return cid.encode()
        return b""

    with pytest.raises(RuntimeError, match="fixture failure"):
        with restore._container(docker, "sha256:" + "b" * 64, [], [], memory="384m"):
            pytest.fail("The failed container started")
    start, inspect, remove = commands
    label = start[start.index("--label") + 1]
    assert start[start.index("--network") + 1] == "none"
    assert start[start.index("--pull") + 1] == "never"
    assert inspect[-1] == "label=" + label
    assert remove == ("rm", "-f", "-v", cid)


def test_complete_restore_checks_every_component_and_links_receipts(tmp_path, monkeypatch):
    archive = tmp_path / "news-checkpoint"
    archive.mkdir()
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    (archive / "capture.json").write_bytes(b"capture")
    monkeypatch.setattr(Path, "is_mount", lambda path: path == tmp_path)
    seen = []
    facts, paths = {}, {}
    for component in restore.COMPONENTS:
        paths[component] = archive / component
        paths[component].write_bytes(component.encode())
        facts[component] = dict(
            byte_length=len(component), artifact_sha256=restore._digest(paths[component]),
            source_entry_count=1,
            source_inventory_sha256=hashlib.sha256(restore._encoded([component])).hexdigest(),
        )
    monkeypatch.setattr(restore, "_ready_for_restore", lambda: None)
    monkeypatch.setattr(restore, "_read_capture", lambda *_: (
        {"capture_interval": {"closed_at": "2026-12-16T00:00:00Z"}}, facts, paths,
    ))

    def postgres(_docker, _target, group, _facts, _paths, verified):
        for component in (f"{group}-roles", *restore.DATABASES[group]):
            seen.append(component)
            verified[component] = facts[component]["artifact_sha256"]

    def volume(path, target):
        seen.append(path.name)
        (target / "fixture").write_text(path.name)

    monkeypatch.setattr(restore, "_restore_postgres", postgres)
    monkeypatch.setattr(restore, "_restore_redis", lambda *_: seen.append("redis"))
    monkeypatch.setattr(restore, "_restore_search", lambda *_: seen.append("search-native"))
    monkeypatch.setattr(restore, "restore_archive", volume)
    monkeypatch.setattr(restore, "inventory", lambda path: [(path / "fixture").read_text()])
    image = "sha256:" + "a" * 64
    databases = {
        group: restore.PostgresRestoreTarget(image, "editorial", tuple(name.replace("-", "_") for name in components))
        for group, components in restore.DATABASES.items()
    }
    params = dict(archive=archive, scratch=scratch, capture_sha256=restore._digest(archive / "capture.json"),
                  instance_id="news-test", postgres=databases, redis_image=image, search_image=image)
    with pytest.raises(ValueError, match="SCOPE_INVALID"):
        restore.restore_news_checkpoint(**params, paused=False)
    proof = restore.restore_news_checkpoint(**params, paused=True)
    assert set(seen) == restore.COMPONENTS | {"search-native"}
    backup, receipt = json.loads(proof.backup), json.loads(proof.receipt)
    assert receipt["backup_receipt_sha256"] == hashlib.sha256(proof.backup).hexdigest()
    assert receipt["paused"] and receipt["isolated"] and not list(scratch.iterdir())
    assert {row["component_id"]: row["source_fingerprint_sha256"] for row in backup["components"]} == {
        row["component_id"]: row["restored_fingerprint_sha256"] for row in receipt["components"]
    }


def test_database_role_comparison_ignores_only_restrict_token():
    left = b"\\restrict first\nCREATE ROLE a;\n\\unrestrict first\n"
    right = left.replace(b"first", b"second")
    assert restore._roles_content(left) == restore._roles_content(right)
    assert restore._roles_content(left) != restore._roles_content(right.replace(b"ROLE a", b"ROLE b"))
