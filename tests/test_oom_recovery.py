"""Recovery survives controller crashes without replaying an uncertain article."""

import copy
import json

import httpx
import pytest

from max_postiz_agent import oom_quarantine, oom_recovery, oom_supervisor
from max_postiz_agent.config import AgentError
from max_postiz_agent.db import Audit
from max_postiz_agent.hub_models import Dispatch, DispatchAttempt
from max_postiz_agent.server_models import EditorialControl, PublicationSlot
from max_postiz_agent.server_state import CONTROL_ID, require_running
from test_hourly_reserve_controller import (
    configure_hourly_telegram,
    reserve_controller as reserve_controller,
    postgres_reserve as postgres_reserve,
)
from test_oom_quarantine import unknown_pair
from test_oom_supervisor import FakeSupervisor

pytest_plugins = ["test_automatic_policy"]


class Backend(FakeSupervisor):
    def start_gateway(self, ident):
        self.calls.append(("docker-start", ident))
        self.gateway_running = True

    def start_unit(self):
        self.calls.append(("systemd-start", oom_supervisor.UNIT))
        self.unit_running = True

    def wait_ready(self):
        assert self.unit_running and self.gateway_running


@pytest.fixture
def recovery(request, monkeypatch, tmp_path):
    value = request.getfixturevalue(request.param)
    monkeypatch.setattr(oom_supervisor, "_require_root", lambda: None)
    monkeypatch.setattr(oom_supervisor, "_trusted", lambda path, directory=False: None)
    monkeypatch.setattr(oom_quarantine, "now", lambda: value.stamp[0])
    adapter, calls, primary, paired = unknown_pair(value, monkeypatch)
    gateway = {"id": "3" * 64, "image_id": "sha256:" + "4" * 64,
               "name": "max-postiz-mobile-gateway"}
    backend = Backend(gateway)
    options = {"gateway": gateway, "receipt_dir": tmp_path / "receipts",
               "root": value.core.settings.root, "supervisor": backend, "clock": lambda: value.stamp[0]}
    yield value, calls, primary, paired, backend, options
    adapter.client.close()


def snapshot(core, ids):
    with core.db.session() as session:
        return [{"dispatch": {c.name: copy.deepcopy(getattr(session.get(Dispatch, ident), c.name))
                              for c in Dispatch.__table__.columns},
                 "attempts": [{c.name: copy.deepcopy(getattr(a, c.name))
                               for c in DispatchAttempt.__table__.columns}
                              for a in session.query(DispatchAttempt).filter_by(dispatch_id=ident)]}
                for ident in ids]


@pytest.mark.parametrize("recovery", ["reserve_controller", "postgres_reserve"], indirect=True)
def test_real_pair_is_drained_quarantined_and_resumed_once(recovery):
    value, calls, primary, paired, backend, options = recovery
    before = snapshot(value.core, (primary, paired))
    result = oom_recovery.run_once(value.core, **options)
    assert result["status"] == "recovered" and result["external_outcome"] == "unknown"
    assert snapshot(value.core, (primary, paired)) == before
    assert len(calls) == 1
    assert [c[0] for c in backend.calls] == ["docker-stop", "systemd-stop", "docker-start", "systemd-start"]
    with value.core.db.session() as session:
        assert session.query(PublicationSlot).one().state == "missed"
        assert session.get(EditorialControl, CONTROL_ID).runtime["oom_recovery"]["phase"] == "completed"
    require_running(value.core)
    assert oom_recovery.run_once(value.core, **options) == {"status": "idle"}
    assert len(backend.calls) == 4


@pytest.mark.parametrize("recovery", ["reserve_controller", "postgres_reserve"], indirect=True)
@pytest.mark.parametrize("crash", ["after_fence", "after_drain", "after_quarantine", "after_gateway_start"])
def test_each_crash_phase_continues_without_repeating_delivery(recovery, monkeypatch, crash):
    value, calls, primary, paired, backend, options = recovery
    before = snapshot(value.core, (primary, paired))

    class Crash(BaseException):
        pass

    if crash in {"after_fence", "after_drain"}:
        original = oom_supervisor.drain

        def interrupted(*args, **kwargs):
            if crash == "after_drain":
                original(*args, **kwargs)
            raise Crash()

        monkeypatch.setattr(oom_supervisor, "drain", interrupted)
        def restore():
            monkeypatch.setattr(oom_supervisor, "drain", original)
    elif crash == "after_quarantine":
        original = oom_quarantine.quarantine

        def interrupted(*args, **kwargs):
            original(*args, **kwargs)
            raise Crash()

        monkeypatch.setattr(oom_quarantine, "quarantine", interrupted)
        def restore():
            monkeypatch.setattr(oom_quarantine, "quarantine", original)
    else:
        original = backend.start_gateway

        def interrupted(ident):
            original(ident)
            raise Crash()

        monkeypatch.setattr(backend, "start_gateway", interrupted)
        def restore():
            monkeypatch.setattr(backend, "start_gateway", original)
    with pytest.raises(Crash):
        oom_recovery.run_once(value.core, **options)
    with pytest.raises(AgentError, match="EDITORIAL_PAUSED"):
        require_running(value.core)
    restore()
    assert oom_recovery.run_once(value.core, **options)["status"] == "recovered"
    assert snapshot(value.core, (primary, paired)) == before and len(calls) == 1
    assert [c[0] for c in backend.calls].count("docker-stop") == 1
    assert [c[0] for c in backend.calls].count("systemd-stop") == 1


