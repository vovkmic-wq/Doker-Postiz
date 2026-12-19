"""S22 one-shot relay to the S23 executor; it never retries or verifies delivery."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from jsonschema import Draft202012Validator, FormatChecker

from recept_http import (
    CONTRACT_VERSION,
    ReceptHTTPClient,
    ReceptOutcomeUnknown,
    ReceptRequestRejected,
)


CONTRACT_SHA256 = "908e707339326297f98cfa92bd94468536afebf163a1b04cdf71cd37c48e65e9"
MAX_BODY_BYTES = 16 * 1024 * 1024
S23_URL = "http://max-browser:18023"
S23_OPERATION = "max_browser.send"
_SUBJECT = re.compile(r"^[a-z][a-z0-9._:-]{0,127}$")
_CALLER_INGRESS = {"S21": "postiz_provider", "S29": "publisher_reply"}


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate JSON key")
        value[key] = item
    return value


def _error(code: str, status: int, recovery: str) -> JSONResponse:
    return JSONResponse(
        {
            "code": code,
            "category": "auth" if status in {401, 403} else "dependency",
            "message": "The MAX bridge could not complete the dispatch request.",
            "recovery": recovery,
        },
        status_code=status,
    )


def _credentials(raw: Any) -> dict[str, dict[str, str]]:
    if not isinstance(raw, list) or not raw:
        raise RuntimeError("S22_CREDENTIALS_INVALID")
    result: dict[str, dict[str, str]] = {}
    for row in raw:
        if not isinstance(row, dict) or set(row) != {"token_sha256", "role", "subject"}:
            raise RuntimeError("S22_CREDENTIALS_INVALID")
        digest, role, subject = row["token_sha256"], row["role"], row["subject"]
        if (
            not isinstance(digest, str)
            or not re.fullmatch(r"[a-f0-9]{64}", digest)
            or not isinstance(role, str)
            or role not in _CALLER_INGRESS
            or not isinstance(subject, str)
            or not _SUBJECT.fullmatch(subject)
            or digest in result
        ):
            raise RuntimeError("S22_CREDENTIALS_INVALID")
        result[digest] = {"role": role, "subject": subject}
    return result


def _request_validator(client: ReceptHTTPClient) -> Draft202012Validator:
    operation = next(
        (
            item.get("post")
            for item in client.openapi.get("paths", {}).values()
            if isinstance(item, dict)
            and isinstance(item.get("post"), dict)
            and item["post"].get("operationId") == "max.dispatch"
        ),
        None,
    )
    handoff = client.handoffs.get("operations", {}).get("max.dispatch", {})
    role = client.handoffs.get("roles", {}).get("S22", {})
    if (
        client.role != "S22"
        or role.get("service") != "max-bridge"
        or operation is None
        or operation.get("x-provider") != "S22"
        or operation.get("x-callers") != ["S21", "S29"]
        or handoff.get("provider") != "S22"
        or handoff.get("callers") != ["S21", "S29"]
        or handoff.get("method") != "POST"
        or handoff.get("path") != "/v1/max-bridge/dispatch"
        or handoff.get("request") != "DeliveryMaxDispatchRequest"
        or handoff.get("response") != "DeliveryTransportReceipt"
        or client.services != {"max-browser": S23_URL}
        or S23_OPERATION not in role.get("calls", [])
    ):
        raise RuntimeError("S22_OPERATION_CONTRACT_INVALID")
    schemas = client.schemas
    schema = {
        "$schema": schemas["$schema"],
        "$defs": schemas["$defs"],
        "$ref": "#/$defs/DeliveryMaxDispatchRequest",
    }
    Draft202012Validator.check_schema(schemas["$defs"]["DeliveryMaxDispatchRequest"])
    return Draft202012Validator(schema, format_checker=FormatChecker())


def create_app(*, client: ReceptHTTPClient, credentials: Any) -> FastAPI:
    """Build an internal-only relay. Credentials contain inbound hashes only."""
    if not isinstance(client, ReceptHTTPClient):
        raise RuntimeError("S22_CONTRACT_CLIENT_REQUIRED")
    credentials_by_hash = _credentials(credentials)
    validator = _request_validator(client)
    app = FastAPI(title="Recept S22 MAX Bridge", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health/live")
    def live():
        return {"state": "live", "role": "S22"}

    @app.post("/v1/max-bridge/dispatch")
    async def dispatch(request: Request):
        if (
            request.headers.get("X-Recept-Contract") != CONTRACT_VERSION
            or request.headers.get("X-Recept-Contract-SHA256") != CONTRACT_SHA256
        ):
            return _error("CONTRACT_MISMATCH", 412, "operator")
        authorization = request.headers.get("Authorization", "")
        if (
            not authorization.startswith("Bearer ")
            or not authorization[7:]
            or any(char.isspace() for char in authorization[7:])
        ):
            return _error("AUTH_REQUIRED", 401, "operator")
        token_digest = hashlib.sha256(authorization[7:].encode("utf-8")).hexdigest()
        principal = next(
            (
                value
                for expected, value in credentials_by_hash.items()
                if hmac.compare_digest(expected, token_digest)
            ),
            None,
        )
        if principal is None:
            return _error("ACCESS_DENIED", 403, "operator")

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                return _error("REQUEST_TOO_LARGE", 413, "fix_input")
            body.extend(chunk)
        try:
            payload = json.loads(bytes(body), object_pairs_hook=_unique_object)
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            return _error("REQUEST_INVALID", 400, "fix_input")
        if (
            not isinstance(payload, dict)
            or payload.get("ingress") != _CALLER_INGRESS[principal["role"]]
            or next(validator.iter_errors(payload), None) is not None
        ):
            return _error("REQUEST_SCHEMA_INVALID", 400, "fix_input")

        # S22 removes only its ingress mapping. Snapshot, permit, grant and lease
        # are passed byte-for-byte as values to the single authorized S23 call.
        send_payload = {
            key: payload[key]
            for key in ("dispatch", "snapshot", "lease", "grant", "permit", "trace_id")
        }
        try:
            receipt = client.post(S23_OPERATION, send_payload)
        except ReceptOutcomeUnknown:
            return _error("MAX_EFFECT_OUTCOME_UNKNOWN", 503, "reconcile")
        except ReceptRequestRejected as exc:
            body = exc.body if isinstance(exc.body, dict) else {}
            code, category, recovery = body.get("code"), body.get("category"), body.get("recovery")
            if (isinstance(code, str) and re.fullmatch(r"STORAGE_ADMISSION_[A-Z0-9_]{1,80}", code)
                    and category in {"policy", "dependency"}
                    and recovery in {"wait", "operator"}):
                return JSONResponse({
                    "code": code, "category": category,
                    "message": "Storage admission denied this new send before transport execution.",
                    "recovery": recovery,
                }, status_code=429)
            return _error("MAX_DISPATCH_REJECTED", exc.status_code, "fix_input")
        except Exception:
            # Do not retry writes. The caller must reconcile the existing effect.
            return _error("MAX_EFFECT_OUTCOME_UNKNOWN", 503, "reconcile")
        return JSONResponse(receipt, status_code=200)

    return app


def _read_json(path_env: str, *, limit: int) -> Any:
    value = os.environ.get(path_env)
    if not value:
        raise RuntimeError("S22_RUNTIME_CONFIGURATION_INVALID")
    try:
        with Path(value).open("rb") as stream:
            payload = stream.read(limit + 1)
        if not payload or len(payload) > limit:
            raise ValueError
        return json.loads(payload, object_pairs_hook=_unique_object)
    except (OSError, ValueError, UnicodeError):
        raise RuntimeError("S22_RUNTIME_CONFIGURATION_INVALID") from None


def build_runtime_app() -> FastAPI:
    credentials = _read_json("S22_INGRESS_CREDENTIALS_FILE", limit=1024 * 1024)
    token_path = os.environ.get("S22_TO_S23_TOKEN_FILE")
    if not token_path:
        raise RuntimeError("S22_RUNTIME_CONFIGURATION_INVALID")
    try:
        with Path(token_path).open("rb") as stream:
            raw_token = stream.read(4097).decode("utf-8").strip()
    except (OSError, UnicodeError):
        raise RuntimeError("S22_RUNTIME_CONFIGURATION_INVALID") from None
    if not raw_token or len(raw_token) > 4096 or any(c.isspace() for c in raw_token):
        raise RuntimeError("S22_RUNTIME_CONFIGURATION_INVALID")
    client = ReceptHTTPClient(
        role="S22",
        services={"max-browser": S23_URL},
        tokens={"max-bridge": raw_token},
    )
    app = create_app(client=client, credentials=credentials)
    app.router.add_event_handler("shutdown", client.close)
    return app


def main() -> None:
    uvicorn.run(build_runtime_app(), host="0.0.0.0", port=18022, access_log=False)  # noqa: S104


if __name__ == "__main__":
    main()
