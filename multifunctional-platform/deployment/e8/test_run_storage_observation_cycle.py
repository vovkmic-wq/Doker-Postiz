import hashlib
import json

import pytest

from run_storage_observation_cycle import _check_sequence, _cycle_networks, run_stages


PINS = {field: "4" * 64 for field in ("policy", "tables", "readiness", "plan", "backup", "restore", "boundary")}
OPTIONS = {"load_pins": lambda: {"pins": PINS, "policy_key_id": "test-key"}, "image": "sha256:" + "5" * 64}


def test_observation_networks_enable_overlay_only_with_both_distinct_database_networks():
    base = {"STORAGE_POSTGRES_NETWORK": "news", "STORAGE_HEALTH_NETWORK": "health"}
    assert _cycle_networks(base) == (["news", "health"], False)
    optional = {"STORAGE_CONTROL_POSTGRES_NETWORK": "control", "STORAGE_POSTIZ_POSTGRES_NETWORK": "postiz"}
    assert _cycle_networks(base | optional) == (["news", "health", "control", "postiz"], True)
    for rejected in ({"STORAGE_CONTROL_POSTGRES_NETWORK": "control"},
                     optional | {"STORAGE_POSTIZ_POSTGRES_NETWORK": "news"}):
        with pytest.raises(ValueError, match="STORAGE_CYCLE_NETWORK_SCOPE_INVALID"):
            _cycle_networks(base | rejected)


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
    assert support[support.index("--backup-pin") + 1] == PINS["backup"]
    for role in ("support", "publish"):
        arguments = dict(calls)[role]
        assert arguments[arguments.index("--boundary-pin") + 1] == PINS["boundary"]
    publish = dict(calls)["publish"]
    assert publish[publish.index("--support-pin") + 1] == "6" * 64


@pytest.mark.parametrize("role", ["classes", "readiness", "support", "pins"])
def test_failure_cannot_publish_or_reopen_readiness(role):
    calls = []

    def run(name, *args):
        calls.append(name)
        if name == role:
            raise RuntimeError("controlled failure")
        return b"fixture"

    options = dict(OPTIONS)
    if role == "pins":
        options["load_pins"] = lambda: run("pins")
    with pytest.raises(RuntimeError, match="controlled failure"):
        run_stages(run, lambda *_: "8" * 64, **options)
    assert calls[0] == "suspend" and calls[-1] == role
    assert "publish" not in calls


def test_manifest_sequence_refuses_rollback_and_equivocation():
    current = {"sequence": 8, "manifest_sha256": "8" * 64}
    _check_sequence(current, current)
    _check_sequence({"sequence": 9, "manifest_sha256": "9" * 64}, current)
    with pytest.raises(ValueError, match="STORAGE_CYCLE_MANIFEST_ROLLBACK"):
        _check_sequence({"sequence": 7, "manifest_sha256": "7" * 64}, current)
    with pytest.raises(ValueError, match="STORAGE_CYCLE_MANIFEST_ROLLBACK"):
        _check_sequence({"sequence": 8, "manifest_sha256": "1" * 64}, current)


def test_manifest_change_during_run_blocks_publication():
    calls = []

    def run(role, *args):
        calls.append(role)
        return b"6" * 64 if role == "support" else b"fixture"

    versions = iter(({"pins": PINS, "policy_key_id": "test-key", "sequence": 1},
                     {"pins": PINS, "policy_key_id": "test-key", "sequence": 2}))
    with pytest.raises(ValueError, match="STORAGE_CYCLE_MANIFEST_CHANGED"):
        run_stages(run, lambda *_: "8" * 64, load_pins=versions.__next__, image=OPTIONS["image"])
    assert calls == ["suspend", "classes", "readiness", "support"]
