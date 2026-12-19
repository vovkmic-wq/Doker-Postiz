"""Adapt the pinned MADLAD peer-idle check to one read-only llama.cpp model registry."""
import json

import httpx

EXPECTED = {"qwen35-9b", "qwen25-coder-7b"}


def peers_idle(client):
    with client.stream("GET", "http://llama-router:8083/models") as response:
        if response.status_code == 503:
            return False
        response.raise_for_status()
        raw = bytearray()
        for block in response.iter_bytes(8192):
            raw.extend(block)
            if len(raw) > 65536:
                raise ValueError("oversized router state")
    rows = json.loads(raw)["data"]
    if not isinstance(rows, list) or len(rows) != len(EXPECTED) or {r["id"] for r in rows} != EXPECTED:
        raise ValueError("unexpected router models")
    for row in rows:
        status = row["status"]
        if status.get("failed", False) is not False or status["value"] not in {"sleeping","unloaded"}:
            return False
    return True


def main():
    import madlad_container_entry
    import madlad_service

    class RouterTranslator(madlad_service.Translator):
        def _peers_sleeping(self):
            try:
                return peers_idle(self.http)
            except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
                raise madlad_service.ServiceError("MADLAD_PEER_STATE_UNAVAILABLE") from error

    madlad_container_entry.configure(madlad_service)
    madlad_service.Translator = RouterTranslator
    madlad_service.main()


if __name__ == "__main__":
    main()
