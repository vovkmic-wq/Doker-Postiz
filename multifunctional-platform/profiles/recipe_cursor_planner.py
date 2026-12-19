"""Plan S07 cursor eligibility from bounded observations; never commits state."""

from __future__ import annotations

import re
from typing import Any


_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_SKIP_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
_REF_KEYS = {"asset_id", "revision", "sha256"}
_OUTCOMES = {"stored", "duplicate", "skip"}
_MAX_ITEMS = 100
_MAX_REFS = 256


def _ref(value: Any) -> tuple[str, int, str]:
    if (not isinstance(value, dict) or set(value) != _REF_KEYS
            or not isinstance(value["asset_id"], str)
            or not _ID.fullmatch(value["asset_id"])
            or isinstance(value["revision"], bool)
            or not isinstance(value["revision"], int) or value["revision"] < 1
            or not isinstance(value["sha256"], str) or not _SHA256.fullmatch(value["sha256"])):
        raise ValueError("S07_ASSET_REF_INVALID")
    return value["asset_id"], value["revision"], value["sha256"]


def _refs(values: Any, code: str) -> set[tuple[str, int, str]]:
    if not isinstance(values, list) or len(values) > _MAX_REFS:
        raise ValueError(code)
    result = {_ref(value) for value in values}
    if len(result) != len(values):
        raise ValueError(code)
    return result


