"""Synthetic S22-to-S23 relay tests; no browser callback or external send occurs."""

import hashlib
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from max_bridge_relay import CONTRACT_SHA256, S23_URL, create_app
from recept_http import CONTRACT_VERSION, ReceptHTTPClient
from test_max_browser_service import (
    create_app as create_s23_app,
    make_effect_handler,
    native_receipt,
    send_request,
)


def dispatch_request():
    payload = send_request()
    payload["ingress"] = "postiz_provider"
    payload["postiz"] = {
        "post_id": "postiz-post-1",
        "integration_id": "postiz-max-1",
        "mapping_revision": 1,
        "dispatch_id": payload["dispatch"]["dispatch_id"],
        "schedule_at": payload["snapshot"]["body"]["schedule_at"],
        "target": payload["snapshot"]["body"]["target"],
        "snapshot_hash": payload["dispatch"]["snapshot_hash"],
        "remote_cas_sha256": "d" * 64,
    }
    return payload


def app_with_transport(transport):
    ingress_token = "synthetic-s21-token"  # noqa: S105
    s23_token = "synthetic-s22-token"  # noqa: S105
    outbound = ReceptHTTPClient(
        role="S22",
        services={"max-browser": S23_URL},
        tokens={"max-bridge": s23_token},
        client=httpx.Client(transport=transport, trust_env=False, follow_redirects=False),
    )
    credentials = [
        {
            "token_sha256": hashlib.sha256(ingress_token.encode()).hexdigest(),
            "role": "S21",
            "subject": "publisher-synthetic",
        }
    ]
    return create_app(client=outbound, credentials=credentials), ingress_token


def headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "X-Recept-Contract": CONTRACT_VERSION,
        "X-Recept-Contract-SHA256": CONTRACT_SHA256,
    }


def test_s22_validates_and_forwards_one_exact_s23_request():
    calls = []

    def transport(request):
        payload = json.loads(request.content)
        calls.append((request, payload))
        assert request.url == f"{S23_URL}/v1/max-browser/send"
        assert request.headers["Authorization"] == "Bearer synthetic-s22-token"
        assert "ingress" not in payload and "postiz" not in payload
        expected = dispatch_request()
        assert payload == {key: expected[key] for key in (
            "dispatch", "snapshot", "lease", "grant", "permit", "trace_id"
        )}
        return httpx.Response(200, json=native_receipt(payload))

    app, token = app_with_transport(httpx.MockTransport(transport))
    response = TestClient(app).post(
        "/v1/max-bridge/dispatch", headers=headers(token), json=dispatch_request()
    )
    assert response.status_code == 200
    assert response.json()["state"] == "published_unverified"
    assert len(calls) == 1


def test_s22_rejects_auth_contract_and_caller_route_mismatch_before_s23():
    calls = []
    app, token = app_with_transport(
        httpx.MockTransport(lambda request: calls.append(request) or httpx.Response(500))
    )
    client = TestClient(app)
    payload = dispatch_request()
    no_auth = {
        key: value for key, value in headers(token).items() if key != "Authorization"
    }
    assert client.post(
        "/v1/max-bridge/dispatch", headers=no_auth, json=payload
    ).status_code == 401
    wrong_contract = headers(token) | {"X-Recept-Contract-SHA256": "0" * 64}
    assert client.post("/v1/max-bridge/dispatch", headers=wrong_contract, json=payload).status_code == 412
    payload["ingress"] = "publisher_reply"
    denied = client.post("/v1/max-bridge/dispatch", headers=headers(token), json=payload)
    assert denied.status_code == 400
    assert calls == []


def test_s22_returns_unknown_without_retry_after_s23_write_timeout():
    calls = []

    def timeout(request):
        calls.append(request)
        raise httpx.ReadTimeout("synthetic lost ACK")

    app, token = app_with_transport(httpx.MockTransport(timeout))
    response = TestClient(app).post(
        "/v1/max-bridge/dispatch", headers=headers(token), json=dispatch_request()
    )
    assert response.status_code == 503
    assert response.json()["code"] == "MAX_EFFECT_OUTCOME_UNKNOWN"
    assert response.json()["recovery"] == "reconcile"
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("code", "category", "recovery"),
    [
        ("STORAGE_ADMISSION_HARD_FLOOR", "policy", "wait"),
        ("STORAGE_ADMISSION_POLICY_SIGNATURE_INVALID", "dependency", "operator"),
    ],
)
def test_s22_preserves_known_storage_admission_result_without_retrying_s23(code, category, recovery):
    calls = []

    def blocked(request):
        calls.append(request)
        return httpx.Response(429, json={
            "code": code, "category": category,
            "message": "blocked", "recovery": recovery,
        })

    app, token = app_with_transport(httpx.MockTransport(blocked))
    response = TestClient(app).post(
        "/v1/max-bridge/dispatch", headers=headers(token), json=dispatch_request()
    )
    assert response.status_code == 429
    assert response.json()["code"] == code
    assert response.json()["category"] == category
    assert response.json()["recovery"] == recovery
    assert len(calls) == 1


def test_s22_refuses_arbitrary_s23_host_and_duplicate_json_keys():
    unsafe = ReceptHTTPClient(
        role="S22",
        services={"max-browser": "http://127.0.0.1:9000"},
        tokens={"max-bridge": "synthetic-s22-token"},
        client=httpx.Client(transport=httpx.MockTransport(lambda request: pytest.fail("no call"))),
    )
    credentials = [{
        "token_sha256": hashlib.sha256(b"token").hexdigest(),
        "role": "S21",
        "subject": "publisher-synthetic",
    }]
    with pytest.raises(RuntimeError, match="S22_OPERATION_CONTRACT_INVALID"):
        create_app(client=unsafe, credentials=credentials)

    safe, token = app_with_transport(httpx.MockTransport(lambda request: pytest.fail("no call")))
    raw = b'{"ingress":"postiz_provider","ingress":"publisher_reply"}'
    response = TestClient(safe).post(
        "/v1/max-bridge/dispatch",
        content=raw,
        headers=headers(token) | {"Content-Type": "application/json"},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "REQUEST_INVALID"


def test_synthetic_s21_s22_s23_chain_runs_effect_gate_and_native_mock_once():
    native_calls = []
    s23_handler = make_effect_handler(native_calls)
    s23_token = "synthetic-s22-token"  # noqa: S105
    s23_app = create_s23_app(
        handler=s23_handler,
        credentials=[{
            "token_sha256": hashlib.sha256(s23_token.encode()).hexdigest(),
            "role": "S22",
            "subject": "s22-synthetic",
        }],
    )
    s23_http = TestClient(s23_app)

    def forward_to_s23(request):
        response = s23_http.post(
            request.url.path,
            content=request.content,
            headers=dict(request.headers),
        )
        return httpx.Response(
            response.status_code,
            headers={"Content-Type": response.headers.get("content-type", "application/json")},
            content=response.content,
        )

    s22_app, s21_token = app_with_transport(httpx.MockTransport(forward_to_s23))
    result = TestClient(s22_app).post(
        "/v1/max-bridge/dispatch",
        headers=headers(s21_token),
        json=dispatch_request(),
    )
    assert result.status_code == 200
    assert result.json() == native_receipt(dispatch_request())
    assert len(native_calls) == 1
    assert [name for name, _request in s23_handler.effect.state.calls] == [
        "state.inspect_effect",
        "state.use_effect",
        "state.record_effect",
    ]
