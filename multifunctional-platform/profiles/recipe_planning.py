"""Deterministic single-recipe reserve and calendar mutations for C03."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from recipe_task_contract import _validator


class PlanningError(ValueError):
    pass


def need(value, code):
    if not value:
        raise PlanningError(code)


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def reserve_key(recipe_id):
    return "reserve-" + hashlib.sha256(recipe_id.encode()).hexdigest()[:40]


def ready_record(snapshot):
    revision = snapshot["recipe_revision"]
    evidence = [
        snapshot["sealed_snapshot"],
        *snapshot["rights_evidence"],
        snapshot["conversion_evidence"],
        snapshot["review_report"],
        snapshot["opening_photo"],
        *snapshot["media_evidence"],
    ]
    unique = []
    for ref in evidence:
        if ref not in unique:
            unique.append(ref)
    record = {
        "reserve_id": reserve_key(revision["recipe_id"]),
        "recipe_id": revision["recipe_id"],
        "recipe_revision": revision["revision"],
        "snapshot_hash": snapshot["sealed_snapshot"]["sha256"],
        "policy_hash": snapshot["policy"]["sha256"],
        "state": "ready",
        "evidence": unique,
        "ready_at": snapshot["not_before"],
        "expires_at": snapshot["expires_at"],
    }
    need(_validator("CoreReserveRecord").is_valid(record), "RESERVE_RECORD_INVALID")
    return record


def changes_for_task(task, reserve_entry=None):
    """Return a single atomic reservation. Special-purpose candidates require their own ledger."""
    kind = task["task_type"]
    need(kind in {"refill-reserve", "plan"}, "TASK_UNSUPPORTED")
    reserve_task = kind == "refill-reserve"
    p = task["payload"]
    schema = "PrepReserveInput" if reserve_task else "PrepPlanInput"
    need(_validator(schema).is_valid(p), "PLAN_INPUT_INVALID")
    ready = p["ready" if reserve_task else "ready_recipes"]
    need(len(ready) == 1, "SINGLE_READY_SNAPSHOT_REQUIRED")
    snap = ready[0]
    item = ready_record(snap)
    need(task.get("recipe_id", item["recipe_id"]) == item["recipe_id"], "RECIPE_ID_MISMATCH")
    need(not ({"reader_request_id", "event_id"} & snap.keys()), "SPECIAL_QUOTA_REQUIRED")
    need(
        instant(item["ready_at"]) <= instant(p["as_of"]) < instant(item["expires_at"]),
        "SNAPSHOT_INELIGIBLE",
    )
    if reserve_task:
        limits = p["limits"]
        need(
            snap["policy"] == limits["policy"]
            and p["reserve_id"] == item["reserve_id"]
            and p["expected_revision"] == 0
            and not p["available_sources"],
            "RESERVE_POLICY_MISMATCH",
        )
        need(
            limits["refill_at"] <= limits["target"] <= limits["maximum"], "RESERVE_POLICY_MISMATCH"
        )
        counts = p["counts"]
        need(
            (not limits["cuisines"] or snap["cuisine"] in limits["cuisines"])
            and (not limits["categories"] or snap["category"] in limits["categories"]),
            "RESERVE_FILTER_MISMATCH",
        )
        need(
            counts["ready"] < limits["target"]
            and counts["ready"] <= limits["refill_at"]
            and sum(counts[k] for k in ("ready", "assigned", "preparing", "unknown"))
            < limits["maximum"],
            "RESERVE_FULL",
        )
        return [
            {"kind": "reserve", "id": item["reserve_id"], "expected_revision": 0, "record": item}
        ]
    need(reserve_entry and reserve_entry["record"] == item, "RESERVE_NOT_READY")
    need(not p["global_paused"] and snap["policy"] == p["policy"], "PLAN_PAUSED_OR_POLICY_CHANGED")
    need(not p["ad_candidates"], "AD_QUOTA_REQUIRED")
    need(len({w["target"]["platform"] for w in p["target_windows"]}) == 2, "TARGET_WINDOW_INVALID")
    windows = [w for w in p["target_windows"] if w["target"] in snap["ready_for"]]
    need(
        windows and all(not w["paused"] and not w["unknown_operations"] for w in windows),
        "TARGET_PAUSED_OR_UNKNOWN",
    )
    targets = [w["target"] for w in windows]
    gap = timedelta(seconds=p["min_recipe_gap_seconds"])
    when = instant(p["as_of"]) + gap
    for w in windows:
        if "last_verified_recipe_at" in w:
            when = max(when, instant(w["last_verified_recipe_at"]) + gap)
    day = p["plan_day"]
    zone = ZoneInfo(p["timezone"])
    day_start = datetime.combine(date.fromisoformat(day), time(), zone).astimezone(timezone.utc)
    when = max(when, day_start)
    used = set()
    for slot in p["existing_reservations"]:
        if slot["publication_type"] != "recipe" or slot["state"] == "cancelled":
            continue
        need(slot["logical_id"] != item["recipe_id"], "RECIPE_ALREADY_RESERVED")
        if slot["local_day"] == day:
            used.add(slot["logical_id"])
        if slot["target"] in targets:
            need(slot["state"] not in {"unknown", "sending"}, "TARGET_PAUSED_OR_UNKNOWN")
            when = max(when, instant(slot["schedule_at"]) + gap)
    need(len(used) < p["logical_recipe_plan"], "RECIPE_DAY_FULL")
    need(
        when.astimezone(zone).date().isoformat() == day and when < instant(item["expires_at"]),
        "NO_ELIGIBLE_SLOT",
    )
    slot_id = (
        "slot-"
        + hashlib.sha256((p["calendar_id"] + ":" + item["recipe_id"]).encode()).hexdigest()[:40]
    )
    slot = {
        "slot_id": slot_id,
        "snapshot_hash": item["snapshot_hash"],
        "logical_id": item["recipe_id"],
        "publication_type": "recipe",
        "schedule_at": when.isoformat().replace("+00:00", "Z"),
        "timezone": p["timezone"],
        "targets": targets,
        "state": "reserved",
        "policy_hash": item["policy_hash"],
        "evidence": item["evidence"],
    }
    changes = [
        {
            "kind": "reserve",
            "id": item["reserve_id"],
            "expected_revision": reserve_entry["revision"],
            "record": {**item, "state": "reserved"},
        }
    ]
    for target in targets:
        target_slot = tagged("slot-", [slot_id, target])
        changes.append(
            {
                "kind": "slot",
                "id": target_slot,
                "expected_revision": 0,
                "record": {**slot, "slot_id": target_slot, "targets": [target]},
            }
        )
    return changes


def tagged(prefix, basis):
    raw = json.dumps(basis, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return prefix + hashlib.sha256(raw).hexdigest()[:40]


def planning_command_id(task):
    return tagged(
        "cmd-plan-", {k: task[k] for k in ("job_id", "operation_id", "input_hash", "workflow_id")}
    )


def continuation(task, *, command=None, available_at=None):
    """Return the sole internal follow-up allowed by this no-send preparation route."""
    command = command or planning_command_id(task)
    suffix = tagged("", {"command_id": command, "task_type": "advance-workflow"})
    payload = {
        "workflow_id": task["workflow_id"],
        "predecessor_job_id": task["job_id"],
        "predecessor_operation_id": task["operation_id"],
        "predecessor_input_hash": task["input_hash"],
        "predecessor_commit_id": command,
    }
    ident = {
        "contract_version": "1",
        "task_type": "advance-workflow",
        "payload": payload,
        "policy_version": task["policy_version"],
        "workflow_id": task["workflow_id"],
    }
    if "recipe_id" in task:
        ident["recipe_id"] = task["recipe_id"]
    raw = json.dumps(ident, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return {
        "event_id": "event-plan-" + suffix,
        "idempotency_key": "advance-plan-" + suffix,
        "resource": {"kind": "workflow", "id": task["workflow_id"]},
        "priority": 5,
        "available_at": available_at if available_at is not None else task["payload"]["as_of"],
        "envelope": {
            **ident,
            "job_id": "job-plan-" + suffix,
            "operation_id": "op-plan-" + suffix,
            "trace_id": task["trace_id"],
            "input_hash": hashlib.sha256(raw).hexdigest(),
        },
    }


def planning_result(task):
    """Build the unique supported C09/C10 completion tied to the exact committed continuation."""
    p = task["payload"]
    audit_id = tagged("audit-plan-", planning_command_id(task))
    common = {
        "revision": p["expected_revision"] + 1,
        "audit_id": audit_id,
        "outbox_ids": [continuation(task)["event_id"]],
    }
    if task["task_type"] == "refill-reserve":
        changes_for_task(task)
        counts = {**p["counts"], "ready": p["counts"]["ready"] + 1}
        result = {
            **common,
            "reserve_id": p["reserve_id"],
            "counts": counts,
            "deficit": max(0, p["limits"]["target"] - counts["ready"]),
            "ready_recipes": [p["ready"][0]["recipe_revision"]],
            "refill_jobs": [],
            "exclusions": [],
        }
        schema = "PrepReserveOutput"
    else:
        snapshot = p["ready_recipes"][0]
        changes = changes_for_task(task, {"record": ready_record(snapshot), "revision": 1})
        slots = [
            {
                "slot_id": slot["slot_id"],
                "logical_id": slot["logical_id"],
                "target": dst,
                "schedule_at": slot["schedule_at"],
                "timezone": p["timezone"],
                "local_day": p["plan_day"],
                "reservation_id": slot["slot_id"],
                "snapshot": snapshot["sealed_snapshot"],
                "policy": p["policy"],
                "state": "reserved",
                "quota_ids": [],
                "publication_type": "recipe",
                "recipe_revision": snapshot["recipe_revision"],
            }
            for c in changes[1:]
            for slot in [c["record"]]
            for dst in slot["targets"]
        ]
        result = {
            **common,
            "calendar_id": p["calendar_id"],
            "plan_day": p["plan_day"],
            "timezone": p["timezone"],
            "logical_recipe_count": 1,
            "logical_reader_count": 0,
            "ad_quota_count": 0,
            "slots": slots,
            "unplanned": [],
            "ledger_ids": [],
        }
        schema = "PrepPlanOutput"
    need(_validator(schema).is_valid(result), "PLAN_RESULT_INVALID")
    return result
