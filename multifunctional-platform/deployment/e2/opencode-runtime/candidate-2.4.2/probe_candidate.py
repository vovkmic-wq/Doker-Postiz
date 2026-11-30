"""Exercise candidate OpenCode through the exact 0.15.28 native adapter."""

import argparse
from contextlib import contextmanager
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
ANSWER = "SYNTHETIC_OK"
DENY_ALL = [{"action": "*", "resource": "*", "effect": "deny"}]


class ProviderState:
    def __init__(self, scenario):
        self.scenario = scenario
        self.completions = []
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
        if self.server.state.scenario == "drop_response":
            self.close_connection = True
            try:
                self.connection.shutdown(2)
            except OSError:
                pass
            self.connection.close()
            return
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


def _verify_journal(root, evidence):
    directory = Path(root) / evidence["directory"]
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


def _unique_json_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("CANDIDATE_SMOKE_DUPLICATE_JSON_KEY")
        value[key] = item
    return value


def _strict_json(raw):
    return json.loads(raw, object_pairs_hook=_unique_json_object)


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
    if scenario not in {"success", "drop_response"}:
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
    with _fake_provider(scenario) as (provider_state, provider_port):
        if provider_port != 8083:
            raise ValueError("CANDIDATE_SMOKE_PROVIDER_PORT_INVALID")
        backend = OpenCode(Settings(root, {"opencode": options}, {}, {}), transport=transport)
        try:
            info = backend.probe()
            if info.get("reported_version") != EXPECTED_OPENCODE:
                raise ValueError("CANDIDATE_SMOKE_VERSION_MISMATCH")
            backend.model = MODEL_ALIAS
            if scenario == "success":
                answer, _usage = backend.generate_text(PROMPT)
                if answer.strip() != ANSWER or backend.last_completed_generation is None:
                    raise ValueError("CANDIDATE_SMOKE_GENERATION_INVALID")
                evidence = backend.last_completed_generation
                _verify_journal(root, evidence)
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
        finally:
            backend.client.close()

    if len(transport.create_payloads) != 1 or transport.generate_count != 1:
        raise ValueError("CANDIDATE_SMOKE_NATIVE_CALL_COUNT_INVALID")
    if transport.create_payloads[0].get("permissions") != DENY_ALL:
        raise ValueError("CANDIDATE_SMOKE_TOOL_POLICY_NOT_DENY_ALL")
    if len(provider_calls) != 1 or provider_calls[0].get("model") != MODEL_ID:
        raise ValueError("CANDIDATE_SMOKE_PROVIDER_CALL_COUNT_INVALID")
    if provider_calls[0].get("has_tools"):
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
    if scenario == "success":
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
    parser.add_argument("--scenario", choices=("success", "drop_response"), required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.scenario), sort_keys=True))
        return 0
    except Exception as exc:  # Never print exception text from authenticated runtime calls.
        print(json.dumps({"error": type(exc).__name__, "ok": False}), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
