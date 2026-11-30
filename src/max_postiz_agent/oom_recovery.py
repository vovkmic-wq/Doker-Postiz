"""Independent supervisor controller for automatic pair quarantine.

The timer runs from a root-owned installation outside the service it stops.
A committed database fence survives controller death. An applied quarantine is
resumed, never drained or sent again; the original external outcome stays unknown.
"""

import argparse
import copy
import hashlib
import json
import os
import time
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import select

from . import __version__, oom_quarantine, oom_supervisor
from .config import AgentError
from .hourly_telegram import LINK
from .hub_models import Dispatch, Variant
from .server_models import EditorialControl, PublicationSlot
from .server_state import CONTROL_ID, fence_editorial_configuration

PHASES = {"draining", "applying", "resuming"}
ROOT = Path("/opt/max-postiz")
RECEIPTS = Path("/var/lib/max-postiz-recovery")
CONFIG = Path("/etc/max-postiz/recovery.json")


def _require(value, code="OOM_RECOVERY_STATE_CHANGED"):
    if not value:
        raise AgentError(code, 409)


def load_config(path=CONFIG):
    """Explicit owner policy and immutable container identity; no credentials."""
    value = oom_supervisor._read(Path(path))["receipt"]
    _require(set(value) == {"contract", "enabled", "late_remote_effect_accepted", "gateway"}
             and value["contract"] == "automatic-pair-recovery-v1"
             and type(value["enabled"]) is bool
             and value["late_remote_effect_accepted"] is True, "OOM_RECOVERY_CONFIG_INVALID")
    value["gateway"] = oom_supervisor._gateway_binding(value["gateway"])
    return value


class RecoverySupervisor(oom_supervisor.SystemSupervisor):
    def start_gateway(self, ident):
        self._run(["/usr/bin/docker", "container", "start", ident], timeout=45)

    def start_unit(self):
        self._run(["/usr/bin/systemctl", "start", oom_supervisor.UNIT], timeout=75)

    def wait_ready(self):
        deadline = time.monotonic() + 30
        with httpx.Client(trust_env=False, timeout=2, follow_redirects=False) as client:
            while True:
                try:
                    response = client.get("http://127.0.0.1:8092/health")
                    health = response.json() if response.status_code == 200 else {}
                    gateway = client.get("http://127.0.0.1:8093/mobile/v1/capabilities")
                    if (isinstance(health, dict) and health.get("status") == "ready"
                            and health.get("worker_mode") == "autonomous"
                            and health.get("version") == __version__ and gateway.status_code == 401):
                        return
                except (httpx.HTTPError, ValueError):
                    pass
                _require(time.monotonic() < deadline, "OOM_RECOVERY_START_UNCONFIRMED")
                time.sleep(1)


def _marker(core):
    with core.db.session() as session:
        control = session.get(EditorialControl, CONTROL_ID)
        _require(control is not None)
        marker = control.runtime.get("oom_recovery")
        _require(marker is None or isinstance(marker, dict))
        return copy.deepcopy(marker), control.paused


def _checked_control(session, plan):
    fence_editorial_configuration(session)
    control = session.scalar(select(EditorialControl).where(
        EditorialControl.id == CONTROL_ID).with_for_update())
    marker = control.runtime.get("oom_recovery") if control is not None else None
    _require(control is not None and not control.paused
             and control.revision == plan["control_revision"]
             and isinstance(marker, dict) and marker.get("plan") == plan
             and marker.get("operation_id") == plan["operation_id"]
             and marker.get("phase") in PHASES)
    return control, marker


def _assert_fenced(core, plan):
    from .server_maintenance import guard_restart_operation
    guard_restart_operation(core)
    with core.db.session.begin() as session:
        _checked_control(session, plan)


def _phase(core, plan, phase):
    with core.db.session.begin() as session:
        control, marker = _checked_control(session, plan)
        control.runtime = {**control.runtime, "oom_recovery": {**marker, "phase": phase}}


