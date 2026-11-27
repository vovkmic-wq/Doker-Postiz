"""Authenticated internal HTTP boundary for isolated E7 image byte QA."""

from __future__ import annotations

import base64
import hashlib
import hmac
import importlib.metadata
import json
import os
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from media_candidate_gate import MediaCandidateError, verify_image_bytes
from media_video_qa import verify_video_bytes


_MAX_REQUEST_BYTES = 14 * 1024 * 1024
_MAX_IMAGE_BYTES = 10 * 1024 * 1024
_MAX_VIDEO_REQUEST_BYTES = 142 * 1024 * 1024
_MAX_VIDEO_BYTES = 100 * 1024 * 1024
_SHA = re.compile(r"^[a-f0-9]{64}$")


def _secret(path_value: str) -> str:
    path = Path(path_value)
    if path.is_symlink() or not path.is_file():
        raise ValueError("MEDIA_QA_TOKEN_INVALID")
    token = path.read_text(encoding="utf-8").strip()
    if not token or any(char.isspace() for char in token):
        raise ValueError("MEDIA_QA_TOKEN_INVALID")
    return token


def _candidate(payload: Any) -> tuple[dict[str, Any], bytes]:
    if not isinstance(payload, dict) or set(payload) != {
        "c05_record", "content_base64", "width", "height"
    }:
        raise ValueError("MEDIA_QA_REQUEST_INVALID")
    record = payload["c05_record"]
    encoded = payload["content_base64"]
    width, height = payload["width"], payload["height"]
    if (not isinstance(record, dict) or not isinstance(encoded, str)
            or type(width) is not int or width < 1
            or type(height) is not int or height < 1 or width * height > 40_000_000):
        raise ValueError("MEDIA_QA_REQUEST_INVALID")
    try:
        content = base64.b64decode(encoded, validate=True)
        asset = record["asset"]
        if (record["integrity"] != "verified" or record["metadata"]["kind"] != "photo"
                or record["metadata"]["scope"] != "preparation"
                or record["media_type"] not in {"image/png", "image/jpeg"}
                or type(record["byte_length"]) is not int
                or record["byte_length"] != len(content)
                or not isinstance(asset, dict)
                or type(asset.get("revision")) is not int
                or not isinstance(asset.get("asset_id"), str)
                or not isinstance(asset.get("sha256"), str)
                or not _SHA.fullmatch(asset["sha256"])
                or len(content) > _MAX_IMAGE_BYTES
                or hashlib.sha256(content).hexdigest() != asset["sha256"]):
            raise ValueError
        candidate = {
            "asset_id": asset["asset_id"], "revision": asset["revision"],
            "sha256": asset["sha256"], "media_type": record["media_type"],
            "byte_length": len(content), "width": width, "height": height,
        }
    except Exception:
        raise ValueError("MEDIA_QA_C05_BINDING_INVALID") from None
    return candidate, content


def _video_candidate(payload: Any) -> tuple[dict[str, Any], bytes]:
    if not isinstance(payload, dict) or set(payload) != {"c05_record", "content_base64"}:
        raise ValueError("MEDIA_QA_REQUEST_INVALID")
    record, encoded = payload["c05_record"], payload["content_base64"]
    if not isinstance(record, dict) or not isinstance(encoded, str):
        raise ValueError("MEDIA_QA_REQUEST_INVALID")
    try:
        content = base64.b64decode(encoded, validate=True)
        asset = record["asset"]
        if (record["integrity"] != "verified" or record["metadata"]["kind"] != "video"
                or record["metadata"]["scope"] != "preparation"
                or record["media_type"] != "video/mp4"
                or type(record["byte_length"]) is not int
                or record["byte_length"] != len(content) or not 1 <= len(content) <= _MAX_VIDEO_BYTES
                or not isinstance(asset, dict) or type(asset.get("revision")) is not int
                or not isinstance(asset.get("asset_id"), str)
                or not isinstance(asset.get("sha256"), str)
                or not _SHA.fullmatch(asset["sha256"])
                or hashlib.sha256(content).hexdigest() != asset["sha256"]):
            raise ValueError
        candidate = {"asset_id": asset["asset_id"], "revision": asset["revision"],
                     "sha256": asset["sha256"], "media_type": "video/mp4",
                     "byte_length": len(content)}
    except Exception:
        raise ValueError("MEDIA_QA_C05_BINDING_INVALID") from None
    return candidate, content


