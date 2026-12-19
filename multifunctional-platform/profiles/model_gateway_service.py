"""Per-profile authenticated, bounded OpenAI-compatible model gateway."""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import secrets
import time
from typing import Any

import anyio
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse


UPSTREAM = "http://llama-router:8083/v1"
UPSTREAM_MODELS = f"{UPSTREAM}/models"
UPSTREAM_SOCKET = Path("/run/model-upstream/llama-router.sock")
LOCAL_QWEN_SOCKET = Path("/run/local-qwen/qwen.sock")
_MODEL_ALIASES = {"qwen35-9b", "qwen25-coder-7b"}
_REVIEWER_ALIAS = "qwen25-coder-7b"
_REVIEWER_OUTPUT_LIMIT = 512
_REVIEWER_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "news_reviewer",
        "strict": True,
        "schema": {
            "anyOf": [
                {
                    "type": "object",
                    "properties": {
                        "verified": {"type": "boolean"},
                        "issues": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["verified", "issues"],
                    "additionalProperties": False,
                },
                {
                    "type": "object",
                    "properties": {
                        "language": {"enum": ["ru", "non_ru", "mixed", "uncertain"]},
                        "confidence": {"type": "number"},
                        "reason_code": {"enum": ["RU_CONFIRMED", "NON_RUSSIAN", "MIXED", "UNCERTAIN"]},
                    },
                    "required": ["language", "confidence", "reason_code"],
                    "additionalProperties": False,
                },
            ],
        },
    },
}
_REQUEST_FIELDS = {
    "model", "messages", "temperature", "top_p", "max_tokens", "stream", "stop", "seed",
    "presence_penalty", "frequency_penalty", "response_format", "stream_options", "n", "top_k",
    "store", "chat_template_kwargs",
}
_PROXY_ENV = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")


@dataclass(frozen=True)
class GatewayPolicy:
    instance_id: str
    allowed_models: dict[str, int]
    max_request_bytes: int
    max_response_bytes: int
    requests_per_minute: int
    max_concurrency: int


def validate_policy(value: Any) -> GatewayPolicy:
    """Validate server-side profile scope and model permissions."""
    if not isinstance(value, dict) or set(value) != {
            "schema", "instance_id", "operations", "allowed_models", "max_request_bytes",
            "max_response_bytes", "requests_per_minute", "max_concurrency"}:
        raise ValueError("MODEL_GATEWAY_POLICY_INVALID")
    if (value["schema"] != "news-model-gateway-policy-v1"
            or not isinstance(value["instance_id"], str)
            or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", value["instance_id"])
            or value["operations"] != ["GET /v1/models", "POST /v1/chat/completions"]
            or not isinstance(value["allowed_models"], dict)
            or set(value["allowed_models"]) != _MODEL_ALIASES):
        raise ValueError("MODEL_GATEWAY_POLICY_INVALID")
    limits = value["allowed_models"]
    if any(type(limits[name]) is not int or not 1 <= limits[name] <= 4096 for name in _MODEL_ALIASES):
        raise ValueError("MODEL_GATEWAY_POLICY_INVALID")
    bounds = {
        "max_request_bytes": (1024, 4 * 1024 * 1024),
        "max_response_bytes": (1024, 8 * 1024 * 1024),
        "requests_per_minute": (1, 120),
        "max_concurrency": (1, 4),
    }
    for key, (low, high) in bounds.items():
        if type(value[key]) is not int or not low <= value[key] <= high:
            raise ValueError("MODEL_GATEWAY_POLICY_INVALID")
    return GatewayPolicy(value["instance_id"], dict(limits), value["max_request_bytes"],
                         value["max_response_bytes"], value["requests_per_minute"],
                         value["max_concurrency"])


