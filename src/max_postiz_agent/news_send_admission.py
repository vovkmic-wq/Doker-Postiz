"""Verify and bind the signed storage decision for a scoped NEWS attempt."""

from contextlib import contextmanager
import os
import re

from sqlalchemy import select

from .config import AgentError
from .db import Audit


ACTION = "news_max_send_storage_admitted"
TELEGRAM_ACTION = "news_telegram_send_storage_admitted"
ACTOR = "news_dispatch_worker"


def _scope():
    instance = os.environ.get("EDITORIAL_INSTANCE_ID", "")
    if (os.environ.get("EDITORIAL_STORAGE_ADMISSION_MODE") != "required"
            or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance)
            or os.environ.get("EDITORIAL_PROFILE") != "news"):
        raise AgentError("STORAGE_ADMISSION_CONFIGURATION_REQUIRED", 429)
    return instance


@contextmanager
def locked_new_send_admission():
    instance = _scope()
    try:
        from storage_admission import (
            SnapshotAdmissionLockError, check_storage_admission,
            snapshot_admission_lock, valid_durable_admission_receipt,
        )
    except ImportError:
        raise AgentError("STORAGE_ADMISSION_CONFIGURATION_REQUIRED", 429) from None

    try:
        with snapshot_admission_lock():
            decision = check_storage_admission("new_send", instance_id=instance, profile="news")
            if not valid_durable_admission_receipt(
                decision, operation="new_send", instance_id=instance, profile="news",
            ) or not decision.get("ready_sha256"):
                reason = (decision.get("reason_code") if isinstance(decision, dict)
                          and decision.get("allowed") is False else None)
                if not isinstance(reason, str) or not re.fullmatch(r"STORAGE_ADMISSION_[A-Z0-9_]{1,80}", reason):
                    reason = "STORAGE_ADMISSION_RECEIPT_INVALID"
                raise AgentError(reason, 429)
            yield decision
    except SnapshotAdmissionLockError as exc:
        raise AgentError(str(exc), 429) from None


def attempt_binding(dispatch, target):
    """Freeze the lease attempt identity and exact approved dispatch."""
    return {
        "owner": dispatch.owner,
        "attempt": dispatch.attempts,
        "approval_id": dispatch.approval_id,
        "snapshot_hash": dispatch.snapshot_hash,
        "target_id": target.id,
        "binding_hash": target.binding_hash,
    }


def require_current_attempt(session, dispatch, target, current, *, action=ACTION):
    """Find exactly one matching claim receipt and require its policy to remain current."""
    from storage_admission import valid_durable_admission_receipt

    expected = attempt_binding(dispatch, target)
    rows = session.scalars(select(Audit.details).where(
        Audit.entity == dispatch.id, Audit.actor == ACTOR, Audit.action == action,
    ))
    matches = [row.get("storage_admission") for row in rows
               if isinstance(row, dict) and row.get("attempt_binding") == expected]
    if len(matches) != 1 or not valid_durable_admission_receipt(
        matches[0], operation="new_send", instance_id=current["instance_id"], profile="news",
    ):
        raise AgentError("STORAGE_ADMISSION_ATTEMPT_RECEIPT_INVALID", 429)
    previous = matches[0]
    if (not previous.get("ready_sha256")
            or previous["policy_sha256"] != current["policy_sha256"]):
        raise AgentError("STORAGE_ADMISSION_ATTEMPT_POLICY_CHANGED", 429)
