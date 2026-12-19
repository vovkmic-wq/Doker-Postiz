"""Authenticated contract-bound HTTP client for recipes-v1 service roles.

This transport intentionally has no retries. A lost response to a write is
reported as unknown so the caller can inspect the original durable operation.
"""

from __future__ import annotations

import json
import hashlib
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from jsonschema import Draft202012Validator, FormatChecker


CONTRACT_DIR = Path(__file__).parents[1] / "contracts" / "recipes-v1" / "specs" / "integration"
CONTRACT_VERSION = "1"
MAX_JSON_BYTES = 16 * 1024 * 1024
CONTRACT_ARTIFACT_SHA256 = {
    "ROLE_HANDOFFS.json": "3bb1bb2b368aa2b7e1263eccd83220f99b296073361cbe993056f7d3384762ab",
    "openapi.json": "f92c96f36e8165adeb38169ca698d762517513c506a51b350172d0077019c4dd",
    "schemas.json": "616047ed9866cf73aa02f209147df331b6f14d29a01a45305a80c8c90122905c",
}


class ReceptClientError(RuntimeError):
    """Base transport/configuration error without credential-bearing text."""


class ReceptOutcomeUnknown(ReceptClientError):
    """A write may have reached its provider; never retry without inspection."""

    def __init__(self, operation_id: str):
        super().__init__("REMOTE_WRITE_OUTCOME_UNKNOWN")
        self.operation_id = operation_id


class ReceptRequestRejected(ReceptClientError):
    """The provider returned a definite non-success response."""

    def __init__(self, status_code: int, body: Any):
        super().__init__(f"REMOTE_REQUEST_REJECTED:{status_code}")
        self.status_code = status_code
        self.body = body


class ReceptReadFailed(ReceptClientError):
    """A read did not complete; no write retry classification is implied."""


def _canonical(value: Any) -> bytes:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError):
        raise ReceptClientError("REQUEST_JSON_INVALID") from None


def _base_url(value: str) -> str:
    if not isinstance(value, str):
        raise ReceptClientError("SERVICE_URL_INVALID")
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ReceptClientError("SERVICE_URL_INVALID")
    return value.rstrip("/")


