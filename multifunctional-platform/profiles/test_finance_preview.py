"""Offline acceptance tests for deterministic historical finance previews."""

from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json

import pytest

from finance_batch import batch_digest, validate_batch
from finance_store import reader_role
from finance_preview import FinancePreviewError, build_finance_historical_preview, build_persisted_preview


NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)


def policy(**changes):
    value = {
        "version": "finance-bulletin-v1",
        "ttl_seconds": 3600,
        "max_facts": 20,
        "instruments": [],
        "metrics": [],
    }
    value.update(changes)
    return value


def fact(fact_id="fact-a", instrument="SYNTH-A", value="12.50", **changes):
    row = {
        "fact_id": fact_id,
        "metric": "official_reference_rate",
        "instrument": instrument,
        "unit": "currency_per_unit",
        "currency": "SYN",
        "venue": "fixture",
        "period": "2026-11-26",
        "value": value,
        "market_time": "2026-11-26T10:00:00Z",
        "observed_at": "2026-11-26T10:01:00Z",
        "received_at": "2026-11-26T10:02:00Z",
        "availability": "historical",
        "source": {
            "publisher": "Synthetic historical fixture",
            "source_id": "historical-fixture",
            "url": "https://example.invalid/archive",
            "content_sha256": "a" * 64,
            "rights_status": "verified",
            "rights_evidence_sha256": "b" * 64,
        },
    }
    row.update(changes)
    return row


def batch(facts=None):
    result = {
        "version": "finance-fact-batch-v2",
        "instance_id": "finance-test",
        "checked_at": "2026-11-27T11:00:00Z",
        "ttl_seconds": 3600,
        "facts": [fact()] if facts is None else facts,
        "source_policy": {"policy_id": "historical-fixture-policy", "revision": 1,
                          "policy_sha256": "c" * 64},
    }
    result["batch_sha256"] = batch_digest(result)
    return result


def preview(raw=None, *, expected_instance_id="finance-test", now=NOW, bulletin_policy=None):
    return build_finance_historical_preview(
        batch() if raw is None else raw,
        expected_instance_id=expected_instance_id,
        now=now,
        policy=policy() if bulletin_policy is None else bulletin_policy,
    )


