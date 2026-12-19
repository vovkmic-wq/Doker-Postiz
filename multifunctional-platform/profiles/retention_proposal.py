"""Build deterministic, non-executable review proposals for archived hot data.

This adapter never invokes SQL, deletes bytes, or calls the C05 purge authorizer.
It binds a proposed hot-source purge review to the current policy, inventory row,
and verified C05 read-back/restore proof; the authorizer must recheck them under
its own lock or CAS before any future purge operation.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Any

from storage_governance import _time, plan_retention, validate_archive_restore_proof, validate_storage_policy


_REQUIRED_RECHECKS = [
    "policy_revision_and_digest",
    "inventory_row_digest_and_revision",
    "active_links_references_claims_approvals_dispatch_receipts",
    "pins_holds_sending_unknown_quarantine_dispute",
    "hot_deduplication_history",
    "asset_id_revision_sha256_and_size",
    "C05_archive_readback_restore_and_archive_reference",
    "C05_purge_authorizer",
]


def _canonical_sha256(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_retention_review_proposal(
    policy: Any,
    record: Any,
    archive_proof: Any,
    storage_report: Any,
    *,
    expected_record_revision: int,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return an idempotent review artifact for one archived retention record.

    A valid result is only ``review_required``. The caller-supplied row snapshot and
    expected revision are advisory; the proof digest is unkeyed and not authenticated.
    The C05 authorizer must reread the live row and recheck every listed precondition
    before any source removal.
    """
    policy = validate_storage_policy(policy)
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if not isinstance(record, dict):
        raise ValueError("RETENTION_PROPOSAL_RECORD_INVALID")
    if type(expected_record_revision) is not int or expected_record_revision < 1:
        raise ValueError("RETENTION_PROPOSAL_RECORD_REVISION_INVALID")
    if (not isinstance(storage_report, dict)
            or not {"schema", "instance_id", "profile", "observed_at", "sample_age_seconds",
                    "backup_restore_age_seconds", "retention_apply_allowed", "gates"}.issubset(storage_report)):
        raise ValueError("RETENTION_PROPOSAL_STORAGE_REPORT_INVALID")
    if (storage_report.get("schema") != "storage-report-v1"
            or storage_report.get("instance_id") != record.get("instance_id")
            or storage_report.get("profile") != policy["profile"]):
        raise ValueError("RETENTION_PROPOSAL_INSTANCE_SCOPE_MISMATCH")
    if (storage_report.get("policy_id") != policy["policy_id"]
            or storage_report.get("policy_revision") != policy["revision"]
            or storage_report.get("policy_sha256") != _canonical_sha256(policy)):
        raise ValueError("RETENTION_PROPOSAL_POLICY_SCOPE_MISMATCH")
    report_age = storage_report.get("sample_age_seconds")
    observed_at = _time(storage_report.get("observed_at"), "RETENTION_PROPOSAL_STORAGE_REPORT_STALE")
    observed_age = (now - observed_at).total_seconds()
    backup_ages = storage_report.get("backup_restore_age_seconds")
    if (isinstance(report_age, bool) or not isinstance(report_age, (int, float))
            or not math.isfinite(report_age) or not 0 <= report_age <= policy["metric_max_age_seconds"]
            or not 0 <= observed_age <= policy["metric_max_age_seconds"]
            or not isinstance(backup_ages, dict)
            or set(backup_ages) != {"verified_backup", "restore_test"}):
        raise ValueError("RETENTION_PROPOSAL_STORAGE_REPORT_STALE")
    # The report's ages describe its evaluation instant, not this preflight.
    elapsed_since_report = max(0, observed_age - report_age)
    for field, max_age in (("verified_backup", policy["backup_max_age_seconds"]),
                           ("restore_test", policy["restore_max_age_seconds"])):
        age = backup_ages[field]
        if (isinstance(age, bool) or not isinstance(age, (int, float))
                or not math.isfinite(age) or age < 0 or age + elapsed_since_report > max_age):
            raise ValueError("RETENTION_PROPOSAL_STORAGE_REPORT_STALE")
    gates = storage_report.get("gates")
    if (storage_report.get("retention_apply_allowed") is not True
            or not isinstance(gates, dict) or gates.get("retention_apply") != "requires_concrete_archive_package"):
        raise ValueError("RETENTION_PROPOSAL_STORAGE_GATE_BLOCKED")

    resource_id = record.get("resource_id")
    if not isinstance(resource_id, str):
        raise ValueError("RETENTION_PROPOSAL_RECORD_INVALID")

    proof = validate_archive_restore_proof(archive_proof, policy, record)
    post_archive_plan = plan_retention(
        [record], policy, now=now, archive_proofs={resource_id: proof},
    )
    if post_archive_plan["items"][0]["reason"] != "PURGE_REQUIRES_C05_AUTHORIZER":
        raise ValueError("RETENTION_PROPOSAL_ARCHIVE_REVIEW_GATE_FAILED")

    before_archive = dict(record)
    before_archive.update({
        "archive_ref": None,
        "archive_readback_verified": False,
        "archive_restore_verified": False,
    })
    archive_plan = plan_retention([before_archive], policy, now=now)
    candidate = archive_plan["items"][0]
    if candidate["action"] != "archive_candidate" or candidate["reason"] != "DRY_RUN_ONLY":
        raise ValueError("RETENTION_PROPOSAL_SOURCE_NOT_ARCHIVE_ELIGIBLE")

    proposal = {
        "schema": "retention-review-proposal-v1",
        "state": "review_required",
        "proposed_action": "hot_source_purge_after_archive",
        "applied": False,
        "apply_allowed": False,
        "purge_authorization_required": True,
        "source_removal_allowed": False,
        "instance_id": record["instance_id"],
        "profile": record["profile"],
        "policy_id": policy["policy_id"],
        "policy_revision": policy["revision"],
        "policy_sha256": _canonical_sha256(policy),
        "storage_report_sha256": _canonical_sha256(storage_report),
        "storage_report_observed_at": storage_report["observed_at"],
        "storage_report_age_seconds": storage_report["sample_age_seconds"],
        "resource_id": record["resource_id"],
        "record_revision": expected_record_revision,
        "data_class": record["data_class"],
        "asset_revision": record["asset_revision"],
        "asset_sha256": record["sha256"],
        "byte_length": record["bytes"],
        "record_sha256": _canonical_sha256(record),
        "archive_ref": proof["archive_ref"],
        "archive_proof_authentication": "caller_supplied_unkeyed_digest_only",
        "source_volume_id": proof["source_volume_id"],
        "archive_volume_id": proof["archive_volume_id"],
        "source_checkpoint_id": proof["source_checkpoint_id"],
        "source_manifest_sha256": proof["source_manifest_sha256"],
        "archive_checkpoint_id": proof["archive_checkpoint_id"],
        "archive_manifest_sha256": proof["archive_manifest_sha256"],
        "archive_readback_checkpoint_id": proof["archive_readback_checkpoint_id"],
        "archive_readback_manifest_sha256": proof["archive_readback_manifest_sha256"],
        "archive_proof_sha256": proof["proof_sha256"],
        "original_archive_candidate_reason": candidate["reason"],
        "required_rechecks": list(_REQUIRED_RECHECKS),
    }
    proposal["proposal_sha256"] = _canonical_sha256(proposal)
    return proposal


