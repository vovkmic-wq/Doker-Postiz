"""Synthetic checks for S07 cursor planning without state mutation."""

from copy import deepcopy

import pytest

from recipe_cursor_planner import plan_recipe_cursor_commit


def ref(asset_id: str, sha: str) -> dict:
    return {"asset_id": asset_id, "revision": 1, "sha256": sha * 64}


def batch() -> dict:
    terms = ref("terms-1", "a")
    original, extraction = ref("original-1", "b"), ref("extract-1", "c")
    return {
        "source_id": "source-1",
        "expected_cursor_revision": 4,
        "observed_cursor_revision": 4,
        "next_cursor": "opaque-cursor-next",
        "page_status": "complete",
        "claim_state": "active_exact",
        "expected_terms": terms,
        "observed_terms": deepcopy(terms),
        "items": [
            {"item_key": "item-a", "outcome": "stored", "candidate_id": "candidate-a",
             "candidate_hash": "d" * 64, "receipt_refs": [original, extraction]},
            {"item_key": "item-b", "outcome": "duplicate", "existing_recipe_id": "recipe-old",
             "dedup_hash": "e" * 64},
            {"item_key": "item-c", "outcome": "skip", "skip_code": "RECIPE_INCOMPLETE",
             "evidence_refs": []},
        ],
        "required_receipt_refs": [terms, original, extraction],
        "observed_receipt_refs": [terms, original, extraction],
        "source_item_count": 3,
        "unprocessed_item_count": 0,
    }


def test_complete_accounted_batch_only_produces_noncommitting_plan() -> None:
    result = plan_recipe_cursor_commit(batch())
    assert result == {
        "state": "planned_not_committed",
        "source_id": "source-1",
        "expected_cursor_revision": 4,
        "source_item_count": 3,
        "next_cursor": "opaque-cursor-next",
        "reasons": [],
        "candidate_ids": ["candidate-a"],
        "rights_verified": False,
        "c05_receipts_authenticated": False,
        "cursor_committed": False,
    }


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("claim_state", "lost", "CLAIM_NOT_PROVEN_CURRENT"),
        ("claim_state", "unknown", "CLAIM_NOT_PROVEN_CURRENT"),
        ("observed_cursor_revision", 3, "CURSOR_REVISION_MISMATCH"),
        ("page_status", "partial", "PAGE_PARTIAL"),
        ("unprocessed_item_count", 1, "ITEMS_UNPROCESSED"),
        ("source_item_count", 4, "SOURCE_ITEM_COUNT_MISMATCH"),
    ],
)
def test_unfenced_or_partial_batch_is_blocked(field: str, value, reason: str) -> None:
    value_batch = batch()
    value_batch[field] = value
    result = plan_recipe_cursor_commit(value_batch)
    assert result["state"] == "blocked"
    assert reason in result["reasons"]
    assert result["next_cursor"] is None
    assert result["cursor_committed"] is False


def test_changed_terms_or_missing_receipt_blocks() -> None:
    value_batch = batch()
    value_batch["observed_terms"] = ref("terms-1", "f")
    value_batch["observed_receipt_refs"].pop()
    result = plan_recipe_cursor_commit(value_batch)
    assert result["state"] == "blocked"
    assert {"TERMS_CHANGED", "BATCH_RECEIPT_MISSING"} <= set(result["reasons"])


def test_candidate_receipt_must_be_in_declared_batch_evidence() -> None:
    value_batch = batch()
    extra = ref("undeclared", "f")
    value_batch["items"][0]["receipt_refs"].append(extra)
    value_batch["observed_receipt_refs"].append(extra)
    result = plan_recipe_cursor_commit(value_batch)
    assert result["state"] == "blocked"
    assert "CANDIDATE_RECEIPT_NOT_REQUIRED" in result["reasons"]


@pytest.mark.parametrize("candidate_id,candidate_hash,code", [
    ("candidate-a", "d" * 64, "S07_CANDIDATE_ID_DUPLICATE"),
    ("candidate-a", "f" * 64, "S07_CANDIDATE_IDENTITY_CONFLICT"),
    ("candidate-b", "d" * 64, "S07_CANDIDATE_HASH_DUPLICATE"),
])
def test_duplicate_stored_candidate_identity_blocks_planning(candidate_id: str,
                                                              candidate_hash: str,
                                                              code: str) -> None:
    value_batch = batch()
    duplicate = {"item_key": "item-d", "outcome": "stored", "candidate_id": candidate_id,
                 "candidate_hash": candidate_hash, "receipt_refs": [value_batch["items"][0]["receipt_refs"][0]]}
    value_batch["items"].append(duplicate)
    value_batch["source_item_count"] = 4
    with pytest.raises(ValueError, match=code):
        plan_recipe_cursor_commit(value_batch)


def test_skip_requires_a_contract_code_and_records_evidence_refs() -> None:
    value_batch = batch()
    value_batch["items"][2] = {"item_key": "item-c", "outcome": "skip"}
    with pytest.raises(ValueError, match="S07_SKIP_EVIDENCE_INVALID"):
        plan_recipe_cursor_commit(value_batch)
    value_batch["items"][2] = {"item_key": "item-c", "outcome": "skip",
                               "skip_code": "RECIPE_INCOMPLETE", "evidence_refs": []}
    assert plan_recipe_cursor_commit(value_batch)["state"] == "planned_not_committed"


def test_skip_evidence_must_be_declared_and_observed() -> None:
    value_batch = batch()
    extra = ref("skip-evidence", "f")
    value_batch["items"][2]["evidence_refs"] = [extra]
    result = plan_recipe_cursor_commit(value_batch)
    assert result["state"] == "blocked"
    assert {"SKIP_EVIDENCE_NOT_REQUIRED", "SKIP_EVIDENCE_UNOBSERVED"} <= set(result["reasons"])


def test_unknown_item_outcome_blocks_and_dedup_does_not_create_candidate() -> None:
    value_batch = batch()
    value_batch["items"][1]["outcome"] = "unknown"
    result = plan_recipe_cursor_commit(value_batch)
    assert result["state"] == "blocked"
    assert "ITEM_OUTCOME_UNRESOLVED" in result["reasons"]
    assert result["candidate_ids"] == ["candidate-a"]


def test_replay_is_deterministic() -> None:
    value_batch = batch()
    assert plan_recipe_cursor_commit(value_batch) == plan_recipe_cursor_commit(value_batch)


@pytest.mark.parametrize("mutate, code", [
    (lambda value: value.update(extra=True), "S07_BATCH_SHAPE_INVALID"),
    (lambda value: value["items"].append(value["items"][0]), "S07_ITEM_KEY_INVALID"),
    (lambda value: value["items"][0].update(candidate_hash="bad"), "S07_STORED_CANDIDATE_INVALID"),
    (lambda value: value.update(expected_cursor_revision=True), "S07_REVISION_OR_COUNT_INVALID"),
    (lambda value: value.update(source_item_count=False), "S07_REVISION_OR_COUNT_INVALID"),
])
def test_malformed_batch_fails_closed(mutate, code: str) -> None:
    value_batch = batch()
    mutate(value_batch)
    with pytest.raises(ValueError, match=code):
        plan_recipe_cursor_commit(value_batch)


def test_unhashable_page_or_claim_state_fails_with_stable_error() -> None:
    for field, code in (("page_status", "S07_PAGE_STATUS_INVALID"),
                        ("claim_state", "S07_CLAIM_STATE_INVALID")):
        value_batch = batch()
        value_batch[field] = {}
        with pytest.raises(ValueError, match=code):
            plan_recipe_cursor_commit(value_batch)
