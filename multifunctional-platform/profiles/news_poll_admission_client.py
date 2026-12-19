"""Narrow HTTP client for the isolated poll-admission issuer service."""

from __future__ import annotations

import json
import os
import re
import stat
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from typing import Any


MAX_TOKEN_FILE_BYTES = 256


class _RejectHTTPRedirects(HTTPRedirectHandler):
    """Never forward an issuer bearer token to a redirect target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _read_token_file(token_file: str) -> str:
    """Read one bounded token from one no-follow file descriptor."""
    flags = (os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
             | getattr(os, "O_NONBLOCK", 0))
    try:
        descriptor = os.open(token_file, flags)
    except (OSError, TypeError, ValueError):
        raise ValueError("POLL_ADMISSION_ISSUER_TOKEN_INVALID") from None
    try:
        before = os.fstat(descriptor)
        if (not stat.S_ISREG(before.st_mode) or before.st_size > MAX_TOKEN_FILE_BYTES
                or (os.name == "posix" and stat.S_IMODE(before.st_mode) & 0o022)
                or (hasattr(os, "geteuid") and before.st_uid not in {0, os.geteuid()})):
            raise ValueError("POLL_ADMISSION_ISSUER_TOKEN_INVALID")
        data = bytearray()
        while len(data) <= MAX_TOKEN_FILE_BYTES:
            chunk = os.read(descriptor, MAX_TOKEN_FILE_BYTES + 1 - len(data))
            if not chunk:
                break
            data.extend(chunk)
        after = os.fstat(descriptor)
        if (len(data) > MAX_TOKEN_FILE_BYTES
                or (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
            raise ValueError("POLL_ADMISSION_ISSUER_TOKEN_INVALID")
    except OSError:
        raise ValueError("POLL_ADMISSION_ISSUER_TOKEN_INVALID") from None
    finally:
        os.close(descriptor)
    try:
        token = bytes(data).decode("utf-8").strip()
    except UnicodeDecodeError:
        raise ValueError("POLL_ADMISSION_ISSUER_TOKEN_INVALID") from None
    if not re.fullmatch(r"[a-f0-9]{64}", token):
        raise ValueError("POLL_ADMISSION_ISSUER_TOKEN_INVALID")
    return token


def issuer_hostname(instance_id: str) -> str:
    """Return the unique DNS alias for one validated profile instance."""
    if not isinstance(instance_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise ValueError("EDITORIAL_INSTANCE_ID_INVALID")
    return "poll-issuer-" + instance_id


def _valid_endpoint(endpoint: str, *, instance_id: str) -> bool:
    try:
        hostname = issuer_hostname(instance_id)
        parsed = urlsplit(endpoint)
        return (parsed.scheme == "http" and parsed.hostname == hostname
                and parsed.port == 8091 and parsed.path == "/v1/assertions"
                and parsed.username is None and parsed.password is None
                and not parsed.query and not parsed.fragment)
    except (TypeError, ValueError):
        return False


def request_admission_assertion(endpoint: str, *, token_file: str, request_id: str, poll_id: str,
                                source_id: str, activation: dict[str, Any],
                                instance_id: str) -> dict[str, Any]:
    """Ask the one profile-local issuer for the exact stable poll request."""
    if not _valid_endpoint(endpoint, instance_id=instance_id):
        raise ValueError("POLL_ADMISSION_ISSUER_ENDPOINT_INVALID")
    if (not re.fullmatch(r"[a-f0-9-]{36}", request_id)
            or poll_id != request_id
            or not re.fullmatch(r"[a-z][a-z0-9-]{1,47}", source_id)
            or not isinstance(activation, dict)
            or not {"activation_revision", "profile_revision"} <= set(activation)):
        raise ValueError("POLL_ADMISSION_REQUEST_INVALID")
    token = _read_token_file(token_file)
    opener = build_opener(ProxyHandler({}), _RejectHTTPRedirects())
    current_request_id, parent_request_id = request_id, None
    for _ in range(16):
        payload = json.dumps({
            "request_id": current_request_id,
            "poll_id": poll_id,
            "source_id": source_id,
            "activation_revision": activation["activation_revision"],
            "profile_revision": activation["profile_revision"],
            "reissue_of": parent_request_id,
        }, sort_keys=True, separators=(",", ":")).encode("utf-8")
        request = Request(endpoint, data=payload, method="POST", headers={  # noqa: S310 - endpoint is exact HTTP allowlist and redirects are refused
            "Content-Type": "application/json", "Accept": "application/json",
            "Connection": "close", "Authorization": "Bearer " + token,
        })
        try:
            with opener.open(request, timeout=8) as response:
                raw = response.read(4097)
        except HTTPError as exc:
            if 300 <= exc.code < 400:
                raise RuntimeError("POLL_ADMISSION_ISSUER_REDIRECT_REJECTED") from None
            raise RuntimeError("POLL_ADMISSION_ISSUER_UNKNOWN") from None
        except (URLError, TimeoutError, OSError):
            raise RuntimeError("POLL_ADMISSION_ISSUER_UNKNOWN") from None
        if len(raw) > 4096:
            raise RuntimeError("POLL_ADMISSION_ISSUER_RESPONSE_INVALID")
        try:
            result = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise RuntimeError("POLL_ADMISSION_ISSUER_RESPONSE_INVALID") from None
        expected = {"status", "assertion_id", "request_id", "admission_state", "reason_code"}
        if not isinstance(result, dict) or set(result) != expected:
            raise RuntimeError("POLL_ADMISSION_ISSUER_RESPONSE_INVALID")
        if result["request_id"] != current_request_id:
            raise RuntimeError("POLL_ADMISSION_ISSUER_RESPONSE_BINDING_INVALID")
        if result["status"] == "reissue_required":
            try:
                if not isinstance(result["assertion_id"], str):
                    raise ValueError
                parent = uuid.UUID(current_request_id)
                if uuid.UUID(result["assertion_id"]) != parent:
                    raise ValueError
            except (TypeError, ValueError, AttributeError):
                raise RuntimeError("POLL_ADMISSION_REISSUE_PROOF_INVALID") from None
            parent_request_id = current_request_id
            current_request_id = str(uuid.uuid5(uuid.NAMESPACE_URL,
                                                "max-postiz-news-poll-reissue:" + parent_request_id))
            continue
        if result["status"] == "issued":
            if (not isinstance(result["assertion_id"], str)
                    or not re.fullmatch(r"[a-f0-9-]{36}", result["assertion_id"])
                    or result["admission_state"] not in {"allowed", "warning"}
                    or not isinstance(result["reason_code"], str)):
                raise RuntimeError("POLL_ADMISSION_ISSUER_RESPONSE_INVALID")
            result["request_id"] = request_id
            return result
        if result["assertion_id"] is not None:
            raise RuntimeError("POLL_ADMISSION_ISSUER_RESPONSE_INVALID")
        return result
    raise RuntimeError("POLL_ADMISSION_REISSUE_LIMIT")




def issuer_ready(endpoint: str, *, token_file: str, instance_id: str) -> bool:
    """Verify the fixed internal issuer route and local profile bearer secret."""
    if not _valid_endpoint(endpoint, instance_id=instance_id):
        return False
    try:
        token = _read_token_file(token_file)
    except ValueError:
        return False
    health_url = f"http://{issuer_hostname(instance_id)}:8091/health"
    request = Request(health_url, method="GET", headers={
        "Connection": "close", "Authorization": "Bearer " + token,
    })
    try:
        with build_opener(ProxyHandler({}), _RejectHTTPRedirects()).open(request, timeout=2) as response:
            return response.status == 204 and not response.read(1)
    except (HTTPError, URLError, TimeoutError, OSError):
        return False
