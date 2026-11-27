"""Exercise the pinned article clients through their native wire contracts."""

import json
from types import SimpleNamespace

import httpx
import pytest

import news_model_editor as module
from max_postiz_agent.adapters import OpenCode
from max_postiz_agent.config import AgentError
from max_postiz_agent.translation import DedicatedTranslator, MADLAD_MODEL


@pytest.fixture
def model_clients(tmp_path, monkeypatch):
    requests = []
    options = dict(adapter_mode="live", required_version="2.0.17", local_zero_cost=True,
                   generate_transport="session", max_format_repairs=0, runtime_dir="runtime",
                   base_url_env="E8_TEST_ENDPOINT", auth_secret_env="E8_TEST_PASSWORD",
                   model_id_env="E8_TEST_MODEL", task_timeout_seconds=10)
    monkeypatch.setenv("E8_TEST_ENDPOINT", "http://127.0.0.1:4108")
    monkeypatch.setenv("E8_TEST_PASSWORD", "fixture")
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts/EDITOR_AGENT_PROMPT.md").write_text("Return JSON.", encoding="utf-8")
    (tmp_path / "runtime").mkdir()

    def handle(request):
        path = request.url.path
        requests.append((request.method, path, json.loads(request.content or b"{}")))
        if path == "/translate":
            return httpx.Response(200, json={"model": MADLAD_MODEL, "complete": True,
                                            "text": "Текст.", "metrics": {}})
        assert "authorization" in request.headers
        if path == "/api/info":
            return httpx.Response(200, json={"version": "2.0.17"})
        if path == "/api/session":
            return httpx.Response(200, json={"data": {"id": "sesFixture"}})
        if path.endswith("/generate"):
            return httpx.Response(200, json={"data": {"text": '{"verified":true,"issues":[]}'}})
        return httpx.Response(200, json={})

    transport = httpx.MockTransport(handle)
    monkeypatch.setattr(module, "OpenCode", lambda settings: OpenCode(settings, transport))
    monkeypatch.setattr(module, "configured_translator", lambda settings: DedicatedTranslator(
        {"model": MADLAD_MODEL, "base_url": "http://madlad:18099"}, transport))
    editor = module.NewsModelEditor(SimpleNamespace(root=tmp_path, app={"opencode": options}))
    try:
        yield editor, requests
    finally:
        editor.client.close()


def test_native_sessions_select_independent_models(model_clients):
    editor, requests = model_clients
    editor.run("classify", {})
    assert editor.model == "proxmox/qwen35-9b"
    assert editor.writer.last_completed_generation
    result, _ = editor.run("verify", {})
    assert result == {"verified": True, "issues": []}
    assert editor.model == "proxmox/qwen25-coder-7b"
    assert editor.reviewer.last_completed_generation
    creates = [body for _, path, body in requests if path == "/api/session"]
    assert [body["model"] for body in creates] == [
        {"providerID": "proxmox", "id": name} for name in ("qwen35-9b", "qwen25-coder-7b")]
    assert all(body["permissions"] == [{"action": "*", "resource": "*", "effect": "deny"}]
               for body in creates)


def test_madlad_missing_artifact_evidence_blocks_without_retry(model_clients):
    editor, requests = model_clients
    with pytest.raises(AgentError) as failure:
        editor.run("translate", {"materials": [{"title": "Report", "text": "A report.", "language": "en"}]})
    assert failure.value.code == "TRANSLATION_RESPONSE_INVALID"
    assert [path for _, path, _ in requests] == ["/api/info", "/translate"]
