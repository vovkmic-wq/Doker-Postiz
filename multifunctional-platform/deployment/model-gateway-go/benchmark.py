"""Loopback-only A/B/A under Docker --network=none. No user config or persisted tokens."""

import hashlib, http.server, json, os, secrets, socketserver, statistics, subprocess, sys, tarfile, threading, time
from pathlib import Path
import httpx

os.chdir("/tmp")
assert set(x.name for x in Path("/sys/class/net").iterdir()) == {"lo"}
assert (
    hashlib.sha256(Path("/cli.tgz").read_bytes()).hexdigest()
    == "1e76b987ad8000589135222611d27860548cc85395cdd5983827d8f43389505e"
)
with tarfile.open("/cli.tgz") as t:
    data = t.extractfile("package/bin/opencode").read()
assert (
    hashlib.sha256(data).hexdigest()
    == "783e0feeaa56dd80899f5402c0de47c4c5d6c0ec587bf6940a7437a06cc1f397"
)
Path("cli").write_bytes(data)
del data
Path("cli").chmod(0o500)
os.umask(0o077)
token = secrets.token_hex(24)
models = {"qwen35-9b": 4096, "qwen25-coder-7b": 4096}
Path("token").write_text(token)
Path("policy").write_text(
    json.dumps(
        dict(
            schema="news-model-gateway-policy-v1",
            instance_id="news-test",
            operations=["GET /v1/models", "POST /v1/chat/completions"],
            allowed_models=models,
            max_request_bytes=65536,
            max_response_bytes=65536,
            requests_per_minute=120,
            max_concurrency=1,
        )
    )
)
sock = "/run/model-upstream/llama-router.sock"
url = "http://127.0.0.1:8083"
env = dict(
    os.environ,
    MODEL_GATEWAY_POLICY_FILE="/tmp/policy",
    MODEL_GATEWAY_TOKEN_FILE="/tmp/token",
    MODEL_GATEWAY_UPSTREAM_SOCKET=sock,
    NEWS_AGENT_VERSION="0.15.28",
)
calls = []


class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"data": [{"id": k} for k in models]}).encode())

    def do_POST(self):
        assert self.path == "/v1/chat/completions" and not self.headers.get("authorization")
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        calls.append(body["messages"][-1]["content"])
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for delta, reason in [({"role": "assistant", "content": "ok"}, None), ({}, "stop")]:
            item = dict(
                id="chatcmpl-test",
                object="chat.completion.chunk",
                created=1,
                model=body["model"],
                choices=[dict(index=0, delta=delta, finish_reason=reason)],
            )
            self.wfile.write(("data: " + json.dumps(item) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


fake = socketserver.UnixStreamServer(sock, Fake)
threading.Thread(target=fake.serve_forever, daemon=True).start()
deny = [{"action": "*", "resource": "*", "effect": "deny"}]
opts = {
    name: dict(
        name=name,
        capabilities=dict(tools=False, input=["text"], output=["text"]),
        limit=dict(context=16384, output=4096),
        cost=dict(input=0, output=0),
        body=dict(stream=True, max_tokens=4096, response_format=dict(type="json_object")),
    )
    for name in models
}
provider = dict(
    name="Synthetic",
    package="@opencode-ai/ai/providers/openai-compatible",
    settings=dict(baseURL=url + "/v1", apiKey=token),
    models=opts,
)
Path("opencode.json").write_text(
    json.dumps(dict(model="proxmox/qwen35-9b", providers=dict(proxmox=provider), permissions=deny))
)
oc = subprocess.Popen(
    ["./cli", "serve", "--hostname", "127.0.0.1", "--port", "4108"],
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
)
password = next(
    line.strip().split(" ", 2)[2] for line in oc.stdout if line.startswith("server password ")
)
api = httpx.Client(
    base_url="http://127.0.0.1:4108", auth=("opencode", password), trust_env=False, timeout=20
)
client = httpx.Client(base_url=url, trust_env=False, timeout=5)


def wait(c, path):
    for _ in range(120):
        try:
            r = c.get(path)
            if r.status_code == 200:
                return r.json()
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    raise RuntimeError("not ready")


assert wait(api, "/api/info")["version"] == "2.0.17"
print("OpenCode 2.0.17 verified")


def cpu(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().split()
    return (int(fields[13]) + int(fields[14])) / os.sysconf("SC_CLK_TCK")


def sample(stage, i):
    prompt = (
        Path("/prompt").read_text().rstrip()
        + "\nTask type: draft\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n"
        + json.dumps(
            {
                "news_ru_draft_contract_version": "news-ru-draft-segments-v17",
                "marker": f"{stage}-{i:03d}",
            }
        )
    )
    body = dict(
        model="qwen35-9b",
        messages=[dict(role="user", content=prompt)],
        stream=True,
        response_format=dict(type="json_object"),
    )
    start = time.perf_counter()
    r = client.post("/v1/chat/completions", json=body, headers={"Authorization": "Bearer " + token})
    assert r.status_code == 200 and r.content.endswith(b"[DONE]\n\n")
    return (time.perf_counter() - start) * 1000


for stage, cmd in enumerate(
    [
        [sys.executable, "-IB", "/gateway.py"],
        ["/go-gateway"],
        [sys.executable, "-IB", "/gateway.py"],
    ]
):
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        assert wait(client, "/health/ready")["state"] == "ready"
        for k in range(5):
            sample(stage, k)
        before = cpu(proc.pid)
        durations = [sample(stage, k) for k in range(5, 105)]
        elapsed = cpu(proc.pid) - before
        peak = next(
            l
            for l in Path(f"/proc/{proc.pid}/status").read_text().splitlines()
            if l.startswith("VmHWM")
        )
        print(
            stage,
            "p50_ms",
            round(statistics.median(durations), 3),
            "p95_ms",
            round(sorted(durations)[94], 3),
            "cpu_s",
            round(elapsed, 3),
            peak,
        )
        for name in models:
            record = api.post(
                "/api/session",
                json=dict(
                    title="Synthetic",
                    model=dict(providerID="proxmox", id=name),
                    location=dict(directory="/tmp"),
                    permissions=deny,
                ),
            )
            sid = record.raise_for_status().json()["data"]["id"]
            r = api.post(f"/api/session/{sid}/generate", json=dict(prompt=f"test-{stage}-{name}"))
            assert r.status_code == 200 and r.json()["data"]["text"] == "ok", r.status_code
        assert len(calls) == len(set(calls)) == 107 * (stage + 1)
        print("unique completions", len(calls))
    finally:
        proc.terminate()
        proc.wait(timeout=10)
oc.terminate()
oc.wait(timeout=10)