def _valid_completion_body(payload: Any, policy: GatewayPolicy) -> bool:
    if (not isinstance(payload, dict) or set(payload) - _REQUEST_FIELDS
            or payload.get("model") not in policy.allowed_models
            or payload.get("tools") is not None or payload.get("tool_choice") is not None
            or payload.get("functions") is not None or payload.get("function_call") is not None):
        return False
    if "store" in payload and payload["store"] is not False:
        return False
    if "chat_template_kwargs" in payload:
        template = payload["chat_template_kwargs"]
        if (payload["model"] != "qwen35-9b" or not isinstance(template, dict)
                or set(template) != {"enable_thinking"} or template["enable_thinking"] is not False):
            return False
    messages = payload.get("messages")
    if not isinstance(messages, list) or not 1 <= len(messages) <= 128:
        return False
    for message in messages:
        if (not isinstance(message, dict) or set(message) != {"role", "content"}
                or message["role"] not in {"system", "user", "assistant"}
                or not isinstance(message["content"], str)):
            return False
    maximum = policy.allowed_models[payload["model"]]
    output = payload.get("max_tokens", maximum)
    if type(output) is not int or not 1 <= output <= maximum:
        return False
    for name, lower, upper in (("temperature", 0, 2), ("top_p", 0, 1),
                               ("presence_penalty", -2, 2), ("frequency_penalty", -2, 2)):
        item = payload.get(name)
        if item is not None and (type(item) not in (int, float) or not math.isfinite(item)
                                 or not lower <= item <= upper
                                 or (name == "top_p" and item == 0)):
            return False
    if "seed" in payload and (type(payload["seed"]) is not int or not 0 <= payload["seed"] <= 2**31 - 1):
        return False
    if "n" in payload and payload["n"] != 1:
        return False
    if "top_k" in payload and (type(payload["top_k"]) is not int or not 1 <= payload["top_k"] <= 4096):
        return False
    if "response_format" in payload and payload["response_format"] not in (
            {"type": "text"}, {"type": "json_object"}):
        return False
    if "stream_options" in payload and payload["stream_options"] != {"include_usage": True}:
        return False
    if "stream" in payload and type(payload["stream"]) is not bool:
        return False
    if "stop" in payload and not (isinstance(payload["stop"], str)
                                   or isinstance(payload["stop"], list)
                                   and len(payload["stop"]) <= 4
                                   and all(isinstance(item, str) and len(item) <= 128 for item in payload["stop"])):
        return False
    return True


def _short_draft_format(max_segments=4):
    """Limit generated segments without forcing approval or manufacturing facts."""
    segment = {
        "type": "object",
        "properties": {"text": {"type": "string"}, "evidence_id": {"type": "integer"}},
        "required": ["text", "evidence_id"], "additionalProperties": False,
    }
    fields = {
        "title": {"type": "string"},
        "segments": {"type": "array", "maxItems": max_segments, "items": segment},
        "decision": {"enum": ["accept", "review", "reject"]},
        "reason_codes": {"type": "array", "items": {"type": "string"}},
        "confidence": {"type": "number"},
        "payload": {
            "type": "object",
            "properties": {"optional_trailing_segments": {"enum": [0, 1, 2]}},
            "required": ["optional_trailing_segments"], "additionalProperties": False,
        },
    }
    return {"type": "json_schema", "json_schema": {
        "name": "news_short_draft", "strict": True,
        "schema": {"type": "object", "properties": fields,
                   "required": list(fields), "additionalProperties": False},
    }}


