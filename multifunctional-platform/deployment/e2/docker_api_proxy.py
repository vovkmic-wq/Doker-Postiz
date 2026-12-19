"""Narrow internal Docker Engine API proxy for the isolated recovery controller."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.client import HTTPConnection
import json
import os
import re
import socket
from urllib.parse import parse_qs, quote, urlsplit


DOCKER_SOCKET = os.environ.get("E2_DOCKER_SOCKET", "/var/run/docker.sock")


class Policy:
    def __init__(self, *, allowed_ids, project, network_mode, restart_policy, network_name=""):
        ids = tuple(allowed_ids)
        if len(ids) != 2 or ids[0] == ids[1] or any(not re.fullmatch(r"[0-9a-f]{64}", x) for x in ids):
            raise ValueError("two distinct full container IDs are required")
        if not project or not network_mode or not restart_policy:
            raise ValueError("Docker identity policy is incomplete")
        self.allowed_ids = frozenset(ids)
        self.project = project
        self.network_mode = network_mode
        self.restart_policy = restart_policy
        self.network_name = network_name

    def authorize(self, method, target):
        parsed = urlsplit(target)
        if method == "GET" and parsed.path == "/health" and not parsed.query:
            return "health", None, None
        match = re.fullmatch(r"/containers/([0-9a-f]{64})/(json|stop|start|kill|wait)", parsed.path)
        if not match:
            raise PermissionError("Docker API path is outside allowlist")
        ident, action = match.groups()
        if ident not in self.allowed_ids:
            raise PermissionError("container ID is outside allowlist")
        query = parse_qs(parsed.query, strict_parsing=True) if parsed.query else {}
        if action == "json" and method == "GET" and not query:
            return "inspect", ident, None
        if action == "stop" and method == "POST" and set(query) == {"t"}:
            value = query["t"]
            if len(value) == 1 and value[0].isdigit() and int(value[0]) <= 3:
                return "stop", ident, int(value[0])
        if action == "start" and method == "POST" and not query:
            return "start", ident, None
        if action == "kill" and method == "POST" and query == {"signal": ["KILL"]}:
            return "kill", ident, None
        if action == "wait" and method == "POST" and query == {"condition": ["not-running"]}:
            return "wait", ident, None
        raise PermissionError("Docker API method or query is outside allowlist")


def _host_request(method, path, *, timeout=25):
    class UnixConnection(HTTPConnection):
        def connect(self):
            stream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            stream.settimeout(self.timeout)
            stream.connect(DOCKER_SOCKET)
            self.sock = stream

    connection = UnixConnection("localhost", timeout=timeout)
    try:
        connection.request(method, path)
        response = connection.getresponse()
        body = response.read()
        return response.status, response.headers, body
    finally:
        connection.close()


def _validate_identity(spec, policy):
    labels = spec.get("Config", {}).get("Labels") or {}
    host = spec.get("HostConfig", {})
    if (spec.get("Id") not in policy.allowed_ids
            or labels.get("com.docker.compose.project") != policy.project
            or host.get("NetworkMode") != policy.network_mode
            or host.get("RestartPolicy", {}).get("Name") != policy.restart_policy):
        raise PermissionError("Docker target identity does not match policy")
    if (policy.network_name
            and policy.network_name not in (spec.get("NetworkSettings", {}).get("Networks") or {})):
        raise PermissionError("Docker target is outside the pinned private network")
    return spec


def _require_internal_network(policy):
    if not policy.network_name:
        return
    status, _headers, body = _host_request("GET", f"/networks/{quote(policy.network_name, safe='')}")
    if status != 200 or json.loads(body).get("Internal") is not True:
        raise PermissionError("Docker target network is not internal")


def handler_for(policy):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, _format, *_args):
            return

        def _reply(self, status, body=b"", content_type="application/json"):
            self.send_response(status)
            if body:
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _dispatch(self):
            try:
                action, ident, timeout = policy.authorize(self.command, self.path)
                if action == "health":
                    self._reply(200, b'{"status":"ok"}')
                    return
                path = f"/containers/{ident}/json"
                status, _headers, body = _host_request("GET", path)
                if status != 200:
                    self._reply(502, b'{"error":"DOCKER_INSPECT_FAILED"}')
                    return
                spec = _validate_identity(json.loads(body), policy)
                _require_internal_network(policy)
                if action == "inspect":
                    self._reply(200, body)
                    return
                running = bool(spec.get("State", {}).get("Running"))
                if ((action in {"stop", "kill"} and not running)
                        or (action == "start" and running)):
                    self._reply(409, b'{"error":"DOCKER_STATE_CHANGED"}')
                    return
                if action == "stop":
                    method, endpoint = "POST", f"{path.rsplit('/', 1)[0]}/stop?t={timeout}"
                elif action == "start":
                    method, endpoint = "POST", f"{path.rsplit('/', 1)[0]}/start"
                elif action == "kill":
                    method, endpoint = "POST", f"{path.rsplit('/', 1)[0]}/kill?signal=KILL"
                else:
                    method, endpoint = "POST", f"{path.rsplit('/', 1)[0]}/wait?condition=not-running"
                result, _headers, body = _host_request(method, endpoint)
                if result not in (200, 204, 304):
                    self._reply(502, b'{"error":"DOCKER_LIFECYCLE_FAILED"}')
                    return
                self._reply(result, body)
            except PermissionError:
                self._reply(403, b'{"error":"DOCKER_API_FORBIDDEN"}')
            except (ValueError, KeyError, json.JSONDecodeError):
                self._reply(400, b'{"error":"DOCKER_API_REQUEST_INVALID"}')
            except (OSError, TimeoutError, ConnectionError):
                self._reply(503, b'{"error":"DOCKER_API_UNAVAILABLE"}')

        do_GET = _dispatch
        do_POST = _dispatch

    return Handler


def main():
    ids = os.environ.get("E2_ALLOWED_CONTAINER_IDS", "").split(",")
    policy = Policy(
        allowed_ids=ids,
        project=os.environ.get("E2_DOCKER_PROJECT", ""),
        network_mode=os.environ.get("E2_DOCKER_NETWORK_MODE", ""),
        restart_policy=os.environ.get("E2_DOCKER_RESTART_POLICY", ""),
        network_name=os.environ.get("E2_DOCKER_NETWORK_NAME", ""),
    )
    server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("E2_DOCKER_PROXY_PORT", "2375"))),  # noqa: S104 - controller-private container network only
                                 handler_for(policy))
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
