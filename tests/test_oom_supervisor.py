"""Drain proof is produced by stopping both transports, never by lease expiry."""

import copy
import json
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from max_postiz_agent.config import AgentError, fingerprint
from max_postiz_agent import oom_supervisor as supervisor


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setattr(supervisor, "_require_root", lambda: None)
    monkeypatch.setattr(supervisor, "_trusted", lambda p, directory=False: None)
    plan = {"contract": "publication-pair-quarantine-plan-v1", "operation_id": "a" * 32,
            "control_revision": 123, "record_id": "record", "slot_id": "slot",
            "primary_dispatch_id": "max-dispatch", "dispatches": [
                {"dispatch_id": "max-dispatch", "variant_id": "v1", "target_id": "max_test",
                 "scope": "max_browser", "snapshot_hash": "1" * 64,
                 "journal_sha256": None, "journal_absent": True},
                {"dispatch_id": "tg-dispatch", "variant_id": "v2", "target_id": "tg",
                 "scope": "telegram_api", "snapshot_hash": "2" * 64,
                 "journal_sha256": None, "journal_absent": True}]}
    gateway = {"id": "3" * 64, "image_id": "sha256:" + "4" * 64,
               "name": "max-postiz-mobile-clone-mobile-gateway-1"}
    backend = FakeSupervisor(gateway)
    root = tmp_path / "root"
    root.mkdir()
    return plan, gateway, backend, root, tmp_path / "receipts"


class FakeSupervisor:
    def __init__(self, gateway):
        self.gateway = gateway
        self.calls = []
        self.unit_running = self.gateway_running = True
        self.empty = True
        self.boot = "11111111-1111-4111-8111-111111111111"

    def boot_id(self):
        return self.boot

    def unit(self):
        return {"Id": supervisor.UNIT, "ActiveState": "active" if self.unit_running else "inactive",
                "SubState": "running" if self.unit_running else "dead",
                "MainPID": "100" if self.unit_running else "0", "KillMode": "control-group",
                "ControlGroup": "/system.slice/max-postiz-editorial.service",
                "InvocationID": "5" * 32, "SendSIGKILL": "yes"}

    def container(self, ident):
        assert ident == self.gateway["id"]
        return {"id": ident, "name": self.gateway["name"], "image_id": self.gateway["image_id"],
                "running": self.gateway_running, "restarting": False, "paused": False,
                "pid": 200 if self.gateway_running else 0, "status": "running" if self.gateway_running else "exited",
                "finished_at": "2026-11-18T00:00:00Z" if not self.gateway_running else "0001-01-01T00:00:00Z"}

    def container_group(self, state):
        return "/system.slice/docker-" + state["id"] + ".scope" if state["running"] else None

    def group_empty(self, path):
        return self.empty

    def stop_gateway(self, ident):
        self.calls.append(("docker-stop", ident))
        self.gateway_running = False

    def stop_unit(self):
        self.calls.append(("systemd-stop", supervisor.UNIT))
        self.unit_running = False


def run(context, **kwargs):
    plan, gateway, backend, root, directory = context
    return supervisor.drain(plan, receipt_dir=directory, gateway=gateway, root=root,
                            assert_fenced=lambda: None, supervisor=backend, clock=lambda: 1000.0, **kwargs)


def test_drains_both_and_binds_exact_plan_without_publication(context):
    result = run(context)
    plan, gateway, backend, _, directory = context
    assert backend.calls == [("docker-stop", gateway["id"]), ("systemd-stop", supervisor.UNIT)]
    receipt = result["receipt"]
    assert receipt["plan_hash"] == fingerprint(plan)
    assert receipt["local_execution_ended"] is True
    assert receipt["external_outcome"] == "unknown" and receipt["publication_performed"] is False
    assert {t["scope"] for t in receipt["transports"]} == {"max_browser", "telegram_api"}
    assert supervisor.verify_receipt(directory, plan) == result


def test_completed_operation_is_idempotent_and_cannot_drain_again(context):
    first = run(context)
    context[2].calls.clear()
    assert run(context) == first
    assert context[2].calls == []
    context[2].gateway_running = True
    with pytest.raises(AgentError, match="OOM_DRAIN_NOT_STOPPED"):
        run(context)
    assert context[2].calls == []


