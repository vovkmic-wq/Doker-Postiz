"""Retain uncertain outcomes while retiring one drained publication pair.

The supervisor receipt proves a new local drain, never that MAX/Telegram did
not accept an earlier request. A trusted receipt reader is mandatory. This
module performs database operations only and cannot send, retry or drain.
"""

import copy
import hashlib
import json
import math
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from .article_reserve import _IDENTITY, _hash
from .automatic_policy import POLICY_ACTOR
from .config import AgentError, fingerprint
from .db import Audit, now
from .hourly_telegram import LINK, _check_pair
from .hub_models import BridgePost, Dispatch, DispatchAttempt, Target, TargetApproval, Variant, VariantRevision
from .server_models import EditorialControl, EditorialLedger, EditorialPreparationClaim, PublicationSlot
from .server_state import CONTROL_ID, LEDGER_ID, fence_editorial_configuration, require_running

ACTION = "publication_pair_unknown_quarantined"
CONTRACT = "publication-pair-unknown-no-retry-v1"
PLAN_CONTRACT = "publication-pair-quarantine-plan-v1"
RECEIPT_CONTRACT = "transport-pair-drained-v1"
ERROR = "PUBLICATION_PAIR_QUARANTINED_UNKNOWN"


def _require(condition):
    if not condition:
        raise AgentError("ARTICLE_RECONCILIATION_REQUIRED", 409)


