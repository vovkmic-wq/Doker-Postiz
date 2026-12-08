from copy import deepcopy
import json
from pathlib import PurePosixPath
from urllib.parse import parse_qs, urlsplit

import pytest

from checkpoint_writer_fence import hold_checkpoint_writers, hold_checkpoint_writers_multi


_PROJECT = "fixture"
_ID = "a" * 64
_IMAGE = "sha256:" + "b" * 64


class FixtureSupervisor:
    def __init__(self):
        labels = {"com.docker.compose.project": _PROJECT, "com.docker.compose.service": "editorial"}
        self.container = {
            "Id": _ID, "Image": _IMAGE, "Config": {"Labels": labels}, "RestartCount": 0,
            "HostConfig": {"NetworkMode": "none", "RestartPolicy": {"Name": "no"}},
            "State": {"Status": "running", "Pid": 123, "Running": True, "Restarting": False,
                      "Paused": False, "Dead": False, "OOMKilled": False, "ExitCode": 0, "Error": "",
                      "StartedAt": "before", "FinishedAt": "unset"},
        }
        self.roster = [{"Id": _ID, "Labels": labels}]
        self.mutations = []

    def docker(self, *args):
        assert args[-1] == _ID
        if args[0] == "inspect":
            return json.dumps([self.container])
        assert args == ("stop", "--time", "10", _ID)
        self.mutations.append(args[0])
        self.container["State"].update(Status="exited", Pid=0, Running=False, FinishedAt="during")

    def _engine(self, method, path):
        assert method == "GET" and path.startswith("/containers/json?")
        return 200, json.dumps(self.roster)

    def cgroup(self, _container):
        return PurePosixPath("/fixture-cgroup")

    def check_drained(self, observed, group):
        assert not observed["State"]["Running"] and group == PurePosixPath("/fixture-cgroup")


@pytest.fixture
def inputs():
    return {
        "supervisor": FixtureSupervisor(), "project": _PROJECT, "expected_services": {"editorial"},
        "writers": [{"service": "editorial", "container_id": _ID, "image_id": _IMAGE, "network_mode": "none"}],
        "read_boot_id": lambda: "boot-fixture",
    }


def test_stops_exact_writer_and_preserves_generation(inputs):
    with hold_checkpoint_writers(**inputs) as check:
        assert check().endswith("Z")
        assert inputs["supervisor"].mutations == ["stop"]
    assert inputs["supervisor"].container["State"]["Status"] == "exited"


def test_rejects_mismatched_image_before_first_mutation(inputs):
    inputs["writers"][0]["image_id"] = "sha256:" + "c" * 64
    with pytest.raises(ValueError, match="STORAGE_FENCE_WRITER_IDENTITY_MISMATCH"), hold_checkpoint_writers(**inputs):
        pytest.fail("unbound writer acquired")
    assert inputs["supervisor"].mutations == []


@pytest.mark.parametrize("change,reason", [
    ("generation", "STORAGE_FENCE_WRITER_CHANGED"),
    ("roster", "STORAGE_FENCE_WRITER_ROSTER_CHANGED"),
])
def test_capture_end_rejects_a_restart_or_new_writer(inputs, change, reason):
    supervisor = inputs["supervisor"]
    with pytest.raises(ValueError, match=reason), hold_checkpoint_writers(**inputs):
        if change == "generation":
            supervisor.container["State"]["StartedAt"] = "new-generation"
        else:
            row = deepcopy(supervisor.roster[0])
            row["Id"] = "d" * 64
            supervisor.roster.append(row)


def _multi_container(project, service, container_id, *, running=True):
    labels = {"com.docker.compose.project": project, "com.docker.compose.service": service}
    return {
        "Id": container_id, "Image": _IMAGE, "Config": {"Labels": labels}, "RestartCount": 0,
        "HostConfig": {"NetworkMode": "none", "RestartPolicy": {"Name": "no"}},
        "State": {"Status": "running" if running else "exited", "Pid": 456 if running else 0,
                  "Running": running, "Restarting": False, "Paused": False, "Dead": False,
                  "OOMKilled": False, "ExitCode": 0, "Error": "", "StartedAt": f"start-{project}",
                  "FinishedAt": "unset" if running else f"finished-{project}"},
    }


