"""Synthetic contract and uncertainty checks for the internal HTTP adapter."""

import json
import shutil

import httpx
import pytest

import recept_http
from recept_http import (
    CONTRACT_DIR,
    ReceptClientError,
    ReceptHTTPClient,
    ReceptOutcomeUnknown,
    ReceptRequestRejected,
)


SCHEMAS = json.loads((CONTRACT_DIR / "schemas.json").read_text(encoding="utf-8"))["$defs"]
VALID_WRITE = SCHEMAS["CoreStateWriteRequest"]["examples"][0]
VALID_WRITE_REPLY = SCHEMAS["CoreCommitReceipt"]["examples"][0]


def client_for(handler):
    return ReceptHTTPClient(
        role="S08",
        services={"state-store": "http://state-store:8000"},
        tokens={"normalizer": "synthetic-service-token"},
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def test_role_operation_routes_to_provider_with_pinned_contract_headers():
    seen = {}

    def handler(request):
        seen["request"] = request
        return httpx.Response(200, json=VALID_WRITE_REPLY)

    client = client_for(handler)
    try:
        result = client.post("state.write", VALID_WRITE)
    finally:
        client.close()

    request = seen["request"]
    assert result == VALID_WRITE_REPLY
    assert str(request.url) == "http://state-store:8000/v1/state-store/write"
    assert request.headers["Authorization"] == "Bearer synthetic-service-token"
    assert request.headers["Content-Type"] == "application/json"
    assert request.headers["X-Recept-Contract"] == "1"
    assert (
        request.headers["X-Recept-Contract-SHA256"]
        == "523940db1f6c5f4fab2aee80f0a8d9fcea2db8a5c8c4163f4c6c0f7182f27e6a"
    )
    assert request.content == json.dumps(
        VALID_WRITE,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def test_unregistered_role_operation_is_rejected_before_network_io():
    calls = []
    client = client_for(lambda request: calls.append(request) or httpx.Response(200, json={}))
    try:
        with pytest.raises(ReceptClientError, match="ROLE_OPERATION_FORBIDDEN"):
            client.post("editorial.evidence", {})
    finally:
        client.close()
    assert calls == []


def test_invalid_operation_payload_is_rejected_before_network_io():
    calls = []
    client = client_for(lambda request: calls.append(request) or httpx.Response(200, json={}))
    try:
        with pytest.raises(ReceptClientError, match="REQUEST_SCHEMA_INVALID"):
            client.post("state.write", {"not": "a state write"})
    finally:
        client.close()
    assert calls == []


def test_modified_contract_schema_is_rejected(monkeypatch, tmp_path):
    for name in recept_http.CONTRACT_ARTIFACT_SHA256:
        shutil.copyfile(CONTRACT_DIR / name, tmp_path / name)
    (tmp_path / "schemas.json").write_bytes((tmp_path / "schemas.json").read_bytes() + b" ")
    monkeypatch.setattr(recept_http, "CONTRACT_DIR", tmp_path)
    with pytest.raises(ReceptClientError, match="CONTRACT_ARTIFACT_HASH_MISMATCH"):
        ReceptHTTPClient(
            role="S08",
            services={"state-store": "http://state-store:8000"},
            tokens={"normalizer": "synthetic-service-token"},
            client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200))),
        )


def test_lost_write_response_is_unknown_and_never_retried():
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ReadTimeout("synthetic lost response")

    client = client_for(handler)
    try:
        with pytest.raises(ReceptOutcomeUnknown) as error:
            client.post("state.write", VALID_WRITE)
    finally:
        client.close()
    assert error.value.operation_id == "state.write"
    assert str(error.value) == "REMOTE_WRITE_OUTCOME_UNKNOWN"
    assert len(calls) == 1


def test_redirect_after_write_is_unknown_and_not_followed():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(307, headers={"Location": "http://other/v1/write"})

    client = client_for(handler)
    try:
        with pytest.raises(ReceptOutcomeUnknown):
            client.post("state.write", VALID_WRITE)
    finally:
        client.close()
    assert len(calls) == 1


def test_provider_error_message_is_redacted_to_structured_fields():
    client = client_for(
        lambda request: httpx.Response(
            409,
            json={
                "code": "REVISION_CONFLICT",
                "category": "conflict",
                "message": "sensitive-token-value",
                "recovery": "resolve_conflict",
                "trace_id": "trace-synthetic",
            },
        )
    )
    try:
        with pytest.raises(ReceptRequestRejected) as error:
            client.post("state.write", VALID_WRITE)
    finally:
        client.close()
    assert error.value.body == {
        "status": 409,
        "code": "REVISION_CONFLICT",
        "category": "conflict",
        "recovery": "resolve_conflict",
        "trace_id": "trace-synthetic",
    }
    assert "sensitive-token-value" not in str(error.value)


def test_credentials_are_not_accepted_inside_service_url():
    with pytest.raises(ReceptClientError, match="SERVICE_URL_INVALID"):
        ReceptHTTPClient(
            role="S08",
            services={"state-store": "http://user:password@state-store:8000"},
            tokens={"normalizer": "synthetic-service-token"},
            client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200))),
        )
