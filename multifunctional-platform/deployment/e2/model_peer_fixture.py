"""Synthetic llama.cpp /props peer for an internal Docker-network probe."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys


MODEL_ALIAS = sys.argv[2]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/props":
            body = b'{"is_sleeping":true}'
        elif self.path == "/v1/models":
            body = json.dumps({"object": "list", "data": [
                {"id": MODEL_ALIAS, "object": "model", "owned_by": "fixture"}],
            }, separators=(",", ":")).encode()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            request = json.loads(self.rfile.read(length)) if 0 < length <= 65536 else {}
        except (ValueError, TypeError):
            request = {}
        if request.get("model") != MODEL_ALIAS or not isinstance(request.get("messages"), list):
            self.send_error(400)
            return
        body = json.dumps({
            "id": "fixture-completion",
            "object": "chat.completion",
            "model": MODEL_ALIAS,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "fixture"},
                         "finish_reason": "stop"}],
        }, separators=(",", ":")).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1])), Handler).serve_forever()  # noqa: S104 - synthetic internal-network fixture
