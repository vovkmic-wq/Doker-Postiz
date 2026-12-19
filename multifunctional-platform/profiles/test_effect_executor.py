"""Synthetic checks for the one-time C03 executor gate."""

import pytest
import httpx

from effect_executor import EffectExecutionError, EffectExecutor, begin_planned_effect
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

    def __init__(self, *, use_reply=None, begin_reply=None, effect_view=None,
                 fail_use=False, fail_begin=False, fail_record=False):
        self.calls = []
        self.use_reply = use_reply or {"state": "granted_once", "effect_id": permit()["effect_id"],
                                       "consumed_at": "2026-11-26T12:00:01Z"}
        self.begin_reply = begin_reply or {"state": "prepared", "permit": permit()}
        self.effect_view = effect_view or prepared_effect_view()
        self.fail_begin = fail_begin
        self.fail_use = fail_use
        self.fail_record = fail_record

    def post(self, operation, payload):
        self.calls.append((operation, payload))
        if operation == "state.begin_effect" and self.fail_begin:
            raise ReceptOutcomeUnknown(operation)
        if operation == "state.begin_effect":
            return self.begin_reply
        if operation == "state.inspect_effect":
            return {"state": "found", "effect": self.effect_view}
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


def test_s21_issues_and_s23_consumes_exact_plan_permit_over_pinned_clients():
    issuer_requests = []
    executor_requests = []

    def issuer_respond(request):
        issuer_requests.append(request)
        assert request.url.path == "/v1/state-store/begin-effect"
        return httpx.Response(200, json={"state": "prepared", "permit": permit()},
                              request=request)

    def executor_respond(request):
        executor_requests.append(request)
        if request.url.path == "/v1/state-store/inspect-effect":
            return httpx.Response(200, json={"state": "found", "effect": prepared_effect_view()},
                                  request=request)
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

    issuer = ReceptHTTPClient(
        role="S21", services={"state-store": "http://state-store:8000"},
        tokens={"publisher": "synthetic-publisher-token"},
        client=httpx.Client(transport=httpx.MockTransport(issuer_respond)),
    )
    executor_client = ReceptHTTPClient(
        role="S23", services={"state-store": "http://state-store:8000"},
        tokens={"max-browser": "synthetic-max-browser-token"},
        client=httpx.Client(transport=httpx.MockTransport(executor_respond)),
    )
    executor = EffectExecutor(state_client=executor_client, executor_role="S23",
                              executor_identity="max-browser-test")
    try:
        one_time_permit, entry = begin_planned_effect(
            state_client=issuer, issuer_role="S21", claim=active_claim(),
            effect_id="effect-executor-1")
        result = executor.run_inspected_effect_once(
            permit=one_time_permit, grant=active_claim()["grant"],
            execute=lambda: {"outcome": {"state": "unknown", "evidence": [], "error": {
                "code": "EXECUTOR_OUTCOME_UNKNOWN", "category": "internal",
                "message": "The external operation result could not be confirmed.",
                "recovery": "reconcile"}}},
        )
    finally:
        issuer.close()
        executor_client.close()
    assert result["state"] == "applied"
    assert [request.url.path for request in issuer_requests] == [
        "/v1/state-store/begin-effect"]
    assert [request.url.path for request in executor_requests] == [
        "/v1/state-store/inspect-effect", "/v1/state-store/use-effect",
        "/v1/state-store/record-effect"]
    expected_contract = "908e707339326297f98cfa92bd94468536afebf163a1b04cdf71cd37c48e65e9"
    assert all(request.headers["X-Recept-Contract-SHA256"] == expected_contract
               for request in issuer_requests + executor_requests)


def test_effect_executor_rejects_plan_mismatch_before_network():
    client = FakeStateClient()
    executor = EffectExecutor(state_client=client, executor_role="S23",
                              executor_identity="max-browser-test")
    with pytest.raises(ValueError, match="EFFECT_PLAN_BINDING_MISMATCH"):
        executor.run_once(permit=permit(), plan_entry={**plan_entry(), "step_index": 1},
                          kind="publish_send", step="max_send", step_index=0,
                          execute=lambda: {"outcome": {}})
    assert client.calls == []


def prepared_effect_view():
    return {
        "state": "prepared", "effect_id": "effect-executor-1",
        "kind": "publish_send", "operation_id": "step-executor-1",
        "input_hash": "a" * 64, "executor_role": "S23",
        "executor_identity": "max-browser-test", "created_at": "2026-11-26T12:00:00Z",
        "not_after": "2026-11-26T12:00:30Z", "job_id": "job-effect-1",
        "step": "max_send", "step_index": 0,
        "resource": {"kind": "recipe", "id": "recipe-effect-1"},
        "grant_binding_id": "binding-executor-1", "resource_fence": 3,
    }


