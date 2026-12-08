import json
from types import SimpleNamespace

import pytest

import check_e3_search_restore as search
import checkpoint_search_artifact as artifact


@pytest.mark.parametrize("pinned_uuid", ["captured", "different"])
def test_visibility_restore_checks_uuid_before_post(monkeypatch, pinned_uuid):
    calls = []

    def api(_cid, path, *, method="GET", body=None):
        calls.append((path, method, body))
        if path == "_alias":
            return {}
        if path == "_snapshot/rehearsal/before":
            return {"snapshots": [{"uuid": "captured", "state": "SUCCESS", "indices": [search.INDEX]}]}
        return {"snapshot": {"indices": [search.INDEX], "shards": {"successful": 1, "failed": 0}}}

    monkeypatch.setattr(search, "api", api)
    if pinned_uuid == "captured":
        search.restore_visibility("target", snapshot_uuid=pinned_uuid, expected_shards=1)
        assert calls[-1][1] == "POST"
    else:
        with pytest.raises(ValueError, match="E8_SEARCH_SNAPSHOT_IDENTITY_MISMATCH"):
            search.restore_visibility("target", snapshot_uuid=pinned_uuid, expected_shards=1)
        assert not any(method == "POST" for _, method, _ in calls)
    assert calls[1][2]["settings"]["readonly"] is True


def test_visibility_restore_refuses_existing_index(monkeypatch):
    def api(_cid, path, **_):
        assert path == "_alias"
        return {search.INDEX: {}}

    monkeypatch.setattr(search, "api", api)
    with pytest.raises(ValueError, match="E8_SEARCH_EMPTY_TARGET_REQUIRED"):
        search.restore_visibility("target", snapshot_uuid="captured", expected_shards=1)


@pytest.mark.parametrize("mount_matches", [True, False])
def test_capture_archives_only_the_pinned_repository(monkeypatch, tmp_path, mount_matches):
    calls = []
    container_id = "a" * 64
    inspect = [{
        "Id": container_id, "Mounts": [{
            "Destination": search.REPO, "RW": True,
            "Source": str(tmp_path if mount_matches else tmp_path / "other"),
        }],
    }]
    monkeypatch.setattr(artifact.subprocess, "run", lambda *_, **__: SimpleNamespace(stdout=json.dumps(inspect)))
    monkeypatch.setattr(artifact, "api", lambda *_args, **_kwargs: {"approved": {"type": "fs", "settings": {"location": search.REPO}}})

    def snapshot(*_args, **_kwargs):
        calls.append("snapshot")
        return {"uuid": "snap-uuid", "indices": [search.INDEX], "shards": {"successful": 1}}

    def archive():
        calls.append("archive")
        return {"component_id": "visibility", "artifact": "repo.tar"}

    monkeypatch.setattr(artifact, "capture_visibility_in_repository", snapshot)
    capture = artifact.search_capture_callback(
        container_id=container_id, repository="approved", snapshot="checkpoint",
        repository_source=tmp_path, archive_repository=archive, environment={},
    )
    if mount_matches:
        assert capture()["snapshot_uuid"] == "snap-uuid"
        assert calls == ["snapshot", "archive"]
    else:
        with pytest.raises(ValueError, match="STORAGE_CAPTURE_SEARCH_MOUNT_INVALID"):
            capture()
        assert not calls


def test_search_capture_pins_local_docker_and_rejects_context_override(tmp_path):
    container_id = "a" * 64
    calls = []

    def runner(argv, **kwargs):
        calls.append((argv, kwargs))
        return SimpleNamespace(stdout=json.dumps([{
            "Id": container_id, "Mounts": [{
                "Destination": search.REPO, "RW": True, "Source": str(tmp_path / "other"),
            }],
        }]).encode())

    capture = artifact.search_capture_callback(
        container_id=container_id, repository="approved", snapshot="checkpoint",
        repository_source=tmp_path, archive_repository=lambda: {}, run=runner, environment={},
    )
    with pytest.raises(ValueError, match="STORAGE_CAPTURE_SEARCH_MOUNT_INVALID"):
        capture()
    assert calls[0][0][:3] == ["docker", "--host=unix:///var/run/docker.sock", "inspect"]
    assert calls[0][1]["env"] == {}
    assert calls[0][1]["check"] is True

    calls.clear()
    with pytest.raises(ValueError, match="DOCKER_LOCATOR_OVERRIDE_FORBIDDEN"):
        artifact.search_capture_callback(
            container_id=container_id, repository="approved", snapshot="checkpoint",
            repository_source=tmp_path, archive_repository=lambda: {}, run=runner,
            environment={"DOCKER_CONTEXT": "remote"},
        )
    assert calls == []
