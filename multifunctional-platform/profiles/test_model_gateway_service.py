"""Per-profile model gateway authentication and request policy checks."""

import json

import httpx
from fastapi.testclient import TestClient

from model_gateway_service import create_app


TOKEN_A = "profile-a-token-0123456789abcdef"  # noqa: S105
TOKEN_B = "profile-b-token-0123456789abcdef"  # noqa: S105


def policy(instance="e3-news"):
    return {
        "schema": "news-model-gateway-policy-v1",
        "instance_id": instance,
        "operations": ["GET /v1/models", "POST /v1/chat/completions"],
        "allowed_models": {"qwen25-coder-7b": 2048, "qwen35-9b": 4096},
        "max_request_bytes": 65536,
        "max_response_bytes": 65536,
        "requests_per_minute": 10,
        "max_concurrency": 1,
    }


def fake_upstream(calls):
    def handler(request):
        calls.append(request)
        if request.url.path == "/models":
            return httpx.Response(200, json={"data": [{"id": "qwen35-9b"},
                                                        {"id": "qwen25-coder-7b"}]})
        return httpx.Response(200, json={"id": "synthetic-response", "choices": []})
    transport = httpx.MockTransport(handler)
    return httpx.AsyncClient(transport=transport, base_url="http://llama-router:8083")


def completion(model="qwen35-9b"):
    return {"model": model, "messages": [{"role": "user", "content": "synthetic input"}],
            "max_tokens": 32, "stream": False}


def test_owner_token_can_list_models_and_proxy_only_an_allowed_alias():
    calls = []
    upstream = fake_upstream(calls)
    with TestClient(create_app(policy(), TOKEN_A, client=upstream)) as client:
        models = client.get("/v1/models", headers={"Authorization": f"Bearer {TOKEN_A}"})
        response = client.post("/v1/chat/completions", json=completion(),
                               headers={"Authorization": f"Bearer {TOKEN_A}"})
    assert models.status_code == 200
    assert {row["id"] for row in models.json()["data"]} == {"qwen35-9b", "qwen25-coder-7b"}
    assert response.status_code == 200
    assert len(calls) == 1
    assert calls[-1].url.path == "/v1/chat/completions"


def test_other_profile_token_and_unknown_model_are_rejected_before_upstream():
    calls = []
    upstream = fake_upstream(calls)
    with TestClient(create_app(policy("e3-recipes"), TOKEN_B, client=upstream)) as client:
        cross_profile = client.post("/v1/chat/completions", json=completion(),
                                    headers={"Authorization": f"Bearer {TOKEN_A}"})
        unknown_alias = client.post("/v1/chat/completions", json=completion("unlisted-model"),
                                    headers={"Authorization": f"Bearer {TOKEN_B}"})
        no_tools = client.post("/v1/chat/completions",
                               json={**completion(), "tools": [{"type": "function"}]},
                               headers={"Authorization": f"Bearer {TOKEN_B}"})
    assert cross_profile.status_code == 401
    assert unknown_alias.status_code == 422
    assert no_tools.status_code == 422
    assert calls == []


def test_native_opencode_can_explicitly_disable_provider_storage():
    calls = []
    request = {
        "model": "qwen35-9b",
        "messages": [{"role": "system", "content": "Fixture"}, {"role": "user", "content": "Synthetic input"}],
        "max_tokens": 4096,
        "seed": 42,
        "stream": True,
        "stream_options": {"include_usage": True},
        "temperature": 0,
    }
    with TestClient(create_app(policy(), TOKEN_A, client=fake_upstream(calls))) as client:
        headers = {"Authorization": f"Bearer {TOKEN_A}"}
        assert client.post("/v1/chat/completions", json={**request, "store": False}, headers=headers).status_code == 200
        for value in (True, None, 0, "false"):
            assert client.post(
                "/v1/chat/completions", json={**request, "store": value}, headers=headers,
            ).status_code == 422
    upstream, = calls
    assert json.loads(upstream.content) == request


def test_gateway_policy_is_server_scoped_and_rejects_unknown_fields():
    invalid = policy()
    invalid["profile_id"] = "client-controlled"
    try:
        create_app(invalid, TOKEN_A)
    except ValueError as exc:
        assert str(exc) == "MODEL_GATEWAY_POLICY_INVALID"
    else:
        raise AssertionError("unknown policy field was accepted")
