"""Contract-bound S23 HTTP entrypoint and one-shot C03 send adapter."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from jsonschema import Draft202012Validator, FormatChecker

from effect_executor import EffectExecutor
from recept_http import CONTRACT_ARTIFACT_SHA256, CONTRACT_VERSION, ReceptRequestRejected


CONTRACT_DIR = Path(__file__).parents[1] / "contracts" / "recipes-v1" / "specs" / "integration"
CONTRACT_SHA256 = "908e707339326297f98cfa92bd94468536afebf163a1b04cdf71cd37c48e65e9"
MAX_BODY_BYTES = 16 * 1024 * 1024
_SUBJECT = re.compile(r"^[a-z][a-z0-9._:-]{0,127}$")


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _contract(directory: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    names = ("ROLE_HANDOFFS.json", "openapi.json", "schemas.json")
    try:
        raw = {name: (directory / name).read_bytes() for name in names}
        if any(hashlib.sha256(raw[name]).hexdigest() != CONTRACT_ARTIFACT_SHA256[name]
               for name in names):
            raise ValueError
        handoffs, openapi, schemas = (json.loads(raw[name]) for name in names)
    except (OSError, ValueError, json.JSONDecodeError):
        raise RuntimeError("S23_CONTRACT_HASH_MISMATCH") from None
    if (handoffs.get("contract_sha256") != CONTRACT_SHA256
            or openapi.get("x-contract-sha256") != CONTRACT_SHA256):
        raise RuntimeError("S23_CONTRACT_DIGEST_MISMATCH")
    return handoffs, openapi, schemas


def _validate_credentials(credentials: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    if not isinstance(credentials, list) or not credentials:
        raise RuntimeError("S23_CREDENTIALS_INVALID")
    by_hash: dict[str, dict[str, str]] = {}
    for item in credentials:
        if not isinstance(item, dict) or set(item) != {"token_sha256", "role", "subject"}:
            raise RuntimeError("S23_CREDENTIALS_INVALID")
        token_hash, role, subject = item["token_sha256"], item["role"], item["subject"]
        if (not isinstance(token_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", token_hash)
                or role != "S22" or not isinstance(subject, str) or not _SUBJECT.fullmatch(subject)
                or token_hash in by_hash):
            raise RuntimeError("S23_CREDENTIALS_INVALID")
        by_hash[token_hash] = {"role": role, "subject": subject}
    return by_hash


def _validator(schemas: dict[str, Any], name: str) -> Draft202012Validator:
    document = {"$schema": schemas["$schema"], "$defs": schemas["$defs"],
                "$ref": f"#/$defs/{name}"}
    Draft202012Validator.check_schema(schemas["$defs"][name])
    return Draft202012Validator(document, format_checker=FormatChecker())


def _error(code: str, status: int, recovery: str = "fix_input") -> JSONResponse:
    return JSONResponse({"code": code, "category": "auth" if status in (401, 403) else "validation",
                         "message": "The max-browser request could not be accepted.",
                         "recovery": recovery}, status_code=status)


class EffectBoundMaxBrowserSend:
    """Bind a native MAX adapter callback to the S23 one-time effect gate."""

    def __init__(self, *, state_client, executor_identity: str,
                 native_send: Callable[[dict[str, Any]], dict[str, Any]],
                 preclick_guard: Callable[[dict[str, Any]], bool], schemas: dict[str, Any],
                 clock: Callable[[], datetime] | None = None):
        self.effect = EffectExecutor(state_client=state_client, executor_role="S23",
                                     executor_identity=executor_identity)
        self.identity = executor_identity
        self.native_send = native_send
        self.preclick_guard = preclick_guard
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.receipt_validator = _validator(schemas, "DeliveryTransportReceipt")

    def _assert_effect_window_open(self, request: dict[str, Any]) -> None:
        now = self.clock()
        if now.tzinfo is None:
            raise ValueError("S23_CLOCK_MUST_BE_TIMEZONE_AWARE")
        try:
            lease_until = datetime.fromisoformat(request["lease"]["not_after"].replace("Z", "+00:00"))
            permit_until = datetime.fromisoformat(request["permit"]["not_after"].replace("Z", "+00:00"))
        except (AttributeError, TypeError, ValueError):
            raise ValueError("DELIVERY_EXPIRY_INVALID") from None
        if (lease_until.tzinfo is None or permit_until.tzinfo is None
                or now.astimezone(timezone.utc) >= lease_until.astimezone(timezone.utc)
                or now.astimezone(timezone.utc) >= permit_until.astimezone(timezone.utc)):
            raise ValueError("DELIVERY_EFFECT_EXPIRED")

    def __call__(self, request: dict[str, Any]) -> dict[str, Any]:
        snapshot = request["snapshot"]
        body = snapshot["body"]
        self._assert_effect_window_open(request)
        body_hash = hashlib.sha256(_canonical(body)).hexdigest()
        if (body_hash != snapshot["snapshot_hash"]
                or body_hash != snapshot["snapshot_asset"]["sha256"]
                or request["dispatch"]["snapshot_hash"] != body_hash
                or request["dispatch"]["dispatch_id"] != body["dispatch_id"]
                or request["lease"]["target"] != body["target"]
                or request["permit"]["executor_role"] != "S23"
                or request["permit"]["executor_identity"] != self.identity):
            raise ValueError("DELIVERY_SNAPSHOT_BINDING_MISMATCH")

        captured: dict[str, Any] = {}

        def execute_once() -> dict[str, Any]:
            if self.preclick_guard(request) is not True:
                raise RuntimeError("MAX_PRECLICK_GUARD_REJECTED")
            self._assert_effect_window_open(request)
            native = self.native_send(request)
            if not isinstance(native, dict) or not isinstance(native.get("outcome"), dict):
                raise ValueError("MAX_NATIVE_RESULT_INVALID")
            receipt = native.get("receipt")
            if (not isinstance(receipt, dict)
                    or next(self.receipt_validator.iter_errors(receipt), None) is not None):
                raise ValueError("MAX_TRANSPORT_RECEIPT_INVALID")
            expected_effect = {
                "effect_id": request["permit"]["effect_id"],
                "operation_id": request["permit"]["operation_id"],
                "input_hash": request["permit"]["input_hash"],
            }
            expected_state = {"succeeded": "published_unverified",
                              "failed_known": "failed_known", "unknown": "unknown"}.get(
                                  native["outcome"].get("state"))
            if (receipt["dispatch"] != request["dispatch"]
                    or receipt["effect"] != expected_effect
                    or receipt["target"] != body["target"]
                    or receipt["transport_role"] != "S23"
                    or receipt["state"] != expected_state):
                raise ValueError("MAX_TRANSPORT_RECEIPT_BINDING_MISMATCH")
            captured["receipt"] = receipt
            result = {"outcome": native["outcome"]}
            if "asset_pin_receipts" in native:
                result["asset_pin_receipts"] = native["asset_pin_receipts"]
            return result

        durable = self.effect.run_inspected_effect_once(
            permit=request["permit"], grant=request["grant"], execute=execute_once,
        )
        if durable.get("state") != "applied" or "receipt" not in captured:
            raise RuntimeError("MAX_EFFECT_RESULT_NOT_DURABLE")
        return captured["receipt"]


def create_app(*, handler: EffectBoundMaxBrowserSend,
               credentials: list[dict[str, Any]], contract_dir: Path | None = None) -> FastAPI:
    """Create S23 endpoint; credential records contain token hashes only."""
    if not isinstance(handler, EffectBoundMaxBrowserSend):
        raise RuntimeError("S23_EFFECT_GATE_REQUIRED")
    directory = contract_dir or CONTRACT_DIR
    handoffs, openapi, schemas = _contract(directory)
    credentials_by_hash = _validate_credentials(credentials)
    operation_item = next(((path, item.get("post")) for path, item in openapi["paths"].items()
                           if isinstance(item, dict) and isinstance(item.get("post"), dict)
                           and item["post"].get("operationId") == "max_browser.send"), None)
    operation_path, operation = operation_item if operation_item else (None, None)
    handoff = handoffs.get("operations", {}).get("max_browser.send", {})
    if (not operation or openapi.get("info", {}).get("version") != "1.3.2"
            or operation_path != "/v1/max-browser/send"
            or operation.get("x-provider") != "S23"
            or operation.get("x-callers") != ["S22"]
            or handoff.get("provider") != "S23" or handoff.get("callers") != ["S22"]
            or handoff.get("method") != "POST" or handoff.get("path") != operation_path
            or handoff.get("request") != "DeliveryMaxSendRequest"
            or handoff.get("response") != "DeliveryTransportReceipt"):
        raise RuntimeError("S23_OPERATION_CONTRACT_INVALID")
    request_validator = _validator(schemas, "DeliveryMaxSendRequest")
    response_validator = _validator(schemas, "DeliveryTransportReceipt")
    app = FastAPI(title="Recept S23 MAX Browser", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health/live")
    def live():
        return {"state": "live", "role": "S23"}

    @app.post("/v1/max-browser/send")
    async def send(request: Request):
        if (request.headers.get("X-Recept-Contract") != CONTRACT_VERSION
                or request.headers.get("X-Recept-Contract-SHA256") != CONTRACT_SHA256):
            return _error("CONTRACT_MISMATCH", 412)
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer ") or not auth[7:] or any(c.isspace() for c in auth[7:]):
            return _error("AUTH_REQUIRED", 401, "operator")
        token_hash = hashlib.sha256(auth[7:].encode("utf-8")).hexdigest()
        principal = next((value for key, value in credentials_by_hash.items()
                          if hmac.compare_digest(key, token_hash)), None)
        if principal is None or principal["role"] != "S22":
            return _error("ACCESS_DENIED", 403, "operator")
        chunks = []
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_BODY_BYTES:
                return _error("REQUEST_TOO_LARGE", 413)
            chunks.append(chunk)
        raw = b"".join(chunks)
        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return _error("INVALID_INPUT", 400)
        if not isinstance(payload, dict) or next(request_validator.iter_errors(payload), None):
            return _error("REQUEST_SCHEMA_INVALID", 400)
        try:
            response = handler(payload)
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
            return JSONResponse({"code": "MAX_EFFECT_OUTCOME_UNKNOWN", "category": "dependency",
                                 "message": "The transport outcome could not be confirmed.",
                                 "recovery": "reconcile"}, status_code=503)
        except Exception:
            # The operation is external. The caller must treat a lost/failed
            # response as unknown and reconcile the durable effect before acting.
            return JSONResponse({"code": "MAX_EFFECT_OUTCOME_UNKNOWN", "category": "dependency",
                                 "message": "The transport outcome could not be confirmed.",
                                 "recovery": "reconcile"}, status_code=503)
        if not isinstance(response, dict) or next(response_validator.iter_errors(response), None):
            return JSONResponse({"code": "MAX_RECEIPT_INVALID", "category": "dependency",
                                 "message": "The transport receipt could not be confirmed.",
                                 "recovery": "reconcile"}, status_code=503)
        return response

    return app
