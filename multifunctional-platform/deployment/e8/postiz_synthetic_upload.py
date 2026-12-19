"""Perform one isolated, non-publishing Postiz local-media HTTP upload."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
import uuid
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlsplit


BASE_ORIGIN = "http://127.0.0.1:14007"
BACKEND_ORIGIN = "http://127.0.0.1:3000"
LOGIN_PATH = "/api/auth/login"
MEDIA_PATH = "/media"
UPLOAD_PATH = "/media/upload-server"
ALLOWED_INSTANCE = "e3-news"
ALLOWED_PROFILE = "news"
MAX_PNG_BYTES = 65536


def _read_login() -> tuple[str, str]:
    path = Path(os.environ["E8_TEST_LOGIN_FILE"])
    if not path.is_absolute() or path.is_symlink() or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("E8_LOGIN_FILE_INVALID")
    if os.name == "posix" and path.stat().st_mode & 0o077:
        raise ValueError("E8_LOGIN_FILE_PERMISSIONS_INVALID")
    raw = path.read_bytes()
    if not 1 <= len(raw) <= 8192:
        raise ValueError("E8_LOGIN_FILE_INVALID")
    value = json.loads(raw.decode("utf-8"))
    if (not isinstance(value, dict) or set(value) != {"email", "password"}
            or not isinstance(value["email"], str)
            or not value["email"].lower().endswith(".invalid")
            or not isinstance(value["password"], str)
            or not 12 <= len(value["password"]) <= 256
            or "\r" in value["password"] or "\n" in value["password"]):
        raise ValueError("E8_SYNTHETIC_LOGIN_REQUIRED")
    return value["email"], value["password"]


def _read_png() -> bytes:
    path = Path(os.environ["E8_SYNTHETIC_PNG_FILE"])
    if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("E8_PNG_FILE_INVALID")
    data = path.read_bytes()
    if not 8 <= len(data) <= MAX_PNG_BYTES or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("E8_SYNTHETIC_PNG_INVALID")
    return data


def _upload_path(value: object) -> str:
    if not isinstance(value, str) or len(value) > 2048:
        raise ValueError("E8_UPLOAD_PATH_INVALID")
    parsed = urlsplit(value)
    path = PurePosixPath(parsed.path)
    if (parsed.scheme not in {"http", "https"} or not parsed.netloc
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or not path.is_absolute()
            or path.parts[:2] != ("/", "uploads") or ".." in path.parts):
        raise ValueError("E8_UPLOAD_PATH_INVALID")
    return parsed.path


def _find_record(body: object, original_name: str) -> dict | None:
    if not isinstance(body, dict) or not isinstance(body.get("results"), list):
        raise ValueError("E8_MEDIA_READBACK_INVALID")
    matches = [row for row in body["results"] if isinstance(row, dict)
               and row.get("originalName") == original_name]
    if len(matches) > 1:
        raise ValueError("E8_MEDIA_READBACK_DUPLICATE")
    return matches[0] if matches else None


def run() -> dict:
    login_file = Path(os.environ["E8_TEST_LOGIN_FILE"])
    attempt_file = Path(os.environ["E8_UPLOAD_ATTEMPT_FILE"])
    receipt_file = Path(os.environ["E8_UPLOAD_RECEIPT_FILE"])
    if attempt_file.exists() or receipt_file.exists():
        raise ValueError("E8_UPLOAD_ATTEMPT_ALREADY_EXISTS")
    email, password = _read_login()
    png = _read_png()
    if not login_file.is_file():
        raise ValueError("E8_LOGIN_FILE_INVALID")

    filename = f"e8-synthetic-{uuid.uuid4().hex}.png"
    expected_sha = hashlib.sha256(png).hexdigest()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ValueError("E8_PLAYWRIGHT_UNAVAILABLE") from None

    upload_status = None
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            executable_path="/usr/bin/google-chrome",
        )
        context = browser.new_context(service_workers="block")
        try:
            login = context.request.post(
                BASE_ORIGIN + LOGIN_PATH,
                data={"email": email, "password": password, "provider": "LOCAL"},
                timeout=15000,
                max_redirects=0,
            )
            if login.status != 200:
                raise ValueError("E8_TEST_OWNER_LOGIN_FAILED")

            initial = context.request.get(
                BACKEND_ORIGIN + MEDIA_PATH + "?page=1&search=" + quote(filename),
                timeout=15000,
                max_redirects=0,
            )
            if initial.status != 200 or _find_record(initial.json(), filename) is not None:
                raise ValueError("E8_UPLOAD_NAME_NOT_UNIQUE")

            attempt_file.write_text(json.dumps({
                "schema": "e8-postiz-upload-attempt/v1",
                "instance_id": ALLOWED_INSTANCE,
                "original_name": filename,
                "attempts": 1,
                "input_sha256": expected_sha,
                "input_size": len(png),
                "state": "request_started",
            }, sort_keys=True) + "\n", encoding="utf-8")

            upload_error = False
            try:
                response = context.request.post(
                    BACKEND_ORIGIN + UPLOAD_PATH,
                    multipart={"file": {
                        "name": filename,
                        "mimeType": "image/png",
                        "buffer": png,
                    }},
                    headers={"Origin": BASE_ORIGIN},
                    timeout=30000,
                    max_redirects=0,
                )
                upload_status = response.status
            except Exception:
                # Upload outcome is reconciled by readback; this POST is never repeated.
                upload_error = True

            readback = context.request.get(
                BACKEND_ORIGIN + MEDIA_PATH + "?page=1&search=" + quote(filename),
                timeout=15000,
                max_redirects=0,
            )
            if readback.status != 200:
                raise ValueError("E8_UPLOAD_READBACK_FAILED")
            record = _find_record(readback.json(), filename)
            if record is None:
                raise ValueError("E8_UPLOAD_OUTCOME_UNKNOWN" if upload_error else "E8_UPLOAD_NOT_SAVED")
            if not isinstance(record.get("id"), str) or not record["id"]:
                raise ValueError("E8_MEDIA_ID_INVALID")
            path = _upload_path(record.get("path"))

            file_response = context.request.get(
                BASE_ORIGIN + path,
                timeout=15000,
                max_redirects=0,
            )
            if file_response.status != 200:
                raise ValueError("E8_UPLOADED_FILE_HTTP_READBACK_FAILED")
            response_bytes = file_response.body()
            actual_sha = hashlib.sha256(response_bytes).hexdigest()
            content_type = file_response.headers.get("content-type", "").split(";", 1)[0].lower()
            if (actual_sha != expected_sha or len(response_bytes) != len(png)
                    or content_type != "image/png"):
                raise ValueError("E8_UPLOADED_FILE_CONTENT_MISMATCH")

            receipt = {
                "schema": "e8-postiz-upload-receipt/v1",
                "state": "readback_verified",
                "instance_id": ALLOWED_INSTANCE,
                "profile": ALLOWED_PROFILE,
                "method": "POST",
                "route": UPLOAD_PATH,
                "login_route": LOGIN_PATH,
                "upload_attempts": 1,
                "upload_http_status": upload_status,
                "readback_http_status": readback.status,
                "asset_http_status": file_response.status,
                "media_id": record["id"],
                "original_name": filename,
                "path": path,
                "size_bytes": len(response_bytes),
                "sha256": actual_sha,
                "content_type": content_type,
                "cookie_values_read": False,
                "cookie_values_logged": False,
                "publication_or_dispatch_performed": False,
            }
            receipt_file.write_text(
                json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
            return receipt
        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    try:
        result = run()
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    except Exception as exc:
        code = str(exc) if isinstance(exc, ValueError) else "E8_POSTIZ_UPLOAD_FAILED"
        print(json.dumps({
            "schema": "e8-postiz-upload-receipt/v1",
            "state": "failed",
            "code": code,
            "upload_attempts": 1 if Path(os.environ.get("E8_UPLOAD_ATTEMPT_FILE", "/nonexistent")).exists() else 0,
            "publication_or_dispatch_performed": False,
        }, sort_keys=True, separators=(",", ":")))
        sys.exit(1)
