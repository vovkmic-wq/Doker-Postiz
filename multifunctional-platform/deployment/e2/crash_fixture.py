"""Drive the real database worker around an externally killed fixture container."""

import argparse
from contextlib import contextmanager
from pathlib import Path
import shutil
import tempfile
from threading import Event
from unittest.mock import patch

from sqlalchemy import select

from integration import DATABASE, FIXTURE_ID, activate_fixture
from mobile_test_stand import FixturePostiz, FixturePublisher, seed
from max_postiz_agent.config import Settings
from max_postiz_agent.db import Audit, Database, now
from max_postiz_agent.hub import HubService
from max_postiz_agent.hub_models import Dispatch


@contextmanager
def fixture_core():
    with tempfile.TemporaryDirectory(prefix="editorial-e2-") as directory:
        root = Path(directory) / "project"
        shutil.copytree("/inputs/project", root)
        settings = Settings.load(root)
        database = Database(settings, url=DATABASE)
        database.initialize()
        core = HubService(settings, database, publisher=FixturePublisher(), postiz=FixturePostiz(),
                          bootstrap_targets=False)
        try:
            yield core
        finally:
            core.close()


def crash(core):
    seed(core)
    activate_fixture(core)

    def stop_before_receipt(dispatch, target):
        if dispatch.id != FIXTURE_ID or target.id != FIXTURE_ID:
            raise RuntimeError("unexpected target")
        with core.db.session.begin() as session:
            row = session.get(Dispatch, FIXTURE_ID)
            assert row.state == "sending" and row.attempts == 1
            core.db.audit(session, "e2_fixture", "synthetic_send_effect", row.id)
        print("E2_READY_FOR_SIGKILL", flush=True)
        Event().wait(90)
        raise RuntimeError("test did not kill worker")

    core._quality = lambda *_args: None  # synthetic seed has no source article
    core._send = stop_before_receipt
    core.publish_due()
    raise AssertionError("worker returned without external SIGKILL")


def crash_before_effect(core):
    seed(core)
    activate_fixture(core)

    def stop_before_synthetic_effect(dispatch, target):
        if dispatch.id != FIXTURE_ID or target.id != FIXTURE_ID:
            raise RuntimeError("unexpected target")
        with core.db.session.begin() as session:
            row = session.get(Dispatch, FIXTURE_ID)
            assert row.state == "sending" and row.attempts == 1
            events = session.scalars(select(Audit).where(Audit.entity == FIXTURE_ID)).all()
            assert not any(event.action == "synthetic_send_effect" for event in events)
        print("E2_READY_BEFORE_SYNTHETIC_EFFECT", flush=True)
        Event().wait(90)
        raise RuntimeError("test did not kill worker")

    core._quality = lambda *_args: None  # synthetic seed has no source article
    core._send = stop_before_synthetic_effect
    core.publish_due()
    raise AssertionError("worker returned without external SIGKILL")


def contend(core, *, expected_synthetic_effects):
    """Run a second real worker process while the first holds a live send lease."""
    calls = []

    def unexpected_transport(*_args):
        calls.append(True)
        raise AssertionError("second sender reached transport")

    core._quality = lambda *_args: None
    core._send = unexpected_transport
    with core.db.session() as session:
        row = session.get(Dispatch, FIXTURE_ID)
        assert row is not None and row.state == "sending" and row.attempts == 1
        assert row.lease_until is not None and row.lease_until > now()
    assert core.publish_due() == 0
    with core.db.session() as session:
        row = session.get(Dispatch, FIXTURE_ID)
        events = session.scalars(select(Audit).where(Audit.entity == FIXTURE_ID)).all()
        assert row is not None and row.state == "sending" and row.attempts == 1
        assert sum(event.action == "synthetic_send_effect" for event in events) == expected_synthetic_effects
    assert not calls
    print(f"E2_CONCURRENT_SENDER_OK state=sending attempts=1 synthetic_effects={expected_synthetic_effects} transport_calls=0")


def recover(core, *, expected_synthetic_effects=1):
    # The next process must not call the transport even if the old claim expires.
    def unexpected(*_args):
        raise AssertionError("unexpected transport invocation")

    core._send = unexpected
    with core.db.session() as session:
        row = session.get(Dispatch, FIXTURE_ID)
        assert row.state == "sending" and row.attempts == 1
        expiry = row.lease_until
    with patch("max_postiz_agent.hub.now", return_value=expiry - 1):
        assert core.publish_due() == 0
    with patch("max_postiz_agent.hub.now", return_value=expiry + 1):
        assert core.publish_due() == 0
        assert core.publish_due() == 0
    with core.db.session() as session:
        row = session.get(Dispatch, FIXTURE_ID)
        assert (row.state, row.attempts, row.error, row.owner) == (
            "unknown", 1, "SEND_LEASE_EXPIRED", None)
        events = session.scalars(select(Audit).where(Audit.entity == FIXTURE_ID)).all()
        assert sum(event.action == "synthetic_send_effect" for event in events) == expected_synthetic_effects
        assert sum(event.action == "dispatch_send_lease_expired" for event in events) == 1
    print(f"E2_RECOVERY_OK state=unknown attempts=1 synthetic_effects={expected_synthetic_effects}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["crash", "crash-before-effect", "contend-before-effect", "contend-after-effect",
                                           "recover", "recover-before-effect"])
    with fixture_core() as core:
        phase = parser.parse_args().phase
        if phase == "recover-before-effect":
            recover(core, expected_synthetic_effects=0)
        elif phase in {"contend-before-effect", "contend-after-effect"}:
            contend(core, expected_synthetic_effects=int(phase == "contend-after-effect"))
        else:
            {"crash": crash, "crash-before-effect": crash_before_effect, "recover": recover}[phase](core)
