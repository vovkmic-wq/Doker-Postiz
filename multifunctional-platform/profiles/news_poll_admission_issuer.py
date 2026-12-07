"""Per-profile issuer: verify current storage policy then persist one assertion."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
from ipaddress import IPv4Address, IPv4Network, ip_address, ip_network
import json
import os
import re
import stat
from threading import BoundedSemaphore
from typing import Any
import uuid
import sys


MAX_BODY = 4096
MAX_SECRET_FILE_BYTES = 16 * 1024
MAX_TOKEN_FILE_BYTES = 256
RFC1918_NETWORKS = tuple(ip_network(value) for value in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
))


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("POLL_ADMISSION_REQUEST_INVALID")
        result[key] = value
    return result


def _read_secret_file(path: str, *, maximum: int, code: str) -> str:
    flags = (os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
             | getattr(os, "O_NONBLOCK", 0))
    try:
        descriptor = os.open(path, flags)
    except (OSError, TypeError, ValueError):
        raise RuntimeError(code) from None
    try:
        before = os.fstat(descriptor)
        if (not stat.S_ISREG(before.st_mode) or before.st_size > maximum
                or (os.name == "posix" and stat.S_IMODE(before.st_mode) & 0o022)
                or (hasattr(os, "geteuid") and before.st_uid not in {0, os.geteuid()})):
            raise RuntimeError(code)
        data = bytearray()
        while len(data) <= maximum:
            chunk = os.read(descriptor, maximum + 1 - len(data))
            if not chunk:
                break
            data.extend(chunk)
        after = os.fstat(descriptor)
        if (len(data) > maximum
                or (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
            raise RuntimeError(code)
    except OSError:
        raise RuntimeError(code) from None
    finally:
        os.close(descriptor)
    try:
        return bytes(data).decode("utf-8").strip()
    except UnicodeDecodeError:
        raise RuntimeError(code) from None


def _read_secret(name: str) -> str:
    path = os.environ.get(name)
    if not path:
        raise RuntimeError("POLL_ADMISSION_ISSUER_DSN_MISSING")
    raw = _read_secret_file(path, maximum=MAX_SECRET_FILE_BYTES,
                            code="POLL_ADMISSION_ISSUER_DSN_INVALID")
    if not raw or "\n" in raw or "\r" in raw:
        raise RuntimeError("POLL_ADMISSION_ISSUER_DSN_INVALID")
    return raw


def _read_issuer_token() -> str:
    path = os.environ.get("EDITORIAL_POLL_ADMISSION_ISSUER_TOKEN_FILE")
    if not path:
        raise RuntimeError("POLL_ADMISSION_ISSUER_TOKEN_INVALID")
    token = _read_secret_file(path, maximum=MAX_TOKEN_FILE_BYTES,
                              code="POLL_ADMISSION_ISSUER_TOKEN_INVALID")
    if not re.fullmatch(r"[a-f0-9]{64}", token):
        raise RuntimeError("POLL_ADMISSION_ISSUER_TOKEN_INVALID")
    return token


def _issue(body: bytes) -> dict[str, Any]:
    try:
        request = json.loads(body, object_pairs_hook=_reject_duplicate_json_keys)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("POLL_ADMISSION_REQUEST_INVALID") from None
    keys = {"request_id", "poll_id", "source_id", "activation_revision", "profile_revision",
            "reissue_of"}
    if (not isinstance(request, dict) or set(request) != keys
            or not isinstance(request.get("request_id"), str)
            or not re.fullmatch(r"[a-f0-9-]{36}", request["request_id"])
            or not isinstance(request.get("poll_id"), str)
            or not re.fullmatch(r"[a-f0-9-]{36}", request["poll_id"])
            or not isinstance(request.get("source_id"), str)
            or not re.fullmatch(r"[a-z][a-z0-9-]{1,47}", request["source_id"])
            or type(request.get("activation_revision")) is not int
            or request["activation_revision"] < 1
            or not isinstance(request.get("profile_revision"), str)
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", request["profile_revision"])
            or (request["reissue_of"] is not None
                and (not isinstance(request["reissue_of"], str)
                     or not re.fullmatch(r"[a-f0-9-]{36}", request["reissue_of"])) )):
        raise ValueError("POLL_ADMISSION_REQUEST_INVALID")
    try:
        current_request_id = str(uuid.UUID(request["request_id"]))
        poll_id = str(uuid.UUID(request["poll_id"]))
        parent_id = (str(uuid.UUID(request["reissue_of"]))
                     if request["reissue_of"] is not None else None)
    except (TypeError, ValueError, AttributeError):
        raise ValueError("POLL_ADMISSION_REQUEST_INVALID") from None
    expected_request_id = (str(uuid.uuid5(
        uuid.NAMESPACE_URL, "max-postiz-news-poll-reissue:" + parent_id))
        if parent_id else poll_id)
    if current_request_id != expected_request_id:
        raise ValueError("POLL_ADMISSION_REQUEST_BINDING_INVALID")

    instance_id = os.environ.get("EDITORIAL_INSTANCE_ID", "")
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise RuntimeError("EDITORIAL_INSTANCE_ID_INVALID")
    from storage_admission import (SnapshotAdmissionLockError, check_storage_admission,
                                   snapshot_admission_lock, valid_durable_admission_receipt)

    try:
        with snapshot_admission_lock():
            decision = check_storage_admission(
                "new_collection", instance_id=instance_id, profile="news")
            if not isinstance(decision, dict) or decision.get("allowed") is not True:
                code = decision.get("reason_code") if isinstance(decision, dict) else None
                return {"status": code if isinstance(code, str) else "storage_blocked",
                        "assertion_id": None, "request_id": request["request_id"],
                        "admission_state": None,
                        "reason_code": code if isinstance(code, str) else "STORAGE_ADMISSION_DENIED"}
            if not valid_durable_admission_receipt(
                    decision, operation="new_collection", instance_id=instance_id, profile="news"):
                return {"status": "STORAGE_ADMISSION_RECEIPT_INVALID", "assertion_id": None,
                        "request_id": request["request_id"], "admission_state": None,
                        "reason_code": "STORAGE_ADMISSION_RECEIPT_INVALID"}
            import psycopg
            from registry import (issue_source_poll_admission_assertion,
                                  poll_admission_issuer_role_name,
                                  validate_database_conninfo)

            dsn = _read_secret("EDITORIAL_POLL_ADMISSION_ISSUER_DSN_FILE")
            validate_database_conninfo(
                dsn, expected_db=os.environ["PROFILE_CONTROL_DATABASE_NAME"],
                expected_host=os.environ["PROFILE_CONTROL_DATABASE_HOST"],
                expected_user=poll_admission_issuer_role_name(instance_id),
            )
            with psycopg.connect(dsn) as connection:
                result = issue_source_poll_admission_assertion(
                    connection,
                    request_id=request["request_id"],
                    poll_id=request["poll_id"],
                    source_id=request["source_id"],
                    activation={
                        "activation_revision": request["activation_revision"],
                        "profile_revision": request["profile_revision"],
                    },
                    admission_receipt=decision,
                    reissue_of=request["reissue_of"],
                )
    except SnapshotAdmissionLockError as exc:
        return {"status": exc.code, "assertion_id": None, "request_id": request["request_id"],
                "admission_state": None, "reason_code": exc.code}
    return {"status": result["status"], "assertion_id": result["assertion_id"],
            "request_id": request["request_id"],
            "admission_state": result["admission_state"], "reason_code": result["reason_code"]}


class _Handler(BaseHTTPRequestHandler):
    server_version = "EditorialPollAdmissionIssuer/0.15.28"
    sys_version = ""

    def setup(self) -> None:
        self.request.settimeout(5)
        super().setup()

    def _authorized(self) -> bool:
        supplied = self.headers.get("Authorization", "")
        try:
            return hmac.compare_digest(supplied, "Bearer " + _read_issuer_token())
        except RuntimeError:
            return False

    def log_message(self, _format: str, *args: Any) -> None:
        # Requests and IDs can be sensitive operational metadata; never log them.
        return

    def do_GET(self) -> None:
        if self.path == "/health" and self._authorized():
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_error(404 if self.path != "/health" else 401)

    def do_POST(self) -> None:
        if self.path != "/v1/assertions":
            self.send_error(404)
            return
        if not self._authorized():
            self.send_error(401)
            return
        if self.headers.get("Transfer-Encoding") or self.headers.get_content_type() != "application/json":
            self.send_error(415)
            return
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self.send_error(413)
            return
        try:
            result = _issue(self.rfile.read(length))
            response = json.dumps(result, sort_keys=True, separators=(",", ":")).encode("utf-8")
            code = 200
        except Exception:
            response = b'{"status":"POLL_ADMISSION_ISSUER_FAILED","assertion_id":null,' \
                       b'"request_id":null,"admission_state":null,"reason_code":null}'
            code = 503
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(response)


class _BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """Cap concurrent handlers so internal callers cannot exhaust issuer threads."""

    daemon_threads = True
    request_queue_size = 8

    def __init__(self, server_address, handler_class):
        self._handler_slots = BoundedSemaphore(4)
        super().__init__(server_address, handler_class)

    def process_request(self, request, client_address):
        if not self._handler_slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._handler_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._handler_slots.release()


def validated_issuer_bind(bind: str, subnet: str) -> str:
    """Require one usable private IPv4 address inside the pinned pair network."""
    try:
        address = ip_address(bind)
        network = ip_network(subnet, strict=True)
    except ValueError:
        raise ValueError("POLL_ADMISSION_ISSUER_BIND_INVALID") from None
    if (not isinstance(address, IPv4Address) or not isinstance(network, IPv4Network)
            or not any(network.subnet_of(private_network) for private_network in RFC1918_NETWORKS)
            or address not in network or address in {network.network_address, network.broadcast_address}
            or not address.is_private or address.is_unspecified or address.is_loopback
            or address.is_link_local or address.is_multicast or address.is_reserved):
        raise ValueError("POLL_ADMISSION_ISSUER_BIND_INVALID")
    return str(address)


def create_server():
    """Bind the HTTP listener only to its assigned admission-network IPv4."""
    bind = validated_issuer_bind(
        os.environ.get("EDITORIAL_POLL_ADMISSION_ISSUER_BIND", ""),
        os.environ.get("EDITORIAL_ADMISSION_SUBNET", ""),
    )
    return _BoundedThreadingHTTPServer((bind, 8091), _Handler)


def issuer_healthcheck() -> int:
    """Use the production client's bounded token read and no-redirect check."""
    instance_id = os.environ.get("EDITORIAL_INSTANCE_ID", "")
    token_file = os.environ.get("EDITORIAL_POLL_ADMISSION_ISSUER_TOKEN_FILE", "")
    from news_poll_admission_client import issuer_ready

    endpoint = f"http://poll-issuer-{instance_id}:8091/v1/assertions"
    return 0 if issuer_ready(endpoint, token_file=token_file, instance_id=instance_id) else 1


def main(arguments: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if arguments is None else arguments)
    if arguments == ["--healthcheck"]:
        return issuer_healthcheck()
    if arguments:
        return 64
    server = create_server()
    server.serve_forever(poll_interval=0.5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
