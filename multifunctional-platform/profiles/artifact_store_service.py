"""Runnable S06 service boundary for the existing C05 volume artifact store."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from artifact_store import VolumeAssetStore
from artifact_store_api import attach_artifact_store_api


CONTRACT_VERSION = "1"
CONTRACT_SHA256 = "523940db1f6c5f4fab2aee80f0a8d9fcea2db8a5c8c4163f4c6c0f7182f27e6a"
_PACKAGED_CONTRACT_DIR = Path(__file__).parent / "contracts/recipes-v1/specs/integration"
CONTRACT_DIR = (_PACKAGED_CONTRACT_DIR if _PACKAGED_CONTRACT_DIR.is_dir()
                else Path(__file__).parents[1] / "contracts/recipes-v1/specs/integration")
_ALLOWED_SCOPES = {"source", "preparation", "editorial", "publishing", "feedback",
                   "advertising", "maintenance"}
_SERVICE_SUBJECT = re.compile(r"^[a-z][a-z0-9._:-]{0,127}$")
_KEY_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


def _contract_operations() -> dict[tuple[str, str], dict[str, Any]]:
    try:
        artifacts = {
            name: (CONTRACT_DIR / name).read_bytes()
            for name in ("ROLE_HANDOFFS.json", "openapi.json", "schemas.json")
        }
        contract = json.loads(artifacts["ROLE_HANDOFFS.json"])
    except (OSError, json.JSONDecodeError):
        raise RuntimeError("S06_CONTRACT_UNAVAILABLE") from None
    expected_hashes = {
        "ROLE_HANDOFFS.json": "82c5f90efc67bf0a48f3e91ca56c5fe767d15ae9a1677f4364c198085d157515",
        "openapi.json": "6080f743993cf7326656051aaa916db3508256807e1981bdb1394c9ee6934a88",
        "schemas.json": "616047ed9866cf73aa02f209147df331b6f14d29a01a45305a80c8c90122905c",
    }
    if (any(hashlib.sha256(artifacts[name]).hexdigest() != digest
            for name, digest in expected_hashes.items())
            or contract.get("contract_sha256") != CONTRACT_SHA256):
        raise RuntimeError("S06_CONTRACT_HASH_MISMATCH")
    operations = {}
    for operation in contract.get("operations", {}).values():
        if operation.get("provider") == "S06":
            operations[(operation["method"], operation["path"])] = operation
    if not operations:
        raise RuntimeError("S06_CONTRACT_EMPTY")
    return operations


def _validate_credentials(credentials: Any, operations: dict[tuple[str, str], dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if not isinstance(credentials, list) or not credentials:
        raise RuntimeError("S06_CREDENTIALS_INVALID")
    result: dict[str, dict[str, Any]] = {}
    for credential in credentials:
        if not isinstance(credential, dict) or set(credential) != {
            "token_sha256", "role", "subject", "read_scopes", "write_scopes"
        }:
            raise RuntimeError("S06_CREDENTIALS_INVALID")
        digest, role, subject = (credential.get(key) for key in ("token_sha256", "role", "subject"))
        if (not isinstance(digest, str) or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)
                or not isinstance(role, str) or role not in {f"S{number:02d}" for number in range(1, 43)}
                or not isinstance(subject, str) or not _SERVICE_SUBJECT.fullmatch(subject)):
            raise RuntimeError("S06_CREDENTIALS_INVALID")
        if digest in result:
            raise RuntimeError("S06_CREDENTIALS_DUPLICATE")
        for field in ("read_scopes", "write_scopes"):
            scopes = credential[field]
            if not isinstance(scopes, list) or any(
                not isinstance(scope, str) or scope not in _ALLOWED_SCOPES for scope in scopes
            ) or len(scopes) != len(set(scopes)):
                raise RuntimeError("S06_CREDENTIALS_INVALID")
        if not credential["read_scopes"] and not credential["write_scopes"]:
            raise RuntimeError("S06_CREDENTIALS_INVALID")
        allowed_paths = {
            (operation["method"], operation["path"])
            for operation in operations.values()
            if role in operation.get("callers", [])
        }
        if not allowed_paths:
            raise RuntimeError("S06_CREDENTIAL_ROLE_HAS_NO_OPERATIONS")
        result[digest] = {
            "subject": subject,
            "read_scopes": list(credential["read_scopes"]),
            "write_scopes": list(credential["write_scopes"]),
            "role": role,
            "operations": allowed_paths,
        }
    return result


def create_app(
    *,
    store: VolumeAssetStore,
    credentials: list[dict[str, Any]],
    signer: Ed25519PrivateKey,
    key_id: str,
    operations: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> FastAPI:
    operations = operations or _contract_operations()
    by_token_hash = _validate_credentials(credentials, operations)
    if not isinstance(key_id, str) or not _KEY_ID.fullmatch(key_id):
        raise RuntimeError("S06_PIN_KEY_ID_INVALID")
    app = FastAPI(title="Recept S06 Artifact Store", docs_url=None, redoc_url=None,
                  openapi_url=None)

    def principal_dependency(request: Request) -> dict[str, Any]:
        if (request.headers.get("X-Recept-Contract") != CONTRACT_VERSION
                or request.headers.get("X-Recept-Contract-SHA256") != CONTRACT_SHA256):
            raise HTTPException(status_code=412, detail={"code": "CONTRACT_MISMATCH"})
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail={"code": "AUTH_REQUIRED"})
        token = authorization[7:]
        if not token or any(char.isspace() for char in token):
            raise HTTPException(status_code=401, detail={"code": "AUTH_REQUIRED"})
        token_digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        principal = next((value for digest, value in by_token_hash.items()
                          if hmac.compare_digest(digest, token_digest)), None)
        operation = operations.get((request.method, request.url.path))
        if (principal is None or operation is None
                or principal["role"] not in operation.get("callers", [])
                or operation.get("provider") != "S06"):
            raise HTTPException(status_code=403, detail={"code": "ACCESS_DENIED"})
        return principal

    attach_artifact_store_api(
        app,
        store=store,
        principal_dependency=principal_dependency,
        pin_signer=signer.sign,
        pin_key_id=key_id,
    )

    @app.get("/health/live")
    def live():
        return {"state": "live"}

    @app.get("/health/ready")
    def ready():
        try:
            if (store.root.is_symlink() or store.stage.is_symlink() or store.objects.is_symlink()
                    or not store.db_path.is_file() or not os.access(store.root, os.W_OK)):
                raise OSError
            with store._db() as db:
                db.execute("SELECT 1 FROM assets LIMIT 1").fetchone()
        except Exception:
            raise HTTPException(status_code=503, detail={"code": "STORAGE_NOT_READY"}) from None
        return {"state": "ready"}

    return app


def _read_secret(path_variable: str) -> bytes:
    path = Path(os.environ[path_variable])
    data = path.read_bytes()
    if not data or b"\x00" in data:
        raise RuntimeError("S06_SECRET_INVALID")
    return data


def main() -> int:
    import uvicorn

    credentials_value = json.loads(_read_secret("S06_CREDENTIALS_FILE"))
    if not isinstance(credentials_value, dict) or set(credentials_value) != {"credentials"}:
        raise RuntimeError("S06_CREDENTIALS_INVALID")
    private_key = serialization.load_pem_private_key(
        _read_secret("S06_PIN_PRIVATE_KEY_FILE"), password=None
    )
    if not isinstance(private_key, Ed25519PrivateKey):
        raise RuntimeError("S06_PIN_KEY_INVALID")
    store = VolumeAssetStore(os.environ.get("S06_STORE_ROOT", "/var/lib/s06"),
                             max_upload_bytes=int(os.environ.get("S06_MAX_UPLOAD_BYTES", "67108864")))
    app = create_app(
        store=store,
        credentials=credentials_value["credentials"],
        signer=private_key,
        key_id=os.environ["S06_PIN_KEY_ID"],
    )
    uvicorn.run(app, host=os.environ.get("S06_HOST", "127.0.0.1"),
                port=int(os.environ.get("S06_PORT", "18006")),
                access_log=False, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
