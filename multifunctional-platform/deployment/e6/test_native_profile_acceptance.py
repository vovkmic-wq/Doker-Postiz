import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from native_profile_acceptance import load_expected_schedule, verify_expected_schedule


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