def plan_recipe_cursor_commit(batch: Any) -> dict[str, Any]:
    """Return a deterministic eligibility plan, not a C06 cursor mutation.

    Receipt refs and claim/cursor observations are caller supplied observations;
    this function cannot authenticate C05, prove a live claim, or perform CAS.
    """
    required = {
        "source_id", "expected_cursor_revision", "observed_cursor_revision",
        "next_cursor", "page_status", "claim_state", "expected_terms",
        "observed_terms", "items", "required_receipt_refs", "observed_receipt_refs",
        "source_item_count", "unprocessed_item_count",
    }
    if not isinstance(batch, dict) or set(batch) != required:
        raise ValueError("S07_BATCH_SHAPE_INVALID")
    source_id = batch["source_id"]
    if not isinstance(source_id, str) or not _ID.fullmatch(source_id):
        raise ValueError("S07_SOURCE_ID_INVALID")
    for field in ("expected_cursor_revision", "observed_cursor_revision", "source_item_count",
                  "unprocessed_item_count"):
        value = batch[field]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("S07_REVISION_OR_COUNT_INVALID")
    cursor = batch["next_cursor"]
    if not isinstance(cursor, str) or not cursor or len(cursor) > 4096:
        raise ValueError("S07_NEXT_CURSOR_INVALID")
    if not isinstance(batch["page_status"], str) or batch["page_status"] not in {"complete", "partial"}:
        raise ValueError("S07_PAGE_STATUS_INVALID")
    if (not isinstance(batch["claim_state"], str)
            or batch["claim_state"] not in {"active_exact", "lost", "unknown"}):
        raise ValueError("S07_CLAIM_STATE_INVALID")

    expected_terms = _ref(batch["expected_terms"])
    observed_terms = _ref(batch["observed_terms"])
    required_receipts = _refs(batch["required_receipt_refs"], "S07_REQUIRED_RECEIPTS_INVALID")
    observed_receipts = _refs(batch["observed_receipt_refs"], "S07_OBSERVED_RECEIPTS_INVALID")
    items = batch["items"]
    if not isinstance(items, list) or len(items) > _MAX_ITEMS:
        raise ValueError("S07_ITEMS_INVALID")

    reasons: list[str] = []
    if batch["claim_state"] != "active_exact":
        reasons.append("CLAIM_NOT_PROVEN_CURRENT")
    if batch["expected_cursor_revision"] != batch["observed_cursor_revision"]:
        reasons.append("CURSOR_REVISION_MISMATCH")
    if expected_terms != observed_terms:
        reasons.append("TERMS_CHANGED")
    if expected_terms not in required_receipts:
        reasons.append("TERMS_RECEIPT_REQUIRED")
    if batch["page_status"] != "complete":
        reasons.append("PAGE_PARTIAL")
    if batch["unprocessed_item_count"]:
        reasons.append("ITEMS_UNPROCESSED")
    if batch["source_item_count"] != len(items) + batch["unprocessed_item_count"]:
        reasons.append("SOURCE_ITEM_COUNT_MISMATCH")

    seen: set[str] = set()
    candidate_ids: dict[str, str] = {}
    candidate_hashes: set[str] = set()
    item_receipts: set[tuple[str, int, str]] = set()
    for item in items:
        if not isinstance(item, dict) or not {"item_key", "outcome"} <= set(item):
            raise ValueError("S07_ITEM_SHAPE_INVALID")
        if set(item) - {"item_key", "outcome", "candidate_id", "candidate_hash", "receipt_refs",
                        "existing_recipe_id", "dedup_hash", "skip_code", "evidence_refs"}:
            raise ValueError("S07_ITEM_SHAPE_INVALID")
        key, outcome = item["item_key"], item["outcome"]
        if not isinstance(key, str) or not _ID.fullmatch(key) or key in seen:
            raise ValueError("S07_ITEM_KEY_INVALID")
        seen.add(key)
        if not isinstance(outcome, str) or outcome not in _OUTCOMES:
            reasons.append("ITEM_OUTCOME_UNRESOLVED")
            continue
        if outcome == "stored":
            if set(item) != {"item_key", "outcome", "candidate_id", "candidate_hash", "receipt_refs"}:
                raise ValueError("S07_STORED_CANDIDATE_INVALID")
            if (not isinstance(item.get("candidate_id"), str)
                    or not _ID.fullmatch(item["candidate_id"])
                    or not isinstance(item.get("candidate_hash"), str)
                    or not _SHA256.fullmatch(item["candidate_hash"])):
                raise ValueError("S07_STORED_CANDIDATE_INVALID")
            previous_hash = candidate_ids.get(item["candidate_id"])
            if previous_hash is not None:
                code = ("S07_CANDIDATE_IDENTITY_CONFLICT" if previous_hash != item["candidate_hash"]
                        else "S07_CANDIDATE_ID_DUPLICATE")
                raise ValueError(code)
            if item["candidate_hash"] in candidate_hashes:
                raise ValueError("S07_CANDIDATE_HASH_DUPLICATE")
            candidate_ids[item["candidate_id"]] = item["candidate_hash"]
            candidate_hashes.add(item["candidate_hash"])
            refs = _refs(item.get("receipt_refs"), "S07_ITEM_RECEIPTS_INVALID")
            if not refs:
                reasons.append("CANDIDATE_RECEIPT_MISSING")
            item_receipts.update(refs)
        elif outcome == "duplicate":
            if set(item) != {"item_key", "outcome", "existing_recipe_id", "dedup_hash"}:
                raise ValueError("S07_DUPLICATE_IDENTITY_INVALID")
            if (not isinstance(item.get("existing_recipe_id"), str)
                    or not _ID.fullmatch(item["existing_recipe_id"])
                    or not isinstance(item.get("dedup_hash"), str)
                    or not _SHA256.fullmatch(item["dedup_hash"])):
                raise ValueError("S07_DUPLICATE_IDENTITY_INVALID")
        elif outcome == "skip":
            if set(item) != {"item_key", "outcome", "skip_code", "evidence_refs"}:
                raise ValueError("S07_SKIP_EVIDENCE_INVALID")
            if (not isinstance(item["skip_code"], str)
                    or not _SKIP_CODE.fullmatch(item["skip_code"])):
                raise ValueError("S07_SKIP_EVIDENCE_INVALID")
            evidence_refs = _refs(item["evidence_refs"], "S07_SKIP_EVIDENCE_INVALID")
            if not evidence_refs <= required_receipts:
                reasons.append("SKIP_EVIDENCE_NOT_REQUIRED")
            if not evidence_refs <= observed_receipts:
                reasons.append("SKIP_EVIDENCE_UNOBSERVED")
        else:
            if set(item) != {"item_key", "outcome"}:
                raise ValueError("S07_NONCANDIDATE_HAS_RECEIPTS")

    if not required_receipts <= observed_receipts:
        reasons.append("BATCH_RECEIPT_MISSING")
    if not item_receipts <= required_receipts:
        reasons.append("CANDIDATE_RECEIPT_NOT_REQUIRED")
    if not item_receipts <= observed_receipts:
        reasons.append("CANDIDATE_RECEIPT_UNOBSERVED")
    if reasons:
        return {
            "state": "blocked",
            "source_id": source_id,
            "expected_cursor_revision": batch["expected_cursor_revision"],
            "source_item_count": batch["source_item_count"],
            "next_cursor": None,
            "reasons": sorted(set(reasons)),
            "candidate_ids": sorted(item["candidate_id"] for item in items
                                     if isinstance(item, dict) and item.get("outcome") == "stored"
                                     and isinstance(item.get("candidate_id"), str)),
            "rights_verified": False,
            "c05_receipts_authenticated": False,
            "cursor_committed": False,
        }
    return {
        "state": "planned_not_committed",
        "source_id": source_id,
        "expected_cursor_revision": batch["expected_cursor_revision"],
        "source_item_count": batch["source_item_count"],
        "next_cursor": cursor,
        "reasons": [],
        "candidate_ids": sorted(item["candidate_id"] for item in items if item["outcome"] == "stored"),
        "rights_verified": False,
        "c05_receipts_authenticated": False,
        "cursor_committed": False,
    }
