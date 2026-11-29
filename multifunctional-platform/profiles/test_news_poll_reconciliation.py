"""Pure, synthetic plans for reconciling an uncertain NEWS poll lease."""

import hashlib
import json
import uuid

import pytest

from news_poll_reconciliation import plan_poll_lease_reconciliation, reconcile_poll_lease


INSTANCE = "news-reconcile-fixture"
SOURCE = "source-one"
POLL = str(uuid.uuid4())
PROFILE_REVISION = "sha256:" + "a" * 64


def make_state(outcome):
    state = {
        "consecutive_failures": 1 if outcome == "failure" else 0,
        "last_attempt_at": 100.0,
        "last_success_at": None if outcome == "failure" else 100.0,
        "next_poll_at": 130.0,
        "last_error_code": "SOURCE_HTTP_503" if outcome == "failure" else None,
        "last_outcome": outcome,
    }
    if outcome == "failure":
        state["backoff_seconds"] = 30
    return state


def snapshots(outcome="success", *, lease_state="active", lease_outcome=None):
    state = make_state(outcome)
    encoded = json.dumps(state, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    event = {
        "instance_id": INSTANCE, "source_id": SOURCE, "poll_id": POLL,
        "state_revision": 3, "outcome": outcome,
        "activation_revision": 8, "profile_revision": PROFILE_REVISION,
        "state_hash": hashlib.sha256(encoded).hexdigest(), "state": state,
    }
    lease = {
        "instance_id": INSTANCE, "source_id": SOURCE, "poll_id": POLL,
        "activation_revision": 8, "profile_revision": PROFILE_REVISION,
        "state": lease_state, "outcome": lease_outcome,
    }
    return ({"complete": True, "instance_id": INSTANCE, "lease": lease},
            {"complete": True, "instance_id": INSTANCE, "events": [event]})


@pytest.mark.parametrize("outcome", ["success", "not_modified", "failure"])
def test_exact_news_event_proposes_only_matching_lease_finish(outcome):
    control, news = snapshots(outcome)
    result = plan_poll_lease_reconciliation(control, news, instance_id=INSTANCE,
                                            source_id=SOURCE, poll_id=POLL)
    assert result == {
        "status": "finish_lease", "reason": "exact_news_outcome_found",
        "instance_id": INSTANCE, "source_id": SOURCE, "poll_id": POLL,
        "mutation_performed": False, "outcome": outcome,
    }


def test_matching_terminal_receipt_is_reported_without_mutation():
    control, news = snapshots("failure", lease_state="committed", lease_outcome="failure")
    result = plan_poll_lease_reconciliation(control, news, instance_id=INSTANCE,
                                            source_id=SOURCE, poll_id=POLL)
    assert result["status"] == "already_reconciled"
    assert result["mutation_performed"] is False
    assert result["outcome"] == "failure"


@pytest.mark.parametrize("missing", ["event", "lease", "control", "news"])
def test_missing_or_unavailable_evidence_never_releases_a_lease(missing):
    control, news = snapshots()
    if missing == "event":
        news["events"] = []
    elif missing == "lease":
        control["lease"] = None
    elif missing == "control":
        control = None
    else:
        news = None
    result = plan_poll_lease_reconciliation(control, news, instance_id=INSTANCE,
                                            source_id=SOURCE, poll_id=POLL)
    assert result["status"] == "hold_unknown"
    assert result["mutation_performed"] is False


@pytest.mark.parametrize("incomplete", ["control", "news"])
def test_incomplete_database_snapshot_remains_unknown(incomplete):
    control, news = snapshots()
    (control if incomplete == "control" else news)["complete"] = False
    result = plan_poll_lease_reconciliation(control, news, instance_id=INSTANCE,
                                            source_id=SOURCE, poll_id=POLL)
    assert result["status"] == "hold_unknown"
    assert result["reason"] == "snapshot_incomplete"


@pytest.mark.parametrize("mutation", ["wrong_instance", "wrong_source", "wrong_poll", "bad_hash", "duplicate"])
def test_mismatched_or_ambiguous_news_event_never_closes_lease(mutation):
    control, news = snapshots()
    event = news["events"][0]
    if mutation == "wrong_instance":
        event["instance_id"] = "news-neighbor"
    elif mutation == "wrong_source":
        event["source_id"] = "other-source"
    elif mutation == "wrong_poll":
        event["poll_id"] = str(uuid.uuid4())
    elif mutation == "bad_hash":
        event["state_hash"] = "0" * 64
    else:
        news["events"].append(dict(event))
    result = plan_poll_lease_reconciliation(control, news, instance_id=INSTANCE,
                                            source_id=SOURCE, poll_id=POLL)
    assert result["status"] == "conflict"
    assert result["mutation_performed"] is False


@pytest.mark.parametrize("field,value", [
    ("activation_revision", 9),
    ("profile_revision", "sha256:" + "b" * 64),
])
def test_news_event_revision_mismatch_conflicts_with_exact_lease(field, value):
    control, news = snapshots()
    news["events"][0][field] = value
    result = plan_poll_lease_reconciliation(control, news, instance_id=INSTANCE,
                                            source_id=SOURCE, poll_id=POLL)
    assert result["status"] == "conflict"
    assert result["reason"] == "news_event_lease_revision_mismatch"
    assert result["mutation_performed"] is False


@pytest.mark.parametrize("legacy_side", ["lease_activation", "lease_profile",
                                         "event_activation", "event_profile"])
def test_legacy_null_revision_evidence_is_held_unknown(legacy_side):
    control, news = snapshots()
    if legacy_side == "lease_activation":
        control["lease"]["activation_revision"] = None
    elif legacy_side == "lease_profile":
        control["lease"]["profile_revision"] = None
    elif legacy_side == "event_activation":
        news["events"][0]["activation_revision"] = None
    else:
        news["events"][0]["profile_revision"] = None
    result = plan_poll_lease_reconciliation(control, news, instance_id=INSTANCE,
                                            source_id=SOURCE, poll_id=POLL)
    assert result["status"] == "hold_unknown"
    assert result["mutation_performed"] is False


@pytest.mark.parametrize("side,field,value", [
    ("lease", "activation_revision", True),
    ("lease", "activation_revision", 8.0),
    ("lease", "activation_revision", 0),
    ("lease", "profile_revision", "not-a-sha256"),
    ("lease", "profile_revision", 12),
    ("event", "activation_revision", True),
    ("event", "activation_revision", 8.0),
    ("event", "activation_revision", 0),
    ("event", "profile_revision", "sha256:" + "g" * 64),
    ("event", "profile_revision", []),
])
def test_malformed_lease_or_event_revisions_conflict(side, field, value):
    control, news = snapshots()
    row = control["lease"] if side == "lease" else news["events"][0]
    row[field] = value
    result = plan_poll_lease_reconciliation(control, news, instance_id=INSTANCE,
                                            source_id=SOURCE, poll_id=POLL)
    assert result["status"] == "conflict"
    assert result["mutation_performed"] is False


def test_terminal_mismatch_and_aborted_with_news_outcome_are_conflicts():
    for state, outcome in [("committed", "failure"), ("aborted", "aborted")]:
        control, news = snapshots("success", lease_state=state, lease_outcome=outcome)
        result = plan_poll_lease_reconciliation(control, news, instance_id=INSTANCE,
                                                source_id=SOURCE, poll_id=POLL)
        assert result["status"] == "conflict"


def test_unconfigured_request_scope_cannot_produce_finish_plan():
    control, news = snapshots()
    result = plan_poll_lease_reconciliation(control, news, instance_id=INSTANCE,
                                            source_id=SOURCE, poll_id="not-a-uuid")
    assert result["status"] == "hold_unknown"
    assert result["reason"] == "requested_scope_invalid"
    assert result["mutation_performed"] is False


class _Cursor:
    def __init__(self, rows, error=None):
        self.rows = rows
        self.error = error

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params):
        self.query, self.params = query, params
        if self.error:
            raise self.error

    def fetchall(self):
        return self.rows


