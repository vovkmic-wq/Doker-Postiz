"""Per-profile model gateway authentication and request policy checks."""

import asyncio
import json

import httpx
import pytest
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
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen35-9b"},
                                                        {"id": "qwen25-coder-7b"}]})
        return httpx.Response(200, json={"id": "synthetic-response", "choices": []})
    transport = httpx.MockTransport(handler)
    return httpx.AsyncClient(transport=transport, base_url="http://llama-router:8083")


def completion(model="qwen35-9b"):
    return {"model": model, "messages": [{"role": "user", "content": "synthetic input"}],
            "max_tokens": 32, "stream": False}


def test_readiness_uses_the_backend_openai_model_list():
    calls = []
    with TestClient(create_app(policy(), TOKEN_A, client=fake_upstream(calls))) as client:
        response = client.get("/health/ready")
    assert response.status_code == 200
    assert [request.url.path for request in calls] == ["/v1/models"]


def test_gateway_rejects_an_arbitrary_or_regular_file_upstream_socket(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="MODEL_GATEWAY_UPSTREAM_SOCKET_INVALID"):
        create_app(policy(), TOKEN_A, upstream_socket=str(tmp_path / "other.sock"))

    import model_gateway_service

    regular_file = tmp_path / "fake.sock"
    regular_file.touch()
    monkeypatch.setattr(model_gateway_service, "UPSTREAM_SOCKET", regular_file)
    with pytest.raises(ValueError, match="MODEL_GATEWAY_UPSTREAM_SOCKET_INVALID"):
        create_app(policy(), TOKEN_A, upstream_socket=str(regular_file))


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


def test_gateway_forwards_only_pinned_qwen_template_option():
    calls = []
    with TestClient(create_app(policy(), TOKEN_A, client=fake_upstream(calls))) as client:
        headers = {"Authorization": f"Bearer {TOKEN_A}"}
        url = "/v1/chat/completions"
        request = {**completion(), "response_format": {"type": "json_object"},
                   "chat_template_kwargs": {"enable_thinking": False}}
        assert client.post(url, json=request, headers=headers).status_code == 200
        for options in ({"enable_thinking": True}, {"enable_thinking": 0},
                        {"enable_thinking": False, "template": "synthetic-override"}, None):
            assert client.post(url, json={**request, "chat_template_kwargs": options},
                               headers=headers).status_code == 422
        assert client.post(url, json={**request, "model": "qwen25-coder-7b"},
                           headers=headers).status_code == 422
    upstream, = calls
    assert json.loads(upstream.content) == request


def test_gateway_constrains_native_reviewer_json_to_two_fixed_contracts():
    calls = []
    gateway_policy = policy()
    gateway_policy["allowed_models"]["qwen25-coder-7b"] = 4096
    request = {
        **completion("qwen25-coder-7b"),
        "max_tokens": 4096,
        "response_format": {"type": "json_object"},
    }
    with TestClient(create_app(gateway_policy, TOKEN_A, client=fake_upstream(calls))) as client:
        headers = {"Authorization": f"Bearer {TOKEN_A}"}
        url = "/v1/chat/completions"
        assert client.post(url, json=request, headers=headers).status_code == 200
        assert client.post(url, json={**request, "max_tokens": 32}, headers=headers).status_code == 200
        supplied = {"type": "json_schema", "json_schema": {"name": "custom", "schema": {}}}
        assert client.post(url, json={**request, "response_format": supplied}, headers=headers).status_code == 422
    reviewer, bounded = [json.loads(call.content) for call in calls]
    assert reviewer["max_tokens"] == 512
    assert bounded == {**reviewer, "max_tokens": 32}
    schema = reviewer["response_format"]["json_schema"]
    assert schema["strict"] is True
    assert [set(shape["required"]) for shape in schema["schema"]["anyOf"]] == [
        {"verified", "issues"}, {"language", "confidence", "reason_code"},
    ]
    assert all(shape["additionalProperties"] is False for shape in schema["schema"]["anyOf"])