class MultiProjectSupervisor:
    def __init__(self):
        first_id, second_id = "1" * 64, "2" * 64
        self.containers = {
            first_id: _multi_container("owner", "control-db", first_id),
            second_id: _multi_container("news", "profile-api", second_id),
        }
        self.rosters = {
            project: [{"Id": ident, "Labels": row["Config"]["Labels"]}
                      for ident, row in self.containers.items()
                      if row["Config"]["Labels"]["com.docker.compose.project"] == project]
            for project in ("owner", "news")
        }
        self.events = []
        self.fail_start = False
        self.stop_exit_code = 0

    def docker(self, *args):
        ident = args[-1]
        container = self.containers[ident]
        if args[0] == "inspect":
            self.events.append(("inspect", ident))
            return json.dumps([container])
        if args[0] == "stop":
            self.events.append(("stop", ident))
            assert args == ("stop", "--time", "10", ident)
            container["State"].update(Status="exited", Pid=0, Running=False,
                                      ExitCode=self.stop_exit_code, FinishedAt=f"stopped-{ident[0]}")
            return ""
        if args[0] == "start":
            self.events.append(("start", ident))
            if self.fail_start:
                raise RuntimeError("start failed")
            container["State"].update(Status="running", Pid=789, Running=True,
                                      StartedAt=f"recovered-{ident[0]}", FinishedAt="unset")
            return ""
        raise AssertionError(args)

    def _engine(self, method, path):
        assert method == "GET"
        project = json.loads(parse_qs(urlsplit(path).query)["filters"][0])["label"][0].split("=", 1)[1]
        return 200, json.dumps(self.rosters[project])

    def cgroup(self, container):
        project = container["Config"]["Labels"]["com.docker.compose.project"]
        return PurePosixPath("/fixture-cgroup/" + project)

    def check_drained(self, observed, group):
        assert not observed["State"]["Running"]
        assert str(group).endswith(observed["Config"]["Labels"]["com.docker.compose.project"])


@pytest.fixture
def multi_inputs():
    supervisor = MultiProjectSupervisor()
    projects = []
    for project, service, ident in (
            ("owner", "control-db", "1" * 64), ("news", "profile-api", "2" * 64)):
        projects.append({
            "project": project,
            "writers": [{"service": service, "container_id": ident,
                         "image_id": _IMAGE, "network_mode": "none"}],
            "expected_services": {service},
        })
    return {"supervisor": supervisor, "projects": projects,
            "read_boot_id": lambda: "boot-fixture"}


def test_multi_project_preflights_every_project_before_first_stop(multi_inputs):
    supervisor = multi_inputs["supervisor"]
    multi_inputs["projects"][1]["writers"][0]["image_id"] = "sha256:" + "c" * 64
    with pytest.raises(ValueError, match="STORAGE_FENCE_WRITER_IDENTITY_MISMATCH"):
        with hold_checkpoint_writers_multi(**multi_inputs):
            pytest.fail("invalid second project was drained")
    assert not any(event[0] in {"stop", "start"} for event in supervisor.events)


def test_health_log_update_does_not_change_writer_generation(multi_inputs, monkeypatch):
    supervisor = multi_inputs["supervisor"]
    cgroup = supervisor.cgroup

    def update_health(container):
        supervisor.containers[container["Id"]]["State"]["Health"] = {"Status": "healthy", "Log": [1]}
        return cgroup(container)

    monkeypatch.setattr(supervisor, "cgroup", update_health)
    with hold_checkpoint_writers_multi(**multi_inputs) as check:
        assert check()
    assert all(row["State"]["Running"] for row in supervisor.containers.values())