class _Connection:
    def __init__(self, rows, error=None):
        self.sql = _Cursor(rows, error)

    def cursor(self):
        return self.sql


class _FinisherCursor(_Cursor):
    def __init__(self, connection):
        super().__init__([])
        self.connection = connection

    def execute(self, query, params):
        super().execute(query, params)
        if query.startswith("SELECT state,outcome FROM editorial_control.source_poll_leases"):
            self.rows = self.connection.terminal_rows


class _FinisherConnection:
    class Info:
        transaction_status = 0

    def __init__(self):
        self.info = self.Info()
        self.terminal_rows = []
        self.closed = False

    def cursor(self):
        return _FinisherCursor(self)

    def close(self):
        self.closed = True

    def rollback(self):
        self.info.transaction_status = 0


def db_rows(outcome="success", *, lease_state="active", lease_outcome=None):
    control, news = snapshots(outcome, lease_state=lease_state, lease_outcome=lease_outcome)
    lease = control["lease"]
    lease_row = tuple(lease[key] for key in (
        "instance_id", "poll_id", "source_id", "activation_revision",
        "profile_revision", "state", "outcome",
    ))
    event = news["events"][0]
    event_row = tuple(event[key] for key in (
        "instance_id", "source_id", "poll_id", "state_revision", "activation_revision",
        "profile_revision", "outcome", "state_hash", "state",
    ))
    return [lease_row], [event_row]


