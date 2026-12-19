"""Authenticated contract HTTP boundary for the synthetic recipe model island."""

import hmac
import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
import asyncio
from starlette.concurrency import run_in_threadpool

from recipe_task_contract import _validator
from recept_http import CONTRACT_DIR
from state_store_service import CONTRACT_SHA256, MAX_BODY_BYTES, _load_credentials
from hashlib import sha256


ROUTES = {
    "S12": {"model.infer": "infer", "model.status": "status"},
    "S13": {"opencode.infer": "infer", "opencode.status": "status"},
    "S14": {"translation.infer": "infer", "translation.status": "status"},
    "S15": {"review-runtime.infer": "arm", "review-runtime.status": "status"},
}


def create_model_app(role, backend, credentials, *, provider_token=None):
    handoffs = json.loads((CONTRACT_DIR / "ROLE_HANDOFFS.json").read_bytes())
    openapi = json.loads((CONTRACT_DIR / "openapi.json").read_bytes())
    auth = _load_credentials(credentials, handoffs)
    table = {
        p: v["post"]
        for p, v in openapi["paths"].items()
        if v.get("post", {}).get("operationId") in ROUTES[role]
    }
    if role == "S15" and (not provider_token or len(provider_token) < 16):
        raise ValueError("RECIPE_PROVIDER_CREDENTIAL_REQUIRED")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def fail(status, code):
        return JSONResponse(
            {
                "code": code,
                "message": "Recipe operation could not be confirmed.",
                "category": "auth"
                if status in {401, 403}
                else "dependency"
                if status == 503
                else "validation",
                "recovery": "reconcile" if status == 503 else "fix_input",
            },
            status_code=status,
        )

    async def content(request):
        buf = bytearray()
        async for chunk in request.stream():
            if len(buf) + len(chunk) > MAX_BODY_BYTES:
                raise ValueError("MAX_BODY")
            buf.extend(chunk)
        return bytes(buf)

    async def route(request: Request):
        op = table[request.url.path]
        header = request.headers.get("Authorization", "")
        principal = (
            auth.get(sha256(header.removeprefix("Bearer ").encode()).hexdigest())
            if header.startswith("Bearer ")
            else None
        )
        if not principal or principal["role"] not in op["x-callers"]:
            return fail(403, "ACCESS_DENIED")
        if (
            request.headers.get("X-Recept-Contract") != "1"
            or request.headers.get("X-Recept-Contract-SHA256") != CONTRACT_SHA256
        ):
            return fail(412, "CONTRACT_MISMATCH")
        try:
            body = json.loads(await content(request))
            schema = op["requestBody"]["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]
            if not _validator(schema).is_valid(body):
                return fail(400, "INVALID_INPUT")
        except (ValueError, TypeError):
            return fail(400, "INVALID_INPUT")
        try:
            out = await run_in_threadpool(getattr(backend, ROUTES[role][op["operationId"]]), body)
            schema = op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]
            if not _validator(schema).is_valid(out):
                return fail(503, "INVALID_MODEL_OBSERVATION")
            return JSONResponse(out)
        except Exception:
            return fail(503, "MODEL_OPERATION_UNCONFIRMED")

    for path in table:
        app.add_api_route(path, route, methods=["POST"])
    if role == "S15":

        def is_native(request):
            return hmac.compare_digest(
                request.headers.get("Authorization", "").encode(), ("Bearer " + provider_token).encode()
            )

        @app.get("/v1/models")
        def models(request: Request):
            if not is_native(request):
                return fail(403, "ACCESS_DENIED")
            return {
                "object": "list",
                "data": [{"id": backend.policy["model"], "object": "model", "owned_by": "recipe-review"}],
            }

        @app.post("/v1/chat/completions")
        async def completion(request: Request):
            if not is_native(request):
                return fail(403, "ACCESS_DENIED")
            try:
                raw = await content(request)
                if backend.policy.get("wire") == "opencode-2.0.17-openai-sse-v1":

                    async def events():
                        task = asyncio.create_task(run_in_threadpool(backend.complete, raw))
                        try:
                            while not task.done():
                                if (await asyncio.wait({task}, timeout=10))[0]:
                                    break
                                yield b": waiting for verified response\n\n"
                            yield await task
                        except Exception:
                            # A truncated SSE stream carries no valid terminal observation.
                            return

                    return StreamingResponse(events(), media_type="text/event-stream")
                response = await run_in_threadpool(backend.complete, raw)
                return Response(response, media_type="application/json")
            except Exception:
                return fail(503, "MODEL_OPERATION_UNCONFIRMED")

    @app.get("/health")
    def health():
        return {"role": role, "agent": "0.15.28"}

    return app