def test_systemd_stop_timeout_is_terminal_only_after_cgroup_is_empty(context, monkeypatch):
    backend = context[2]
    original = backend.unit
    def unit():
        value = original()
        if not backend.unit_running:
            value.update(ActiveState="failed", SubState="failed")
        return value
    monkeypatch.setattr(backend, "unit", unit)
    backend.empty = False
    with pytest.raises(AgentError, match="OOM_DRAIN_DESCENDANTS_REMAIN"):
        run(context)
    backend.empty = True
    proof = run(context)
    assert all(row["systemd"]["ActiveState"] == "failed" for row in proof["receipt"]["transports"])
    assert proof["receipt"]["local_execution_ended"] is True
    assert proof["receipt"]["external_outcome"] == "unknown"
    assert supervisor.verify_receipt(context[4], context[0]) == proof


@pytest.mark.parametrize("fault", ["wrong_image", "mixed_killmode", "live_descendant", "boot_change"])
def test_no_receipt_on_incomplete_or_changed_transport(context, monkeypatch, fault):
    backend = context[2]
    if fault == "wrong_image":
        context[1]["image_id"] = "sha256:" + "f" * 64
        backend.gateway = {**backend.gateway, "image_id": "sha256:" + "4" * 64}
    elif fault == "mixed_killmode":
        original = backend.unit
        monkeypatch.setattr(backend, "unit", lambda: {**original(), "KillMode": "process"})
    elif fault == "live_descendant":
        backend.empty = False
    else:
        original = backend.stop_unit
        def stop():
            original()
            backend.boot = "22222222-2222-4222-8222-222222222222"
        monkeypatch.setattr(backend, "stop_unit", stop)
    with pytest.raises(AgentError):
        run(context)
    assert not (context[4] / (context[0]["operation_id"] + ".json")).exists()


def test_fence_is_rechecked_and_failure_never_resumes_transports(context):
    plan, gateway, backend, root, directory = context
    count = 0
    def check():
        nonlocal count
        count += 1
        if count == 3:
            raise AgentError("FENCE_LOST")
    with pytest.raises(AgentError, match="FENCE_LOST"):
        supervisor.drain(plan, receipt_dir=directory, gateway=gateway, root=root,
                         assert_fenced=check, supervisor=backend, clock=lambda: 1000.0)
    assert not (directory / (plan["operation_id"] + ".json")).exists()
    assert all("start" not in call[0] for call in backend.calls)


def test_same_operation_cannot_change_plan(context):
    run(context)
    context[2].calls.clear()
    changed = copy.deepcopy(context[0])
    changed["control_revision"] += 1
    with pytest.raises(AgentError, match="OOM_DRAIN_PLAN_CHANGED"):
        run((changed, *context[1:]))
    assert context[2].calls == []


def test_journal_mismatch_prevents_stop(context):
    plan, _, backend, root, _ = context
    path = root / "data/browser-publications/max-dispatch.json"
    path.parent.mkdir(parents=True)
    path.write_text('{}')
    with pytest.raises(AgentError, match="OOM_DRAIN_JOURNAL_CHANGED"):
        run(context)
    assert backend.calls == []


def test_unfinished_controller_can_resume_without_resending(context, monkeypatch):
    backend = context[2]
    stop = backend.stop_unit
    monkeypatch.setattr(backend, "stop_unit", lambda: (_ for _ in ()).throw(OSError("crash")))
    with pytest.raises(OSError):
        run(context)
    monkeypatch.setattr(backend, "stop_unit", stop)
    result = run(context)
    assert result["receipt"]["local_execution_ended"]
    assert all("start" not in call[0] for call in backend.calls)


@pytest.mark.parametrize("crash_at", ["before_gateway", "after_gateway", "after_receipt"])
def test_reboot_creates_a_fresh_drain_and_retains_previous_generation(context, monkeypatch, crash_at):
    backend = context[2]
    method = "stop_gateway" if crash_at == "before_gateway" else "stop_unit"
    original = getattr(backend, method)
    if crash_at != "after_receipt":
        monkeypatch.setattr(backend, method, lambda *args: (_ for _ in ()).throw(OSError("crash")))
        with pytest.raises(OSError):
            run(context)
        monkeypatch.setattr(backend, method, original)
    else:
        run(context)
    directory = context[4]
    checkpoint_path = directory / (context[0]["operation_id"] + ".plan.json")
    previous = checkpoint_path.read_bytes()
    receipt_path = directory / (context[0]["operation_id"] + ".json")
    old_receipt = receipt_path.read_bytes() if receipt_path.exists() else None
    backend.boot = "22222222-2222-4222-8222-222222222222"
    backend.unit_running = backend.gateway_running = True
    backend.calls.clear()
    result = run(context)
    assert backend.calls == [("docker-stop", context[1]["id"]), ("systemd-stop", supervisor.UNIT)]
    assert result["receipt"]["boot_id"] == backend.boot
    assert result["receipt"]["drain_generation"] == 1
    history = [path.read_bytes() for path in directory.glob("*.history")]
    assert previous in history
    assert old_receipt is None or old_receipt in history
    assert all("start" not in call[0] for call in backend.calls)