def test_preview_is_deterministic_review_only_and_binds_exact_provenance():
    staged = batch()
    first = preview(staged)
    replay = preview(staged)

    assert first == replay
    assert first["version"] == "finance-historical-preview-v1"
    assert first["state"] == "historical_review"
    assert first["review_required"] is True
    assert first["publishable"] is False
    assert first["evidence"]["batch_sha256"] == staged["batch_sha256"]
    assert first["evidence"]["source_policy"] == staged["source_policy"]
    assert first["evidence"]["fact_ids"] == ["fact-a"]
    assert first["evidence"]["policy_sha256"] == hashlib.sha256(
        json.dumps(policy(), ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    assert first["evidence"]["source_evidence"] == [{
        "source_id": "historical-fixture",
        "publisher": "Synthetic historical fixture",
        "url": "https://example.invalid/archive",
        "content_sha256": "a" * 64,
        "rights_status": "verified",
        "rights_evidence_sha256": "b" * 64,
    }]
    assert all(row["availability"] == "historical" for row in first["facts"])
    assert all(row["current_claim_allowed"] is False for row in first["facts"])
    assert first["preview_id"] == "sha256:" + first["evidence_sha256"]


@pytest.mark.parametrize(("field", "value", "code"), [
    ("batch_sha256", "0" * 64, "FINANCE_BATCH_DIGEST_MISMATCH"),
    ("batch_sha256", "not-a-hash", "FINANCE_BATCH_DIGEST_INVALID"),
    ("batch_sha256", "A" * 64, "FINANCE_BATCH_DIGEST_INVALID"),
    ("instance_id", "another-instance", "FINANCE_PREVIEW_INSTANCE_MISMATCH"),
    ("checked_at", "2026-11-27T12:01:00Z", "FINANCE_PREVIEW_TIME_BEFORE_BATCH"),
])
def test_preview_rejects_digest_scope_and_clock_mismatches(field, value, code):
    staged = deepcopy(batch())
    if field == "batch_sha256":
        staged[field] = value
        expected = "finance-test"
    elif field == "instance_id":
        expected = "finance-test"
        staged[field] = value
        staged["batch_sha256"] = batch_digest(staged)
    else:
        staged[field] = value
        staged["batch_sha256"] = batch_digest(staged)
        expected = "finance-test"
    with pytest.raises(FinancePreviewError, match=code):
        preview(staged, expected_instance_id=expected)


@pytest.mark.parametrize("availability", ["live", "delayed", "close"])
def test_preview_rejects_non_historical_facts(availability):
    with pytest.raises(FinancePreviewError, match="FINANCE_BATCH_HISTORICAL_ONLY"):
        preview(batch([fact(availability=availability)]))


def test_preview_rejects_duplicates_and_policy_with_no_matching_facts():

    duplicate = batch([fact(), fact()])
    with pytest.raises(FinancePreviewError, match="FINANCE_BATCH_DUPLICATE_FACT_ID"):
        preview(duplicate)

    with pytest.raises(FinancePreviewError, match="FINANCE_PREVIEW_NO_MATCHING_FACTS"):
        preview(bulletin_policy=policy(instruments=["NOT-IN-BATCH"]))


def test_preview_rejects_naive_clock_and_over_limit_historical_batch():
    with pytest.raises(FinancePreviewError, match="FINANCE_PREVIEW_TIME_INVALID"):
        preview(now=datetime(2026, 11, 27, 12, 0))

    oversized = batch([fact(f"fact-{index}") for index in range(1001)])
    with pytest.raises(FinancePreviewError, match="FINANCE_BATCH_FACTS_INVALID"):
        preview(oversized)


def test_preview_preserves_conflicting_values_and_never_makes_them_current():
    facts = [fact("fact-a", value="12.5"), fact("fact-b", value="13.5", source={
        "publisher": "Other synthetic archive",
        "source_id": "archive-b",
        "url": "https://archive-b.example.invalid/data",
        "content_sha256": "c" * 64,
        "rights_status": "verified",
        "rights_evidence_sha256": "d" * 64,
    })]
    result = preview(batch(facts))

    assert result["publishable"] is False
    assert len(result["conflicts"]) == 1
    assert {row["fact_id"]: row["value"] for row in result["facts"]} == {
        "fact-a": "12.5", "fact-b": "13.5",
    }
    assert set(result["conflicts"][0]["fact_ids"]) == {"fact-a", "fact-b"}
    assert set(result["conflicts"][0]["source_ids"]) == {
        "historical-fixture", "archive-b",
    }
    assert all(row["current_claim_allowed"] is False for row in result["facts"])
    assert all(row["conflict_id"] is not None for row in result["facts"])


def test_renderer_order_is_stable_and_source_hash_change_changes_receipt():
    first_fact = fact("fact-a", "SYNTH-A")
    second_fact = fact("fact-b", "SYNTH-B", "14.0", source={
        **fact()["source"], "source_id": "archive-b", "content_sha256": "c" * 64,
    })
    ordered = preview(batch([first_fact, second_fact]))
    reversed_result = preview(batch([second_fact, first_fact]))
    assert ordered["body"] == reversed_result["body"]
    assert ordered["facts"] == reversed_result["facts"]
    assert ordered["evidence"]["batch_sha256"] != reversed_result["evidence"]["batch_sha256"]
    assert ordered["evidence_sha256"] != reversed_result["evidence_sha256"]

    updated_policy = policy(max_facts=1)
    policy_bound = preview(batch([first_fact, second_fact]), bulletin_policy=updated_policy)
    assert policy_bound["evidence"]["policy_sha256"] != ordered["evidence"]["policy_sha256"]
    assert policy_bound["evidence_sha256"] != ordered["evidence_sha256"]

    changed = deepcopy(first_fact)
    changed["source"]["content_sha256"] = "e" * 64
    changed_preview = preview(batch([changed, second_fact]))
    assert changed_preview["evidence_sha256"] != ordered["evidence_sha256"]


def test_preview_rejects_fact_receipt_after_batch_check_time():
    future_received = fact(received_at="2026-11-27T11:30:00Z")
    with pytest.raises(FinancePreviewError, match="FINANCE_PREVIEW_FACT_AFTER_BATCH_CHECK"):
        preview(batch([future_received]))

class Snapshot:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []

    def transaction(self):
        return nullcontext()

    def cursor(self):
        return nullcontext(self)

    def execute(self, statement, params=None):
        if not statement.startswith("SELECT session_user,"):
            self.statements.append((statement, params))

    def fetchone(self):
        return (reader_role("finance-test"), "finance-test")

    def fetchall(self):
        return [(row,) for row in self.rows]


def test_persisted_review_includes_later_conflicting_observation():
    checked = validate_batch(batch())
    rows = validate_batch(batch([fact(), fact("other", value="17")]))["facts"]
    snapshot = Snapshot(rows)
    result = build_persisted_preview(snapshot, checked, now=NOW)
    assert snapshot.statements[0][0] == "SET TRANSACTION READ ONLY"
    assert snapshot.statements[1][1] == ("finance-test", "finance-test", ["fact-a"])
    assert len(result["conflicts"]) == 1
    assert all(row["conflict_id"] and not row["current_claim_allowed"] for row in result["facts"])
    assert result["evidence"]["input_batch_sha256"] == checked["batch_sha256"]
    assert not result["publishable"]


def test_persisted_review_refuses_different_committed_bytes_and_unbounded_peers():
    checked = validate_batch(batch())
    wrong = validate_batch(batch([fact(value="45")]))["facts"]
    with pytest.raises(FinancePreviewError, match="BATCH_NOT_COMMITTED"):
        build_persisted_preview(Snapshot(wrong), checked, now=NOW)
    with pytest.raises(FinancePreviewError, match="TOO_MANY_RELATED_FACTS"):
        build_persisted_preview(Snapshot(wrong * 1001), checked, now=NOW)


def test_persisted_review_refuses_wrong_database_binding():
    checked = validate_batch(batch())
    snapshot = Snapshot(checked["facts"])
    snapshot.fetchone = lambda: (reader_role("other-profile"), "other-profile")
    with pytest.raises(FinancePreviewError, match="FINANCE_INSTANCE_ACCESS_DENIED"):
        build_persisted_preview(snapshot, checked, now=NOW)