@pytest.mark.parametrize("recovery", ["reserve_controller"], indirect=True)
@pytest.mark.parametrize("change", ["pause", "revision", "gateway"])
def test_owner_change_or_transport_change_does_not_resume(recovery, monkeypatch, change):
    value, _calls, _primary, _paired, backend, options = recovery
    original = oom_quarantine.quarantine

    def changed(*args, **kwargs):
        result = original(*args, **kwargs)
        if change == "gateway":
            backend.gateway = {**backend.gateway, "image_id": "sha256:" + "9" * 64}
        else:
            with value.core.db.session.begin() as session:
                row = session.get(EditorialControl, CONTROL_ID)
                if change == "pause":
                    row.paused = True
                row.revision += 1
        return result

    monkeypatch.setattr(oom_quarantine, "quarantine", changed)
    with pytest.raises(AgentError):
        oom_recovery.run_once(value.core, **options)
    assert not backend.unit_running and not backend.gateway_running
    assert all("start" not in command for command, _ in backend.calls)


@pytest.mark.parametrize("recovery", ["reserve_controller"], indirect=True)
def test_second_controller_is_fenced_by_kernel_lock(recovery):
    value, _calls, _primary, _paired, backend, options = recovery
    options["receipt_dir"].mkdir()
    descriptor = oom_supervisor._lock_controller(options["receipt_dir"] / "controller.lock")
    try:
        with pytest.raises(AgentError, match="OOM_DRAIN_CONTROLLER_BUSY"):
            oom_recovery.run_once(value.core, **options)
        assert not backend.calls
    finally:
        import os
        os.close(descriptor)


@pytest.mark.parametrize("recovery", ["reserve_controller"], indirect=True)
def test_pending_maintenance_does_not_stop_transports(recovery):
    from max_postiz_agent.server_route_admin import PENDING_PATH
    value, _calls, _primary, _paired, backend, options = recovery
    path = options["root"] / PENDING_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}")
    with pytest.raises(AgentError, match="ROUTE_ADMIN_RECOVERY_REQUIRED"):
        oom_recovery.run_once(value.core, **options)
    assert not backend.calls


@pytest.mark.parametrize("recovery", ["reserve_controller"], indirect=True)
def test_unready_started_process_keeps_fence_and_next_pass_resumes(recovery, monkeypatch):
    value, calls, primary, paired, backend, options = recovery
    before = snapshot(value.core, (primary, paired))
    original = backend.wait_ready

    def unready():
        raise AgentError("OOM_RECOVERY_START_UNCONFIRMED", 409)

    monkeypatch.setattr(backend, "wait_ready", unready)
    with pytest.raises(AgentError, match="OOM_RECOVERY_START_UNCONFIRMED"):
        oom_recovery.run_once(value.core, **options)
    with pytest.raises(AgentError, match="EDITORIAL_PAUSED"):
        require_running(value.core)
    monkeypatch.setattr(backend, "wait_ready", original)
    assert oom_recovery.run_once(value.core, **options)["status"] == "recovered"
    assert snapshot(value.core, (primary, paired)) == before and len(calls) == 1
    assert [c[0] for c in backend.calls].count("docker-stop") == 1


def test_policy_requires_explicit_late_effect_acceptance(tmp_path, monkeypatch):
    monkeypatch.setattr(oom_supervisor, "_trusted", lambda path, directory=False: None)
    path = tmp_path / "recovery.json"
    policy = {"contract": "automatic-pair-recovery-v1", "enabled": True,
              "late_remote_effect_accepted": False,
              "gateway": {"id": "3" * 64, "image_id": "sha256:" + "4" * 64,
                          "name": "max-postiz-mobile-gateway"}}
    path.write_text(json.dumps(policy))
    with pytest.raises(AgentError, match="OOM_RECOVERY_CONFIG_INVALID"):
        oom_recovery.load_config(path)
    policy["late_remote_effect_accepted"] = True
    path.write_text(json.dumps(policy))
    assert oom_recovery.load_config(path) == policy