def _copy_format(payload):
    if payload["model"] != "qwen35-9b" or payload.get("response_format") != {"type": "json_object"}:
        return None
    last = payload["messages"][-1]
    prefix, sep, body = last["content"].partition("\nTask type: draft\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n")
    if last["role"] != "user" or not sep or hashlib.sha256(prefix.encode()).hexdigest() != (
        "d8d4bde085076a7879c23cdd20a701739dae763a41211fc3543172a1622faccc"
    ):
        return None
    try:
        wire = json.loads(body)
    except (ValueError, RecursionError):
        return None
    if not isinstance(wire, dict) or set(wire) != {"rewrite"} or not isinstance(wire["rewrite"], dict):
        return None
    keys = list(wire["rewrite"])
    if not keys or not set(keys) <= {"title", "text", "text1", "text2"} or "text" in keys and len(keys) != 1:
        return None
    return {"type": "json_schema", "json_schema": {
        "name": "news_copy_repair", "strict": True,
        "schema": {"type": "object", "properties": {k: {"type": "string", "maxLength": 160} for k in keys},
                   "required": keys, "additionalProperties": False},
    }}


def _short_news_limit(payload) -> int | None:
    if payload["model"] != "qwen35-9b" or payload.get("response_format") != {"type": "json_object"}:
        return None
    last = payload["messages"][-1]
    if last["role"] != "user":
        return None
    instruction, sep, context = last["content"].partition(
        "\nTask type: draft\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n"
    )
    if not sep:
        return None
    digest = hashlib.sha256(instruction.encode()).hexdigest()
    try:
        data = json.loads(context)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    version = data.get("news_ru_draft_contract_version")
    if version == "news-ru-draft-segments-v18" and digest == "464101075b2146a546e3d06e8bbcc39f0462c2bb26f30ed41111883028465680":
        return 2
    if version == "news-ru-draft-segments-v17" and digest == (
        "eead0c4c8ebf84a91282f281f4b85283927c71f194699c2fbebb6cdb4916c16d"
    ):
        return 2
    if version == "news-ru-draft-segments-v16" and digest == (
        "513a8068d91d17d077ab1cca2024e6271ab0767cdfa3e76ed6de088b9cac810b"
    ):
        return 2
    if version in ("news-ru-draft-segments-v14", "news-ru-draft-segments-v15") and digest == (
        "f5ccec3710499cb70058883518f975e55787a641f2350d1b2e5cc6725e74844d"
    ):
        return 2
    if version in ("news-ru-draft-segments-v12", "news-ru-draft-segments-v13") and digest == (
        "71ea492e9eeb69f7de87f98b9aade21870921cb6a9b105d0c087f2b33611e7be"
    ):
        return 4
    return None


class _RateGate:
    def __init__(self, limit: int, concurrency: int):
        self.limit = limit
        self.semaphore = asyncio.Semaphore(concurrency)
        self._times: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire_request(self) -> bool:
        async with self._lock:
            now = time.monotonic()
            while self._times and now - self._times[0] >= 60:
                self._times.popleft()
            if len(self._times) >= self.limit:
                return False
            self._times.append(now)
            return True


class _ModelEventStream(StreamingResponse):
    """Keep the upstream response and concurrency slot until ASGI finishes."""

    def __init__(self, upstream: httpx.Response, lifetime: AsyncExitStack, *,
                 max_bytes: int, headers: dict[str, str]):
        self._lifetime = lifetime
        super().__init__(self._events(upstream, max_bytes), status_code=upstream.status_code,
                         media_type="text/event-stream", headers=headers)

    @staticmethod
    async def _events(upstream: httpx.Response, max_bytes: int):
        total = 0
        try:
            async for chunk in upstream.aiter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise RuntimeError("MODEL_GATEWAY_RESPONSE_TOO_LARGE")
                yield chunk
        except httpx.HTTPError:
            # Headers are already sent. Abort the transfer without a terminal
            # event so the client sees an unknown outcome.
            raise RuntimeError("MODEL_GATEWAY_UPSTREAM_UNKNOWN") from None

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                await self._lifetime.aclose()


