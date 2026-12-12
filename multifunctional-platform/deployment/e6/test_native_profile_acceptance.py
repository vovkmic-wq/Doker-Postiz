import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from native_profile_acceptance import (
    load_expected_finance,
    load_expected_schedule,
    verify_expected_finance,
    verify_expected_schedule,
)


def test_native_finance_checks_exact_events_historical_values_and_withdrawal(tmp_path):
    events = [
        {"event_id": f"event-{index}", "title": f"Release {index}",
         "url": f"https://example.invalid/{index}", "source_id": "fixture",
         "event_at": "2026-12-05T00:00:00+00:00"}
        for index in (1, 2)
    ]
    facts = {"body": "2026-12-05: USD 77.1000", "evidence_sha256": "a" * 64,
             "fact_count": 1, "conflict_count": 0}
    expected = {"schema": "E6NativeFinanceExpectation/v1", "instance_id": "e56-finance",
                "events": events, "facts_state": "historical_review", "facts": facts}
    path = tmp_path / "finance.json"
    path.write_text(json.dumps(expected), encoding="utf-8")
    loaded = load_expected_finance(path, "e56-finance", False)
    verify_expected_finance(loaded, {**expected, "events": events[::-1]})
    for changed in (
        {"events": [events[0], events[0]]},
        {"events": [events[0], {**events[1], "source_id": "wrong-source"}]},
        {"facts": {**facts, "body": "2026-12-06: USD 77.1000"}},
        {"facts": {**facts, "evidence_sha256": "b" * 64}},
    ):
        with pytest.raises(ValueError, match="NATIVE_FINANCE_EXPECTATION_MISMATCH"):
            verify_expected_finance(loaded, {**expected, **changed})
    with pytest.raises(ValueError, match="NATIVE_FINANCE_EXPECTATION_INVALID"):
        load_expected_finance(path, "e56-finance", True)

    dynamic_facts = {key: value for key, value in facts.items() if key != "evidence_sha256"}
    path.write_text(json.dumps({**expected, "facts": dynamic_facts}), encoding="utf-8")
    loaded = load_expected_finance(path, "e56-finance", False)
    verify_expected_finance(loaded, expected)
    verify_expected_finance(loaded, {**expected, "facts": {**facts, "evidence_sha256": "b" * 64}})
    with pytest.raises(ValueError, match="NATIVE_FINANCE_EXPECTATION_MISMATCH"):
        verify_expected_finance(loaded, {**expected, "facts": dynamic_facts})

    withdrawn = {**expected, "facts_state": "rights_review", "facts": None}
    path.write_text(json.dumps(withdrawn), encoding="utf-8")
    loaded = load_expected_finance(path, "e56-finance", True)
    verify_expected_finance(loaded, withdrawn)
    with pytest.raises(ValueError, match="NATIVE_FINANCE_EXPECTATION_MISMATCH"):
        verify_expected_finance(loaded, {**withdrawn, "facts": facts})


def expected_schedule():
    return {
        "schema": "E5NativeScheduleExpectation/v1",
        "instance_id": "e56-recipes",
        "recipe_id": "recipe-s10-42",
        "recipe_revision": 3,
        "reserve_id": "reserve-s20-42",
        "slot_ids": ["slot-max-42", "slot-telegram-42"],
        "slot_targets": [
            {"slot_id": "slot-max-42", "platform": "max", "target_id": "synthetic-max"},
            {"slot_id": "slot-telegram-42", "platform": "telegram", "target_id": "synthetic-telegram"},
        ],
        "snapshot_sha256": "a" * 64,
        "seed_kind": "approved-s10-c05",
    }


def test_native_readback_requires_exact_s10_s20_ids_and_revision(tmp_path):
    source = expected_schedule()
    receipt = tmp_path / "expected.json"
    receipt.write_text(json.dumps(source), encoding="utf-8")
    receipt.chmod(0o400)
    loaded = load_expected_schedule(receipt, "e56-recipes")
    slots = [
        {"slot_id": target["slot_id"], "logical_id": source["recipe_id"], "targets": [{
            "platform": target["platform"], "target_id": target["target_id"],
        }]}
        for target in source["slot_targets"]
    ]
    reserves = [{
        "reserve_id": source["reserve_id"], "recipe_id": source["recipe_id"],
        "recipe_revision": source["recipe_revision"],
    }]

    verify_expected_schedule(loaded, slots, reserves)
    altered_slot = [{**slots[0], "slot_id": "stale-slot"}, slots[1]]
    with pytest.raises(ValueError, match="NATIVE_SCHEDULE_EXPECTATION_MISMATCH"):
        verify_expected_schedule(loaded, altered_slot, reserves)
    swapped_targets = [
        {**slots[0], "targets": [slots[1]["targets"][0]]},
        {**slots[1], "targets": [slots[0]["targets"][0]]},
    ]
    with pytest.raises(ValueError, match="NATIVE_SCHEDULE_EXPECTATION_MISMATCH"):
        verify_expected_schedule(loaded, swapped_targets, reserves)
    coalesced_targets = [
        {**slots[0], "targets": slots[0]["targets"] + slots[1]["targets"]},
        {**slots[1], "targets": []},
    ]
    with pytest.raises(ValueError, match="NATIVE_SCHEDULE_EXPECTATION_MISMATCH"):
        verify_expected_schedule(loaded, coalesced_targets, reserves)
    with pytest.raises(ValueError, match="NATIVE_SCHEDULE_EXPECTATION_MISMATCH"):
        verify_expected_schedule(loaded, slots, [{**reserves[0], "recipe_revision": 2}])


def test_native_readback_rejects_duplicate_keys_and_foreign_instance(tmp_path):
    receipt = tmp_path / "expected.json"
    receipt.write_text('{"schema":"E5NativeScheduleExpectation/v1","schema":"bad"}', encoding="utf-8")
    with pytest.raises(ValueError, match="NATIVE_SCHEDULE_EXPECTATION_INVALID"):
        load_expected_schedule(receipt, "e56-recipes")

    receipt.write_text(json.dumps(expected_schedule()), encoding="utf-8")
    with pytest.raises(ValueError, match="NATIVE_SCHEDULE_EXPECTATION_INVALID"):
        load_expected_schedule(receipt, "e56-finance")

    malformed = expected_schedule()
    malformed["recipe_revision"] = True
    receipt.write_text(json.dumps(malformed), encoding="utf-8")
    with pytest.raises(ValueError, match="NATIVE_SCHEDULE_EXPECTATION_INVALID"):
        load_expected_schedule(receipt, "e56-recipes")
