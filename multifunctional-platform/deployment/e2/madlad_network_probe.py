"""Run one synthetic real-MADLAD inference through Compose-network peers."""

import hashlib
import json
import time

import httpx


MODEL = "madlad400-3b-q4k-causal-v2"
ARTIFACTS = {
    "worker": "7b3fd9c77e130992a9b233c30b26a0245b9bb4386a5ecc7250f244d90d4e97cd",
    "model": "ea6e5531a3e95213c7f0635988d119e078a655c09306e47851e15d4c0c3f9c37",
    "tokenizer": "a2799ccc696b752ba00c34f58726bfe253a04921ceb6cfc620400f560474790b",
    "config": "cad399cab799b99409a6ec2d90d72552257c2bb752861261d2016691e0643e7c",
}


def main():
    with httpx.Client(base_url="http://madlad:18099", trust_env=False, timeout=600) as client:
        deadline = time.monotonic() + 45
        while True:
            try:
                health = client.get("/health")
                if health.status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if time.monotonic() >= deadline:
                raise RuntimeError("MADLAD_INTERNAL_HEALTH_UNAVAILABLE")
            time.sleep(0.25)
        health_value = health.json()
        if (health_value.get("model") != MODEL or health_value.get("artifacts_verified") is not True
                or health_value.get("inference_verified") is not False):
            raise RuntimeError("MADLAD_INTERNAL_HEALTH_INVALID")
        response = client.post("/translate", json={
            "model": MODEL,
            "text": "The telescope observes distant stars.",
            "source": "en",
            "target": "ru",
        })
        if response.status_code != 200:
            raise RuntimeError("MADLAD_INTERNAL_INFERENCE_FAILED")
        result = response.json()
        metrics = result.get("metrics", {})
        text = result.get("text", "")
        if (result.get("model") != MODEL or result.get("complete") is not True
                or not any("\u0400" <= char <= "\u04ff" for char in text)
                or metrics.get("backend_contract") != "madlad400-candle-causal-v2"
                or metrics.get("artifact_sha256") != ARTIFACTS):
            raise RuntimeError("MADLAD_INTERNAL_RESULT_INVALID")
        print(json.dumps({
            "model": MODEL,
            "complete": True,
            "result_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "request_id": metrics.get("request_id"),
            "peer_contract": "qwen:8083/props+ministral:8083/props",
            "external_publications": 0,
        }, sort_keys=True))


if __name__ == "__main__":
    main()