def test_reconcile_reads_exact_rows_then_calls_existing_scoped_finisher_once():
    control_rows, news_rows = db_rows("not_modified")
    control, news = _Connection(control_rows), _Connection(news_rows)
    finisher = _FinisherConnection()
    finishes = []

    def finish(connection, **kwargs):
        finishes.append((connection, kwargs))
        connection.terminal_rows = [("committed", kwargs["outcome"])]
        return {"status": "committed", "outcome": kwargs["outcome"]}

    result = reconcile_poll_lease(control, news, instance_id=INSTANCE, source_id=SOURCE,
                                  poll_id=POLL, finish_connection_factory=lambda: finisher,
                                  finish=finish)
    assert result["status"] == "reconciled"
    assert result["outcome"] == "not_modified"
    assert result["mutation_performed"] is None
    assert result["terminal_state_confirmed"] is True
    assert len(finishes) == 1 and finishes[0][0] is finisher
    assert finishes[0][1] == {"instance_id": INSTANCE, "poll_id": POLL, "outcome": "not_modified"}
    assert finisher.closed is True
    assert control.sql.params == (INSTANCE, POLL)
    assert news.sql.params == (INSTANCE, SOURCE, POLL)
    assert "activation_revision,profile_revision" in control.sql.query
    assert "state_revision,activation_revision,profile_revision,outcome" in news.sql.query


def test_reconcile_missing_news_event_keeps_lease_active():
    control_rows, _ = db_rows()
    control = _Connection(control_rows)
    news = _Connection([])
    finishes = []
    result = reconcile_poll_lease(control, news, instance_id=INSTANCE, source_id=SOURCE,
                                  poll_id=POLL, finish_connection_factory=lambda: pytest.fail("no event means no finish"),
                                  finish=lambda *_args, **_kwargs: finishes.append(True))
    assert result["status"] == "hold_unknown"
    assert result["reason"] == "news_outcome_missing"
    assert result["mutation_performed"] is False
    assert finishes == []


def test_reconcile_read_failure_and_lost_finish_reply_remain_unknown():
    control_rows, news_rows = db_rows()
    read_failed = reconcile_poll_lease(
        _Connection(control_rows, RuntimeError("synthetic read error")), _Connection(news_rows),
        instance_id=INSTANCE, source_id=SOURCE, poll_id=POLL,
        finish_connection_factory=lambda: pytest.fail("read failure cannot open finisher"),
        finish=lambda *_args, **_kwargs: pytest.fail("read error cannot mutate lease"),
    )
    assert read_failed["status"] == "hold_unknown"
    assert read_failed["reason"] == "snapshot_read_failed"

    finisher = _FinisherConnection()
    finish_lost = reconcile_poll_lease(
        _Connection(control_rows), _Connection(news_rows), instance_id=INSTANCE,
        source_id=SOURCE, poll_id=POLL, finish_connection_factory=lambda: finisher,
        finish=lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("lost reply")),
    )
    assert finish_lost["status"] == "finish_unknown"
    assert finish_lost["mutation_performed"] is None
    assert finisher.closed is True


def test_reconcile_refuses_ambient_writer_transaction_and_bad_commit_readback():
    control_rows, news_rows = db_rows()
    busy_finisher = _FinisherConnection()
    busy_finisher.info.transaction_status = 2
    finishes = []
    busy = reconcile_poll_lease(
        _Connection(control_rows), _Connection(news_rows), instance_id=INSTANCE,
        source_id=SOURCE, poll_id=POLL, finish_connection_factory=lambda: busy_finisher,
        finish=lambda *_args, **_kwargs: finishes.append(True),
    )
    assert busy["status"] == "hold_unknown"
    assert busy["reason"] == "finisher_connection_not_idle"
    assert finishes == [] and busy_finisher.closed

    bad_readback = _FinisherConnection()
    unconfirmed = reconcile_poll_lease(
        _Connection(control_rows), _Connection(news_rows), instance_id=INSTANCE,
        source_id=SOURCE, poll_id=POLL, finish_connection_factory=lambda: bad_readback,
        finish=lambda *_args, **_kwargs: {"status": "committed", "outcome": "success"},
    )
    assert unconfirmed["status"] == "finish_unknown"
    assert unconfirmed["reason"] == "lease_finish_readback_mismatch"
    assert unconfirmed["mutation_performed"] is None and bad_readback.closed


def test_reconcile_matching_terminal_row_only_reads_and_does_not_finish_again():
    control_rows, news_rows = db_rows("success", lease_state="committed", lease_outcome="success")
    result = reconcile_poll_lease(
        _Connection(control_rows), _Connection(news_rows), instance_id=INSTANCE,
        source_id=SOURCE, poll_id=POLL,
        finish_connection_factory=lambda: pytest.fail("terminal match must not open writer"),
        finish=lambda *_args, **_kwargs: pytest.fail("terminal match is read-only"),
    )
    assert result["status"] == "already_reconciled"
    assert result["mutation_performed"] is False
