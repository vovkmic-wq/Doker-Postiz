"""Exercise the pinned article clients through their native wire contracts."""

import json
from types import SimpleNamespace

import httpx
import pytest

import news_model_editor as module
from max_postiz_agent.adapters import OpenCode
from max_postiz_agent.config import AgentError, fingerprint
from max_postiz_agent.translation import (DedicatedTranslator, MADLAD_ARTIFACT_SHA256, MADLAD_BACKEND_CONTRACT,
                                          MADLAD_MODEL)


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
            metrics = ({"backend_contract": MADLAD_BACKEND_CONTRACT, "artifact_sha256": MADLAD_ARTIFACT_SHA256}
                       if requests[-1][2]["text"] == "The observatory opened." else {})
            return httpx.Response(200, json={"model": MADLAD_MODEL, "complete": True,
                                            "text": "Текст.", "metrics": metrics})
        assert "authorization" in request.headers
        if path == "/api/info":
            return httpx.Response(200, json={"version": "2.0.17"})
        if path == "/api/session":
            return httpx.Response(200, json={"data": {"id": "sesFixture"}})
        if path.endswith("/generate"):
            if "Task type: classify" in json.dumps(requests[-1][2]):
                return httpx.Response(200, json={"data": {"text": json.dumps(
                    {"relevance": 0.8, "decision": "accept", "reason": "Relevant."})}})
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
    material = {"language": "ru", "id": "fixture-material"}
    candidate = {"body": "Тест"}
    context = {"materials": [material], "draft": candidate, "channel": {"id": "main"}}
    result, usage = editor.run("verify", context)
    from news_review_evidence import replay_review
    assert replay_review(editor.reviewer.root, usage, candidate, material, context["channel"]) == context
    with pytest.raises(ValueError, match="CONTEXT_MISMATCH"):
        replay_review(editor.reviewer.root, usage, {"body":"Иной текст"}, material, context["channel"])
    assert usage["native_completion"] == editor.reviewer.last_completed_generation
    assert usage["context_sha256"] == fingerprint(context)
    assert usage["result_sha256"] == fingerprint(result)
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

@pytest.mark.parametrize("lang,minimum", [("ru", 0.65), ("en", 0.65), ("en", 0.9)])
def test_replay_binds_generation_rows_and_detects_changed_native_response(model_clients, lang, minimum):
    from pathlib import Path
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from max_postiz_agent.db import Generation
    from news_review_evidence import check_generation_rows

    editor, _ = model_clients
    material = {"language": lang, "id": "fixture-material", "title": "Report", "text": "The observatory opened."}
    channel = {"id":"main", "quality":{"min_relevance":minimum}}
    context = {"materials": [material], "channel": channel}
    _, classify_usage = editor.run("classify", context)
    rows = [("classify", editor.writer.model, classify_usage)]
    if lang == "en":
        translated, usage = editor.run("translate", context)
        rows.append(("translate", MADLAD_MODEL, usage))
        context["translation"] = translated["text"]
    candidate, draft_usage = editor.run("draft", context)
    _, review_usage = editor.run("verify", {**context, "draft": candidate})
    settings = SimpleNamespace(root=editor.writer.root, hash="a" * 64)
    engine = create_engine("sqlite://")
    try:
        Generation.__table__.create(engine)
        with Session(engine) as session:
            rows.extend([("draft", editor.writer.model, draft_usage), ("verify", editor.reviewer.model, review_usage)])
            for task, model, usage in rows:
                session.add(Generation(task_type=task, model=model, runtime="2.0.17",
                                       state="completed", config_id=settings.hash, usage=usage))
            session.flush()
            if minimum > 0.8:
                with pytest.raises(ValueError, match="CLASSIFICATION_NOT_ACCEPTED"):
                    check_generation_rows(session, settings, candidate, material, channel)
                return
            check_generation_rows(session, settings, candidate, material, channel)
            with pytest.raises(ValueError, match="MODEL_GENERATION_MISSING"):
                check_generation_rows(session, settings, {"body":"another draft"}, material, channel)
            classifier_file = Path(settings.root) / classify_usage["native_completion"]["directory"] / "intent.json"
            original_intent = classifier_file.read_bytes()
            classifier_file.write_bytes(b"{}")
            with pytest.raises(ValueError, match="JOURNAL_CHANGED"):
                check_generation_rows(session, settings, candidate, material, channel)
            classifier_file.write_bytes(original_intent)
            writer_response = Path(settings.root) / draft_usage["native_completion"]["directory"] / "response.raw"
            original_response = writer_response.read_bytes()
            writer_response.write_bytes(b"{}")
            with pytest.raises(ValueError, match="JOURNAL_CHANGED"):
                check_generation_rows(session, settings, candidate, material, channel)
            writer_response.write_bytes(original_response)
            directory = Path(settings.root) / review_usage["native_completion"]["directory"]
            (directory / "response.raw").write_bytes(b"{}")
            with pytest.raises(ValueError, match="JOURNAL_CHANGED"):
                check_generation_rows(session, settings, candidate, material, channel)
    finally:
        engine.dispose()

@pytest.mark.parametrize("patch", [
    {"relevance": True}, {"relevance": "0.8"}, {"relevance": 1.5},
    {"relevance": float("nan")}, {"decision": "unknown"}, {"reason": " "},
])
def test_malformed_classification_blocks_before_native_edit(patch):
    with pytest.raises(AgentError) as failure:
        module.validate_classification({"relevance": 0.8, "decision": "accept", "reason": "Relevant.", **patch})
    assert failure.value.code == "NEWS_CLASSIFICATION_INVALID"
