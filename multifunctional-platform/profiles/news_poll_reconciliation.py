"""Plan conservative reconciliation from exact NEWS poll lease/event snapshots.

This module is pure: it does not query either database, close a lease, refetch a
source, or alter any cursor. Callers must provide complete, freshly read
snapshots from the control and NEWS databases.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import Any

from news_poll_snapshot import _validate_poll_state
from news_store import NewsStoreError

_OUTCOMES = {"success", "not_modified", "failure"}
_TERMINAL_LEASE_STATES = {"committed", "aborted"}
_SHA256 = re.compile(r"[a-f0-9]{64}")
_PROFILE_REVISION = re.compile(r"sha256:[a-f0-9]{64}")
_INSTANCE_ID = re.compile(r"[a-z][a-z0-9-]{2,47}")
_SOURCE_ID = re.compile(r"[a-z][a-z0-9-]{1,47}")


def _result(status: str, reason: str, *, instance_id: str, source_id: str,
            poll_id: str, outcome: str | None = None) -> dict[str, Any]:
    result = {"status": status, "reason": reason, "instance_id": instance_id,
              "source_id": source_id, "poll_id": poll_id, "mutation_performed": False}
    if outcome is not None:
        result["outcome"] = outcome
    return result


def _canonical_poll_id(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = str(uuid.UUID(value))
    except (TypeError, ValueError, AttributeError):
        return None
    return parsed if parsed == value else None


def _event_valid(event: Any, *, instance_id: str, source_id: str,
                 poll_id: str) -> bool:
    if not isinstance(event, dict):
        return False
    if (event.get("instance_id") != instance_id or event.get("source_id") != source_id
            or event.get("poll_id") != poll_id):
        return False
    outcome = event.get("outcome")
    revision = event.get("state_revision")
    activation_revision = event.get("activation_revision")
    profile_revision = event.get("profile_revision")
    state_hash = event.get("state_hash")
    state = event.get("state")
    if (not isinstance(outcome, str) or outcome not in _OUTCOMES
            or type(revision) is not int or revision < 1
            or (activation_revision is not None
                and (type(activation_revision) is not int or activation_revision < 1))
            or (profile_revision is not None
                and (not isinstance(profile_revision, str)
                     or not _PROFILE_REVISION.fullmatch(profile_revision)))
            or not isinstance(state_hash, str) or not _SHA256.fullmatch(state_hash)
            or not isinstance(state, dict) or state.get("last_outcome") != outcome):
        return False
    try:
        _validate_poll_state(state, instance_id=instance_id)
        encoded = json.dumps(state, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (NewsStoreError, TypeError, ValueError, OverflowError):
        return False
    return hashlib.sha256(encoded).hexdigest() == state_hash


def plan_poll_lease_reconciliation(
    control_snapshot: dict[str, Any] | None,
    news_snapshot: dict[str, Any] | None,
    *,
    instance_id: str,
    source_id: str,
    poll_id: str,
) -> dict[str, Any]:
    """Return a no-write plan for one exact control lease and NEWS event pair.

    `finish_lease` is only a proposed call to the existing scoped lease API. The
    caller must retain both database snapshots and let that API recheck the
    current control row. Missing or partial evidence always returns
    `hold_unknown`; this planner never infers an aborted poll from absence.
    """
    if (not isinstance(instance_id, str) or not _INSTANCE_ID.fullmatch(instance_id)
            or not isinstance(source_id, str) or not _SOURCE_ID.fullmatch(source_id)
            or _canonical_poll_id(poll_id) != poll_id):
        return _result("hold_unknown", "requested_scope_invalid", instance_id="invalid",
                       source_id="invalid", poll_id="invalid")
    base = {"instance_id": instance_id, "source_id": source_id, "poll_id": poll_id}
    if not isinstance(control_snapshot, dict) or not isinstance(news_snapshot, dict):
        return _result("hold_unknown", "snapshot_unavailable", **base)
    if control_snapshot.get("complete") is not True or news_snapshot.get("complete") is not True:
        return _result("hold_unknown", "snapshot_incomplete", **base)
    if (control_snapshot.get("instance_id") != instance_id
            or news_snapshot.get("instance_id") != instance_id):
        return _result("conflict", "instance_scope_mismatch", **base)

    lease = control_snapshot.get("lease")
    if lease is None:
        return _result("hold_unknown", "lease_missing", **base)
    if not isinstance(lease, dict):
        return _result("hold_unknown", "lease_snapshot_invalid", **base)
    if (lease.get("instance_id") != instance_id or lease.get("source_id") != source_id
            or lease.get("poll_id") != poll_id):
        return _result("conflict", "lease_identity_mismatch", **base)
    if lease.get("activation_revision") is None or lease.get("profile_revision") is None:
        return _result("hold_unknown", "lease_revisions_missing", **base)
    if (type(lease.get("activation_revision")) is not int
            or lease["activation_revision"] < 1
            or not isinstance(lease.get("profile_revision"), str)
            or not _PROFILE_REVISION.fullmatch(lease["profile_revision"])):
        return _result("conflict", "lease_identity_mismatch", **base)
    lease_state, lease_outcome = lease.get("state"), lease.get("outcome")
    if not isinstance(lease_state, str) or lease_state not in ({"active"} | _TERMINAL_LEASE_STATES):
        return _result("conflict", "lease_state_invalid", **base)
    if ((lease_state == "active" and lease_outcome is not None)
            or (lease_state == "committed"
                and (not isinstance(lease_outcome, str) or lease_outcome not in _OUTCOMES))
            or (lease_state == "aborted" and lease_outcome != "aborted")):
        return _result("conflict", "lease_outcome_invalid", **base)

    events = news_snapshot.get("events")
    if not isinstance(events, list):
        return _result("hold_unknown", "news_events_incomplete", **base)
    if len(events) > 1:
        return _result("conflict", "duplicate_news_outcomes", **base)
    if not events:
        return _result("hold_unknown", "news_outcome_missing", **base)
    event = events[0]
    if not _event_valid(event, instance_id=instance_id, source_id=source_id, poll_id=poll_id):
        return _result("conflict", "news_outcome_invalid_or_mismatched", **base)
    if (event.get("activation_revision") is None
            or event.get("profile_revision") is None):
        return _result("hold_unknown", "news_event_revisions_missing", outcome=event["outcome"], **base)
    if (event["activation_revision"] != lease["activation_revision"]
            or event["profile_revision"] != lease["profile_revision"]):
        return _result("conflict", "news_event_lease_revision_mismatch", outcome=event["outcome"], **base)

    outcome = event["outcome"]
    if lease_state == "active":
        return _result("finish_lease", "exact_news_outcome_found", outcome=outcome, **base)
    if lease_state == "committed" and lease_outcome == outcome:
        return _result("already_reconciled", "exact_terminal_outcome_matches", outcome=outcome, **base)
    return _result("conflict", "terminal_outcome_mismatch", outcome=outcome, **base)


def reconcile_poll_lease(
    control_connection,
    news_connection,
    *,
    instance_id: str,
    source_id: str,
    poll_id: str,
    finish_connection_factory,
    finish=None,
) -> dict[str, Any]:
    """Read both journals and close only a lease with its exact committed event.

    A failed read returns `hold_unknown`. Finishing uses a new connection from
    `finish_connection_factory`; the caller must return it idle and outside an
    ambient transaction. The function verifies the terminal row after the
    finisher returns. A lost finish response/read-back returns `finish_unknown`;
    it never refetches the source and never loops or retries. The existing scoped
    `finish_source_poll_lease` function does the final locked/idempotent check.
    """
    base = {"instance_id": instance_id, "source_id": source_id, "poll_id": poll_id}
    # Validate the requested IDs before issuing SQL against either connection.
    invalid = plan_poll_lease_reconciliation(None, None, **base)
    if invalid["reason"] == "requested_scope_invalid":
        return invalid
    try:
        with control_connection.cursor() as cursor:
            cursor.execute(
                "SELECT instance_id,poll_id::text,source_id,activation_revision,profile_revision,state,outcome "
                "FROM editorial_control.source_poll_leases WHERE instance_id=%s AND poll_id=%s LIMIT 2",
                (instance_id, poll_id),
            )
            rows = cursor.fetchall()
        if len(rows) > 1:
            return _result("conflict", "duplicate_control_leases", **base)
        lease = None
        if rows:
            row = rows[0]
            lease = dict(zip(("instance_id", "poll_id", "source_id", "activation_revision",
                              "profile_revision", "state", "outcome"), row, strict=True))
        with news_connection.cursor() as cursor:
            cursor.execute(
                "SELECT instance_id,source_id,poll_id,state_revision,activation_revision,"
                "profile_revision,outcome,state_hash,state "
                "FROM editorial_news.source_poll_events "
                "WHERE instance_id=%s AND source_id=%s AND poll_id=%s LIMIT 2",
                (instance_id, source_id, poll_id),
            )
            rows = cursor.fetchall()
        if len(rows) > 1:
            return _result("conflict", "duplicate_news_outcomes", **base)
        events = []
        if rows:
            row = rows[0]
            events.append(dict(zip(("instance_id", "source_id", "poll_id", "state_revision",
                                    "activation_revision", "profile_revision", "outcome",
                                    "state_hash", "state"), row, strict=True)))
    except Exception:
        return _result("hold_unknown", "snapshot_read_failed", **base)

    plan = plan_poll_lease_reconciliation(
        {"complete": True, "instance_id": instance_id, "lease": lease},
        {"complete": True, "instance_id": instance_id, "events": events},
        **base,
    )
    if plan["status"] != "finish_lease":
        return plan
    if not callable(finish_connection_factory):
        return {**plan, "status": "hold_unknown", "reason": "finisher_connection_required"}
    if finish is None:
        from registry import finish_source_poll_lease

        finish = finish_source_poll_lease
    finish_connection = None
    connection_close_failed = False
    try:
        finish_connection = finish_connection_factory()
        if finish_connection is control_connection or finish_connection is news_connection:
            return {**plan, "status": "hold_unknown", "reason": "finisher_connection_not_separate"}
        info = getattr(finish_connection, "info", None)
        transaction_status = getattr(info, "transaction_status", None)
        if transaction_status is None:
            return {**plan, "status": "hold_unknown", "reason": "finisher_transaction_status_unavailable"}
        if int(transaction_status) != 0:
            finish_connection.rollback()
            return {**plan, "status": "hold_unknown", "reason": "finisher_connection_not_idle"}
        receipt = finish(finish_connection, instance_id=instance_id, poll_id=poll_id,
                         outcome=plan["outcome"])
        if (not isinstance(receipt, dict) or receipt.get("status") != "committed"
                or receipt.get("outcome") != plan["outcome"]):
            return {**plan, "status": "finish_unknown", "reason": "lease_finish_receipt_invalid",
                    "mutation_performed": None}
        # The scoped finisher must have returned at a top-level transaction boundary.
        if int(finish_connection.info.transaction_status) != 0:
            return {**plan, "status": "finish_unknown", "reason": "lease_finish_commit_unconfirmed",
                    "mutation_performed": None}
        with finish_connection.cursor() as cursor:
            cursor.execute(
                "SELECT state,outcome FROM editorial_control.source_poll_leases "
                "WHERE instance_id=%s AND poll_id=%s",
                (instance_id, poll_id),
            )
            terminal_rows = cursor.fetchall()
        if terminal_rows != [("committed", plan["outcome"])]:
            return {**plan, "status": "finish_unknown", "reason": "lease_finish_readback_mismatch",
                    "mutation_performed": None}
    except Exception:
        return {**plan, "status": "finish_unknown", "reason": "lease_finish_unconfirmed",
                "mutation_performed": None}
    finally:
        if finish_connection is not None:
            try:
                finish_connection.close()
            except Exception:
                connection_close_failed = True
    if connection_close_failed:
        return {**plan, "status": "reconciled", "reason": "lease_finish_readback_confirmed_close_warning",
                "mutation_performed": None, "terminal_state_confirmed": True,
                "connection_close_warning": True}
    return {**plan, "status": "reconciled", "reason": "lease_finish_confirmed",
            "mutation_performed": None, "terminal_state_confirmed": True}
