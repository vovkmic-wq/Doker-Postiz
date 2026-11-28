"""Synthetic S23 HTTP and one-time MAX transport tests; no native Send occurs."""

import hashlib
import json
import httpx

import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timezone

from max_browser_service import (
    CONTRACT_SHA256,
    EffectBoundMaxBrowserSend,
    create_app,
)
from max_browser_native_adapter import (
    BrowserNativeAdapter, S03PreclickGuard, _canonical,
)
from recept_http import CONTRACT_VERSION, ReceptHTTPClient, ReceptRequestRejected


def asset(asset_id, digest="a" * 64):
    return {"asset_id": asset_id, "revision": 1, "sha256": digest}


def send_request():
    body = {
        "dispatch_id": "dispatch-1", "logical_id": "logical-1", "slot_id": "slot-1",
        "target": {"platform": "max", "target_id": "target-1"},
        "route": "postiz_max", "schedule_at": "2026-11-26T12:00:00Z",
        "timezone": "UTC", "local_day": "2026-11-26",
        "window": {"not_before": "2026-11-26T12:00:00Z",
                   "expires_at": "2026-11-26T13:00:00Z"},
        "policy": {"policy_id": "policy-1", "version": "1", "policy_sha256": "a" * 64},
        "publication_type": "recipe",
        "render": {
            "native_profile": asset("profile-1"), "text": "Суп", "text_sha256": "a" * 64,
            "entities": [{"kind": "bold", "offset": 0, "length": 3}],
            "media": [{"kind": "opening_photo", "asset": asset("media-1"),
                       "source_asset": asset("source-1"), "source_url": "https://example.test/photo",
                       "credit": "Synthetic", "rights_evidence": asset("rights-1"),
                       "transport_evidence": asset("transport-1")}],
            "links": ["https://example.test/recipe"],
            "ordering": "media_before_text", "title": "Суп",
        },
        "recipe": {"id": "recipe-1", "revision": 1, "sha256": "a" * 64},
        "ready_snapshot": asset("ready-1"), "source_url": "https://example.test/recipe",
        "quality_evidence": [asset("quality-1")], "rights_evidence": [asset("rights-1")],
    }
    body_hash = hashlib.sha256(json.dumps(
        body, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")).hexdigest()
    target = body["target"]
    permit = {
        "effect_id": "effect-executor-1", "operation_id": "step-executor-1",
        "input_hash": "b" * 64, "grant_binding_id": "binding-executor-1",
        "resource_fence": 3, "executor_role": "S23",
        "executor_identity": "max-browser-test", "permit_token": "A" * 43,
        "not_after": "2026-11-26T12:00:30Z",
    }
    return {
        "dispatch": {"dispatch_id": "dispatch-1", "dispatch_revision": 1,
                     "operation_id": "parent-op-1", "snapshot_hash": body_hash},
        "snapshot": {
            "body": body, "snapshot_hash": body_hash,
            "snapshot_asset": asset("snapshot-1", body_hash),
            "approval": {
                "decision_id": "approval-1", "decision_revision": 1, "decision": "approve",
                "actor": {"kind": "person", "role": "owner", "actor_id": "owner-1",
                          "delegation_id": "delegate-1"},
                "subject_revision": 1, "snapshot_hash": body_hash, "target": target,
                "schedule_at": "2026-11-26T12:00:00Z", "audit_id": "audit-1",
                "evidence": [asset("approval-evidence-1")],
            },
        },
        "lease": {"lease_id": "lease-1", "target": target, "fence": 3,
                  "not_after": "2026-11-26T12:00:30Z"},
        "grant": {"resource": {"kind": "recipe", "id": "recipe-1"},
                  "binding_id": "binding-executor-1", "job_id": "job-effect-1",
                  "queue_epoch": 2, "operation_id": "parent-op-1",
                  "input_hash": "c" * 64, "resource_fence": 3},
        "permit": permit, "trace_id": "trace-1",
    }


def test_native_adapter_binds_01528_worker_and_preclick_guard_without_sending(tmp_path):
    request = send_request()
    body = request["snapshot"]["body"]
    text = "Суп\nПроверенный синтетический материал"
    body["render"]["text"] = text
    body["render"]["text_sha256"] = hashlib.sha256(text.encode()).hexdigest()
    image = b"synthetic image bytes"
    digest = hashlib.sha256(image).hexdigest()
    body["render"]["media"][0]["asset"]["sha256"] = digest
    calls = []

    def worker(settings, payload, *, authorize_before_click, publisher_invocation_id):
        assert payload["presentation_contract"] == "article-illustrated-v2"
        assert payload["title_text"] == "Суп" and payload["title_format"] == "bold"
        assert hashlib.sha256((tmp_path / payload["attachment"]["payload"]["path"])
                              .read_bytes()).hexdigest() == digest
        authorize_before_click()
        calls.append(publisher_invocation_id)
        return {"state": "confirmed", "external_id": "synthetic-remote-1",
                "permalink": "https://example.test/synthetic"}

    evidence = asset("receipt-evidence-1", "b" * 64)
    pin = {"pin": {"reference_id": "synthetic"}, "signature": "synthetic"}
    asset_bridge = type("AssetBridge", (), {
        "read_image": lambda _self, ref: (image, "image/png"),
        "write_evidence": lambda _self, value: (evidence, pin),
    })()
    adapter = BrowserNativeAdapter(
        settings=type("Settings", (), {"root": tmp_path})(),
        browser_publish=worker,
        read_preclick_failure=lambda *args, **kwargs: {},
        image_dimensions=lambda path: [1600, 900],
        fingerprint=lambda value: hashlib.sha256(_canonical(value)).hexdigest(),
        illustrated_presentation=lambda value: value == "article-illustrated-v2",
        asset_bridge=asset_bridge,
        preclick_guard=lambda value: True,
        clock=lambda: datetime(2026, 11, 26, 12, 0, 10, tzinfo=timezone.utc),
    )

    result = adapter(request)
    assert result["outcome"]["state"] == "succeeded"
    assert result["receipt"]["state"] == "published_unverified"
    assert result["receipt"]["native_remote"]["remote_ids"] == ["synthetic-remote-1"]
    assert result["asset_pin_receipts"] == [pin]
    assert len(calls) == 1


def test_native_adapter_rejects_image_hash_mismatch_before_worker(tmp_path):
    request = send_request()
    text = "Суп\nПроверенный синтетический материал"
    request["snapshot"]["body"]["render"]["text"] = text
    request["snapshot"]["body"]["render"]["text_sha256"] = hashlib.sha256(text.encode()).hexdigest()
    calls = []
    adapter = BrowserNativeAdapter(
        settings=type("Settings", (), {"root": tmp_path})(),
        browser_publish=lambda *args, **kwargs: calls.append(args),
        read_preclick_failure=lambda *args, **kwargs: {},
        image_dimensions=lambda path: [1600, 900], fingerprint=lambda value: "a" * 64,
        illustrated_presentation=lambda value: True,
        asset_reader=lambda ref: (b"wrong", "image/png"), evidence_writer=lambda value: ({}, {}),
        preclick_guard=lambda value: True,
        clock=lambda: datetime(2026, 11, 26, 12, 0, 10, tzinfo=timezone.utc),
    )
    with pytest.raises(ValueError, match="MAX_BROWSER_IMAGE_ASSET_INVALID"):
        adapter(request)
    assert calls == []


def test_s03_guard_rechecks_active_binding_and_consumed_effect_before_click():
    request = send_request()
    grant = request["grant"]
    permit = request["permit"]

    class State:
        def __init__(self, *, binding_state="active", effect_state="consumed", fence=3):
            self.calls = []
            self.binding_state = binding_state
            self.effect_state = effect_state
            self.fence = fence

        def post(self, operation, payload):
            self.calls.append((operation, payload))
            if operation == "state.inspect_binding":
                return {"state": self.binding_state, "grant": {
                    **grant, "resource_fence": self.fence,
                    "worker_id": "max-browser-test",
                    "not_after": "2026-11-26T12:00:20Z",
                }}
            if operation == "state.inspect_effect":
                return {"state": "found", "effect": {
                    "state": self.effect_state, "effect_id": permit["effect_id"],
                    "operation_id": permit["operation_id"], "input_hash": permit["input_hash"],
                    "executor_role": "S23", "executor_identity": "max-browser-test",
                    "grant_binding_id": grant["binding_id"], "resource_fence": self.fence,
                    "resource": grant["resource"],
                }}
            raise AssertionError(operation)

    def clock():
        return datetime(2026, 11, 26, 12, 0, 10, tzinfo=timezone.utc)

    state = State()
    assert S03PreclickGuard(state, clock=clock)(request) is True
    assert [name for name, _ in state.calls] == [
        "state.inspect_binding", "state.inspect_effect"]
    assert S03PreclickGuard(State(binding_state="expired"), clock=clock)(request) is False
    assert S03PreclickGuard(State(fence=4), clock=clock)(request) is False
    assert S03PreclickGuard(State(effect_state="recorded"), clock=clock)(request) is False


def test_s23_role_client_can_read_c03_binding_from_pinned_contract():
    grant = {
        "resource": {"kind": "recipe", "id": "recipe-1"},
        "binding_id": "binding-executor-1", "job_id": "job-effect-1",
        "queue_epoch": 2, "operation_id": "parent-op-1", "input_hash": "c" * 64,
        "worker_id": "max-browser-test", "resource_fence": 3,
        "not_after": "2026-11-26T12:00:20Z",
    }
    seen = []

    def transport(request):
        seen.append(request)
        return httpx.Response(200, json={"state": "active", "grant": grant})

    http = httpx.Client(transport=httpx.MockTransport(transport))
    client = ReceptHTTPClient(
        role="S23", services={"state-store": "http://state-store:8000"},
        tokens={"max-browser": "synthetic-s23-token"}, client=http,
    )
    try:
        result = client.post("state.inspect_binding", {
            "resource": grant["resource"], "binding_id": grant["binding_id"],
        })
    finally:
        client.close()
        http.close()
    assert result == {"state": "active", "grant": grant}
    assert seen[0].url.path == "/v1/state-store/inspect-binding"


class FakeS23StateClient:
    role = "S23"

    def __init__(self, *, effect_state="prepared", use_error=None):
        self.calls = []
        self.effect_state = effect_state
        self.use_error = use_error

    def post(self, operation, payload):
        self.calls.append((operation, payload))
        if operation == "state.inspect_effect":
            return {"state": "found", "effect": {
                "state": self.effect_state, "effect_id": "effect-executor-1",
                "kind": "publish_send", "operation_id": "step-executor-1",
                "input_hash": "b" * 64, "executor_role": "S23",
                "executor_identity": "max-browser-test", "created_at": "2026-11-26T12:00:00Z",
                "not_after": "2026-11-26T12:00:30Z", "job_id": "job-effect-1",
                "step": "max_send", "step_index": 0,
                "resource": {"kind": "recipe", "id": "recipe-1"},
                "grant_binding_id": "binding-executor-1", "resource_fence": 3,
            }}
        if operation == "state.use_effect":
            if self.use_error is not None:
                raise self.use_error
            return {"state": "granted_once", "effect_id": "effect-executor-1",
                    "consumed_at": "2026-11-26T12:00:01Z"}
        if operation == "state.record_effect":
            return {"state": "applied", "audit_id": "audit-1"}
        raise AssertionError(operation)


def native_receipt(request):
    return {
        "dispatch": request["dispatch"],
        "effect": {key: request["permit"][key]
                   for key in ("effect_id", "operation_id", "input_hash")},
        "target": request["snapshot"]["body"]["target"],
        "transport_role": "S23", "receipt_id": "receipt-1",
        "recorded_at": "2026-11-26T12:00:02Z", "state": "published_unverified",
        "evidence": [asset("transport-receipt-evidence")],
        "native_result": asset("native-result"),
        "native_remote": {"platform": "max", "target_id": "target-1",
                          "remote_ids": ["remote-1"]},
    }



def make_effect_handler(calls):
    schemas = json.loads((__import__("pathlib").Path(__file__).parents[1]
                          / "contracts/recipes-v1/specs/integration/schemas.json").read_text())
    return EffectBoundMaxBrowserSend(
        state_client=FakeS23StateClient(), executor_identity="max-browser-test",
        schemas=schemas, preclick_guard=lambda request: True,
        clock=lambda: datetime(2026, 11, 26, 12, 0, 10, tzinfo=timezone.utc),
        native_send=lambda request: (calls.append(request) or {
            "outcome": {"state": "succeeded", "evidence": [asset("native-result")]},
            "asset_pin_receipts": [{"synthetic": True}],
            "receipt": native_receipt(request),
        }),
    )

def test_effect_bound_send_checks_snapshot_then_records_one_synthetic_callback():
    state = FakeS23StateClient()
    calls = []
    handler = EffectBoundMaxBrowserSend(
        state_client=state, executor_identity="max-browser-test",
        preclick_guard=lambda request: True,
        native_send=lambda request: (calls.append(request) or {
            "outcome": {"state": "succeeded", "evidence": [asset("native-result")]},
            "asset_pin_receipts": [{"synthetic": True}],
            "receipt": native_receipt(request),
        }),
        schemas=json.loads((__import__("pathlib").Path(__file__).parents[1]
                           / "contracts/recipes-v1/specs/integration/schemas.json").read_text()),
        clock=lambda: datetime(2026, 11, 26, 12, 0, 10, tzinfo=timezone.utc),
    )
    request = send_request()
    receipt = handler(request)
    assert receipt == native_receipt(request)
    assert len(calls) == 1
    assert [name for name, _ in state.calls] == [
        "state.inspect_effect", "state.use_effect", "state.record_effect"]


def test_effect_bound_send_rejects_changed_snapshot_without_state_or_native_call():
    state = FakeS23StateClient()
    calls = []
    schemas = json.loads((__import__("pathlib").Path(__file__).parents[1]
                          / "contracts/recipes-v1/specs/integration/schemas.json").read_text())
    handler = EffectBoundMaxBrowserSend(
        state_client=state, executor_identity="max-browser-test", schemas=schemas,
        preclick_guard=lambda request: True,
        clock=lambda: datetime(2026, 11, 26, 12, 0, 10, tzinfo=timezone.utc),
        native_send=lambda request: calls.append(request) or {},
    )
    request = send_request()
    request["snapshot"]["body"]["render"]["text"] = "Изменённый текст"
    with pytest.raises(ValueError, match="DELIVERY_SNAPSHOT_BINDING_MISMATCH"):
        handler(request)
    assert calls == []
    assert state.calls == []


def test_s23_endpoint_authenticates_s22_and_validates_request_and_receipt():
    credential = "synthetic-s22-credential"
    called = []
    handler = make_effect_handler(called)
    response = native_receipt(send_request())
    app = create_app(
        handler=handler,
        credentials=[{"token_sha256": hashlib.sha256(credential.encode()).hexdigest(),
                      "role": "S22", "subject": "bridge-test"}],
    )
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {credential}", "X-Recept-Contract": CONTRACT_VERSION,
               "X-Recept-Contract-SHA256": CONTRACT_SHA256}
    rejected = client.post("/v1/max-browser/send", headers=headers, json={})
    assert rejected.status_code == 400
    assert rejected.json()["code"] == "REQUEST_SCHEMA_INVALID"
    assert called == []
    accepted = client.post("/v1/max-browser/send", headers=headers, json=send_request())
    assert accepted.status_code == 200
    assert accepted.json() == response
    assert len(called) == 1
    assert client.get("/health/live").json() == {"state": "live", "role": "S23"}


def test_s23_endpoint_rejects_wrong_role_and_contract_before_handler():
    credential = "synthetic-s22-credential"
    called = []
    app = create_app(
        handler=make_effect_handler(called),
        credentials=[{"token_sha256": hashlib.sha256(credential.encode()).hexdigest(),
                      "role": "S22", "subject": "bridge-test"}],
    )
    client = TestClient(app)
    base = {"Authorization": f"Bearer {credential}", "X-Recept-Contract": CONTRACT_VERSION,
            "X-Recept-Contract-SHA256": CONTRACT_SHA256}
    no_auth = client.post("/v1/max-browser/send", headers={
        "X-Recept-Contract": CONTRACT_VERSION, "X-Recept-Contract-SHA256": CONTRACT_SHA256,
    }, json={})
    wrong_contract = client.post("/v1/max-browser/send", headers={
        **base, "X-Recept-Contract-SHA256": "0" * 64,
    }, json={})
    assert no_auth.status_code == 401
    assert wrong_contract.status_code == 412
    assert called == []


@pytest.mark.parametrize(
    ("code", "category", "recovery"),
    [
        ("STORAGE_ADMISSION_HARD_FLOOR", "policy", "wait"),
        ("STORAGE_ADMISSION_POLICY_SIGNATURE_INVALID", "dependency", "operator"),
    ],
)
def test_s23_reports_storage_admission_as_known_pre_effect_rejection(code, category, recovery):
    credential = "synthetic-s22-credential"
    calls = []
    state = FakeS23StateClient(use_error=ReceptRequestRejected(
        429, {"code": code, "category": category, "recovery": recovery},
    ))
    handler = EffectBoundMaxBrowserSend(
        state_client=state, executor_identity="max-browser-test", schemas=json.loads(
            (__import__("pathlib").Path(__file__).parents[1]
             / "contracts/recipes-v1/specs/integration/schemas.json").read_text()),
        preclick_guard=lambda _request: True,
        native_send=lambda request: calls.append(request) or {},
        clock=lambda: datetime(2026, 11, 26, 12, 0, 10, tzinfo=timezone.utc),
    )
    app = create_app(handler=handler,
                     credentials=[{"token_sha256": hashlib.sha256(credential.encode()).hexdigest(),
                                   "role": "S22", "subject": "bridge-test"}])
    response = TestClient(app).post("/v1/max-browser/send", headers={
        "Authorization": f"Bearer {credential}", "X-Recept-Contract": CONTRACT_VERSION,
        "X-Recept-Contract-SHA256": CONTRACT_SHA256,
    }, json=send_request())
    assert response.status_code == 429
    assert response.json()["code"] == code
    assert response.json()["category"] == category
    assert response.json()["recovery"] == recovery
    assert calls == []


def test_preclick_guard_blocks_native_callback_after_permit_consume():
    state = FakeS23StateClient()
    calls = []
    schemas = json.loads((__import__("pathlib").Path(__file__).parents[1]
                          / "contracts/recipes-v1/specs/integration/schemas.json").read_text())
    handler = EffectBoundMaxBrowserSend(
        state_client=state, executor_identity="max-browser-test", schemas=schemas,
        preclick_guard=lambda request: False,
        clock=lambda: datetime(2026, 11, 26, 12, 0, 10, tzinfo=timezone.utc),
        native_send=lambda request: calls.append(request) or {},
    )
    with pytest.raises(RuntimeError, match="MAX_EFFECT_RESULT_NOT_DURABLE"):
        handler(send_request())
    assert calls == []
    assert [name for name, _ in state.calls] == [
        "state.inspect_effect", "state.use_effect", "state.record_effect"]
    assert state.calls[-1][1]["outcome"]["state"] == "unknown"


def test_s23_app_cannot_be_composed_without_the_effect_gate():
    credential = "synthetic-s22-credential"
    with pytest.raises(RuntimeError, match="S23_EFFECT_GATE_REQUIRED"):
        create_app(
            handler=lambda payload: native_receipt(payload),
            credentials=[{"token_sha256": hashlib.sha256(credential.encode()).hexdigest(),
                          "role": "S22", "subject": "bridge-test"}],
        )


def test_expired_mutation_lease_or_permit_stops_before_state_access():
    state = FakeS23StateClient()
    calls = []
    schemas = json.loads((__import__("pathlib").Path(__file__).parents[1]
                          / "contracts/recipes-v1/specs/integration/schemas.json").read_text())
    handler = EffectBoundMaxBrowserSend(
        state_client=state, executor_identity="max-browser-test", schemas=schemas,
        preclick_guard=lambda request: True,
        clock=lambda: datetime(2026, 11, 26, 12, 1, 0, tzinfo=timezone.utc),
        native_send=lambda request: calls.append(request) or {},
    )
    with pytest.raises(ValueError, match="DELIVERY_EFFECT_EXPIRED"):
        handler(send_request())
    assert calls == []
    assert state.calls == []


def test_lease_expiring_between_preflight_and_native_call_blocks_click():
    state = FakeS23StateClient()
    calls = []
    instants = iter([
        datetime(2026, 11, 26, 12, 0, 10, tzinfo=timezone.utc),
        datetime(2026, 11, 26, 12, 1, 0, tzinfo=timezone.utc),
    ])
    schemas = json.loads((__import__("pathlib").Path(__file__).parents[1]
                          / "contracts/recipes-v1/specs/integration/schemas.json").read_text())
    handler = EffectBoundMaxBrowserSend(
        state_client=state, executor_identity="max-browser-test", schemas=schemas,
        preclick_guard=lambda request: True, clock=lambda: next(instants),
        native_send=lambda request: calls.append(request) or {},
    )
    with pytest.raises(RuntimeError, match="MAX_EFFECT_RESULT_NOT_DURABLE"):
        handler(send_request())
    assert calls == []
    assert state.calls[-1][1]["outcome"]["state"] == "unknown"
    assert [name for name, _ in state.calls] == [
        "state.inspect_effect", "state.use_effect", "state.record_effect"]
