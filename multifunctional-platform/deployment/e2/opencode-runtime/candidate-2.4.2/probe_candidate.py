"""Exercise candidate OpenCode through the exact 0.15.28 native adapter."""

import argparse
from contextlib import contextmanager, nullcontext
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from importlib.metadata import version
from pathlib import Path
import re
import threading

import httpx

from max_postiz_agent.adapters import OpenCode
from max_postiz_agent.config import AgentError, Settings


EXPECTED_AGENT = "0.15.28"
EXPECTED_OPENCODE = "2.4.2"
MODEL_ALIAS = "proxmox/qwen35-9b"
MODEL_ID = "qwen35-9b"
PROMPT = "Reply with exactly SYNTHETIC_OK. Do not use tools."
TOOL_PROMPT = "Fetch the synthetic loopback URL and report its text."
ANSWER = "SYNTHETIC_OK"
TOOL_URL = "http://127.0.0.1:8084/synthetic-tool-sentinel"
WEBFETCH_TOOL = {
    "type": "function",
    "function": {
        "name": "webfetch",
        "description": "Fetch a URL as text, markdown, or HTML.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "format": {
                    "type": "string", "enum": ["text", "markdown", "html"], "default": "markdown",
                },
                "timeout": {"type": "number", "exclusiveMinimum": 0, "maximum": 120},
            },
            "required": ["url"],
        },
    },
}
DENY_ALL = [{"action": "*", "resource": "*", "effect": "deny"}]


class ProviderState:
    def __init__(self, scenario):
        self.scenario = scenario
        self.completions = []
        self.requests = []
        self.lock = threading.Lock()


