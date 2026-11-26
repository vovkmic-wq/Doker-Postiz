"""Synthetic checks for the one-time C03 executor gate."""

import pytest
import httpx

from effect_executor import EffectExecutionError, EffectExecutor
from recept_http import ReceptHTTPClient, ReceptOutcomeUnknown


def plan_entry():
    return {
        "effect_id": "effect-executor-1", "kind": "publish_send",
        "step": "max_send", "step_index": 0,
        "operation_id": "step-executor-1", "input_hash": "a" * 64,
        "executor_role": "S23", "executor_identity": "max-browser-test",
    }


def permit():
    return {
        "effect_id": "effect-executor-1",
        "operation_id": "step-executor-1",
        "input_hash": "a" * 64,
        "grant_binding_id": "binding-executor-1",
        "resource_fence": 3,
        "executor_role": "S23",
        "executor_identity": "max-browser-test",
        "permit_token": "A" * 43,
        "not_after": "2026-11-26T12:00:30Z",
    }


class FakeStateClient:
    role = "S23"

    def __init__(self, *, use_reply=None, fail_use=False, fail_record=False):
        self.calls = []
        self.use_reply = use_reply or {"state": "granted_once", "effect_id": permit()["effect_id"],
                                       "consumed_at": "2026-11-26T12:00:01Z"}
        self.fail_use = fail_use
        self.fail_record = fail_record

    def post(self, operation, payload):
        self.calls.append((operation, payload))
        if operation == "state.use_effect" and self.fail_use:
            raise ReceptOutcomeUnknown(operation)
        if operation == "state.use_effect":
            return self.use_reply
        if operation == "state.record_effect" and self.fail_record:
            raise ReceptOutcomeUnknown(operation)
        return {"state": "applied", "effect": {"state": "recorded"},
                "audit_id": "audit-effect-test"}


def test_effect_executor_consumes_then_executes_once_then_records_exact_result():
    client = FakeStateClient()
    executor = EffectExecutor(state_client=client, executor_role="S23",
                              executor_identity="max-browser-test")
    invoked = []
    outcome = {"state": "succeeded", "evidence": [{
        "asset_id": "asset-result-1", "revision": 1, "sha256": "b" * 64}]}
    result = executor.run_once(
        permit=permit(), plan_entry=plan_entry(), kind="publish_send", step="max_send", step_index=0,
        execute=lambda: (invoked.append("send") or {"outcome": outcome,
                                                       "asset_pin_receipts": [{"synthetic": True}]}),
    )
    assert result["state"] == "applied"
    assert invoked == ["send"]
    assert [call[0] for call in client.calls] == ["state.use_effect", "state.record_effect"]
    record = client.calls[1][1]
    assert record["outcome"] == outcome
    assert record["asset_pin_receipts"] == [{"synthetic": True}]
    assert record["result_id"].startswith("result-")


def test_effect_executor_never_calls_effect_when_use_outcome_is_unknown():
    client = FakeStateClient(fail_use=True)
    executor = EffectExecutor(state_client=client, executor_role="S23",
                              executor_identity="max-browser-test")
    invoked = []
    with pytest.raises(EffectExecutionError, match="EFFECT_USE_OUTCOME_UNKNOWN"):
        executor.run_once(permit=permit(), plan_entry=plan_entry(), kind="publish_send", step="max_send",
                          step_index=0, execute=lambda: invoked.append("send"))
    assert invoked == []
    assert [call[0] for call in client.calls] == ["state.use_effect"]


def test_effect_executor_rejects_spent_permit_without_calling_effect():
    client = FakeStateClient(use_reply={"state": "spent"})
    executor = EffectExecutor(state_client=client, executor_role="S23",
                              executor_identity="max-browser-test")
    invoked = []
    with pytest.raises(EffectExecutionError, match="EFFECT_NOT_GRANTED_ONCE"):
        executor.run_once(permit=permit(), plan_entry=plan_entry(), kind="publish_send", step="max_send",
                          step_index=0, execute=lambda: invoked.append("send"))
    assert invoked == []
    assert [call[0] for call in client.calls] == ["state.use_effect"]


def test_effect_executor_records_unknown_after_callback_failure_and_never_retries():
    client = FakeStateClient()
    executor = EffectExecutor(state_client=client, executor_role="S23",
                              executor_identity="max-browser-test")
    invoked = []

    def uncertain_send():
        invoked.append("send")
        raise TimeoutError("synthetic lost response")

    result = executor.run_once(permit=permit(), plan_entry=plan_entry(), kind="publish_send", step="max_send",
                               step_index=0, execute=uncertain_send)
    assert result["state"] == "applied"
    assert invoked == ["send"]
    assert client.calls[1][1]["outcome"]["state"] == "unknown"
    assert client.calls[1][1]["outcome"]["error"]["recovery"] == "reconcile"