def create_app(policy_value: dict, token: str, *, client: httpx.AsyncClient | None = None,
               upstream_socket: str | None = None, local_qwen_socket: str | None = None) -> FastAPI:
    policy = validate_policy(policy_value)
    if not isinstance(token, str) or len(token) < 32 or any(char.isspace() for char in token):
        raise ValueError("MODEL_GATEWAY_TOKEN_INVALID")
    if upstream_socket is not None and (
        client is not None or upstream_socket != str(UPSTREAM_SOCKET)
        or UPSTREAM_SOCKET.is_symlink() or not UPSTREAM_SOCKET.is_socket()
    ):
        raise ValueError("MODEL_GATEWAY_UPSTREAM_SOCKET_INVALID")
    if local_qwen_socket is not None and (
        local_qwen_socket != str(LOCAL_QWEN_SOCKET)
        or LOCAL_QWEN_SOCKET.is_symlink() or not LOCAL_QWEN_SOCKET.is_socket()
        or "qwen35-9b" not in policy.allowed_models
    ):
        raise ValueError("MODEL_GATEWAY_LOCAL_QWEN_SOCKET_INVALID")
    gate = _RateGate(policy.requests_per_minute, policy.max_concurrency)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if client is None:
            transport = httpx.AsyncHTTPTransport(uds=upstream_socket, trust_env=False) if upstream_socket else None
            app.state.client = httpx.AsyncClient(
                trust_env=False, timeout=httpx.Timeout(600.0, connect=3.0), transport=transport,
            )
            app.state.owns_client = True
        else:
            app.state.client = client
            app.state.owns_client = False
        app.state.local_qwen = None
        try:
            if local_qwen_socket:
                app.state.local_qwen = httpx.AsyncClient(
                    transport=httpx.AsyncHTTPTransport(uds=local_qwen_socket, trust_env=False),
                    trust_env=False, timeout=httpx.Timeout(600.0, connect=3.0),
                )
            yield
        finally:
            if app.state.local_qwen is not None:
                await app.state.local_qwen.aclose()
            if app.state.owns_client:
                await app.state.client.aclose()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.policy = policy
    app.state.token = token

    def authorized(request: Request) -> bool:
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer "):
            return False
        return secrets.compare_digest(header[7:], token)

    @app.get("/health/live")
    async def live():
        return {"state": "live"}

    @app.get("/health/ready")
    async def ready():
        try:
            response = await app.state.client.get(UPSTREAM_MODELS, timeout=3.0)
            response.raise_for_status()
            rows = response.json().get("data")
            aliases = {row.get("id") for row in rows if isinstance(row, dict)} if isinstance(rows, list) else set()
            required = set(policy.allowed_models)
            if app.state.local_qwen is not None:
                local = await app.state.local_qwen.get(UPSTREAM_MODELS, timeout=3.0)
                local.raise_for_status()
                if not any(row.get("id") == "qwen35-9b" for row in local.json()["data"]):
                    raise ValueError
                required.remove("qwen35-9b")
            if not required <= aliases:
                raise ValueError
        except Exception:
            return JSONResponse({"state": "not_ready"}, status_code=503)
        return {"state": "ready"}

    @app.get("/v1/models")
    async def models(request: Request):
        if not authorized(request):
            return JSONResponse({"code": "MODEL_GATEWAY_AUTH_REQUIRED"}, status_code=401)
        return {"object": "list", "data": [
            {"id": alias, "object": "model", "created": 0, "owned_by": "editorial-model-gateway"}
            for alias in sorted(policy.allowed_models)
        ]}

    @app.post("/v1/chat/completions")
    async def completions(request: Request):
        if not authorized(request):
            return JSONResponse({"code": "MODEL_GATEWAY_AUTH_REQUIRED"}, status_code=401)
        length = request.headers.get("content-length")
        if length and (not length.isdigit() or int(length) > policy.max_request_bytes):
            return JSONResponse({"code": "MODEL_GATEWAY_REQUEST_TOO_LARGE"}, status_code=413)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > policy.max_request_bytes:
                return JSONResponse({"code": "MODEL_GATEWAY_REQUEST_TOO_LARGE"}, status_code=413)
            body.extend(chunk)
        try:
            payload = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JSONResponse({"code": "MODEL_GATEWAY_INVALID_REQUEST"}, status_code=400)
        if not _valid_completion_body(payload, policy):
            return JSONResponse({"code": "MODEL_GATEWAY_REQUEST_REJECTED"}, status_code=422)
        # OpenCode 2.0.17 explicitly disables provider-side storage.
        payload.pop("store", None)
        if payload["model"] == _REVIEWER_ALIAS and payload.get("response_format") == {"type": "json_object"}:
            payload["response_format"] = _REVIEWER_RESPONSE_FORMAT
            maximum = policy.allowed_models[_REVIEWER_ALIAS]
            payload["max_tokens"] = min(payload.get("max_tokens", maximum), _REVIEWER_OUTPUT_LIMIT)
        if limit := _short_news_limit(payload):
            payload["response_format"] = _short_draft_format(limit)
        elif repair_format := _copy_format(payload):
            payload["response_format"] = repair_format
        if not await gate.acquire_request():
            return JSONResponse({"code": "MODEL_GATEWAY_QUOTA_EXCEEDED"}, status_code=429,
                                headers={"Retry-After": "60"})
        async with AsyncExitStack() as lifetime:
            await lifetime.enter_async_context(gate.semaphore)
            try:
                selected = (app.state.local_qwen if payload["model"] == "qwen35-9b"
                            and app.state.local_qwen is not None else app.state.client)
                upstream = await lifetime.enter_async_context(selected.stream(
                    "POST", UPSTREAM + "/chat/completions", json=payload,
                    headers={"accept": "text/event-stream, application/json"},
                ))
                media_type = upstream.headers.get("content-type", "application/json").split(";", 1)[0].strip().lower()
                headers = {key: value for key, value in upstream.headers.items()
                           if key.lower() in {"retry-after", "x-request-id"}}
                if payload.get("stream") is True and upstream.is_success and media_type == "text/event-stream":
                    return _ModelEventStream(upstream, lifetime.pop_all(),
                                             max_bytes=policy.max_response_bytes, headers=headers)
                chunks = []
                total = 0
                async for chunk in upstream.aiter_bytes():
                    total += len(chunk)
                    if total > policy.max_response_bytes:
                        return JSONResponse({"code": "MODEL_GATEWAY_RESPONSE_TOO_LARGE"}, status_code=502)
                    chunks.append(chunk)
            except httpx.HTTPError:
                return JSONResponse({"code": "MODEL_GATEWAY_UPSTREAM_UNKNOWN"}, status_code=503)
        return Response(content=b"".join(chunks), status_code=upstream.status_code,
                        media_type=media_type, headers=headers)

    return app


def _read_private_file(env_name: str) -> bytes:
    name = os.environ.get(env_name)
    path = Path(name) if name else None
    if path is None or path.is_symlink() or not path.is_file():
        raise ValueError("MODEL_GATEWAY_INPUT_FILE_INVALID")
    return path.read_bytes()


def main() -> int:
    import max_postiz_agent
    import uvicorn

    if (max_postiz_agent.__version__ != "0.15.28"
            or importlib.metadata.version("max-postiz-agent") != "0.15.28"):
        raise SystemExit(78)
    policy = json.loads(_read_private_file("MODEL_GATEWAY_POLICY_FILE"))
    token = _read_private_file("MODEL_GATEWAY_TOKEN_FILE").decode("utf-8").strip()
    for name in _PROXY_ENV:
        os.environ.pop(name, None)
    app = create_app(policy, token, upstream_socket=os.environ.get("MODEL_GATEWAY_UPSTREAM_SOCKET"),
                     local_qwen_socket=os.environ.get("MODEL_GATEWAY_LOCAL_QWEN_SOCKET"))
    # The only listener is inside a Compose network with no published port.
    uvicorn.run(app, host="0.0.0.0", port=8083, log_level="warning", access_log=False)  # noqa: S104
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