def create_app(*, token: str | None = None) -> FastAPI:
    """Expose bounded image and video byte QA; both remain review-only."""
    import max_postiz_agent

    if (max_postiz_agent.__version__ != "0.15.28"
            or importlib.metadata.version("max-postiz-agent") != "0.15.28"):
        raise ValueError("PINNED_COLLECTOR_VERSION_MISMATCH")
    expected_token = token if token is not None else _secret(os.environ["MEDIA_QA_TOKEN_FILE"])
    if not expected_token or any(char.isspace() for char in expected_token):
        raise ValueError("MEDIA_QA_TOKEN_INVALID")
    app = FastAPI(title="E7 media byte QA", docs_url=None, redoc_url=None)

    @app.get("/health/ready")
    def ready():
        return {"status": "ready", "version": "media-byte-qa-v1"}

    @app.post("/v1/media/qa")
    async def inspect(request: Request):
        authorization = request.headers.get("authorization", "")
        if not hmac.compare_digest(authorization, "Bearer " + expected_token):
            return JSONResponse({"code": "MEDIA_QA_UNAUTHORIZED"}, status_code=401)
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > _MAX_REQUEST_BYTES:
                    return JSONResponse({"code": "MEDIA_QA_REQUEST_TOO_LARGE"}, status_code=413)
            except ValueError:
                return JSONResponse({"code": "MEDIA_QA_REQUEST_INVALID"}, status_code=400)
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > _MAX_REQUEST_BYTES:
                return JSONResponse({"code": "MEDIA_QA_REQUEST_TOO_LARGE"}, status_code=413)
        try:
            payload = json.loads(bytes(body).decode("utf-8"))
            candidate, content = _candidate(payload)
            result = verify_image_bytes(candidate, content, max_bytes=_MAX_IMAGE_BYTES)
            envelope = {
                "version": "media-byte-qa-v1", "kind": "image",
                "state": result["state"], "publishable": False,
                "receipt": result["receipt"], "receipt_sha256": result["receipt_sha256"],
            }
            return envelope
        except MediaCandidateError as exc:
            return JSONResponse({"code": exc.code}, status_code=422)
        except (UnicodeError, ValueError, TypeError, KeyError):
            return JSONResponse({"code": "MEDIA_QA_REQUEST_INVALID"}, status_code=400)

    @app.post("/v1/media/video-qa")
    async def inspect_video(request: Request):
        authorization = request.headers.get("authorization", "")
        if not hmac.compare_digest(authorization, "Bearer " + expected_token):
            return JSONResponse({"code": "MEDIA_QA_UNAUTHORIZED"}, status_code=401)
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > _MAX_VIDEO_REQUEST_BYTES:
                    return JSONResponse({"code": "MEDIA_QA_REQUEST_TOO_LARGE"}, status_code=413)
            except ValueError:
                return JSONResponse({"code": "MEDIA_QA_REQUEST_INVALID"}, status_code=400)
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > _MAX_VIDEO_REQUEST_BYTES:
                return JSONResponse({"code": "MEDIA_QA_REQUEST_TOO_LARGE"}, status_code=413)
        try:
            payload = json.loads(bytes(body).decode("utf-8"))
            candidate, content = _video_candidate(payload)
            result = verify_video_bytes(candidate, content, max_bytes=_MAX_VIDEO_BYTES)
            return {"version": "media-byte-qa-v1", "kind": "video",
                    "state": result["state"], "publishable": False,
                    "receipt": result["receipt"], "receipt_sha256": result["receipt_sha256"]}
        except MediaCandidateError as exc:
            return JSONResponse({"code": exc.code}, status_code=422)
        except (UnicodeError, ValueError, TypeError, KeyError):
            return JSONResponse({"code": "MEDIA_QA_REQUEST_INVALID"}, status_code=400)

    return app


def main() -> int:
    import uvicorn

    app = create_app()
    uvicorn.run(app, host=os.environ.get("MEDIA_QA_HOST", "0.0.0.0"),  # noqa: S104
                port=int(os.environ.get("MEDIA_QA_PORT", "8098")),
                log_config=None, access_log=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
