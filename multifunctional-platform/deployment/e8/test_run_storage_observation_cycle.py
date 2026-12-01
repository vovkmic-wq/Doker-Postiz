import hashlib
import json

import pytest

from run_storage_observation_cycle import run_stages


PINS = {field + "_pin": "4" * 64 for field in ("policy", "tables", "readiness", "plan", "backup", "restore")}
OPTIONS = {**PINS, "policy_key_id": "test-key", "image": "sha256:" + "5" * 64}


def test_observation_cycle_pins_exact_stage_bytes():
    calls = []
    class_bytes, application_bytes = b'{"class": 5}\n', b'{"application": 6}\n'
    receipt = {"snapshot_id": "obs-" + "7" * 64, "published": True}
    replies = {"suspend": b"", "classes": class_bytes, "readiness": application_bytes,
               "support": b"6" * 64 + b"\n", "publish": json.dumps(receipt).encode()}
    staged = []

    def run(role, *args):
        calls.append((role, args))
        return replies[role]

    def stage(kind, data):
        staged.append((kind, data))
        return hashlib.sha256(data).hexdigest()

    assert run_stages(run, stage, **OPTIONS) == receipt
    assert [name for name, _ in calls] == ["suspend", "classes", "readiness", "support", "publish"]
    assert staged == [("classes", class_bytes), ("application", application_bytes)]
    readiness, support = dict(calls)["readiness"], dict(calls)["support"]
    assert readiness[readiness.index("--classes-pin") + 1] == hashlib.sha256(class_bytes).hexdigest()
    assert support[support.index("--application-pin") + 1] == hashlib.sha256(application_bytes).hexdigest()
    assert support[support.index("--backup-pin") + 1] == OPTIONS["backup_pin"]


@pytest.mark.parametrize("role", ["classes", "readiness", "support"])
def test_failure_cannot_publish_or_reopen_readiness(role):
    calls = []

    def run(name, *args):
        calls.append(name)
        if name == role:
            raise RuntimeError("controlled failure")
        return b"fixture"

    with pytest.raises(RuntimeError, match="controlled failure"):
        run_stages(run, lambda *_: "8" * 64, **OPTIONS)
    assert calls[0] == "suspend" and calls[-1] == role
    assert "publish" not in calls
