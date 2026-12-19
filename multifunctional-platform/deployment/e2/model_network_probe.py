"""Check exact internal model DNS names and the existing /props contract."""

import json
import time
from urllib.parse import urlsplit

import httpx


PEERS = (
    ("http://qwen:8083", "qwen35-9b"),
    ("http://ministral:8083", "qwen25-coder-7b"),
)
PEER_HOSTS = {"qwen", "ministral"}
PEER_PATHS = {"/props", "/v1/models", "/v1/chat/completions"}
MAX_RESPONSE_BYTES = 65536


def _peer_url(base, path):
    try:
        parsed = urlsplit(base)
        port = parsed.port
    except ValueError:
        raise RuntimeError("MODEL_PEER_URL_INVALID") from None
    if (parsed.scheme != "http" or parsed.hostname not in PEER_HOSTS or port != 8083
            or parsed.username is not None or parsed.password is not None
            or parsed.path or parsed.query or parsed.fragment or path not in PEER_PATHS):
        raise RuntimeError("MODEL_PEER_URL_INVALID")
    return "http://" + parsed.hostname + ":8083" + path


def _read_json(client, method, url, *, json_body=None):
    with client.stream(method, url, json=json_body) as response:
        if response.status_code != 200:
            raise RuntimeError("MODEL_PEER_RESPONSE_INVALID")
        body = bytearray()
        for chunk in response.iter_bytes():
            body.extend(chunk)
            if len(body) > MAX_RESPONSE_BYTES:
                raise RuntimeError("MODEL_PEER_RESPONSE_INVALID")
    try:
        return json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError("MODEL_PEER_RESPONSE_INVALID") from None


def _check_peer(client, base, alias):
    props = _read_json(client, "GET", _peer_url(base, "/props"))
    if not isinstance(props, dict) or props.get("is_sleeping") is not True:
        raise RuntimeError("MODEL_PEER_STATE_INVALID")

    models = _read_json(client, "GET", _peer_url(base, "/v1/models"))
    if (not isinstance(models, dict) or not isinstance(models.get("data"), list)
            or alias not in {row.get("id") for row in models["data"] if isinstance(row, dict)}):
        raise RuntimeError("MODEL_PEER_ALIAS_INVALID")

    completion = _read_json(
        client, "POST", _peer_url(base, "/v1/chat/completions"),
        json_body={"model": alias, "messages": [{"role": "user", "content": "fixture"}]},
    )
    choices = completion.get("choices") if isinstance(completion, dict) else None
    if (not isinstance(completion, dict) or completion.get("model") != alias
            or not isinstance(choices, list) or not choices
            or not isinstance(choices[0], dict)
            or choices[0].get("finish_reason") != "stop"):
        raise RuntimeError("MODEL_PEER_COMPLETION_INVALID")


def main():
    deadline = time.monotonic() + 20
    while True:
        try:
            with httpx.Client(timeout=1, trust_env=False, follow_redirects=False) as client:
                for base, alias in PEERS:
                    _check_peer(client, base, alias)
            print("internal_dns_props_and_openai_api_ok")
            return
        except httpx.HTTPError:
            if time.monotonic() >= deadline:
                raise RuntimeError("MODEL_PEER_UNAVAILABLE") from None
            time.sleep(0.2)


if __name__ == "__main__":
    main()