@pytest.mark.parametrize("recovery", ["reserve_controller", "postgres_reserve"], indirect=True)
def test_journal_finish_during_drain_retains_old_plan_and_recovers(recovery, monkeypatch):
    value, calls, primary, paired, backend, options = recovery
    before = snapshot(value.core, (primary, paired))
    original = backend.stop_unit
    changed = []

    def finish_old_journal():
        original()
        if not changed:
            path = options["root"] / "data/browser-publications" / (primary + ".json")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('{"old_request_finished":true}', encoding="utf-8")
            changed.append(True)

    monkeypatch.setattr(backend, "stop_unit", finish_old_journal)
    assert oom_recovery.run_once(value.core, **options)["status"] == "recovered"
    assert snapshot(value.core, (primary, paired)) == before and len(calls) == 1
    with value.core.db.session() as session:
        audit = session.query(Audit).filter_by(action="publication_pair_recovery_replanned").one()
        assert audit.details["old_plan"]["operation_id"] != audit.details["new_plan"]["operation_id"]
    assert len(list(options["receipt_dir"].glob("*.plan.json"))) == 2
    assert [c[0] for c in backend.calls].count("docker-start") == 1


@pytest.mark.parametrize("healthy", [True, False])
def test_readiness_uses_only_fixed_safe_gets_and_exact_release(monkeypatch, healthy):
    calls = []

    def request(req):
        calls.append((req.method, str(req.url)))
        if req.url.path == "/health":
            return httpx.Response(200, json={"status": "ready", "worker_mode": "autonomous",
                "version": oom_recovery.__version__ if healthy else "old-release"})
        return httpx.Response(401)

    client = httpx.Client(transport=httpx.MockTransport(request))
    monkeypatch.setattr(oom_recovery.httpx, "Client", lambda **_kwargs: client)
    stamps = iter((0, 31))
    monkeypatch.setattr(oom_recovery.time, "monotonic", lambda: next(stamps))
    backend = object.__new__(oom_recovery.RecoverySupervisor)
    if healthy:
        backend.wait_ready()
    else:
        with pytest.raises(AgentError, match="OOM_RECOVERY_START_UNCONFIRMED"):
            backend.wait_ready()
    assert calls == [("GET", "http://127.0.0.1:8092/health"),
                     ("GET", "http://127.0.0.1:8093/mobile/v1/capabilities")]


@pytest.mark.parametrize("backend_name", ["reserve_controller", "postgres_reserve"])
def test_oom_after_max_published_discovers_unknown_telegram_without_active_slot(
    request, backend_name, monkeypatch, tmp_path,
):
    value = request.getfixturevalue(backend_name)
    monkeypatch.setattr(oom_supervisor, "_require_root", lambda: None)
    monkeypatch.setattr(oom_supervisor, "_trusted", lambda path, directory=False: None)
    monkeypatch.setattr(oom_quarantine, "now", lambda: value.stamp[0])
    calls = []

    class Oom(BaseException):
        pass

    def telegram(req):
        calls.append(req)
        raise Oom()

    adapter = configure_hourly_telegram(value, monkeypatch, telegram)
    try:
        value.controller.prepare_once()
        value.controller.run_once()
        record = value.cycle._load()["records"][0]
        value.stamp[0] = record["due_at"] + 1
        value.core.publisher.mode = "browser"
        assert value.core.dispatch_tick() == 1
        value.posts[record["postiz_id"]]["state"] = "PUBLISHED"
        value.controller.run_once()
        with pytest.raises(Oom):
            value.core.publish_due(platform_routes_only=True)
        value.stamp[0] += 601
        value.core._expire_send_leases()
        with value.core.db.session() as session:
            primary = session.get(Dispatch, record["dispatch_id"])
            companion = session.query(Dispatch).filter(Dispatch.id != primary.id).one()
            assert primary.state == "published" and companion.state == "unknown"
            slot = session.query(PublicationSlot).one()
            assert slot.state == "published" and slot.active_target is None
            slot_before = {c.name: copy.deepcopy(getattr(slot, c.name)) for c in PublicationSlot.__table__.columns}
            ids = primary.id, companion.id
        before = snapshot(value.core, ids)
        gateway = {"id": "3" * 64, "image_id": "sha256:" + "4" * 64,
                   "name": "max-postiz-mobile-gateway"}
        backend = Backend(gateway)
        assert oom_recovery.run_once(value.core, gateway=gateway, receipt_dir=tmp_path / "receipts",
            root=value.core.settings.root, supervisor=backend, clock=lambda: value.stamp[0])["status"] == "recovered"
        assert snapshot(value.core, ids) == before and len(calls) == 1
        with value.core.db.session() as session:
            slot = session.query(PublicationSlot).one()
            assert {c.name: getattr(slot, c.name) for c in PublicationSlot.__table__.columns} == slot_before
        assert [c[0] for c in backend.calls] == ["docker-stop", "systemd-stop", "docker-start", "systemd-start"]
    finally:
        adapter.close()