def _candidate(core):
    """Lease expiry only selects work; it never proves the sender has ended."""
    from .telegram_unknown import disposition
    with core.db.session() as session:
        slots = list(session.scalars(select(PublicationSlot).where(
            PublicationSlot.active_target.is_not(None))))
        _require(len(slots) <= 1)
        candidates = set()
        for slot in slots:
            dispatch = session.get(Dispatch, slot.dispatch_id)
            if dispatch is not None and (dispatch.state == "unknown"
                    or slot.state == "blocked_unknown" and dispatch.state == "failed"
                    and dispatch.error == "POSTIZ_UNAVAILABLE"):
                candidates.add(dispatch.id)
        # MAX can have completed before Telegram's sender is killed. Its slot
        # is already closed, but the unknown companion still needs fresh drain.
        for dispatch in session.scalars(select(Dispatch).where(Dispatch.state == "unknown")):
            if disposition(session, dispatch) is not None:
                continue
            variant = session.get(Variant, dispatch.variant_id)
            link = variant.metadata_json.get(LINK, {}) if variant is not None else {}
            original = session.get(Dispatch, link.get("dispatch_id")) if link.get("dispatch_id") else None
            if original is not None and original.state in {"published", "pending", "unknown"}:
                candidates.add(original.id)
        if not candidates:
            return None
        _require(len(candidates) == 1)
        primary = session.get(Dispatch, candidates.pop())
        original = session.get(Variant, primary.variant_id)
        _require(original is not None)
        companion = [v for v in session.scalars(select(Variant).where(
            Variant.draft_id == original.draft_id, Variant.id != original.id))
            if v.metadata_json.get(LINK, {}).get("dispatch_id") == primary.id]
        _require(len(companion) == 1)
        paired = list(session.scalars(select(Dispatch).where(Dispatch.variant_id == companion[0].id)))
        _require(len(paired) == 1)
        return primary.id, [(primary.id, "max_browser"), (paired[0].id, "telegram_api")]


def _journals(root, rows):
    result = {}
    for ident, scope in rows:
        relative = (Path("data/browser-publications") / (ident + ".json") if scope == "max_browser"
                    else Path("data/telegram-deliveries") / ident / "journal.json")
        path = oom_supervisor._plain(root / relative)
        if path.exists():
            _require(path.is_file(), "OOM_RECOVERY_JOURNAL_INVALID")
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
        else:
            digest = None
        result[ident] = {"journal_absent": digest is None, "journal_sha256": digest}
    return result


def _applied(core, plan):
    with core.db.session() as session:
        return _applied_in_session(session, plan)


def _applied_in_session(session, plan):
    results = []
    for row in plan["dispatches"]:
        dispatch = session.get(Dispatch, row["dispatch_id"])
        _require(dispatch is not None)
        result = oom_quarantine.disposition(session, dispatch)
        if result is not None:
            _require(result["plan"] == plan)
            results.append(result)
    return results[0] if results else None


def _resume(core, plan, proof, backend, gateway, clock):
    # Starts occur under the short configuration transition lock. Newly started
    # editorial workers see the durable fence until both transports are ready.
    # A failed command rolls back only this phase, never the committed quarantine.
    from .server_maintenance import guard_restart_operation
    guard_restart_operation(core)
    with core.db.session.begin() as session:
        control, marker = _checked_control(session, plan)
        applied = _applied_in_session(session, plan)
        _require(applied is not None and applied["plan"] == plan and applied["proof"] == proof)
        oom_supervisor._container_matches(backend.container(gateway["id"]), gateway)
        oom_supervisor._unit_valid(backend.unit())
        backend.start_gateway(gateway["id"])
        oom_supervisor._container_matches(backend.container(gateway["id"]), gateway)
        _require(backend.container(gateway["id"]).get("running") is True,
                 "OOM_RECOVERY_START_UNCONFIRMED")
        backend.start_unit()
        backend.wait_ready()
        unit = backend.unit()
        oom_supervisor._unit_valid(unit)
        _require(unit.get("ActiveState") == "active" and unit.get("SubState") == "running"
                 and unit.get("MainPID", "0") != "0", "OOM_RECOVERY_START_UNCONFIRMED")
        container = backend.container(gateway["id"])
        oom_supervisor._container_matches(container, gateway)
        _require(container.get("running") is True and container.get("restarting") is False
                 and container.get("paused") is False, "OOM_RECOVERY_START_UNCONFIRMED")
        control.runtime = {**control.runtime, "oom_recovery": {
            **marker, "phase": "completed", "completed_at": clock(),
            "proof_sha256": proof["sha256"], "permanent_no_retry": True}}


