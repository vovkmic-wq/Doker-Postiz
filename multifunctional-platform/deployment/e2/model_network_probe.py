"""Check exact internal service DNS names and the existing /props contract."""

import json
import time
from urllib.error import URLError
from urllib.request import Request, urlopen


PEERS = (
    ("http://qwen:8083", "qwen35-9b"),
    ("http://ministral:8083", "qwen25-coder-7b"),
)


def main():
    deadline = time.monotonic() + 20
    while True:
        try:
            for base, alias in PEERS:
                with urlopen(base + "/props", timeout=1) as response:
                    body = response.read(65537)
                    if response.status != 200 or len(body) > 65536:
                        raise RuntimeError("MODEL_PEER_RESPONSE_INVALID")
                value = json.loads(body)
                if not isinstance(value, dict) or value.get("is_sleeping") is not True:
                    raise RuntimeError("MODEL_PEER_STATE_INVALID")
                with urlopen(base + "/v1/models", timeout=1) as response:
                    models = json.loads(response.read(65537))
                if alias not in {row.get("id") for row in models.get("data", [])}:
                    raise RuntimeError("MODEL_PEER_ALIAS_INVALID")
                request = Request(
                    base + "/v1/chat/completions",
                    data=json.dumps({"model": alias, "messages": [{"role": "user", "content": "fixture"}]}).encode(),
                    headers={"Content-Type": "application/json"}, method="POST")
                with urlopen(request, timeout=1) as response:
                    completion = json.loads(response.read(65537))
                if (completion.get("model") != alias or completion.get("choices", [{}])[0]
                        .get("finish_reason") != "stop"):
                    raise RuntimeError("MODEL_PEER_COMPLETION_INVALID")
            print("internal_dns_props_and_openai_api_ok")
            return
        except (OSError, ValueError, URLError):
            if time.monotonic() >= deadline:
                raise RuntimeError("MODEL_PEER_UNAVAILABLE")
            time.sleep(0.2)


if __name__ == "__main__":
    main()
