"""Real pinned MADLAD worker with synthetic sleeping peer responses."""

import json
from pathlib import Path
import sys
from threading import Thread

import httpx

sys.path.insert(0, "/opt/models")
import madlad_service as service  # noqa: E402


class SleepingPeer(service.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/props":
            self.send_error(404)
            return
        body = b'{"is_sleeping":true}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


def main():
    if {path.name for path in Path("/sys/class/net").iterdir()} != {"lo"}:
        raise RuntimeError("offline probe requires network_mode: none")
    translator = service.Translator(service.load_config("/config/madlad.json"))
    service.Handler.translator = translator
    with service.ThreadingHTTPServer(("127.0.0.1", 0), SleepingPeer) as peer:
        service.PEER_PROPS = (f"http://127.0.0.1:{peer.server_port}/props",)
        with service.ThreadingHTTPServer(("127.0.0.1", 0), service.Handler) as gateway:
            servers = (peer, gateway)
            threads = [Thread(target=server.serve_forever) for server in servers]
            for thread in threads:
                thread.start()
            try:
                base = f"http://127.0.0.1:{gateway.server_port}"
                with httpx.Client(base_url=base, trust_env=False, timeout=600) as client:
                    client.get("/health").raise_for_status()
                    response = client.post("/translate", json={
                        "model": service.MODEL, "text": "The telescope observes distant stars.",
                        "source": "en", "target": "ru",
                    })
                    if response.status_code != 200:
                        raise RuntimeError(f"MADLAD returned {response.status_code}: {response.json().get('error')}")
                    result = response.json()
                    assert result["complete"] and any("\u0400" <= ch <= "\u04ff" for ch in result["text"])
                    print(json.dumps({"model": service.MODEL, "complete": True,
                                      "synthetic_peers": True, "external_publications": 0}))
            finally:
                for server, thread in zip(servers, threads, strict=True):
                    server.shutdown()
                    thread.join()
                translator.close()


if __name__ == "__main__":
    main()
