from copy import deepcopy
import json
from pathlib import PurePosixPath

import pytest

from checkpoint_writer_fence import hold_checkpoint_writers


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