@pytest.mark.parametrize("termination", ["complete", "too_large", "drop", "disconnect"])
def test_sse_delivers_before_upstream_finishes_and_releases_capacity(termination):
    async def verify():
        upstream_open = asyncio.Event()
        first_frame = asyncio.Event()
        finish = asyncio.Event()
        upstream_closed = asyncio.Event()
        calls = 0
        initial = b"data: first\n\n"
        terminal = b"data: [DONE]\n\n"

        class FakeStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                upstream_open.set()
                yield initial
                await finish.wait()
                if termination == "too_large":
                    yield b"x" * 65536
                elif termination == "drop":
                    raise httpx.ReadError("synthetic transport loss")
                else:
                    yield terminal

            async def aclose(self):
                upstream_closed.set()

        def backend(_request):
            nonlocal calls
            calls += 1
            if calls == 1:
                return httpx.Response(200, headers={"content-type": "text/event-stream; charset=utf-8"},
                                      stream=FakeStream())
            return httpx.Response(200, json={"ready": True})

        async def send(message):
            messages.append(message)
            if message.get("body") == initial:
                first_frame.set()
            if termination == "disconnect" and first_frame.is_set():
                raise OSError("downstream connection closed")

        request = json.dumps({**completion(), "stream": True}).encode()
        events = iter([{"type": "http.request", "body": request, "more_body": False}])
        messages = []
        scope = {"type": "http", "asgi": {"spec_version": "2.4"}, "http_version": "1.1",
                 "method": "POST", "scheme": "http", "path": "/v1/chat/completions",
                 "query_string": b"", "headers": [(b"authorization", ("Bearer " + TOKEN_A).encode())]}

        async def receive():
            return next(events)

        transport = httpx.MockTransport(backend)
        async with httpx.AsyncClient(transport=transport) as upstream:
            app = create_app(policy(), TOKEN_A, client=upstream)
            async with app.router.lifespan_context(app):
                work = asyncio.create_task(app(scope, receive, send))
                try:
                    await asyncio.wait_for(first_frame.wait(), timeout=2)
                    assert upstream_open.is_set()
                    if termination != "disconnect":
                        assert not upstream_closed.is_set()
                    assert messages[0]["status"] == 200
                    assert messages[1]["body"] == initial
                    assert messages[1]["more_body"] is True
                    finish.set()
                    if termination == "complete":
                        await work
                        assert messages[2]["body"] == terminal
                        assert messages[-1]["more_body"] is False
                    elif termination == "disconnect":
                        from starlette.requests import ClientDisconnect

                        with pytest.raises(ClientDisconnect):
                            await work
                    else:
                        reason = "RESPONSE_TOO_LARGE" if termination == "too_large" else "UPSTREAM_UNKNOWN"
                        with pytest.raises(RuntimeError, match=reason):
                            await work
                        assert len(messages) == 2
                    assert upstream_closed.is_set()
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                                 base_url="http://gateway") as client:
                        response = await asyncio.wait_for(
                            client.post("/v1/chat/completions", json=completion(),
                                        headers={"Authorization": "Bearer " + TOKEN_A}), timeout=2,
                        )
                    assert response.status_code == 200 and calls == 2
                finally:
                    if not work.done():
                        work.cancel()
                        await asyncio.gather(work, return_exceptions=True)

    asyncio.run(verify())


def test_gateway_policy_is_server_scoped_and_rejects_unknown_fields():
    invalid = policy()
    invalid["profile_id"] = "client-controlled"
    try:
        create_app(invalid, TOKEN_A)
    except ValueError as exc:
        assert str(exc) == "MODEL_GATEWAY_POLICY_INVALID"
    else:
        raise AssertionError("unknown policy field was accepted")


def test_v16_copy_schema_is_limited_to_requested_fields():
    from pathlib import Path
    from model_gateway_service import _copy_format
    prompt = (Path(__file__).parent / "prompts/NEWS_RU_COPY_V16.md").read_text(encoding="utf-8").rstrip()
    prefix = prompt + "\nTask type: draft\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n"
    def schema(instruction, key):
        body = instruction + json.dumps({"rewrite": {key: {"copy": "Example"}}})
        return _copy_format({"model": "qwen35-9b", "response_format": {"type": "json_object"},
                             "messages": [{"role": "user", "content": body}]})
    result = schema(prefix, "text")["json_schema"]["schema"]
    assert result["properties"] == {"text": {"type": "string", "maxLength": 160}}
    assert result["required"] == ["text"] and not result["additionalProperties"]
    assert schema("extra " + prefix, "text") is None
    assert schema(prefix, "evidence_id") is None


@pytest.mark.parametrize("version", ["v12", "v13", "v14", "v15", "v16", "v17"])
def test_only_pinned_new_drafts_use_fixed_output_schema(version):
    from pathlib import Path
    filename = "NEWS_RU_DRAFT_V14.md" if version in ("v14", "v15") else "NEWS_RU_DRAFT_V11.md"
    if version in ("v16", "v17"):
        filename = f"NEWS_RU_DRAFT_{version.upper()}.md"
    prompt = (Path(__file__).parent / "prompts" / filename).read_text(encoding="utf-8").rstrip()
    content = prompt + '\nTask type: draft\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n' + json.dumps(
        {"news_ru_draft_contract_version": "news-ru-draft-segments-" + version}
    )
    calls = []
    with TestClient(create_app(policy(), TOKEN_A, client=fake_upstream(calls))) as client:
        for text in (content, "untrusted " + content, content.replace(version, "v11"),
                     content.replace(version, "v13" if version in ("v14", "v15") else "v14"),
                     content.replace("Task type: draft", "Task type: classify"), content + "!"):
            request = {**completion(), "response_format": {"type": "json_object"},
                       "messages": [{"role": "user", "content": text}]}
            assert client.post("/v1/chat/completions", json=request,
                               headers={"Authorization": f"Bearer {TOKEN_A}"}).status_code == 200
            sent = json.loads(calls[-1].content)
            if text == content:
                schema = sent["response_format"]["json_schema"]["schema"]
                assert schema["properties"]["segments"]["maxItems"] == (2 if version in ("v14", "v15", "v16", "v17") else 4)
                assert set(schema["properties"]["decision"]["enum"]) == {"accept", "review", "reject"}
                assert not schema["additionalProperties"]
                assert sent["messages"] == request["messages"]
            else:
                assert sent == request