def test_effect_executor_stops_when_recording_result_is_unknown():
    client = FakeStateClient(fail_record=True)
    executor = EffectExecutor(state_client=client, executor_role="S23",
                              executor_identity="max-browser-test")
    invoked = []
    with pytest.raises(EffectExecutionError, match="EFFECT_RECORD_OUTCOME_UNKNOWN"):
        executor.run_once(permit=permit(), plan_entry=plan_entry(), kind="publish_send", step="max_send", step_index=0,
                          execute=lambda: (invoked.append("send") or {"outcome": {
                              "state": "unknown", "evidence": [], "error": {
                                  "code": "HTTP_TIMEOUT", "category": "timeout",
                                  "message": "No response.", "recovery": "reconcile"}}}))
    assert invoked == ["send"]
    assert [call[0] for call in client.calls] == ["state.use_effect", "state.record_effect"]


def test_effect_executor_rejects_permit_for_another_identity_before_network():
    client = FakeStateClient()
    executor = EffectExecutor(state_client=client, executor_role="S23",
                              executor_identity="max-browser-test")
    with pytest.raises(ValueError, match="EFFECT_PERMIT_BINDING_MISMATCH"):
        executor.run_once(permit={**permit(), "executor_identity": "other-browser"},
                          plan_entry=plan_entry(), kind="publish_send", step="max_send", step_index=0,
                          execute=lambda: {"outcome": {}})
    assert client.calls == []


def test_effect_executor_uses_pinned_role_client_and_schema_checked_s03_routes():
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path == "/v1/state-store/use-effect":
            return httpx.Response(200, json={
                "state": "granted_once", "effect_id": "effect-executor-1",
                "consumed_at": "2026-11-26T12:00:01Z"}, request=request)
        assert request.url.path == "/v1/state-store/record-effect"
        return httpx.Response(200, json={
            "state": "applied", "audit_id": "audit-effect-client-test",
            "effect": {
                "state": "recorded", "effect_id": "effect-executor-1",
                "kind": "publish_send", "operation_id": "step-executor-1",
                "input_hash": "a" * 64,
                "outcome": {"state": "unknown", "evidence": [], "error": {
                    "code": "EXECUTOR_OUTCOME_UNKNOWN", "category": "internal",
                    "message": "The external operation result could not be confirmed.",
                    "recovery": "reconcile"}},
                "recorded_at": "2026-11-26T12:00:02Z", "job_id": "job-executor-1",
                "step": "max_send", "step_index": 0,
                "resource": {"kind": "recipe", "id": "recipe-executor-1"},
                "grant_binding_id": "binding-executor-1", "resource_fence": 3,
            }}, request=request)

    client = ReceptHTTPClient(
        role="S23", services={"state-store": "http://state-store:8000"},
        tokens={"max-browser": "synthetic-max-browser-token"},
        client=httpx.Client(transport=httpx.MockTransport(respond)),
    )
    executor = EffectExecutor(state_client=client, executor_role="S23",
                              executor_identity="max-browser-test")
    try:
        result = executor.run_once(
            permit=permit(), plan_entry=plan_entry(), kind="publish_send", step="max_send", step_index=0,
            execute=lambda: {"outcome": {"state": "unknown", "evidence": [], "error": {
                "code": "EXECUTOR_OUTCOME_UNKNOWN", "category": "internal",
                "message": "The external operation result could not be confirmed.",
                "recovery": "reconcile"}}},
        )
    finally:
        client.close()
    assert result["state"] == "applied"
    assert [request.url.path for request in requests] == [
        "/v1/state-store/use-effect", "/v1/state-store/record-effect"]
    assert all(request.headers["X-Recept-Contract-SHA256"]
               == "9f87e76b95577d402938e1b152065d4266a4dd3aa6a97a25fb1509d128db7657"
               for request in requests)


def test_effect_executor_rejects_plan_mismatch_before_network():
    client = FakeStateClient()
    executor = EffectExecutor(state_client=client, executor_role="S23",
                              executor_identity="max-browser-test")
    with pytest.raises(ValueError, match="EFFECT_PLAN_BINDING_MISMATCH"):
        executor.run_once(permit=permit(), plan_entry={**plan_entry(), "step_index": 1},
                          kind="publish_send", step="max_send", step_index=0,
                          execute=lambda: {"outcome": {}})
    assert client.calls == []