def run_once(core, *, gateway, receipt_dir=RECEIPTS, root=ROOT, supervisor=None, clock=time.time):
    """One bounded pass; safe to repeat after a crash at any persisted phase."""
    oom_supervisor._require_root()
    gateway = oom_supervisor._gateway_binding(gateway)
    root, directory = oom_supervisor._plain(root), oom_supervisor._plain(receipt_dir)
    directory.mkdir(mode=0o755, parents=True, exist_ok=True)
    oom_supervisor._trusted(directory, directory=True)
    descriptor = oom_supervisor._lock_controller(directory / "controller.lock")
    try:
        marker, paused = _marker(core)
        if paused:
            return {"status": "paused"}
        if marker is None or marker.get("phase") == "completed":
            from .server_maintenance import guard_restart_operation
            guard_restart_operation(core)
            candidate = _candidate(core)
            if candidate is None:
                return {"status": "idle"}
            primary, rows = candidate
            plan = oom_quarantine.make_plan(core, primary, operation_id=uuid4().hex,
                journals=_journals(root, rows), fence=True)
        else:
            _require(marker.get("phase") in PHASES)
            plan = marker.get("plan")
        oom_supervisor.validate_plan(plan)
        _assert_fenced(core, plan)
        backend = supervisor or RecoverySupervisor()
        applied = _applied(core, plan)
        if applied is None:
            current, _paused = _marker(core)
            _require(current["phase"] in {"draining", "applying"})
            _phase(core, plan, "draining")
            try:
                oom_supervisor.drain(plan, receipt_dir=directory, gateway=gateway, root=root,
                    assert_fenced=lambda: _assert_fenced(core, plan), supervisor=backend, clock=clock)
            except AgentError as error:
                if error.code != "OOM_DRAIN_JOURNAL_CHANGED":
                    raise
                # A surviving old request may finish its journal during drain.
                # Retain the old plan/proof and re-pin only unchanged database
                # outcomes. One rollover per pass prevents a hot retry loop.
                candidate = _candidate(core)
                _require(candidate is not None and candidate[0] == plan["primary_dispatch_id"])
                plan = oom_quarantine.make_plan(core, candidate[0], operation_id=uuid4().hex,
                    journals=_journals(root, candidate[1]), fence=True,
                    replace_operation_id=plan["operation_id"])
                oom_supervisor.drain(plan, receipt_dir=directory, gateway=gateway, root=root,
                    assert_fenced=lambda: _assert_fenced(core, plan), supervisor=backend, clock=clock)
            _phase(core, plan, "applying")
            applied = oom_quarantine.quarantine(core, plan["primary_dispatch_id"], plan=plan,
                verify_receipt=lambda: oom_supervisor.verify_receipt(directory, plan))
        proof = oom_supervisor.verify_receipt(directory, plan)
        _require(applied["proof"] == proof)
        _phase(core, plan, "resuming")
        _resume(core, plan, proof, backend, gateway, clock)
        return {"status": "recovered", "operation_id": plan["operation_id"],
                "record_id": plan["record_id"], "external_outcome": "unknown", "permanent_no_retry": True}
    finally:
        os.close(descriptor)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Automatic recovery of a drained uncertain publication pair")
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args(argv)
    core = None
    try:
        oom_supervisor._require_root()
        config = load_config(args.config)
        if not config["enabled"]:
            print(json.dumps({"status": "disabled"}))
            return 0
        from .hub_cli import build
        core = build(ROOT, activate=False, initialize=False)
        print(json.dumps(run_once(core, gateway=config["gateway"]), sort_keys=True))
        return 0
    except AgentError as error:
        print(json.dumps({"status": "blocked", "code": error.code}))
        return 1
    except (OSError, ValueError):
        print(json.dumps({"status": "blocked", "code": "OOM_RECOVERY_ENVIRONMENT_UNCONFIRMED"}))
        return 1
    except Exception:
        # Database/configuration exceptions can contain private connection data.
        print(json.dumps({"status": "blocked", "code": "OOM_RECOVERY_INTERNAL_ERROR"}))
        return 1
    finally:
        if core is not None:
            core.close()


if __name__ == "__main__":
    raise SystemExit(main())
