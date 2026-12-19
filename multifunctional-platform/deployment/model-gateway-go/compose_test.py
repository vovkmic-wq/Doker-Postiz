"""Synthetic Compose swap on a disposable internal bridge, no published ports."""

import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time

from preflight import command, preflight, require

base = "sha256:c923f8149af6b6831fb43ac1387b469c6c6ac2020ccba0f642f0ff7813796996"
fake = """
import http.server, socketserver, json, os

class Fake(http.server.BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def do_GET(self):
  self.send_response(200);self.end_headers()
  self.wfile.write(b'{"data":[{"id":"qwen35-9b"},{"id":"qwen25-coder-7b"}]}')
 def do_POST(self):
  assert not self.headers.get("authorization")
  body=json.loads(self.rfile.read(int(self.headers['content-length'])))
  msg=body['messages'][-1]['content']
  assert msg in ('msg0','msg1','msg2')
  print(msg,flush=True)
  self.send_response(200);self.end_headers();self.wfile.write(b'{"ok":true}')
server=socketserver.UnixStreamServer('/relay/llama-router.sock',Fake)
os.chmod('/relay/llama-router.sock',0o777)
server.serve_forever()
"""
client = """
import httpx,sys
url='http://model-gateway:8083/v1/chat/completions'
for char,expected in [('y',401),('x',200)]:
 r=httpx.post(url,headers={'Authorization':'Bearer '+char*32},json={'model':'qwen35-9b','messages':[{'role':'user','content':'msg'+sys.argv[1]}]})
 assert r.status_code==expected,r.status_code
 if expected==200:assert r.json()['ok']
"""


def main(tmp):
    name = "testgw" + secrets.token_hex(5)
    project = [
        "docker",
        "compose",
        "-p",
        name,
        "--profile",
        "news-production-prepare",
        "-f",
        str(tmp / "base.yaml"),
        "-f",
        str(tmp / "production.yaml"),
    ]
    overlay = ["-f", str(Path("compose.go.yaml").resolve())]
    tags = [name + "-go", name + "-py"]

    def build(tag, recipe):
        subprocess.run(
            ["docker", "build", "--pull=false", "--network=none", "-t", tag, "-f", "-", "."],
            input=recipe.encode(),
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            cwd=tmp,
        )
        return command("docker", "image", "inspect", "--format", "{{.Id}}", tag).decode().strip()

    relay = tmp / "relay"
    relay.mkdir()
    command(
        "mount", "-t", "tmpfs", "-o", "size=1m,uid=10001,gid=10001,mode=755", "tmpfs", str(relay)
    )
    provider = None
    try:
        provider = (
            command(
                "docker",
                "run",
                "-v",
                str(relay) + ":/relay",
                "-d",
                "--rm",
                "--network=none",
                "--pull=never",
                "--read-only",
                "--cap-drop=ALL",
                "--tmpfs",
                "/tmp:mode=1777",
                "--entrypoint",
                "/opt/venv/bin/python",
                base,
                "-IB",
                "-c",
                fake,
            )
            .decode()
            .strip()
        )
        (tmp / "gateway.py").write_bytes(
            Path("../../profiles/model_gateway_service.py").read_bytes()
        )
        subprocess.run(
            ["go", "build", "-trimpath", "-o", str(tmp / "model-gateway"), "."], check=True
        )
        require(
            command(
                "docker", "image", "inspect", "--format", "{{.Id}}", "stage4-model-gateway:1400660a"
            )
            .decode()
            .strip()
            == base,
            "BASE_IMAGE",
        )
        py = build(
            tags[1],
            f"FROM stage4-model-gateway:1400660a\nCOPY gateway.py /opt/model-gateway/model_gateway_service.py\n",
        )
        go = build(tags[0], Path("Dockerfile").read_text())
        pid = command("docker", "inspect", "--format", "{{.State.Pid}}", provider).decode().strip()
        require(pid.isdigit(), "PID")
        require(Path(relay, "llama-router.sock").is_socket(), "FAKE_SOCKET")
        (tmp / "token").write_text("x" * 32)
        (tmp / "policy").write_text(
            json.dumps(
                dict(
                    schema="news-model-gateway-policy-v1",
                    instance_id="news-test",
                    operations=["GET /v1/models", "POST /v1/chat/completions"],
                    allowed_models={"qwen35-9b": 4096, "qwen25-coder-7b": 4096},
                    max_request_bytes=65536,
                    max_response_bytes=65536,
                    requests_per_minute=120,
                    max_concurrency=1,
                )
            )
        )
        os.environ.update(
            MODEL_GATEWAY_IMAGE=py,
            EDITORIAL_BASE=base,
            NEWS_GO_GATEWAY_ID=go,
            MODEL_GATEWAY_POLICY_SECRET_FILE=str(tmp / "policy"),
            MODEL_GATEWAY_TOKEN_SECRET_FILE=str(tmp / "token"),
            NEWS_PRODUCTION_MODEL_RELAY_DIR=str(relay),
        )

        # Extract exact gateway sections. No production volumes, workers or tokens.
        def service(path):
            src = Path(path).read_text().split("\n  model-gateway:\n", 1)[1]
            return "services:\n  model-gateway:\n" + src.split("\n\n", 1)[0] + "\n"

        (tmp / "base.yaml").write_text(
            service("../../profiles/compose.news-prepare.yaml")
            + """
networks:
  profile_model:
    internal: true
  model_backend: {}
secrets:
  model_gateway_policy:
    file: ${MODEL_GATEWAY_POLICY_SECRET_FILE}
  model_gateway_token:
    file: ${MODEL_GATEWAY_TOKEN_SECRET_FILE}
"""
        )
        (tmp / "production.yaml").write_text(
            service("../e8/compose.news-ru-production-prepare.yaml")
        )
        for i, extra in enumerate([[], overlay, []]):
            command(
                *project,
                *extra,
                "up",
                "--no-deps",
                "--pull",
                "never",
                "--no-build",
                "-d",
                "model-gateway",
            )
            cid = command(*project, *extra, "ps", "-q", "model-gateway").decode().strip()
            for _ in range(60):
                live = json.loads(command("docker", "inspect", cid))[0]
                if live["State"]["Health"]["Status"] == "healthy":
                    break
                time.sleep(0.3)
            require(
                live["State"]["Health"]["Status"] == "healthy" and live["Image"] == [py, go, py][i],
                "LIVE_GATEWAY",
            )
            if i == 0:
                preflight(project)
            command(
                "docker",
                "run",
                "--rm",
                "--network",
                name + "_profile_model",
                "--read-only",
                "--cap-drop=ALL",
                "--pull=never",
                "--entrypoint",
                "/opt/venv/bin/python",
                base,
                "-IB",
                "-c",
                client,
                str(i),
            )
            print("healthy", i, live["Image"][:18])
        require(
            command("docker", "logs", provider).decode().splitlines() == ["msg0", "msg1", "msg2"],
            "DUPLICATE",
        )
        print("unique completions 3")
    finally:
        if (tmp / "production.yaml").exists():
            subprocess.run([*project, "down"], check=False)
        if provider:
            subprocess.run(["docker", "stop", "-t", "2", provider], check=False)
        command("umount", str(relay))
        subprocess.run(["docker", "image", "rm", *tags], check=False, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=".", prefix=".bench.") as folder:
        try:
            main(Path(folder).resolve())
        except subprocess.CalledProcessError as e:
            print(e.stderr[-800:])
            raise SystemExit(1)