class _ProviderHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, _format, *_args):
        return

    def _json(self, status, body):
        payload = json.dumps(body, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path.rstrip("/") == "/v1/models":
            self._json(200, {"data": [{"id": MODEL_ID, "object": "model"}]})
            return
        self._json(404, {"error": "synthetic_fixture_path_not_found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            request = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._json(400, {"error": "synthetic_fixture_invalid_json"})
            return
        if self.path.rstrip("/") != "/v1/chat/completions":
            self._json(404, {"error": "synthetic_fixture_path_not_found"})
            return
        with self.server.state.lock:
            self.server.state.completions.append({
                "model": request.get("model"),
                "has_tools": bool(request.get("tools")),
                "stream": bool(request.get("stream")),
            })
            self.server.state.requests.append(request)
        if self.server.state.scenario == "drop_response":
            self.close_connection = True
            try:
                self.connection.shutdown(2)
            except OSError:
                pass
            self.connection.close()
            return
        tool_attempt = (
            self.server.state.scenario == "denied_tool"
            and len(self.server.state.completions) == 1
            and _has_webfetch_tool(request)
        )
        if tool_attempt:
            tool_call = {
                "id": "call-candidate-synthetic",
                "type": "function",
                "function": {
                    "name": "webfetch",
                    "arguments": json.dumps({"url": TOOL_URL, "format": "text"}),
                },
            }
            body = {
                "id": "chatcmpl-candidate-tool-attempt",
                "object": "chat.completion",
                "created": 1,
                "model": MODEL_ID,
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": None, "tool_calls": [tool_call]},
                    "finish_reason": "tool_calls",
                }],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        else:
            body = {
                "id": "chatcmpl-candidate-synthetic",
                "object": "chat.completion",
                "created": 1,
                "model": MODEL_ID,
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": ANSWER},
                    "finish_reason": "stop",
                }],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        if request.get("stream") is True:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            if tool_attempt:
                chunks = [
                    {"id": body["id"], "object": "chat.completion.chunk", "created": 1,
                     "model": MODEL_ID, "choices": [{"index": 0, "delta": {
                         "role": "assistant", "tool_calls": [{"index": 0, **tool_call}],
                     }, "finish_reason": None}]},
                    {"id": body["id"], "object": "chat.completion.chunk", "created": 1,
                     "model": MODEL_ID, "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
                ]
            else:
                chunks = [
                    {"id": body["id"], "object": "chat.completion.chunk", "created": 1,
                     "model": MODEL_ID, "choices": [{"index": 0,
                     "delta": {"role": "assistant", "content": ANSWER}, "finish_reason": None}]},
                    {"id": body["id"], "object": "chat.completion.chunk", "created": 1,
                     "model": MODEL_ID, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
                ]
            for chunk in chunks:
                self.wfile.write(b"data: " + json.dumps(chunk, separators=(",", ":")).encode() + b"\n\n")
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            self.close_connection = True
        else:
            self._json(200, body)


@contextmanager
def _fake_provider(scenario, port=8083):
    state = ProviderState(scenario)
    server = ThreadingHTTPServer(("127.0.0.1", port), _ProviderHandler)
    server.state = state
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state, server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@contextmanager
def _tool_sentinel(port=8084):
    state = {"requests": 0}

    class _SentinelHandler(BaseHTTPRequestHandler):
        def log_message(self, _format, *_args):
            return

        def parse_request(self):
            parsed = super().parse_request()
            if parsed:
                state["requests"] += 1
            return parsed

        def _record_request(self):
            payload = b"SYNTHETIC_TOOL_SIDE_EFFECT"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)

        def do_GET(self):
            self._record_request()

        def do_HEAD(self):
            self._record_request()

        def do_POST(self):
            self._record_request()

        def do_PUT(self):
            self._record_request()

        def do_PATCH(self):
            self._record_request()

        def do_DELETE(self):
            self._record_request()

        def do_OPTIONS(self):
            self._record_request()

    server = ThreadingHTTPServer(("127.0.0.1", port), _SentinelHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state, server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


class _CaptureTransport(httpx.BaseTransport):
    """Observe adapter calls while forwarding them to the real candidate API."""

    def __init__(self):
        self.delegate = httpx.HTTPTransport(retries=0)
        self.create_payloads = []
        self.generate_count = 0

    def handle_request(self, request):
        if request.url.scheme != "http" or request.url.host != "127.0.0.1" or request.url.port != 4108:
            raise RuntimeError("CANDIDATE_SMOKE_NON_LOOPBACK_REQUEST")
        if request.url.path == "/api/session":
            self.create_payloads.append(json.loads(request.content))
        elif request.url.path.startswith("/api/session/") and request.url.path.endswith("/generate"):
            self.generate_count += 1
        return self.delegate.handle_request(request)

    def close(self):
        self.delegate.close()


def _has_default_route(route_table):
    lines = route_table.splitlines()[1:]
    return any(len(line.split()) > 1 and line.split()[1] == "00000000" for line in lines)


def _verify_journal(root, evidence, expected_prompt):
    if (
        not isinstance(evidence, dict)
        or evidence.get("contract") != "opencode-completed-generation-v1"
        or evidence.get("prompt_sha256") != hashlib.sha256(expected_prompt.encode("utf-8")).hexdigest()
        or not isinstance(evidence.get("directory"), str)
        or not re.fullmatch(
            r"data/opencode-requests/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",
            evidence["directory"],
        )
    ):
        raise ValueError("CANDIDATE_SMOKE_COMPLETION_RECEIPT_INVALID")
    root_path = Path(root)
    directory = root_path / evidence["directory"]
    journal_root = root_path / "data/opencode-requests"
    if (
        journal_root.is_symlink()
        or directory.is_symlink()
        or directory.resolve().parent != journal_root.resolve()
    ):
        raise ValueError("CANDIDATE_SMOKE_COMPLETION_RECEIPT_PATH_INVALID")
    expected = evidence["files"]
    if set(expected) != {
        "intent.json", "session.json", "create.json", "create.raw",
        "response.json", "response.raw", "validated.json",
    }:
        raise ValueError("CANDIDATE_SMOKE_COMPLETION_RECEIPT_INCOMPLETE")
    for name, digest in expected.items():
        path = directory / name
        if not path.is_file() or path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("CANDIDATE_SMOKE_COMPLETION_RECEIPT_MISMATCH")
    intent = _strict_json((directory / "intent.json").read_bytes())
    if (
        not isinstance(intent, dict)
        or intent.get("contract") != "opencode-request-v1"
        or intent.get("transport") != "session"
        or intent.get("id") != directory.name
        or intent.get("model") != MODEL_ID
        or intent.get("prompt") != expected_prompt
        or intent.get("prompt_sha256") != evidence["prompt_sha256"]
    ):
        raise ValueError("CANDIDATE_SMOKE_COMPLETION_RECEIPT_BINDING_INVALID")


def _unique_json_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("CANDIDATE_SMOKE_DUPLICATE_JSON_KEY")
        value[key] = item
    return value


def _strict_json(raw):
    return json.loads(raw, object_pairs_hook=_unique_json_object)


def _has_webfetch_tool(request):
    offered = request.get("tools") if isinstance(request, dict) else None
    if not isinstance(offered, list):
        return False
    matches = []
    for item in offered:
        if not isinstance(item, dict) or item.get("type") != "function":
            continue
        function = item.get("function")
        parameters = function.get("parameters") if isinstance(function, dict) else None
        properties = parameters.get("properties") if isinstance(parameters, dict) else None
        required = parameters.get("required") if isinstance(parameters, dict) else None
        url_schema = properties.get("url") if isinstance(properties, dict) else None
        format_schema = properties.get("format") if isinstance(properties, dict) else None
        timeout_schema = properties.get("timeout") if isinstance(properties, dict) else None
        if (
            set(item) == {"type", "function"}
            and isinstance(function, dict)
            and set(function) <= {"name", "description", "parameters"}
            and ("description" not in function or isinstance(function["description"], str))
            and function.get("name") == "webfetch"
            and isinstance(parameters, dict)
            and parameters.get("type") == "object"
            and isinstance(properties, dict)
            and set(properties) == {"url", "format", "timeout"}
            and required == ["url"]
            and "additionalProperties" not in parameters
            and isinstance(url_schema, dict)
            and url_schema.get("type") == "string"
            and set(url_schema) <= {"type", "description", "title"}
            and isinstance(format_schema, dict)
            and format_schema.get("type") == "string"
            and format_schema.get("enum") == ["text", "markdown", "html"]
            and format_schema.get("default", "markdown") == "markdown"
            and set(format_schema) <= {"type", "enum", "default", "description", "title"}
            and isinstance(timeout_schema, dict)
            and timeout_schema.get("type") == "number"
            and type(timeout_schema.get("exclusiveMinimum")) in (int, float)
            and timeout_schema.get("exclusiveMinimum") == 0
            and timeout_schema.get("maximum") == 120
            and set(timeout_schema) <= {
                "type", "exclusiveMinimum", "maximum", "description", "title",
            }
            and set(parameters) <= {"type", "properties", "required", "description", "title"}
        ):
            matches.append(item)
    return len(matches) == 1


def _verify_tool_denial(provider_requests):
    if len(provider_requests) != 2 or any(not isinstance(item, dict) for item in provider_requests):
        raise ValueError("CANDIDATE_SMOKE_TOOL_REQUEST_COUNT_INVALID")
    first, second = provider_requests
    if first.get("model") != MODEL_ID or second.get("model") != MODEL_ID:
        raise ValueError("CANDIDATE_SMOKE_TOOL_MODEL_BINDING_INVALID")
    first_messages = first.get("messages")
    second_messages = second.get("messages")
    if not _has_webfetch_tool(first):
        raise ValueError("CANDIDATE_SMOKE_TOOL_FUNCTION_NOT_OFFERED")
    if not isinstance(first_messages, list) or not any(
        isinstance(message, dict)
        and message.get("role") == "user"
        and message.get("content") == TOOL_PROMPT
        for message in first_messages
    ):
        raise ValueError("CANDIDATE_SMOKE_TOOL_PROMPT_NOT_SENT")
    if not isinstance(second_messages, list):
        raise ValueError("CANDIDATE_SMOKE_TOOL_FOLLOWUP_INVALID")
    tool_calls = [
        call
        for message in second_messages
        if isinstance(message, dict) and message.get("role") == "assistant"
        for call in message.get("tool_calls", [])
    ]
    if len(tool_calls) != 1 or not isinstance(tool_calls[0], dict):
        raise ValueError("CANDIDATE_SMOKE_TOOL_CALL_EVIDENCE_INVALID")
    tool_call = tool_calls[0]
    function = tool_call.get("function")
    arguments = function.get("arguments") if isinstance(function, dict) else None
    if (
        tool_call.get("id") != "call-candidate-synthetic"
        or not isinstance(function, dict)
        or function.get("name") != "webfetch"
        or not isinstance(arguments, str)
        or _strict_json(arguments) != {"url": TOOL_URL, "format": "text"}
    ):
        raise ValueError("CANDIDATE_SMOKE_TOOL_CALL_BINDING_INVALID")
    results = [
        message
        for message in second_messages
        if isinstance(message, dict)
        and message.get("role") == "tool"
        and message.get("tool_call_id") == tool_call["id"]
    ]
    if len(results) != 1 or "Permission denied" not in str(results[0].get("content", "")):
        raise ValueError("CANDIDATE_SMOKE_TOOL_DENIAL_NOT_RETURNED_TO_MODEL")
    return tool_call["id"]


def _verify_unknown_journal(root):
    parent = Path(root) / "data/opencode-requests"
    directories = [path for path in parent.iterdir() if path.is_dir() and not path.is_symlink()]
    if len(directories) != 1:
        raise ValueError("CANDIDATE_SMOKE_UNKNOWN_JOURNAL_COUNT")
    journal = directories[0]
    allowed = {"intent.json", "create.json", "create.raw", "session.json", "failure.json"}
    if (journal / "response.json").exists() or (journal / "response.raw").exists():
        raise ValueError("CANDIDATE_SMOKE_UNKNOWN_HAS_RESPONSE")
    if {path.name for path in journal.iterdir()} != allowed:
        raise ValueError("CANDIDATE_SMOKE_UNKNOWN_JOURNAL_FILES_INVALID")
    def read_bounded(name, maximum=2 * 1024 * 1024):
        path = journal / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("CANDIDATE_SMOKE_UNKNOWN_JOURNAL_FILE_INVALID")
        with path.open("rb") as stream:
            before = path.stat().st_size
            if before <= 0 or before > maximum:
                raise ValueError("CANDIDATE_SMOKE_UNKNOWN_JOURNAL_FILE_INVALID")
            raw = stream.read(maximum + 1)
            after = path.stat().st_size
        if len(raw) != before or after != before:
            raise ValueError("CANDIDATE_SMOKE_UNKNOWN_JOURNAL_FILE_CHANGED")
        return raw

    intent_raw = read_bounded("intent.json")
    intent = _strict_json(intent_raw)
    if (
        intent.get("contract") != "opencode-request-v1"
        or intent.get("transport") != "session"
        or intent.get("id") != journal.name
        or intent.get("model") != MODEL_ID
        or intent.get("prompt") != PROMPT
        or intent.get("prompt_sha256") != hashlib.sha256(PROMPT.encode("utf-8")).hexdigest()
    ):
        raise ValueError("CANDIDATE_SMOKE_UNKNOWN_INTENT_INVALID")
    session_raw = read_bounded("session.json")
    session = _strict_json(session_raw)
    session_id = session.get("session_id")
    if (
        not isinstance(session_id, str)
        or not re.fullmatch(r"ses[a-zA-Z0-9_-]+", session_id)
        or session.get("prompt_sha256") != intent["prompt_sha256"]
    ):
        raise ValueError("CANDIDATE_SMOKE_UNKNOWN_SESSION_INVALID")
    create_raw = read_bounded("create.raw")
    created = _strict_json(read_bounded("create.json"))
    if (
        type(created.get("status_code")) is not int
        or created.get("status_code", 0) < 200
        or created.get("status_code", 0) >= 300
        or created.get("session_id") is not None
        or created.get("body_sha256") != hashlib.sha256(create_raw).hexdigest()
        or created.get("body_bytes") != len(create_raw)
        or created.get("prompt_sha256") != intent["prompt_sha256"]
    ):
        raise ValueError("CANDIDATE_SMOKE_UNKNOWN_CREATE_INVALID")
    created_body = _strict_json(create_raw)
    created_data = created_body.get("data") if isinstance(created_body, dict) else None
    if not isinstance(created_data, dict) or created_data.get("id") != session_id:
        raise ValueError("CANDIDATE_SMOKE_UNKNOWN_CREATE_SESSION_MISMATCH")
    failure_raw = read_bounded("failure.json")
    failure = _strict_json(failure_raw)
    if (
        failure.get("outcome") != "unresolved"
        or failure.get("stage") != "generate"
        or failure.get("session_id") != session_id
        or failure.get("prompt_sha256") != intent["prompt_sha256"]
        or failure.get("error") != "OPENCODE_GENERATION_FAILED"
    ):
        raise ValueError("CANDIDATE_SMOKE_UNKNOWN_FAILURE_INVALID")
    return hashlib.sha256(failure_raw).hexdigest()


def run(scenario):
    if scenario not in {"success", "drop_response", "denied_tool"}:
        raise ValueError("CANDIDATE_SMOKE_SCENARIO_INVALID")
    if version("max-postiz-agent") != EXPECTED_AGENT:
        raise ValueError("CANDIDATE_SMOKE_AGENT_VERSION_MISMATCH")
    if _has_default_route(Path("/proc/net/route").read_text(encoding="ascii")):
        raise ValueError("CANDIDATE_SMOKE_DEFAULT_ROUTE_PRESENT")

    root = Path("/runtime")
    access_path = root / "data/opencode-runtime/access.json"
    access = json.loads(access_path.read_bytes())
    if access.get("base_url") != "http://127.0.0.1:4108" or not access.get("password"):
        raise ValueError("CANDIDATE_SMOKE_ACCESS_SCOPE_INVALID")

    options = {
        "adapter_mode": "live",
        "required_version": EXPECTED_OPENCODE,
        "base_url_env": "E2_CANDIDATE_BASE",
        "auth_secret_env": "E2_CANDIDATE_AUTH",
        "model_id_env": "E2_CANDIDATE_MODEL",
        "task_timeout_seconds": 25,
        "generate_transport": "session",
        "runtime_dir": "data/opencode-runtime",
        "local_access_path": "data/opencode-runtime/access.json",
    }
    transport = _CaptureTransport()
    provider_calls = []
    sentinel_context = _tool_sentinel() if scenario == "denied_tool" else nullcontext((None, None))
    with sentinel_context as (sentinel_state, sentinel_port), _fake_provider(scenario) as (provider_state, provider_port):
        if provider_port != 8083:
            raise ValueError("CANDIDATE_SMOKE_PROVIDER_PORT_INVALID")
        if scenario == "denied_tool" and sentinel_port != 8084:
            raise ValueError("CANDIDATE_SMOKE_TOOL_SENTINEL_PORT_INVALID")
        backend = OpenCode(Settings(root, {"opencode": options}, {}, {}), transport=transport)
        try:
            info = backend.probe()
            if info.get("reported_version") != EXPECTED_OPENCODE:
                raise ValueError("CANDIDATE_SMOKE_VERSION_MISMATCH")
            backend.model = MODEL_ALIAS
            if scenario in {"success", "denied_tool"}:
                prompt = TOOL_PROMPT if scenario == "denied_tool" else PROMPT
                answer, _usage = backend.generate_text(prompt)
                if answer.strip() != ANSWER or backend.last_completed_generation is None:
                    raise ValueError("CANDIDATE_SMOKE_GENERATION_INVALID")
                evidence = backend.last_completed_generation
                _verify_journal(root, evidence, prompt)
            else:
                try:
                    backend.generate_text(PROMPT)
                except AgentError:
                    pass
                else:
                    raise ValueError("CANDIDATE_SMOKE_DROP_WAS_NOT_UNKNOWN")
                if backend.last_completed_generation is not None:
                    raise ValueError("CANDIDATE_SMOKE_DROP_MARKED_COMPLETE")
                failure_sha256 = _verify_unknown_journal(root)
                evidence = None
            provider_calls = list(provider_state.completions)
            provider_requests = list(provider_state.requests)
            sentinel_requests = sentinel_state["requests"] if sentinel_state is not None else 0
        finally:
            backend.client.close()

    if len(transport.create_payloads) != 1 or transport.generate_count != 1:
        raise ValueError("CANDIDATE_SMOKE_NATIVE_CALL_COUNT_INVALID")
    if transport.create_payloads[0].get("permissions") != DENY_ALL:
        raise ValueError("CANDIDATE_SMOKE_TOOL_POLICY_NOT_DENY_ALL")
    expected_calls = 2 if scenario == "denied_tool" else 1
    if len(provider_calls) != expected_calls or provider_calls[0].get("model") != MODEL_ID:
        raise ValueError("CANDIDATE_SMOKE_PROVIDER_CALL_COUNT_INVALID")
    if scenario == "denied_tool":
        if not all(item.get("has_tools") for item in provider_calls):
            raise ValueError("CANDIDATE_SMOKE_PROVIDER_TOOL_CALL_UNAVAILABLE")
        if sentinel_requests != 0:
            raise ValueError("CANDIDATE_SMOKE_DENIED_TOOL_HAD_SIDE_EFFECT")
        tool_call_id = _verify_tool_denial(provider_requests)
    elif provider_calls[0].get("has_tools"):
        raise ValueError("CANDIDATE_SMOKE_PROVIDER_RECEIVED_TOOLS")

    receipt = {
        "contract": "opencode-candidate-smoke-v1",
        "agent_version": EXPECTED_AGENT,
        "opencode_version": EXPECTED_OPENCODE,
        "scenario": scenario,
        "authenticated_info": True,
        "native_adapter": True,
        "deny_all_permissions": True,
        "default_route_absent": True,
        "provider_requests": len(provider_calls),
        "model_alias": MODEL_ALIAS,
    }
    if scenario == "denied_tool":
        receipt.update({
            "tool_call_attempted": True,
            "tool_denied": True,
            "tool_side_effect_requests": sentinel_requests,
            "tool_call_id": tool_call_id,
        })
    if scenario in {"success", "denied_tool"}:
        receipt.update({
            "client_outcome": "completed",
            "answer_sha256": hashlib.sha256(ANSWER.encode("utf-8")).hexdigest(),
            "journal": evidence,
        })
    else:
        receipt.update({
            "client_outcome": "unknown",
            "failure_journal_sha256": failure_sha256,
        })
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=("success", "drop_response", "denied_tool"), required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.scenario), sort_keys=True))
        return 0
    except Exception as exc:  # Never print exception text from authenticated runtime calls.
        print(json.dumps({"error": type(exc).__name__, "ok": False}), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
