"""The one-slot llama.cpp router may discover only the two exact mounted artifacts."""
import hashlib

import pytest

import llama_router_entry
from llama_router_entry import MODELS, model_directory


@pytest.mark.parametrize(("budget", "threads"), [(None, "2"), ("4", "4"), ("6", "6")])
@pytest.mark.parametrize(("context", "context_flag"), [(None, "4096"), ("6144", "6144")])
def test_router_uses_matching_threads_for_bounded_cpu_budget(monkeypatch, budget, threads, context, context_flag):
    monkeypatch.delenv("LLAMA_ROUTER_CPUS", raising=False)
    monkeypatch.delenv("LLAMA_ROUTER_CONTEXT_TOKENS", raising=False)
    if budget is not None:
        monkeypatch.setenv("LLAMA_ROUTER_CPUS", budget)
    if context is not None:
        monkeypatch.setenv("LLAMA_ROUTER_CONTEXT_TOKENS", context)
    monkeypatch.setattr(llama_router_entry, "verify", lambda *_: None)
    monkeypatch.setattr(llama_router_entry, "model_directory", lambda *_: None)
    monkeypatch.setattr(llama_router_entry.Path, "read_bytes", lambda *_: b'{"artifacts":{}}')
    launches = []
    monkeypatch.setattr(llama_router_entry.os, "execv", lambda exe, args: launches.append(args))
    llama_router_entry.main()
    command, = launches
    assert command[command.index("--threads") + 1] == threads
    assert command[command.index("--ctx-size") + 1] == context_flag
    assert command[command.index("--models-max") + 1] == "1"


@pytest.mark.parametrize("unsupported", ["0", "16", "4.5", ""])
def test_router_rejects_an_unsupported_cpu_budget_before_mount_checks(monkeypatch, unsupported):
    monkeypatch.setenv("LLAMA_ROUTER_CPUS", unsupported)
    with pytest.raises(ValueError, match="CPU_BUDGET_INVALID"):
        llama_router_entry.main()


@pytest.mark.parametrize("unsupported", ["0", "8192", "4.5", ""])
def test_router_rejects_unsupported_context_before_mount_checks(monkeypatch, unsupported):
    monkeypatch.setenv("LLAMA_ROUTER_CPUS", "2")
    monkeypatch.setenv("LLAMA_ROUTER_CONTEXT_TOKENS", unsupported)
    with pytest.raises(ValueError, match="CONTEXT_BUDGET_INVALID"):
        llama_router_entry.main()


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

    rows = [{"id": alias, "status": {"value": state}} for alias, state in zip(MODELS, states, strict=True)]
    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"data":rows}))) as http:
        assert peers_idle(http) is expected
        rows[0]["status"] = {"value": "unloaded", "failed": True}
        assert not peers_idle(http)
        rows[0]["id"] = rows[1]["id"]
        with pytest.raises(ValueError, match="unexpected router models"):
            peers_idle(http)
