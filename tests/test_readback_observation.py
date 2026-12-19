"""Observation identity does not imply a sender lifecycle."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from max_postiz_agent import __version__
from max_postiz_agent.hub_models import Dispatch, Target
from test_four_platform_hub import four_hub as four_hub
from test_hub import approve, variants
from test_route_dispatch_postgres import postgres_routes as postgres_routes


@pytest.fixture
def readback(monkeypatch):
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    spec = importlib.util.spec_from_file_location("readback_observation_test", scripts / "readback_max.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_new_report_separates_unknown_sender_from_publication(readback):
    report = readback.new_report("record-1")
    report["state"] = "verified"
    assert report["state"] == "verified"
    assert report["delivery_sender_attribution"] == {
        "status": "unknown", "reason": "SENDER_LIFECYCLE_EVIDENCE_UNAVAILABLE"
    }
    assert report["upload_or_send_calls"] == 0


def test_reconciled_observation_keeps_one_physical_send_and_two_observations(tmp_path, monkeypatch, readback):
    monkeypatch.setattr(readback, "ROOT", tmp_path)
    record_id = "81e4db37-a169-42e0-825e-0bc9252c2a24"
    dispatch_id = "52125814-e3ff-486b-890a-a9d636389c03"
    dispatch = SimpleNamespace(id=dispatch_id, attempts=1, snapshot_hash="snapshot",
                               snapshot={"body": "body", "media": [{"sha256": "media"}]})
    unknown = SimpleNamespace(id="unknown-observation", dispatch_id=dispatch_id, result="unknown",
                              error="UNKNOWN", created_at=1)
    published = SimpleNamespace(id="published-observation", dispatch_id=dispatch_id, result="published",
                                error=None, created_at=2)
    journal = {"state": "confirmed", "request_id": dispatch_id, "text": "body",
               "delivery": {"state": "confirmed", "external_id": "browser-" + dispatch_id,
                            "image_proof": {"uploaded_sha256": "media"}}}
    path = tmp_path / "data/browser-publications" / (dispatch_id + ".json")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(journal), encoding="utf-8")
    keys = ("id", "dispatch_id", "result", "error", "created_at")
    audit = SimpleNamespace(actor="article_reserve", action="existing_max_message_reconciled", entity=dispatch_id,
        details={"contract": "existing-max-image-observation-no-send-v1", "physical_send_count": 1,
                 "new_publish_calls": 0,
                 "original_unknown_attempt": {key: getattr(unknown, key) for key in keys},
                 "published_observation": {key: getattr(published, key) for key in keys},
                 "proposal": {"record_id": record_id, "dispatch_id": dispatch_id, "snapshot_hash": "snapshot"},
                 "journal_before_sha256": "c07364331f263cc530571caace17a5e0ac041df0201d256f99a798244da0841b",
                 "journal_after_sha256": readback.sha(path.read_bytes())})
    db = SimpleNamespace(get=lambda _model, _id: audit)
    assert readback.published_observation(db, dispatch, record_id, [unknown, published]).id == "published-observation"
    dispatch.attempts = 2
    with pytest.raises(ValueError, match="ONE_PHYSICAL_SEND_REQUIRED"):
        readback.published_observation(db, dispatch, record_id, [unknown, published])


def test_stdout_keeps_unknown_sender_even_when_content_verified(tmp_path, monkeypatch, capsys, readback):
    monkeypatch.setattr(readback, "ROOT", tmp_path)
    output = tmp_path / "private-report.json"
    output.write_text("{}", encoding="utf-8")
    report = readback.new_report("record-1")
    report["state"] = "verified"
    readback.print_summary(report, output, None)
    message = json.loads(capsys.readouterr().out)
    assert message["state"] == "verified"
    assert message["delivery_sender_attribution"] == {
        "status": "unknown", "reason": "SENDER_LIFECYCLE_EVIDENCE_UNAVAILABLE"
    }
    assert message["external_mutations_performed"] == 0

@pytest.fixture
def telegram_readback_window(readback, four_hub):
    readback.load_verified_application(__version__)
    for target_id in ("max", "vk", "pikabu"):
        four_hub.pause_target(target_id, True)
    return readback, four_hub


def test_idle_telegram_does_not_block_max_readback(telegram_readback_window):
    readback, core = telegram_readback_window
    with core.db.session() as session:
        assert not session.get(Target, "telegram").paused
        assert readback.publication_window(session, {"records": []}, "max-record", core.settings,
                                          allow_known_future=False) is None
        assert not session.get(Target, "telegram").paused
    assert core.fixture_publishers["telegram"].publications == []


@pytest.mark.parametrize(("state", "owner", "lease_until"), [
    ("sending", "worker", 123),
    ("unknown", None, 0),
    ("pending", None, 0),
    ("cancelled", None, 123),
])
def test_telegram_dispatch_and_lease_still_block_readback(telegram_readback_window, state, owner, lease_until):
    readback, core = telegram_readback_window
    dispatch_id = approve(core, variants(core)["telegram"])
    with core.db.session.begin() as session:
        dispatch = session.get(Dispatch, dispatch_id)
        dispatch.state, dispatch.owner, dispatch.lease_until = state, owner, lease_until
    with core.db.session() as session:
        with pytest.raises(ValueError, match="EXTERNAL_OPERATIONS_NOT_CLEAR"):
            readback.publication_window(session, {"records": []}, "max-record", core.settings,
                                        allow_known_future=False)
        assert session.get(Dispatch, dispatch_id).state == state


def test_future_exception_does_not_allow_pending_telegram(telegram_readback_window):
    readback, core = telegram_readback_window
    approve(core, variants(core)["telegram"])
    with core.db.session() as session:
        with pytest.raises(ValueError, match="ONE_DISTINCT_FUTURE_RECORD_REQUIRED"):
            readback.publication_window(session, {"records": []}, "max-record", core.settings,
                                        allow_known_future=True)


@pytest.mark.parametrize("target_id", ["max", "vk", "pikabu"])
def test_other_unpaused_routes_remain_blocked(telegram_readback_window, target_id):
    readback, core = telegram_readback_window
    core.pause_target(target_id, False)
    with core.db.session() as session:
        with pytest.raises(ValueError, match="OTHER_UNPAUSED_TARGET"):
            readback.publication_window(session, {"records": []}, "max-record", core.settings,
                                        allow_known_future=False)


def test_readback_checks_telegram_dispatch_in_read_only_postgresql_transaction(readback, postgres_routes):
    core = postgres_routes
    readback.load_verified_application(__version__)
    for target_id in ("max", "vk", "pikabu"):
        core.pause_target(target_id, True)
    with core.db.session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        assert readback.publication_window(session, {"records": []}, "max-record", core.settings,
                                          allow_known_future=True) is None

    dispatch_id = approve(core, variants(core)["telegram"])
    with core.db.session.begin() as session:
        dispatch = session.get(Dispatch, dispatch_id)
        dispatch.state, dispatch.owner = "sending", "fixture-worker"
    with core.db.session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        with pytest.raises(ValueError, match="EXTERNAL_OPERATIONS_NOT_CLEAR"):
            readback.publication_window(session, {"records": []}, "max-record", core.settings,
                                        allow_known_future=True)
        assert not session.get(Target, "telegram").paused
