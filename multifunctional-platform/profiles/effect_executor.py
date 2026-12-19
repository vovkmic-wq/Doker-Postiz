"""One-time executor-side gate for contract-bound C03 effects."""

from __future__ import annotations

import hashlib
from typing import Any, Callable

from recept_http import ReceptOutcomeUnknown


class EffectExecutionError(RuntimeError):
    """The effect was not safely admitted or its durable outcome is unknown."""

    def __init__(self, code: str, effect_id: str):
        super().__init__(code)
        self.code = code
        self.effect_id = effect_id


def begin_planned_effect(*, state_client, issuer_role: str, claim: dict[str, Any],
                         effect_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """S21-side permit issuance from its active claim; the permit is relayed onward.

    The issuer and executor are deliberately separate principals. This function
    only prepares the durable C03 permit and returns it with its exact plan entry;
    the executor service must consume and record it under its own role.
    """
    if getattr(state_client, "role", issuer_role) != issuer_role:
        raise ValueError("EFFECT_ISSUER_ROLE_MISMATCH")
    if not isinstance(claim, dict) or claim.get("state") != "active":
        raise ValueError("EFFECT_CLAIM_INVALID")
    envelope, grant, proof = (claim.get("envelope"), claim.get("grant"), claim.get("proof"))
    if not all(isinstance(value, dict) for value in (envelope, grant, proof)):
        raise ValueError("EFFECT_CLAIM_INVALID")
    if (
        envelope.get("job_id") != grant.get("job_id")
        or envelope.get("operation_id") != grant.get("operation_id")
        or envelope.get("input_hash") != grant.get("input_hash")
        or proof.get("job_id") != grant.get("job_id")
        or proof.get("queue_epoch") != grant.get("queue_epoch")
    ):
        raise ValueError("EFFECT_CLAIM_BINDING_MISMATCH")
    plan = envelope.get("effect_plan")
    if not isinstance(plan, list):
        raise ValueError("EFFECT_PLAN_MISSING")
    matches = [item for item in plan if isinstance(item, dict)
               and item.get("effect_id") == effect_id]
    if len(matches) != 1:
        raise ValueError("EFFECT_PLAN_ENTRY_NOT_UNIQUE")
    entry = matches[0]
    begin_request = {
        "effect_id": entry.get("effect_id"), "kind": entry.get("kind"),
        "step": entry.get("step"), "step_index": entry.get("step_index"),
        "operation_id": entry.get("operation_id"), "input_hash": entry.get("input_hash"),
        "trace_id": envelope.get("trace_id"),
        "grant": {key: grant[key] for key in (
            "resource", "binding_id", "job_id", "queue_epoch", "operation_id",
            "input_hash", "resource_fence") if key in grant},
        "executor_role": entry.get("executor_role"),
        "executor_identity": entry.get("executor_identity"),
    }
    begun = state_client.post("state.begin_effect", begin_request)
    if not isinstance(begun, dict):
        raise ValueError("EFFECT_BEGIN_REPLY_INVALID")
    if begun.get("state") == "spent":
        raise EffectExecutionError("EFFECT_ALREADY_SPENT", effect_id)
    if begun.get("state") != "prepared" or not isinstance(begun.get("permit"), dict):
        raise ValueError("EFFECT_BEGIN_REPLY_INVALID")
    permit = begun["permit"]
    if (permit.get("effect_id") != entry.get("effect_id")
            or permit.get("operation_id") != entry.get("operation_id")
            or permit.get("input_hash") != entry.get("input_hash")
            or permit.get("executor_role") != entry.get("executor_role")
            or permit.get("executor_identity") != entry.get("executor_identity")):
        raise ValueError("EFFECT_PERMIT_BINDING_MISMATCH")
    return permit, entry


def _unknown_outcome(code: str, message: str) -> dict[str, Any]:
    return {
        "state": "unknown",
        "evidence": [],
        "error": {
            "code": code,
            "category": "internal",
            "message": message,
            "recovery": "reconcile",
        },
    }


class EffectExecutor:
    """Consume a durable permit before one effect and persist its exact outcome.

    `state_client` must be authenticated as the plan's executor role. The caller
    supplies the exact task effect_plan entry and owns C04 permit delivery; this helper never issues or renews one.
    It never retries the callback, including when recording the outcome is unknown.
    """

    def __init__(self, *, state_client, executor_role: str, executor_identity: str):
        if not isinstance(executor_role, str) or not executor_role:
            raise ValueError("EFFECT_EXECUTOR_ROLE_INVALID")
        if not isinstance(executor_identity, str) or not executor_identity:
            raise ValueError("EFFECT_EXECUTOR_IDENTITY_INVALID")
        if getattr(state_client, "role", executor_role) != executor_role:
            raise ValueError("EFFECT_CLIENT_ROLE_MISMATCH")
        self.state = state_client
        self.role = executor_role
        self.identity = executor_identity

    def run_once(
        self,
        *,
        permit: dict[str, Any],
        plan_entry: dict[str, Any],
        kind: str,
        step: str,
        step_index: int,
        execute: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        """Consume one permit, invoke `execute` at most once, and record its result.

        The callback returns `{outcome, asset_pin_receipts?}` using the pinned
        CoreEffectOutcome contract. Any exception or malformed result is recorded
        as unknown with no inferred claim that the external effect did not happen.
        """
        if not isinstance(permit, dict) or not isinstance(plan_entry, dict):
            raise ValueError("EFFECT_PERMIT_INVALID")
        effect_id = permit.get("effect_id")
        operation_id = permit.get("operation_id")
        input_hash = permit.get("input_hash")
        if (not isinstance(effect_id, str) or not effect_id
                or not isinstance(operation_id, str) or not operation_id
                or not isinstance(input_hash, str) or len(input_hash) != 64
                or permit.get("executor_role") != self.role
                or permit.get("executor_identity") != self.identity):
            raise ValueError("EFFECT_PERMIT_BINDING_MISMATCH")
        if (
            plan_entry.get("effect_id") != effect_id
            or plan_entry.get("operation_id") != operation_id
            or plan_entry.get("input_hash") != input_hash
            or plan_entry.get("executor_role") != self.role
            or plan_entry.get("executor_identity") != self.identity
            or plan_entry.get("kind") != kind
            or plan_entry.get("step") != step
            or plan_entry.get("step_index") != step_index
        ):
            raise ValueError("EFFECT_PLAN_BINDING_MISMATCH")
        use_request = {
            "permit": permit,
            "kind": kind,
            "step": step,
            "step_index": step_index,
            "operation_id": operation_id,
            "input_hash": input_hash,
        }
        try:
            used = self.state.post("state.use_effect", use_request)
        except ReceptOutcomeUnknown as exc:
            raise EffectExecutionError("EFFECT_USE_OUTCOME_UNKNOWN", effect_id) from exc
        if not isinstance(used, dict) or used.get("state") != "granted_once":
            raise EffectExecutionError("EFFECT_NOT_GRANTED_ONCE", effect_id)

        try:
            produced = execute()
        except Exception:
            produced = {"outcome": _unknown_outcome(
                "EXECUTOR_OUTCOME_UNKNOWN", "The external operation result could not be confirmed.")}
        if (not isinstance(produced, dict) or not isinstance(produced.get("outcome"), dict)
                or set(produced) - {"outcome", "asset_pin_receipts"}):
            produced = {"outcome": _unknown_outcome(
                "EXECUTOR_RESULT_INVALID", "The executor returned no valid outcome record.")}

        result_id = "result-" + hashlib.sha256(effect_id.encode("utf-8")).hexdigest()[:40]
        record_request = {
            "effect_id": effect_id,
            "operation_id": operation_id,
            "input_hash": input_hash,
            "result_id": result_id,
            "outcome": produced["outcome"],
        }
        if "asset_pin_receipts" in produced:
            record_request["asset_pin_receipts"] = produced["asset_pin_receipts"]
        try:
            return self.state.post("state.record_effect", record_request)
        except Exception as exc:
            raise EffectExecutionError("EFFECT_RECORD_OUTCOME_UNKNOWN", effect_id) from exc

    def run_inspected_effect_once(
        self,
        *,
        permit: dict[str, Any],
        grant: dict[str, Any],
        execute: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        """S23 entrypoint: inspect the prepared C03 effect before consuming it."""
        if not isinstance(permit, dict) or not isinstance(grant, dict):
            raise ValueError("EFFECT_HANDOFF_INVALID")
        effect_id = permit.get("effect_id")
        operation_id = permit.get("operation_id")
        if not isinstance(effect_id, str) or not isinstance(operation_id, str):
            raise ValueError("EFFECT_PERMIT_INVALID")
        inspected = self.state.post(
            "state.inspect_effect", {"effect_id": effect_id, "operation_id": operation_id}
        )
        if not isinstance(inspected, dict) or inspected.get("state") != "found":
            raise ValueError("EFFECT_INSPECTION_UNAVAILABLE")
        effect = inspected.get("effect")
        if not isinstance(effect, dict) or effect.get("state") != "prepared":
            raise EffectExecutionError("EFFECT_NOT_PREPARED", effect_id)
        if (
            effect.get("effect_id") != effect_id
            or effect.get("operation_id") != operation_id
            or effect.get("input_hash") != permit.get("input_hash")
            or effect.get("executor_role") != self.role
            or effect.get("executor_role") != permit.get("executor_role")
            or effect.get("executor_identity") != self.identity
            or effect.get("executor_identity") != permit.get("executor_identity")
            or effect.get("grant_binding_id") != grant.get("binding_id")
            or effect.get("resource") != grant.get("resource")
            or effect.get("resource_fence") != grant.get("resource_fence")
        ):
            raise ValueError("EFFECT_INSPECTION_BINDING_MISMATCH")
        plan_entry = {
            "effect_id": effect["effect_id"], "kind": effect["kind"],
            "step": effect["step"], "step_index": effect["step_index"],
            "operation_id": effect["operation_id"], "input_hash": effect["input_hash"],
            "executor_role": effect["executor_role"],
            "executor_identity": effect["executor_identity"],
        }
        return self.run_once(
            permit=permit, plan_entry=plan_entry, kind=effect["kind"],
            step=effect["step"], step_index=effect["step_index"], execute=execute,
        )