def _stamp(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def audit_id(dispatch_id):
    return str(uuid5(NAMESPACE_URL, CONTRACT + ":" + dispatch_id))


def _attempts(session, dispatch):
    return [{column.name: getattr(row, column.name) for column in DispatchAttempt.__table__.columns}
            for row in session.scalars(select(DispatchAttempt).where(
                DispatchAttempt.dispatch_id == dispatch.id).order_by(DispatchAttempt.id))]


def _slot_binding(slot):
    return {c.name: getattr(slot, c.name) for c in PublicationSlot.__table__.columns
            if c.name not in {"state", "active_target", "error", "updated_at"}}


def _outcome(session, dispatch):
    return {"dispatch_id": dispatch.id, "variant_id": dispatch.variant_id,
            "approval_id": dispatch.approval_id, "revision": dispatch.revision,
            "snapshot_hash": dispatch.snapshot_hash, "due_at": dispatch.due_at,
            "state": dispatch.state, "error": dispatch.error, "attempts": dispatch.attempts,
            "verified": dispatch.verified, "external_id": dispatch.external_id,
            "permalink": dispatch.permalink, "attempt_rows": _attempts(session, dispatch)}


def _idle(session):
    _require(not session.scalar(select(Dispatch.id).where(
        (Dispatch.state == "sending") | Dispatch.owner.is_not(None)
        | (Dispatch.lease_until != 0) | Dispatch.lease_until.is_(None)).limit(1)))
    _require(not session.scalar(select(BridgePost.post_id).where(
        BridgePost.mutation_owner.is_not(None) | (BridgePost.mutation_until != 0)
        | BridgePost.mutation_until.is_(None)).limit(1)))


def _postiz_error_hashes(core, primary_id):
    """Read Postiz outside the locking transaction for a legacy ERROR import."""
    with core.db.session() as session:
        dispatch = session.get(Dispatch, primary_id)
        if (dispatch is None or dispatch.state != "failed" or dispatch.error != "POSTIZ_UNAVAILABLE"
                or session.get(Audit, audit_id(primary_id)) is not None):
            return None
        approval = session.get(TargetApproval, dispatch.approval_id)
        if approval is None or not approval.revoked:
            return None
        post_id = dispatch.snapshot["metadata"].get("postiz_post_id")
        _require(bool(post_id))
    remote = core.postiz.get_post(post_id)
    _require(isinstance(remote, dict) and remote.get("id") == post_id and remote.get("state") == "ERROR")
    return (core.bridge.normalize({**remote, "state": "QUEUE"})[3], core.bridge.normalize(remote)[3])


def _error_import(session, dispatch, variant, approval, current, remote_hashes):
    """Recognize a single archived Postiz import for retirement only."""
    frozen = dispatch.snapshot
    metadata = frozen["metadata"]
    bridge = session.get(BridgePost, metadata.get("postiz_post_id"))
    _require(approval.revoked and approval.actor == POLICY_ACTOR
             and approval.variant_id == variant.id and approval.revision == dispatch.revision == frozen["revision"]
             and approval.scheduled_at == dispatch.due_at and metadata.get("postiz_state") == "QUEUE"
             and bridge is not None and bridge.active and bridge.variant_id == variant.id
             and bridge.target_id == variant.target_id and bridge.remote_state == "ERROR"
             and _hash(bridge.remote_hash) and bridge.remote_hash != metadata.get("postiz_hash")
             and remote_hashes == (metadata.get("postiz_hash"), bridge.remote_hash))
    expected = {**frozen, "revision": dispatch.revision + 1, "metadata": {
        **metadata, "postiz_state": "ERROR", "postiz_hash": bridge.remote_hash}}
    _require(current == expected)
    history = list(session.scalars(select(VariantRevision).where(
        VariantRevision.variant_id == variant.id, VariantRevision.revision.in_(
            [dispatch.revision, dispatch.revision + 1])).order_by(VariantRevision.revision)))
    _require(len(history) == 2 and history[0].payload == frozen and history[1].payload == expected
             and history[1].actor == "postiz_bridge")


def _pair(core, session, primary_dispatch_id, remote_hashes=None):
    """Read exact approvals/content and history before any retirement mutation."""
    primary = session.get(Dispatch, primary_dispatch_id)
    _require(primary is not None)
    original = session.get(Variant, primary.variant_id)
    _require(original is not None)
    candidates = list(session.scalars(select(Variant).where(
        Variant.draft_id == original.draft_id, Variant.id != original.id)))
    companions = [v for v in candidates if v.metadata_json.get(LINK, {}).get("dispatch_id") == primary.id]
    _require(len(companions) == 1)
    companion = companions[0]
    rows = list(session.scalars(select(Dispatch).where(
        Dispatch.variant_id == companion.id).with_for_update()))
    _require(len(rows) == 1)
    paired = rows[0]
    members = []
    retired_primary = False
    for dispatch in (primary, paired):
        variant = session.scalar(select(Variant).where(Variant.id == dispatch.variant_id).with_for_update())
        target = session.scalar(select(Target).where(Target.id == variant.target_id).with_for_update())
        dispatch = session.scalar(select(Dispatch).where(Dispatch.id == dispatch.id).with_for_update()
                                  .execution_options(populate_existing=True))
        approval = session.scalar(select(TargetApproval).where(
            TargetApproval.id == dispatch.approval_id).with_for_update())
        _require(target is not None and approval is not None and target.enabled
                 and dispatch.owner is None and dispatch.lease_until == 0
                 and dispatch.snapshot_hash == approval.snapshot_hash
                 == fingerprint({"content": dispatch.snapshot, "due_at": dispatch.due_at}))
        current = core.snapshot(variant, target)
        if dispatch.id == primary.id and approval.revoked:
            _require(dispatch.state == "failed" and dispatch.error == "POSTIZ_UNAVAILABLE"
                     and paired.state == "published")
            _error_import(session, dispatch, variant, approval, current, remote_hashes)
            retired_primary = True
        else:
            _require(not approval.revoked and current == dispatch.snapshot)
        attempts = _attempts(session, dispatch)
        if dispatch.state == "unknown":
            _require(dispatch.attempts == 1 and not dispatch.verified
                     and ((len(attempts) == 1 and attempts[0]["result"] == "unknown"
                           and attempts[0]["error"] == dispatch.error)
                          or (not attempts and dispatch.error == "SEND_LEASE_EXPIRED")))
        elif dispatch.state == "published":
            _require(dispatch.attempts == 1 and (dispatch.id != primary.id or dispatch.verified)
                     and len(attempts) == 1 and attempts[0]["result"] == "published"
                     and bool(dispatch.external_id))
        elif dispatch.state == "failed":
            expected_failure = (("max_browser", "POSTIZ_UNAVAILABLE") if dispatch.id == primary.id
                                else ("telegram_api", "TELEGRAM_REJECTED"))
            _require((target.route, dispatch.error) == expected_failure and dispatch.attempts == 1
                     and len(attempts) == 1 and attempts[0]["result"] == "failed"
                     and attempts[0]["error"] == dispatch.error and not dispatch.verified
                     and dispatch.external_id is None and dispatch.permalink is None)
        else:
            _require(dispatch.state == "pending" and dispatch.attempts == 0 and not attempts
                     and not dispatch.verified and dispatch.external_id is None and dispatch.permalink is None
                     and dispatch.error is None)
        _require(all(_stamp(a["created_at"]) and a["created_at"] >= dispatch.due_at for a in attempts))
        members.append((dispatch, variant, target, approval))
    postiz_failure = primary.state == "failed" and primary.error == "POSTIZ_UNAVAILABLE"
    if postiz_failure:
        _require(members[1][0].state == "published")
    else:
        _require(any(d.state == "unknown" for d, *_ in members))
    _check_pair(session, members[1][1], members[1][2], paired, members[1][3],
                snapshot=core.snapshot, retired_primary=retired_primary)
    slot = session.scalar(select(PublicationSlot).where(
        PublicationSlot.dispatch_id == primary.id).with_for_update())
    ledger = session.scalar(select(EditorialLedger).where(EditorialLedger.id == LEDGER_ID).with_for_update())
    _require(slot is not None and ledger is not None and slot.due_at == primary.due_at)
    if postiz_failure:
        _require(slot.state == "blocked_unknown")
    if primary.state == "published":
        _require(slot.state in {"published", "delivered"}
                 and slot.active_target == (None if slot.state == "published" else members[0][2].id)
                 and slot.delivered_at == _attempts(session, primary)[0]["created_at"])
    else:
        _require(slot.state in {"pending", "blocked_unknown"}
                 and slot.active_target == members[0][2].id and slot.delivered_at is None)
    records = [r for r in ledger.payload["records"] if r.get("id") == slot.record_id]
    _require(len(records) == 1)
    record = records[0]
    claim = record.get("reserve_claim", {})
    preparation = session.get(EditorialPreparationClaim, claim.get("id"))
    _require(preparation is not None and preparation.record_id == record["id"]
             and preparation.token == claim.get("token")
             and preparation.control_revision == claim.get("control_revision")
             and preparation.state == "quality_ready" and preparation.active_key is None)
    _require(record.get("state") in ({"published", "pending", "unknown", "awaiting_postiz"}
                                    if primary.state == "published"
                                    else {"pending", "unknown", "failed"} if postiz_failure
                                    else {"pending", "unknown"})
             and record.get("dispatch_id") == primary.id and record.get("variant_id") == primary.variant_id
             and record.get("due_at") == primary.due_at
             and {key: record.get(key) for key in _IDENTITY} == slot.binding
             and slot.text_hash == record.get("reserve_prepared_hash")
             and primary.snapshot["metadata"].get("machine_review_evidence_hash") == slot.evidence_hash
             and primary.snapshot["metadata"].get("record_id") == record["id"]
             and primary.snapshot["metadata"].get("reserve_contract") == "article-reserve-v1"
             and members[0][3].actor == POLICY_ACTOR)
    bridge = session.scalar(select(BridgePost).where(BridgePost.variant_id == primary.variant_id).with_for_update())
    # Only retiring an uncertain pair allows minute-level Postiz drift.
    _require(bridge is not None and bridge.post_id == record.get("postiz_id") and bridge.active
             and bridge.target_id == slot.target_id and _stamp(bridge.due_at)
             and abs(bridge.due_at - slot.due_at) <= 60)
    _require(not session.scalar(select(PublicationSlot.id).where(
        PublicationSlot.id != slot.id, PublicationSlot.active_target.is_not(None)).limit(1)))
    return members, slot, ledger, record, bridge


def make_plan(core, primary_dispatch_id, *, operation_id, journals, fence=False, replace_operation_id=None):
    """Capture the exact pair; journal inventory is read by the supervisor."""
    _require(isinstance(operation_id, str) and 1 <= len(operation_id) <= 128)
    remote_hashes = _postiz_error_hashes(core, primary_dispatch_id)
    with core.db.session.begin() as session:
        fence_editorial_configuration(session)
        control = session.scalar(select(EditorialControl).where(
            EditorialControl.id == CONTROL_ID).with_for_update())
        previous = None
        if replace_operation_id is None:
            require_running(core, session, lock=True)
        else:
            marker = control.runtime.get("oom_recovery", {}) if control is not None else {}
            previous = marker.get("plan")
            _require(fence and control is not None and not control.paused
                     and marker.get("phase") == "draining" and marker.get("operation_id") == replace_operation_id
                     and operation_id != replace_operation_id and isinstance(previous, dict)
                     and previous.get("control_revision") == control.revision)
        _idle(session)
        members, slot, _ledger, record, _bridge = _pair(core, session, primary_dispatch_id, remote_hashes)
        _require(isinstance(journals, dict) and set(journals) == {d.id for d, *_ in members})
        dispatches = []
        for dispatch, variant, target, _approval in members:
            journal = journals.get(dispatch.id, {})
            _require(set(journal) == {"journal_sha256", "journal_absent"}
                     and type(journal["journal_absent"]) is bool
                     and (journal["journal_sha256"] is None if journal["journal_absent"]
                          else _hash(journal["journal_sha256"])))
            dispatches.append({"dispatch_id": dispatch.id, "variant_id": variant.id,
                               "target_id": target.id, "scope": target.route,
                               "snapshot_hash": dispatch.snapshot_hash, **journal})
        control = session.get(EditorialControl, CONTROL_ID)
        plan = {"contract": PLAN_CONTRACT, "operation_id": operation_id,
                "control_revision": control.revision,
                "record_id": record["id"], "slot_id": slot.id,
                "primary_dispatch_id": primary_dispatch_id, "dispatches": dispatches}
        from .oom_supervisor import validate_plan

        validate_plan(plan)
        if previous is not None:
            def bindings(value):
                return {**{k: v for k, v in value.items() if k not in {"operation_id", "dispatches"}},
                        "dispatches": [{k: v for k, v in row.items() if not k.startswith("journal_")}
                                       for row in value["dispatches"]]}
            _require(bindings(previous) == bindings(plan)
                     and [r.get("journal_sha256") for r in previous["dispatches"]]
                     != [r["journal_sha256"] for r in plan["dispatches"]])
            session.add(Audit(actor="article_reserve", action="publication_pair_recovery_replanned",
                              entity=replace_operation_id, details={"old_plan": previous, "new_plan": plan,
                                                                    "reason": "journal_changed"}))
        if fence:
            control.runtime = {**control.runtime, "oom_recovery": {
                "operation_id": operation_id, "plan": plan, "phase": "draining"}}
        return plan


def _receipt(proof, plan, stamp):
    _require(isinstance(plan, dict) and plan.get("contract") == PLAN_CONTRACT
             and isinstance(plan.get("dispatches"), list) and len(plan["dispatches"]) == 2
             and all(isinstance(r, dict) for r in plan["dispatches"]))
    _require(isinstance(proof, dict) and set(proof) == {"receipt", "sha256"} and _hash(proof["sha256"]))
    receipt = proof["receipt"]
    _require(isinstance(receipt, dict) and receipt.get("contract") == RECEIPT_CONTRACT
             and receipt.get("operation_id") == plan.get("operation_id")
             and receipt.get("plan_hash") == fingerprint(plan)
             and receipt.get("local_execution_ended") is True
             and receipt.get("publication_performed") is False
             and receipt.get("external_outcome") == "unknown"
             and _stamp(receipt.get("completed_at")) and receipt["completed_at"] <= stamp
             and isinstance(receipt.get("boot_id"), str) and bool(receipt["boot_id"])
             and isinstance(receipt.get("transports"), list)
             and len(receipt["transports"]) == 2
             and all(isinstance(t, dict) for t in receipt["transports"])
             and {t.get("scope") for t in receipt["transports"]} == {"max_browser", "telegram_api"}
             and receipt.get("journal_hashes") == {r.get("dispatch_id"): r.get("journal_sha256")
                                                   for r in plan["dispatches"]})
    canonical = (json.dumps(receipt, ensure_ascii=True, sort_keys=True) + "\n").encode()
    _require(hashlib.sha256(canonical).hexdigest() == proof["sha256"])
    return receipt


def disposition(session, dispatch):
    try:
        return _disposition(session, dispatch)
    except (KeyError, TypeError, ValueError, AttributeError, StopIteration) as exc:
        raise AgentError("ARTICLE_RECONCILIATION_REQUIRED", 409) from exc


def _disposition(session, dispatch):
    """Recognize only an intact entire pair; damaged history blocks guards."""
    audit = session.get(Audit, audit_id(dispatch.id))
    if audit is None:
        return None
    details = audit.details
    _require(isinstance(details, dict) and audit.action == ACTION and audit.actor == "article_reserve"
             and audit.entity == dispatch.id and details.get("contract") == CONTRACT
             and details.get("permanent_no_retry") is True and details.get("late_remote_effect_accepted") is True
             and details.get("verified_delivery") is False and _stamp(details.get("quarantined_at")))
    plan = details.get("plan", {})
    receipt = _receipt(details.get("proof"), plan, details["quarantined_at"])
    _require(details.get("quarantined_at") >= receipt["completed_at"]
             and details.get("draft_id") and details.get("dispatch_id") == dispatch.id
             and plan.get("contract") == PLAN_CONTRACT and len(plan.get("dispatches", [])) == 2)
    originals, retained = details.get("originals", []), details.get("retained_outcomes", [])
    _require(len(originals) == len(retained) == 2 and {r["dispatch_id"] for r in originals}
             == {r["dispatch_id"] for r in plan["dispatches"]})
    shared = {k: v for k, v in details.items() if k != "dispatch_id"}
    for original, retained_outcome in zip(originals, retained, strict=True):
        member = session.get(Dispatch, original["dispatch_id"])
        expected = copy.deepcopy(original)
        if original["state"] == "pending":
            expected.update(state="cancelled", error=ERROR)
        _require(retained_outcome == expected)
        _require(member is not None and member.owner is None and member.lease_until == 0
                 and _outcome(session, member) == retained_outcome
                 and member.snapshot_hash == fingerprint({"content": member.snapshot, "due_at": member.due_at}))
        variant = session.get(Variant, member.variant_id)
        approval = session.get(TargetApproval, member.approval_id)
        binding = next(p for p in plan["dispatches"] if p["dispatch_id"] == member.id)
        expected = member.snapshot
        if "retired_postiz_hash" in details and member.id == plan["primary_dispatch_id"]:
            _require(member.state == "failed" and member.error == "POSTIZ_UNAVAILABLE")
            expected = {**expected, "revision": expected["revision"] + 1, "metadata": {
                **expected["metadata"], "postiz_state": "ERROR", "postiz_hash": details["retired_postiz_hash"]}}
        _require(variant is not None and approval is not None and approval.revoked
                 and variant.draft_id == details["draft_id"] and variant.target_id == binding["target_id"]
                 and member.variant_id == binding["variant_id"] and member.snapshot_hash == binding["snapshot_hash"]
                 and approval.variant_id == variant.id and approval.snapshot_hash == member.snapshot_hash
                 and approval.revision == member.revision and approval.scheduled_at == member.due_at
                 and all(getattr(variant, field) == expected[key] for field, key in (
                     ("revision", "revision"), ("title", "title"), ("body", "body"), ("media", "media"),
                     ("metadata_json", "metadata"), ("sources", "sources"), ("source_revision", "source_revision"),
                     ("config_hash", "config_hash"), ("binding_hash", "binding_hash"))))
        other = session.get(Audit, audit_id(member.id))
        _require(other is not None and other.action == ACTION and other.actor == "article_reserve"
                 and other.entity == member.id and other.details.get("dispatch_id") == member.id
                 and {k: v for k, v in other.details.items() if k != "dispatch_id"} == shared)
    slot = session.get(PublicationSlot, plan["slot_id"])
    ledger = session.get(EditorialLedger, LEDGER_ID)
    primary_published = originals[0]["state"] == "published"
    _require(slot is not None and slot.dispatch_id == plan["primary_dispatch_id"]
             and slot.record_id == plan["record_id"] and slot.active_target is None
             and (slot.state == details["original_slot"]["state"]
                  and slot.error == (details["original_slot"]["error"] if slot.state == "published" else ERROR)
                  if primary_published
                  else slot.state == "missed" and slot.error == ERROR and slot.delivered_at is None)
             and _slot_binding(slot) == details.get("slot_binding")
             and ledger is not None)
    rows = [r for r in ledger.payload["records"] if r.get("id") == plan["record_id"]]
    _require(len(rows) == 1 and rows[0].get("state") == "cancelled"
             and rows[0].get("dispatch_id") == plan["primary_dispatch_id"]
             and rows[0].get("permanent_no_retry") is True and rows[0].get("source_remains_ever_used") is True
             and rows[0].get("original_external_result") == "UNKNOWN"
             and {key: rows[0].get(key) for key in _IDENTITY} == slot.binding
             and slot.text_hash == rows[0].get("reserve_prepared_hash")
             and slot.due_at == session.get(Dispatch, plan["primary_dispatch_id"]).due_at
             and rows[0].get("pair_quarantine") == shared)
    _require(rows[0] == {**details["original_record"], "state": "cancelled",
                        "original_external_result": "UNKNOWN", "permanent_no_retry": True,
                        "source_remains_ever_used": True, "publication_slot_id": slot.id,
                        "pair_quarantine": shared})
    bridge = session.get(BridgePost, details["postiz_id"])
    _require(bridge is not None and not bridge.active and bridge.error == ERROR
             and bridge.mutation_owner is None and bridge.mutation_until == 0)
    return details


def quarantine(core, primary_dispatch_id, *, plan, verify_receipt):
    """Atomically retire a drained exact pair, retaining every outcome row."""
    _require(callable(verify_receipt) and isinstance(plan, dict)
             and plan.get("contract") == PLAN_CONTRACT
             and plan.get("primary_dispatch_id") == primary_dispatch_id)
    plan = copy.deepcopy(plan)
    proof = copy.deepcopy(verify_receipt())
    receipt = _receipt(proof, plan, now())
    remote_hashes = _postiz_error_hashes(core, primary_dispatch_id)
    with core.db.session.begin() as session:
        fence_editorial_configuration(session)
        primary = session.get(Dispatch, primary_dispatch_id)
        _require(primary is not None)
        existing = disposition(session, primary)
        if existing is not None:
            _require(existing["plan"] == plan and existing["proof"] == proof)
            return existing
        control = session.scalar(select(EditorialControl).where(
            EditorialControl.id == CONTROL_ID).with_for_update())
        _require(control is not None and not control.paused and control.revision == plan["control_revision"])
        marker = control.runtime.get("oom_recovery", {})
        _require(marker.get("phase") in {"draining", "applying"}
                 and marker.get("operation_id") == plan["operation_id"] and marker.get("plan") == plan)
        _idle(session)
        members, slot, ledger, record, bridge = _pair(core, session, primary_dispatch_id, remote_hashes)
        expected = [{"dispatch_id": d.id, "variant_id": v.id, "target_id": t.id,
                     "scope": t.route, "snapshot_hash": d.snapshot_hash} for d, v, t, _a in members]
        _require(plan["record_id"] == record["id"] and plan["slot_id"] == slot.id
                 and [{k: row.get(k) for k in expected[0]} for row in plan["dispatches"]] == expected)
        stamp = now()
        _require(stamp >= receipt["completed_at"] >= max(d.due_at for d, _v, _t, _a in members)
                 and proof == verify_receipt())
        originals = [_outcome(session, d) for d, _v, _t, _a in members]
        _require(all(receipt["completed_at"] >= a["created_at"]
                     for o in originals for a in o["attempt_rows"]))
        for dispatch, variant, _target, approval in members:
            approval.revoked = True
            if dispatch.state == "pending":
                dispatch.state, dispatch.error, variant.state = "cancelled", ERROR, "cancelled"
        retained = [_outcome(session, d) for d, _v, _t, _a in members]
        shared = {"contract": CONTRACT, "plan": plan, "proof": proof, "originals": originals,
                  "retained_outcomes": retained,
                  "original_record": copy.deepcopy(record),
                  "original_slot": {c.name: getattr(slot, c.name) for c in PublicationSlot.__table__.columns},
                  "slot_binding": _slot_binding(slot),
                  "draft_id": members[0][1].draft_id, "postiz_id": bridge.post_id,
                  "quarantined_at": stamp, "finished_at": receipt["completed_at"],
                  "permanent_no_retry": True, "source_remains_ever_used": True,
                  "automatic_primary_target_paused": True,
                  "late_remote_effect_accepted": True, "verified_delivery": False}
        # Same automatic between-publications pause as normal MAX completion.
        if members[0][1].revision != primary.revision:
            shared["retired_postiz_hash"] = bridge.remote_hash
        # The manual pause policy is retained; the next approved slot may resume.
        members[0][2].paused = True
        for dispatch, _variant, _target, _approval in members:
            session.add(Audit(id=audit_id(dispatch.id), actor="article_reserve", action=ACTION,
                              entity=dispatch.id, details={**shared, "dispatch_id": dispatch.id}))
        payload = copy.deepcopy(ledger.payload)
        row = next(r for r in payload["records"] if r["id"] == record["id"])
        primary_published = members[0][0].state == "published"
        row.update(state="cancelled", original_external_result="UNKNOWN", permanent_no_retry=True,
                   source_remains_ever_used=True, publication_slot_id=slot.id, pair_quarantine=shared)
        if not primary_published:
            slot.state, slot.active_target, slot.error, slot.updated_at = "missed", None, ERROR, stamp
        elif slot.state == "delivered":
            slot.active_target, slot.error, slot.updated_at = None, ERROR, stamp
        bridge.active, bridge.error, bridge.updated_at = False, ERROR, stamp
        ledger.payload, ledger.revision, ledger.updated_at = payload, ledger.revision + 1, stamp
        session.flush()
        return disposition(session, primary)


def draft_blocked(session, draft_id):
    return session.scalar(select(Audit.id).where(
        Audit.action == ACTION, Audit.details["draft_id"].as_string() == draft_id)) is not None


def validate_retained_journal(session, dispatch, raw_sha256, value):
    """A drained journal is immutable history, never a publication receipt."""
    details = disposition(session, dispatch)
    if details is None:
        return False
    binding = next(row for row in details["plan"]["dispatches"] if row["dispatch_id"] == dispatch.id)
    _require(not binding["journal_absent"] and _hash(raw_sha256)
             and raw_sha256 == binding["journal_sha256"] and isinstance(value, dict)
             and value.get("request_id") == dispatch.id)
    if dispatch.state == "published" and value.get("state") == "confirmed" and "contract" not in value:
        # The existing strict legacy validator reconstructs its native payload.
        # Its absence of a newer contract is not an uncertain publication.
        return False
    _require(value.get("contract") == "browser-send-journal-v1"
             and value.get("snapshot_hash") == fingerprint(dispatch.snapshot))
    return True