def test_multi_project_restores_only_originally_running_exact_ids_on_success(multi_inputs):
    supervisor = multi_inputs["supervisor"]
    # This project writer was already offline and must not be started by recovery.
    ident = "2" * 64
    supervisor.containers[ident]["State"].update(
        Status="exited", Pid=0, Running=False, FinishedAt="already-finished")
    with hold_checkpoint_writers_multi(**multi_inputs) as check:
        assert check().endswith("Z")
        assert all(not row["State"]["Running"] for row in supervisor.containers.values())
    assert [ident for action, ident in supervisor.events if action == "start"] == ["1" * 64]
    assert supervisor.containers["1" * 64]["State"]["Running"] is True
    assert supervisor.containers["2" * 64]["State"]["Running"] is False


@pytest.mark.parametrize("drift_field", ["StartedAt", "FinishedAt"])
def test_multi_project_exception_restores_unchanged_writer_but_not_generation_drift(multi_inputs, drift_field):
    supervisor = multi_inputs["supervisor"]
    with pytest.raises(RuntimeError, match="capture failed"):
        with hold_checkpoint_writers_multi(**multi_inputs):
            supervisor.containers["2" * 64]["State"][drift_field] = "unexpected-generation"
            raise RuntimeError("capture failed")
    assert [ident for action, ident in supervisor.events if action == "start"] == ["1" * 64]
    assert supervisor.containers["1" * 64]["State"]["Running"] is True
    assert supervisor.containers["2" * 64]["State"]["Running"] is False


@pytest.mark.parametrize("exit_code", [130, 137])
def test_ungraceful_stop_denies_capture_but_resumes_original_writer(multi_inputs, exit_code):
    supervisor = multi_inputs["supervisor"]
    supervisor.stop_exit_code = exit_code
    with pytest.raises(ValueError, match="STORAGE_FENCE_WRITER_NOT_DRAINED"):
        with hold_checkpoint_writers_multi(**multi_inputs):
            pytest.fail("capture started after ungraceful stop")
    assert [ident for action, ident in supervisor.events if action == "start"] == ["1" * 64]
    assert all(row["State"]["Running"] for row in supervisor.containers.values())


def test_multi_project_surfaces_recovery_failure_on_successful_capture(multi_inputs):
    multi_inputs["supervisor"].fail_start = True
    with pytest.raises(ValueError, match="STORAGE_FENCE_WRITER_RECOVERY_FAILED"):
        with hold_checkpoint_writers_multi(**multi_inputs):
            pass


def test_multi_project_recovers_first_stop_after_later_stop_failure(multi_inputs):
    supervisor = multi_inputs["supervisor"]
    original_docker = supervisor.docker

    def fail_second_stop(*args):
        if args[0] == "stop" and args[-1] == "2" * 64:
            raise RuntimeError("stop failed")
        return original_docker(*args)

    supervisor.docker = fail_second_stop
    with pytest.raises(RuntimeError, match="stop failed"):
        with hold_checkpoint_writers_multi(**multi_inputs):
            pytest.fail("must not enter after failed stop")
    assert supervisor.containers["1" * 64]["State"]["Running"] is True
    assert supervisor.containers["2" * 64]["State"]["Running"] is True
    assert [ident for action, ident in supervisor.events if action == "start"] == ["1" * 64]


def test_multi_project_boot_drift_prohibits_all_restores(multi_inputs):
    boot = ["boot-fixture"]
    multi_inputs["read_boot_id"] = lambda: boot[0]
    supervisor = multi_inputs["supervisor"]
    with pytest.raises(RuntimeError, match="capture failed") as exc_info:
        with hold_checkpoint_writers_multi(**multi_inputs):
            boot[0] = "new-boot"
            raise RuntimeError("capture failed")
    assert not [event for event in supervisor.events if event[0] == "start"]
    assert "STORAGE_FENCE_HOST_GENERATION_CHANGED" in " ".join(exc_info.value.__notes__)
