"""Resolve a recipe instance's preparation policy without reserving slots or jobs."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from recipe_task_contract import _validator


def check_contract(name: str, value: dict) -> None:
    if next(_validator(name).iter_errors(value), None) is not None:
        raise ValueError(f"invalid recipe policy: {name}")


def resolve_plan(profile: dict) -> dict:
    """Read missing settings as defaults without changing the stored profile revision."""
    if profile["profile"] != "recipes":
        raise ValueError("recipe plan requires a recipes profile")
    raw = profile["profile_options"].get("editorial_plan", {})
    if not isinstance(raw, dict) or raw.keys() - {
        "daily_recipes", "reserve", "holidays", "reader_requests_enabled"
    }:
        raise ValueError("unknown recipe plan settings")
    daily = raw.get("daily_recipes", 24)
    readers = raw.get("reader_requests_enabled", True)
    if type(daily) is not int or not 1 <= daily <= 24 or type(readers) is not bool:
        raise ValueError("invalid daily recipe or reader plan")
    reserve = raw.get("reserve", {})
    holidays = raw.get("holidays", {})
    if not isinstance(reserve, dict) or "policy" in reserve or not isinstance(holidays, dict):
        raise ValueError("invalid recipe reserve or holidays")
    reserve = {"target": 48, "refill_at": 24, "maximum": 72,
               "parallel_preparation_limit": profile["budgets"]["max_parallel_preparations"],
               "cuisines": [], "categories": [], **reserve}
    holiday = {"preparation_lead_days": 14, "publication_lead_days": 7, "events": [], **holidays}
    plan = {"daily_recipes": daily, "reader_requests_enabled": readers, "reserve": reserve,
            "holidays": holiday, "reader_logical_limit": daily // 10 if readers else 0}
    digest = hashlib.sha256(json.dumps(plan, ensure_ascii=False, separators=(",", ":"),
                                       sort_keys=True, allow_nan=False).encode()).hexdigest()
    reserve["policy"] = {"policy_id": "recipe-reserve", "version": "1", "sha256": digest}
    check_contract("PrepReservePolicy", reserve)
    check_contract("PrepHolidayPolicy", holiday)
    if not (reserve["refill_at"] <= reserve["target"] <= reserve["maximum"]
            and reserve["parallel_preparation_limit"] <= min(
                reserve["maximum"], profile["budgets"]["max_parallel_preparations"])):
        raise ValueError("inconsistent recipe reserve limits")
    if holiday["preparation_lead_days"] < holiday["publication_lead_days"]:
        raise ValueError("holiday preparation must precede publication")
    ids = [event["event_id"] for event in holiday["events"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate recipe calendar event id")
    return plan


def reserve_preview(profile: dict, counts: dict) -> dict:
    """Report capacity only, preserving uncertainty and in-flight preparation slots."""
    plan = resolve_plan(profile)
    check_contract("PrepReserveCounts", counts)
    limits = plan["reserve"]
    occupied = counts["ready"] + counts["preparing"] + counts["assigned"] + counts["unknown"]
    capacity = min(limits["maximum"] - occupied, limits["parallel_preparation_limit"] - counts["preparing"],
                   limits["target"] - counts["ready"] - counts["preparing"])
    return {"instance_id": profile["instance_id"], "plan": plan, "counts": counts,
            "available_preparations": max(0, capacity) if counts["ready"] <= limits["refill_at"] else 0}


if __name__ == "__main__":
    from validate_profiles import validate_profile

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("counts", type=Path)
    args = parser.parse_args()
    profile = json.loads(args.profile.read_bytes())
    validate_profile(profile)
    print(json.dumps(reserve_preview(profile, json.loads(args.counts.read_bytes())), ensure_ascii=False))
