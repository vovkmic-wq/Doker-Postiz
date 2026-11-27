"""The one-slot llama.cpp router may discover only the two exact mounted artifacts."""
import hashlib

import pytest

from llama_router_entry import MODELS, model_directory


def test_discovery_checks_every_mount_before_start(tmp_path):
    artifacts = {}
    for alias, key in MODELS.items():
        raw = alias.encode()
        (tmp_path / (alias + ".gguf")).write_bytes(raw)
        artifacts[key] = {"size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    model_directory(tmp_path, artifacts)
    extra = tmp_path / "accidental.gguf"
    extra.write_bytes(b"unused")
    with pytest.raises(ValueError, match="UNEXPECTED_ASSET"):
        model_directory(tmp_path, artifacts)
    extra.unlink()
    path = tmp_path / "qwen25-coder-7b.gguf"
    path.write_bytes(b"x" * path.stat().st_size)
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        model_directory(tmp_path, artifacts)
    path.write_bytes(b"")
    with pytest.raises(ValueError, match="INVALID_ASSET"):
        model_directory(tmp_path, artifacts)

@pytest.mark.parametrize(("states", "expected"), [
    (["unloaded", "sleeping"], True), (["loaded", "unloaded"], False),
    (["loading", "sleeping"], False), (["incomplete", "unloaded"], False),
])
def test_router_status_controls_madlad_memory_gate(states, expected):
    import httpx
    from madlad_router_entry import peers_idle

    rows = [{"id": alias, "status": {"value": state}} for alias, state in zip(MODELS, states)]
    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"data":rows}))) as http:
        assert peers_idle(http) is expected
        rows[0]["status"] = {"value": "unloaded", "failed": True}
        assert not peers_idle(http)
        rows[0]["id"] = rows[1]["id"]
        with pytest.raises(ValueError, match="unexpected router models"):
            peers_idle(http)
