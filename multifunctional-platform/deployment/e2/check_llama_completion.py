"""Read one real synthetic completion from the VM113 localhost llama.cpp listener."""
import json
import re
import sys
import time
from urllib.request import ProxyHandler, Request, build_opener

from model_network_probe import MAX_RESPONSE_BYTES

SAMPLES = {
    "hy-mt2-7b-q8": "Translate the following segment into Russian, without additional explanation.\n\nThe sky is blue.",
    "qwen35-9b": "Answer in English in a single word. What color is grass?",
    "qwen25-coder-7b": "Answer in English in a single word. What color is a ripe lemon?",
}


def validate(data, alias):
    if data.get("model") != alias or len(data.get("choices", [])) != 1:
        raise ValueError("Unexpected completion identity or choice count")
    choice = data["choices"][0]
    content = choice["message"]["content"]
    usage = data["usage"]
    if (not isinstance(content, str) or not content.strip()
            or choice["finish_reason"] not in {"stop", "length"}
            or type(usage["completion_tokens"]) is not int or not 1 <= usage["completion_tokens"] <= 64
            or type(usage["prompt_tokens"]) is not int or usage["prompt_tokens"] <= 0):
        raise ValueError("Missing decoded text or invalid token counters")
    if alias == "hy-mt2-7b-q8" and not re.search("[А-Яа-яЁё]", content):
        raise ValueError("The synthetic translation contained no Cyrillic text")
    return {"alias": alias, "text": content.strip(), "completion_tokens": usage["completion_tokens"],
            "prompt_tokens": usage["prompt_tokens"], "finish_reason": choice["finish_reason"]}


def main(alias):
    prompt = SAMPLES[alias]
    opener = build_opener(ProxyHandler({}))

    def request(path, payload=None):
        req = Request("http://127.0.0.1:8083" + path,
                      data=None if payload is None else json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
        with opener.open(req, timeout=600) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("Model response too large")
        return json.loads(raw)

    models = request("/v1/models")
    if alias not in [row["id"] for row in models["data"]]:
        raise ValueError("Pinned model alias missing from listener")
    started = time.monotonic()
    result = validate(request("/v1/chat/completions", {
        "model": alias, "messages": [{"role": "user", "content": prompt}],
        "temperature": 0, "max_tokens": 64, "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }), alias)
    result["completion_seconds"] = round(time.monotonic() - started, 3)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1])
