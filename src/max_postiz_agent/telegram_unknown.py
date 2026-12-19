"""Isolate a returned Telegram call, retaining its uncertain external outcome.

Owner policy 2026-11-16 accepts a late remote effect. The cooldown is measured
from local quarantine, not a claim that Telegram has finished processing.
"""

import math
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from .config import AgentError, fingerprint
from .db import Audit, now
from .hub_models import BridgePost, Dispatch, DispatchAttempt, Target, TargetApproval, Variant
from .server_models import PublicationSlot
from .server_state import fence_editorial_configuration, require_running

ACTION = "telegram_unknown_quarantined"
CONTRACT = "telegram-returned-unknown-no-retry-v1"


def audit_id(dispatch_id):
    return str(uuid5(NAMESPACE_URL, CONTRACT + ":" + dispatch_id))


def _require(ok):
    if not ok:
        raise AgentError("ARTICLE_RECONCILIATION_REQUIRED", 409)


def _proof(session, dispatch):
    """Only the synchronous send completion path writes both these rows."""
    attempts = list(session.scalars(select(DispatchAttempt).where(
        DispatchAttempt.dispatch_id == dispatch.id)))
    evidence = list(session.scalars(select(Audit).where(
        Audit.entity == dispatch.id, Audit.action == "delivery_evidence",
        Audit.actor == "platform_transport")))
    _require(len(attempts) == len(evidence) == 1)
    attempt, audit = attempts[0], evidence[0]
    data = audit.details.get("evidence", {})
    variant = session.get(Variant, dispatch.variant_id)
    target = session.get(Target, variant.target_id) if variant is not None else None
    _require(target is not None and target.platform == "telegram" and target.route == "telegram_api")
    _require(attempt.result == "unknown" and attempt.error == dispatch.error
             and dispatch.error == "TELEGRAM_UNKNOWN"
             and audit.details.get("snapshot_hash") == dispatch.snapshot_hash
             and data.get("platform") == "telegram"
             and data.get("verification") == "api_receipt"
             and data.get("request_id") == dispatch.id
             and data.get("journal_state") == "unknown"
             and data.get("failure_code") == "TELEGRAM_UNKNOWN"
             and type(data.get("fixture")) is bool
             and data.get("binding_hash") == fingerprint({
                 "destination": target.destination, "snapshot": dispatch.snapshot,
                 "media_layout": target.options.get("media_layout", "atomic"), "fixture": data["fixture"]})
             and type(attempt.created_at) in (int, float)
             and math.isfinite(attempt.created_at) and attempt.created_at >= dispatch.due_at)
    return attempt, audit


def disposition(session, dispatch):
    """A missing/changed proof fails closed; unknown itself remains unchanged."""
    audit = session.get(Audit, audit_id(dispatch.id))
    if audit is None:
        from .oom_quarantine import disposition as drained_disposition

        return drained_disposition(session, dispatch)
    details = audit.details
    attempt, proof = _proof(session, dispatch)
    approval = session.get(TargetApproval, dispatch.approval_id)
    _require(audit.action == ACTION and audit.actor == "article_reserve"
             and audit.entity == dispatch.id and details.get("contract") == CONTRACT
             and details.get("snapshot_hash") == dispatch.snapshot_hash
             and dispatch.snapshot_hash == fingerprint({"content": dispatch.snapshot, "due_at": dispatch.due_at})
             and details.get("attempt_id") == attempt.id
             and details.get("proof_hash") == fingerprint(proof.details)
             and details.get("finished_at") == attempt.created_at
             and details.get("permanent_no_retry") is True
             and details.get("late_remote_effect_accepted") is True
             and dispatch.state == "unknown" and dispatch.attempts == 1
             and not dispatch.verified and dispatch.owner is None and dispatch.lease_until == 0
             and approval is not None and approval.revoked
             and approval.snapshot_hash == dispatch.snapshot_hash
             and type(details.get("quarantined_at")) in (int, float)
             and math.isfinite(details["quarantined_at"])
             and details["quarantined_at"] >= attempt.created_at)
    return details


def blocking(session, dispatches):
    return [d for d in dispatches if d.state != "unknown" or disposition(session, d) is None]


def draft_blocked(session, draft_id):
    from .oom_quarantine import ACTION as DRAINED_ACTION

    return session.scalar(select(Audit.id).where(
        Audit.action.in_({ACTION, DRAINED_ACTION}),
        Audit.details["draft_id"].as_string() == draft_id)) is not None


def quarantine(core, dispatch_id):
    """Idempotent local disposition. No retry, readback or transport mutation."""
    from .hourly_telegram import check_pair

    with core.db.session.begin() as session:
        fence_editorial_configuration(session)
        require_running(core, session, lock=True)
        dispatch = session.get(Dispatch, dispatch_id)
        _require(dispatch is not None)
        variant = session.scalar(select(Variant).where(
            Variant.id == dispatch.variant_id).with_for_update())
        _require(variant is not None)
        target = session.scalar(select(Target).where(Target.id == variant.target_id).with_for_update())
        dispatch = session.scalar(select(Dispatch).where(Dispatch.id == dispatch_id)
                                  .with_for_update().execution_options(populate_existing=True))
        existing = disposition(session, dispatch)
        if existing is not None:
            return existing
        _require(dispatch.state == "unknown" and dispatch.attempts == 1
                 and not dispatch.verified and dispatch.owner is None and dispatch.lease_until == 0)
        _require(not session.scalar(select(Dispatch.id).where(
            (Dispatch.state == "sending") | Dispatch.owner.is_not(None)
            | (Dispatch.lease_until != 0) | Dispatch.lease_until.is_(None)).limit(1)))
        _require(not session.scalar(select(BridgePost.variant_id).where(
            BridgePost.mutation_owner.is_not(None) | (BridgePost.mutation_until != 0)
            | BridgePost.mutation_until.is_(None)).limit(1)))
        approval = session.scalar(select(TargetApproval).where(
            TargetApproval.id == dispatch.approval_id).with_for_update())
        _require(target is not None)
        primary = check_pair(session, variant, target, dispatch, approval, snapshot=core.snapshot)
        _require(primary.state == "published" and primary.verified)
        slot = session.scalar(select(PublicationSlot).where(PublicationSlot.dispatch_id == primary.id))
        _require(slot is not None and slot.state == "published" and slot.active_target is None)
        attempt, proof = _proof(session, dispatch)
        stamp = now()
        _require(stamp >= attempt.created_at)
        details = {"contract": CONTRACT, "dispatch_id": dispatch.id,
                   "variant_id": variant.id, "draft_id": variant.draft_id,
                   "target_id": target.id, "primary_dispatch_id": primary.id,
                   "snapshot_hash": dispatch.snapshot_hash, "attempt_id": attempt.id,
                   "proof_hash": fingerprint(proof.details), "finished_at": attempt.created_at,
                   "quarantined_at": stamp, "permanent_no_retry": True,
                   "late_remote_effect_accepted": True, "verified_delivery": False}
        approval.revoked = True
        session.add(Audit(id=audit_id(dispatch.id), actor="article_reserve", action=ACTION,
                          entity=dispatch.id, details=details))
        return details