def active_claim():
    return {
        "state": "active",
        "envelope": {
            "job_id": "job-effect-1", "operation_id": "parent-op-1",
            "input_hash": "c" * 64, "trace_id": "trace-effect-1",
            "effect_plan": [plan_entry()],
        },
        "grant": {
            "resource": {"kind": "recipe", "id": "recipe-effect-1"},
            "binding_id": "binding-executor-1", "job_id": "job-effect-1",
            "queue_epoch": 2, "operation_id": "parent-op-1",
            "input_hash": "c" * 64, "worker_id": "publisher-worker-test",
            "resource_fence": 3, "not_after": "2026-11-26T12:00:30Z",
        },
        "proof": {"job_id": "job-effect-1", "queue_epoch": 2,
                  "claim_token": "B" * 43, "expected_revision": 1},
    }


class FakeIssuerClient:
    role = "S21"

    def __init__(self, *, reply=None, unknown=False):
        self.calls = []
        self.reply = reply or {"state": "prepared", "permit": permit()}
        self.unknown = unknown

    def post(self, operation, payload):
        self.calls.append((operation, payload))
        if self.unknown:
            raise ReceptOutcomeUnknown(operation)
        return self.reply


def test_begin_planned_effect_builds_bound_request_and_returns_exact_plan():
    issuer = FakeIssuerClient()
    claimed = active_claim()
    result_permit, entry = begin_planned_effect(
        state_client=issuer, issuer_role="S21", claim=claimed,
        effect_id="effect-executor-1")
    assert result_permit == permit()
    assert entry == plan_entry()
    assert [name for name, _ in issuer.calls] == ["state.begin_effect"]
    request = issuer.calls[0][1]
    assert request["trace_id"] == "trace-effect-1"
    assert request["executor_role"] == "S23"
    assert request["grant"] == {
        "resource": claimed["grant"]["resource"], "binding_id": "binding-executor-1",
        "job_id": "job-effect-1", "queue_epoch": 2, "operation_id": "parent-op-1",
        "input_hash": "c" * 64, "resource_fence": 3,
    }


def test_begin_planned_effect_rejects_spent_and_unknown_without_retry():
    for issuer in (
        FakeIssuerClient(reply={"state": "spent", "effect": {"state": "consumed"}}),
        FakeIssuerClient(unknown=True),
    ):
        with pytest.raises((EffectExecutionError, ReceptOutcomeUnknown)):
            begin_planned_effect(state_client=issuer, issuer_role="S21",
                                 claim=active_claim(), effect_id="effect-executor-1")
        assert [name for name, _ in issuer.calls] == ["state.begin_effect"]


def test_begin_planned_effect_rejects_wrong_issuer_role_before_network():
    issuer = FakeIssuerClient()
    with pytest.raises(ValueError, match="EFFECT_ISSUER_ROLE_MISMATCH"):
        begin_planned_effect(state_client=issuer, issuer_role="S23",
                             claim=active_claim(), effect_id="effect-executor-1")
    assert issuer.calls == []


def test_s23_rejects_inspected_resource_or_permit_mismatch_before_use():
    wrong = {**prepared_effect_view(), "resource_fence": 4}
    client = FakeStateClient(effect_view=wrong)
    executor = EffectExecutor(state_client=client, executor_role="S23",
                              executor_identity="max-browser-test")
    invoked = []
    with pytest.raises(ValueError, match="EFFECT_INSPECTION_BINDING_MISMATCH"):
        executor.run_inspected_effect_once(
            permit=permit(), grant=active_claim()["grant"],
            execute=lambda: invoked.append("native"),
        )
    assert invoked == []
    assert [name for name, _ in client.calls] == ["state.inspect_effect"]


def test_s23_does_not_execute_when_effect_is_not_prepared():
    client = FakeStateClient(effect_view={**prepared_effect_view(), "state": "consumed"})
    executor = EffectExecutor(state_client=client, executor_role="S23",
                              executor_identity="max-browser-test")
    invoked = []
    with pytest.raises(EffectExecutionError, match="EFFECT_NOT_PREPARED"):
        executor.run_inspected_effect_once(
            permit=permit(), grant=active_claim()["grant"],
            execute=lambda: invoked.append("native"),
        )
    assert invoked == []
    assert [name for name, _ in client.calls] == ["state.inspect_effect"]