def test_reboot_still_requires_new_positive_cgroup_proof(context):
    run(context)
    backend = context[2]
    backend.boot = "22222222-2222-4222-8222-222222222222"
    backend.unit_running = backend.gateway_running = True
    backend.empty = False
    with pytest.raises(AgentError, match="OOM_DRAIN_DESCENDANTS_REMAIN"):
        run(context)
    # The preserved old receipt is not a receipt for the current generation.
    with pytest.raises(AgentError, match="OOM_DRAIN_PROOF_INVALID"):
        supervisor.verify_receipt(context[4], context[0])


def test_reader_rejects_modified_receipt_binding(context):
    run(context)
    plan, _, _, _, directory = context
    path = directory / (plan["operation_id"] + ".json")
    value = json.loads(path.read_text())
    value["plan_hash"] = "f" * 64
    path.write_text(json.dumps(value))
    with pytest.raises(AgentError):
        supervisor.verify_receipt(directory, plan)


def test_concurrent_controller_cannot_stop_or_write(context, monkeypatch):
    backend = context[2]
    original = backend.stop_gateway
    def stop(ident):
        with pytest.raises(AgentError, match="OOM_DRAIN_CONTROLLER_BUSY"):
            run(context)
        original(ident)
    monkeypatch.setattr(backend, "stop_gateway", stop)
    run(context)
    assert len(backend.calls) == 2


@pytest.mark.parametrize("damage", [None, [], [None], [{"scope": "max_browser"}]])
def test_malformed_plan_never_stops(context, damage):
    context[0]["dispatches"] = damage
    with pytest.raises(AgentError):
        run(context)
    assert not context[2].calls


def test_system_commands_are_bounded_argv_and_do_not_expose_failure_output():
    calls = []
    def runner(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 1, "private output", "private error")
    backend = supervisor.SystemSupervisor.__new__(supervisor.SystemSupervisor)
    backend.runner = runner
    with pytest.raises(AgentError, match="OOM_DRAIN_COMMAND_UNCONFIRMED") as result:
        backend.stop_unit()
    assert "private" not in str(result.value)
    argv, kwargs = calls[0]
    assert argv == ["/usr/bin/systemctl", "stop", supervisor.UNIT]
    assert kwargs["timeout"] == 75 and kwargs.get("shell") is not True
    assert kwargs["stdin"] is subprocess.DEVNULL


def test_journal_appearing_during_stop_does_not_produce_stale_receipt(context, monkeypatch):
    backend = context[2]
    original = backend.stop_unit
    def stop():
        original()
        path = context[3] / "data/browser-publications/max-dispatch.json"
        path.parent.mkdir(parents=True)
        path.write_text('{}')
    monkeypatch.setattr(backend, "stop_unit", stop)
    with pytest.raises(AgentError, match="OOM_DRAIN_JOURNAL_CHANGED"):
        run(context)
    assert not (context[4] / (context[0]["operation_id"] + ".json")).exists()


@pytest.mark.parametrize("fault", ["leaf_owner", "leaf_writable", "parent_owner", "parent_writable"])
def test_receipt_trust_rejects_untrusted_file_or_parent(tmp_path, monkeypatch, fault):
    path = tmp_path / "receipt.json"
    monkeypatch.setattr(supervisor, "_plain", lambda value: value)
    def info(current):
        leaf = current == path
        owner = 1000 if ((fault == "leaf_owner" and leaf)
                         or (fault == "parent_owner" and current == path.parent)) else 0
        writable = ((fault == "leaf_writable" and leaf)
                    or (fault == "parent_writable" and current == path.parent))
        return SimpleNamespace(st_uid=owner,
            st_mode=(stat.S_IFREG if leaf else stat.S_IFDIR) | (0o666 if writable else 0o644))
    monkeypatch.setattr(Path, "lstat", info)
    with pytest.raises(AgentError, match="OOM_DRAIN_UNTRUSTED_PROOF"):
        supervisor._trusted(path)