class ReceptHTTPClient:
    """Call only operations listed for the authenticated role in the contract."""

    def __init__(
        self,
        *,
        role: str,
        services: dict[str, str],
        tokens: dict[str, str],
        client: httpx.Client | None = None,
        timeout: float = 15.0,
    ):
        self.role = role
        try:
            artifact_bytes = {
                name: (CONTRACT_DIR / name).read_bytes() for name in CONTRACT_ARTIFACT_SHA256
            }
        except OSError:
            raise ReceptClientError("CONTRACT_FILES_INVALID") from None
        if any(
            hashlib.sha256(raw).hexdigest() != CONTRACT_ARTIFACT_SHA256[name]
            for name, raw in artifact_bytes.items()
        ):
            raise ReceptClientError("CONTRACT_ARTIFACT_HASH_MISMATCH")
        try:
            self.handoffs = json.loads(artifact_bytes["ROLE_HANDOFFS.json"])
            self.openapi = json.loads(artifact_bytes["openapi.json"])
            self.schemas = json.loads(artifact_bytes["schemas.json"])
        except json.JSONDecodeError:
            raise ReceptClientError("CONTRACT_FILES_INVALID") from None
        digest = self.handoffs.get("contract_sha256")
        if (
            not isinstance(digest, str)
            or self.openapi.get("x-contract-sha256") != digest
            or self.openapi.get("info", {}).get("version") != "1.3.2"
        ):
            raise ReceptClientError("CONTRACT_DIGEST_MISMATCH")
        role_record = self.handoffs.get("roles", {}).get(role)
        if not isinstance(role_record, dict) or not isinstance(role_record.get("service"), str):
            raise ReceptClientError("ROLE_NOT_REGISTERED")
        self.role_record = role_record
        self.service = role_record["service"]
        if self.service not in tokens:
            raise ReceptClientError("SERVICE_CONFIGURATION_MISSING")
        token = tokens[self.service]
        if not isinstance(token, str) or not token.strip() or any(ch.isspace() for ch in token):
            raise ReceptClientError("SERVICE_TOKEN_INVALID")
        self.services = {name: _base_url(url) for name, url in services.items()}
        self.token = token
        self.client = client or httpx.Client(
            timeout=timeout, follow_redirects=False, trust_env=False
        )
        self._owns_client = client is None

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def post(self, operation_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        operation = self._operation(operation_id)
        if operation.get("method") != "POST" or operation.get("x-effect") not in {
            "read",
            "write",
            "external",
        }:
            raise ReceptClientError("OPERATION_UNSUPPORTED")
        effect_may_have_committed = operation["x-effect"] in {"write", "external"}
        if not isinstance(payload, dict):
            raise ReceptClientError("REQUEST_BODY_INVALID")
        body = _canonical(payload)
        if len(body) > MAX_JSON_BYTES:
            raise ReceptClientError("REQUEST_TOO_LARGE")
        request_errors = list(self._validator(operation, "requestBody").iter_errors(payload))
        if request_errors:
            raise ReceptClientError("REQUEST_SCHEMA_INVALID")
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "X-Recept-Contract": CONTRACT_VERSION,
            "X-Recept-Contract-SHA256": self.handoffs["contract_sha256"],
        }
        provider_role = operation.get("x-provider")
        provider_record = self.handoffs.get("roles", {}).get(provider_role, {})
        provider_service = provider_record.get("service")
        if provider_service not in self.services:
            raise ReceptClientError("PROVIDER_CONFIGURATION_MISSING")
        try:
            response = self.client.post(
                self.services[provider_service] + operation["path"],
                content=body,
                headers=headers,
                follow_redirects=False,
            )
        except httpx.HTTPError:
            if effect_may_have_committed:
                raise ReceptOutcomeUnknown(operation_id) from None
            raise ReceptReadFailed("REMOTE_READ_FAILED") from None
        if 200 <= response.status_code < 300:
            if len(response.content) > MAX_JSON_BYTES:
                if effect_may_have_committed:
                    raise ReceptOutcomeUnknown(operation_id)
                raise ReceptReadFailed("REMOTE_RESPONSE_TOO_LARGE")
            try:
                result = response.json()
            except (json.JSONDecodeError, ValueError):
                if effect_may_have_committed:
                    raise ReceptOutcomeUnknown(operation_id) from None
                raise ReceptReadFailed("REMOTE_RESPONSE_INVALID") from None
            if not isinstance(result, dict):
                if effect_may_have_committed:
                    raise ReceptOutcomeUnknown(operation_id)
                raise ReceptReadFailed("REMOTE_RESPONSE_INVALID")
            response_errors = list(self._validator(operation, "responses").iter_errors(result))
            if response_errors:
                if operation["x-effect"] == "write":
                    raise ReceptOutcomeUnknown(operation_id)
                raise ReceptReadFailed("REMOTE_RESPONSE_INVALID")
            return result
        if response.status_code >= 500 or 300 <= response.status_code < 400:
            if effect_may_have_committed:
                raise ReceptOutcomeUnknown(operation_id)
            raise ReceptReadFailed("REMOTE_READ_FAILED")
        try:
            raw_error = response.json()
        except ValueError:
            raw_error = None
        error_body = {"status": response.status_code}
        if isinstance(raw_error, dict):
            for key in ("code", "category", "recovery", "trace_id"):
                value = raw_error.get(key)
                if isinstance(value, str) and len(value) <= 128:
                    error_body[key] = value
        raise ReceptRequestRejected(response.status_code, error_body)

    def _validator(self, operation: dict[str, Any], section: str) -> Draft202012Validator:
        try:
            if section == "requestBody":
                schema_ref = operation[section]["content"]["application/json"]["schema"]["$ref"]
            else:
                schema_ref = operation[section]["200"]["content"]["application/json"]["schema"][
                    "$ref"
                ]
            prefix = "./schemas.json#/$defs/"
            if not schema_ref.startswith(prefix):
                raise ValueError("unknown schema reference")
            schema_name = schema_ref[len(prefix) :]
            if schema_name not in self.schemas["$defs"]:
                raise ValueError("missing contract schema")
            schema = {
                "$schema": self.schemas["$schema"],
                "$defs": self.schemas["$defs"],
                "$ref": "#/$defs/" + schema_name,
            }
            return Draft202012Validator(schema, format_checker=FormatChecker())
        except (KeyError, TypeError, ValueError):
            raise ReceptClientError("OPERATION_SCHEMA_INVALID") from None

    def _operation(self, operation_id: str) -> dict[str, Any]:
        for path_item in self.openapi.get("paths", {}).values():
            operation = path_item.get("post") if isinstance(path_item, dict) else None
            if not isinstance(operation, dict) or operation.get("operationId") != operation_id:
                continue
            if operation_id not in self.role_record.get(
                "calls", []
            ) or self.role not in operation.get("x-callers", []):
                raise ReceptClientError("ROLE_OPERATION_FORBIDDEN")
            return {
                **operation,
                "method": "POST",
                "path": next(
                    path
                    for path, item in self.openapi["paths"].items()
                    if item.get("post") == operation
                ),
            }
        raise ReceptClientError("OPERATION_NOT_REGISTERED")
