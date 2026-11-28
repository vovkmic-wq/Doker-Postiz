"""Check the fixture-scoped NEWS gateway token and alias boundary without model calls."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import httpx


def _read_token(token_file: Path, error_code: str) -> str:
    if token_file.is_symlink() or not token_file.is_file():
        raise ValueError("E8_GATEWAY_TOKEN_FILE_INVALID")
    token = token_file.read_text(encoding="utf-8").strip()
    if len(token) != 64 or any(char not in "0123456789abcdef" for char in token):
        raise ValueError(error_code)
    return token


def check_gateway(token_file: Path, neighbor_token_file: Path) -> dict[str, object]:
    token = _read_token(token_file, "E8_GATEWAY_TOKEN_INVALID")
    neighbor_token = _read_token(neighbor_token_file, "E8_GATEWAY_NEIGHBOR_TOKEN_INVALID")
    if token == neighbor_token:
        raise ValueError("E8_GATEWAY_TOKENS_NOT_ISOLATED")
    with httpx.Client(base_url="http://model-gateway:8083", trust_env=False, timeout=5) as client:
        own = client.get("/v1/models", headers={"Authorization": f"Bearer {token}"})
        neighbor = client.get("/v1/models", headers={"Authorization": f"Bearer {neighbor_token}"})
        unknown = client.post("/v1/chat/completions", headers={"Authorization": f"Bearer {token}"},
                              json={"model": "madlad400-3b-q4k-causal-v2",
                                    "messages": [{"role": "user", "content": "synthetic"}],
                                    "max_tokens": 1})
    if (own.status_code != 200 or {row["id"] for row in own.json()["data"]}
            != {"qwen35-9b", "qwen25-coder-7b"}):
        raise ValueError("E8_GATEWAY_OWNER_TOKEN_REJECTED")
    if neighbor.status_code != 401 or unknown.status_code != 422:
        raise ValueError("E8_GATEWAY_DENIAL_CONTRACT_FAILED")
    return {"state": "verified", "own_token_models": 200, "neighbor_token": 401,
            "unknown_alias": 422, "model_calls": 0}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--neighbor-token-file", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(check_gateway(args.token_file, args.neighbor_token_file), sort_keys=True))
        return 0
    except Exception as exc:
        code = (str(exc) if isinstance(exc, ValueError) and str(exc).startswith("E8_")
                else "E8_GATEWAY_CHECK_FAILED")
        print(json.dumps({"state": "failed", "code": code}, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
