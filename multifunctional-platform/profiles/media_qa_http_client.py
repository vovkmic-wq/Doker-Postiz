"""No-retry internal HTTP adapter for the isolated E7 byte-QA service."""

from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import httpx


_MAX_VIDEO_BYTES = 100 * 1024 * 1024


class MediaQAHTTPError(ValueError):
    """Stable QA transport failure that omits URL, body, and credentials."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _read_token(path_value: str) -> str:
    path = Path(path_value)
    if path.is_symlink() or not path.is_file():
        raise MediaQAHTTPError("MEDIA_QA_TOKEN_INVALID")
    token = path.read_text(encoding="utf-8").strip()
    if not token or any(char.isspace() for char in token):
        raise MediaQAHTTPError("MEDIA_QA_TOKEN_INVALID")
    return token


class MediaQAHTTPClient:
    """Call one fixed internal QA peer once; network failures are never retried."""

    def __init__(self, *, token: str, client: httpx.Client | None = None,
                 timeout: float = 150.0):
        url = os.environ.get("MEDIA_QA_SERVICE_URL", "http://media-qa-service:8098")
        parsed = urlsplit(url)
        if (parsed.scheme != "http" or parsed.hostname != "media-qa-service"
                or parsed.port != 8098 or parsed.path not in {"", "/"}
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or not isinstance(token, str) or not token or any(c.isspace() for c in token)
                or not 1 <= timeout <= 300):
            raise MediaQAHTTPError("MEDIA_QA_SERVICE_CONFIGURATION_INVALID")
        self.url = "http://media-qa-service:8098/v1/media/qa"
        self.token = token
        self.client = client or httpx.Client(timeout=timeout, follow_redirects=False,
                                             trust_env=False)
        self.owns_client = client is None

    def close(self) -> None:
        if self.owns_client:
            self.client.close()

    def __call__(self, record: dict, content: bytes, width: int, height: int) -> dict:
        if not isinstance(content, bytes) or not 1 <= len(content) <= 10 * 1024 * 1024:
            raise MediaQAHTTPError("MEDIA_QA_INPUT_INVALID")
        payload = {
            "c05_record": record,
            "content_base64": base64.b64encode(content).decode("ascii"),
            "width": width,
            "height": height,
        }
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"), allow_nan=False).encode("utf-8")
        if len(body) > 14 * 1024 * 1024:
            raise MediaQAHTTPError("MEDIA_QA_INPUT_INVALID")
        try:
            response = self.client.post(
                self.url, content=body,
                headers={"Authorization": "Bearer " + self.token,
                         "Content-Type": "application/json"},
                follow_redirects=False,
            )
        except httpx.HTTPError:
            raise MediaQAHTTPError("MEDIA_QA_TRANSPORT_FAILED") from None
        if response.status_code != 200:
            raise MediaQAHTTPError("MEDIA_QA_SERVICE_REJECTED")
        if len(response.content) > 256 * 1024:
            raise MediaQAHTTPError("MEDIA_QA_RESPONSE_TOO_LARGE")
        try:
            envelope = response.json()
        except (ValueError, json.JSONDecodeError):
            raise MediaQAHTTPError("MEDIA_QA_RESPONSE_INVALID") from None
        if (not isinstance(envelope, dict) or set(envelope) != {
                "version", "kind", "state", "publishable", "receipt", "receipt_sha256"}
                or envelope.get("version") != "media-byte-qa-v1"
                or envelope.get("kind") != "image"
                or envelope.get("publishable") is not False
                or not isinstance(envelope.get("receipt_sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", envelope["receipt_sha256"])):
            raise MediaQAHTTPError("MEDIA_QA_RESPONSE_INVALID")
        return envelope

    def verify_video(self, record: dict, content: bytes, _width: int = 1,
                     _height: int = 1) -> dict:
        """Call the pinned internal video QA endpoint once with exact C05 bytes."""
        if not isinstance(content, bytes) or not 1 <= len(content) <= _MAX_VIDEO_BYTES:
            raise MediaQAHTTPError("MEDIA_QA_INPUT_INVALID")
        payload = {"c05_record": record,
                   "content_base64": base64.b64encode(content).decode("ascii")}
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode("utf-8")
        if len(body) > 142 * 1024 * 1024:
            raise MediaQAHTTPError("MEDIA_QA_INPUT_INVALID")
        try:
            response = self.client.post(
                "http://media-qa-service:8098/v1/media/video-qa", content=body,
                headers={"Authorization": "Bearer " + self.token,
                         "Content-Type": "application/json"},
                follow_redirects=False,
            )
        except httpx.HTTPError:
            raise MediaQAHTTPError("MEDIA_QA_TRANSPORT_FAILED") from None
        if response.status_code != 200:
            raise MediaQAHTTPError("MEDIA_QA_SERVICE_REJECTED")
        if len(response.content) > 256 * 1024:
            raise MediaQAHTTPError("MEDIA_QA_RESPONSE_TOO_LARGE")
        try:
            envelope = response.json()
        except (ValueError, json.JSONDecodeError):
            raise MediaQAHTTPError("MEDIA_QA_RESPONSE_INVALID") from None
        if (not isinstance(envelope, dict) or set(envelope) != {
                "version", "kind", "state", "publishable", "receipt", "receipt_sha256"}
                or envelope.get("version") != "media-byte-qa-v1"
                or envelope.get("kind") != "video"
                or envelope.get("state") not in {"video_bytes_verified", "review_required"}
                or envelope.get("publishable") is not False
                or not isinstance(envelope.get("receipt_sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", envelope["receipt_sha256"])):
            raise MediaQAHTTPError("MEDIA_QA_RESPONSE_INVALID")
        return envelope


def client_from_environment() -> MediaQAHTTPClient:
    try:
        token = _read_token(os.environ["MEDIA_QA_TOKEN_FILE"])
    except (KeyError, OSError):
        raise MediaQAHTTPError("MEDIA_QA_TOKEN_INVALID") from None
    return MediaQAHTTPClient(token=token)