def preflight_retention_review_proposal(
    proposal: Any,
    policy: Any,
    record: Any,
    archive_proof: Any,
    storage_report: Any,
    *,
    current_record_revision: int,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Rebuild a review proposal from caller-supplied current snapshots.

    This detects a stale or altered proposal and re-runs the dry-run eligibility
    checks. It is not a C05 authorization: callers must obtain authoritative
    snapshots and the purge authorizer must repeat these checks under its lock or
    CAS immediately before any source removal.
    """
    if not isinstance(proposal, dict) or not isinstance(proposal.get("proposal_sha256"), str):
        raise ValueError("RETENTION_PROPOSAL_INVALID")
    unsigned = dict(proposal)
    provided_digest = unsigned.pop("proposal_sha256")
    if provided_digest != _canonical_sha256(unsigned):
        raise ValueError("RETENTION_PROPOSAL_HASH_INVALID")

    current = build_retention_review_proposal(
        policy, record, archive_proof, storage_report,
        expected_record_revision=current_record_revision, now=now,
    )
    if proposal != current:
        raise ValueError("RETENTION_PROPOSAL_STALE")
    return {
        "schema": "retention-review-preflight-v1",
        "state": "preflight_passed",
        "proposal_sha256": provided_digest,
        "apply_allowed": False,
        "purge_authorization_required": True,
    }
