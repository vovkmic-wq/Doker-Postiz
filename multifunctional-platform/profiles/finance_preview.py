"""Build a historical finance review artifact without storage or delivery effects."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from finance_batch import FinanceBatchError, validate_batch
from finance_bulletin import FinanceBulletinError, build_finance_bulletin


class FinancePreviewError(ValueError):
    """Stable preview validation code safe for operator logs."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def build_finance_historical_preview(
    raw_batch: Any,
    *,
    expected_instance_id: str,
    now: datetime,
    policy: dict[str, Any],
) -> dict[str, Any]:
    """Render a validated historical batch as a deterministic, review-only artifact.

    The exact batch digest, instance, policy and source evidence are bound to the
    preview. This function performs no filesystem, database, provider, approval,
    Postiz or transport operations; its output is never publishable.
    """
    try:
        batch = validate_batch(raw_batch)
    except FinanceBatchError as exc:
        raise FinancePreviewError(exc.code) from None
    if (not isinstance(expected_instance_id, str)
            or batch["instance_id"] != expected_instance_id):
        raise FinancePreviewError("FINANCE_PREVIEW_INSTANCE_MISMATCH")
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise FinancePreviewError("FINANCE_PREVIEW_TIME_INVALID")
    checked_now = now.astimezone(timezone.utc)
    if checked_now < batch["checked_at"].astimezone(timezone.utc):
        raise FinancePreviewError("FINANCE_PREVIEW_TIME_BEFORE_BATCH")

    facts = batch["facts"]
    if not facts or any(fact["availability"] != "historical" for fact in facts):
        raise FinancePreviewError("FINANCE_PREVIEW_HISTORICAL_ONLY")
    if any(
        datetime.fromisoformat(fact["received_at"].replace("Z", "+00:00"))
        > batch["checked_at"]
        for fact in facts
    ):
        raise FinancePreviewError("FINANCE_PREVIEW_FACT_AFTER_BATCH_CHECK")
    try:
        rendered = build_finance_bulletin(facts, now=checked_now, policy=policy)
    except FinanceBulletinError as exc:
        raise FinancePreviewError(exc.code) from None
    if not rendered["facts"]:
        raise FinancePreviewError("FINANCE_PREVIEW_NO_MATCHING_FACTS")
    if any(row["current_claim_allowed"] for row in rendered["facts"]):
        raise FinancePreviewError("FINANCE_PREVIEW_CURRENT_CLAIM_FORBIDDEN")

    conflicts = sorted(rendered["conflicts"], key=lambda row: row["semantic_key_sha256"])
    source_evidence = sorted(
        ({
            "source_id": fact["source"]["source_id"],
            "publisher": fact["source"]["publisher"],
            "url": fact["source"]["url"],
            "content_sha256": fact["source"]["content_sha256"],
            "rights_status": fact["source"]["rights_status"],
            "rights_evidence_sha256": fact["source"]["rights_evidence_sha256"],
        } for fact in facts),
        key=lambda row: (row["source_id"], row["url"], row["content_sha256"]),
    )
    policy_sha256 = hashlib.sha256(_canonical(policy)).hexdigest()
    evidence = {
        "version": "finance-historical-preview-v1",
        "instance_id": batch["instance_id"],
        "batch_sha256": batch["batch_sha256"],
        "batch_checked_at": batch["checked_at"].astimezone(timezone.utc).isoformat(),
        "batch_ttl_seconds": batch["ttl_seconds"],
        "checked_at": checked_now.isoformat(),
        "policy_sha256": policy_sha256,
        "fact_ids": sorted(row["fact_id"] for row in rendered["facts"]),
        "conflicts": conflicts,
        "source_evidence": source_evidence,
    }
    evidence_sha256 = hashlib.sha256(_canonical(evidence)).hexdigest()
    return {
        "version": "finance-historical-preview-v1",
        "preview_id": "sha256:" + evidence_sha256,
        "state": "historical_review",
        "review_required": True,
        "publishable": False,
        "instance_id": batch["instance_id"],
        "body": rendered["body"],
        "facts": rendered["facts"],
        "conflicts": conflicts,
        "evidence": evidence,
        "evidence_sha256": evidence_sha256,
    }
