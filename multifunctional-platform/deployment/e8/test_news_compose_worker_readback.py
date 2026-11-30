"""Keep Compose-worker acceptance read-only after the worker has run."""

import ast
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest


def test_compose_worker_readback_never_runs_prepare_or_dispatch_logic():
    path = Path(__file__).with_name("soak_news_prepare.py")
    module = ast.parse(path.read_text(encoding="utf-8"))
    function = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "read_worker_result")
    calls = {node.func.id for node in ast.walk(function)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    sql_literals = [node.value for node in ast.walk(function)
                    if isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and any(token in node.value.upper() for token in ("SELECT ", "UPDATE ", "INSERT ", "DELETE "))]

    assert not calls.intersection({"prepare_one", "transition_claim", "dispatch_prepared"})
    assert sql_literals and all("SELECT " in statement.upper() for statement in sql_literals)


def test_runner_waits_for_compose_worker_readback_before_replaying_or_pausing():
    runner = Path(__file__).with_name("run_news_model_fixture.sh").read_text(encoding="utf-8")
    readback = runner.index("--worker-readback")
    completed_poll = runner.index('if [[ "$rc" -eq 0 ]]; then break; fi', readback)
    replay = runner.index("Only replay after the Compose worker durably completed", readback)
    pause = runner.index('docker pause "$worker" >"$out/worker-paused.id"', readback)

    assert readback < completed_poll < replay < pause
    cleanup = runner.index("trap on_exit EXIT")
    config = runner.index('dc config --quiet')
    build = runner.index('dc build --pull=false model-gateway news-prepare')
    run_branch = runner.index('elif [[ "$phase" == run ]]; then')
    db_preflight = runner.index('db=$(cat "$out/db.id")', run_branch)
    identity = runner.index('test "$(docker inspect -f', db_preflight)
    setup_trap = runner.index('trap on_setup_exit EXIT')
    setup = runner.index('if [[ "$phase" == setup ]]; then\n    mkdir "$out"')
    marker = runner.index('setup_created_out=1', setup)
    assert setup_trap < setup < marker
    assert db_preflight < identity < cleanup < config < build
    assert 'if [[ "$status" -eq 0 ]]; then exit 0; fi\n    if [[ "$setup_created_out" -eq 1 ]]; then' in runner
    assert '[[ "$setup_created_out" -eq 1 ]]' in runner
    assert 'project="e8-${profile}-$(openssl rand -hex 12)"' in runner


def _language_receipt(root, *, model, language="ru", confidence=0.99, reason="RU_CONFIRMED",
                      response_result=None):
    from news_model_editor import _language_prompt
    from max_postiz_agent.config import fingerprint

    context = {"expected_language": "ru", "parser_signal": "ru", "title": "Тестовая новость",
               "text": "Это русский синтетический материал для проверки. " * 4}
    result = {"language": language, "confidence": confidence, "reason_code": reason}
    text = json.dumps(response_result if response_result is not None else result, ensure_ascii=False)
    ident = str(uuid4())
    directory = f"data/opencode-requests/{ident}"
    request_dir = root / directory
    request_dir.mkdir(parents=True)
    prompt = _language_prompt(context)
    prompt_sha = sha256(prompt.encode()).hexdigest()
    session_id = "sesSynthetic123"
    created_raw = json.dumps({"data": {"id": session_id}}).encode()
    response_raw = json.dumps({"data": {"session_id": session_id, "text": text}}).encode()
    file_objects = {
        "intent.json": {"contract": "opencode-request-v1", "id": ident, "created_at": 10.0,
                        "transport": "session", "model": {"providerID": "proxmox", "id": model},
                        "prompt": prompt, "prompt_sha256": prompt_sha},
        "session.json": {"session_id": session_id, "bound_at": 11.0, "prompt_sha256": prompt_sha},
        "create.json": {"status_code": 201, "received_at": 12.0,
                         "body_sha256": sha256(created_raw).hexdigest(), "body_bytes": len(created_raw),
                         "prompt_sha256": prompt_sha, "session_id": None},
        "response.json": {"status_code": 200, "received_at": 13.0,
                           "body_sha256": sha256(response_raw).hexdigest(), "body_bytes": len(response_raw),
                           "prompt_sha256": prompt_sha, "session_id": session_id},
        "validated.json": {"session_id": session_id, "validated_at": 14.0,
                            "prompt_sha256": prompt_sha, "text_sha256": sha256(text.encode()).hexdigest(),
                            "text_bytes": len(text.encode())},
    }
    for name, value in file_objects.items():
        (request_dir / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    (request_dir / "create.raw").write_bytes(created_raw)
    (request_dir / "response.raw").write_bytes(response_raw)
    file_hashes = {path.name: sha256(path.read_bytes()).hexdigest() for path in request_dir.iterdir()}
    receipt = {**result, "model": f"proxmox/{model}", "context_sha256": fingerprint(context),
               "result_sha256": fingerprint(result),
               "native_completion": {"contract": "opencode-completed-generation-v1", "directory": directory,
                                     "prompt_sha256": prompt_sha,
                                     "text_sha256": sha256(text.encode()).hexdigest(), "files": file_hashes}}
    return context, receipt


class _ReceiptEvents:
    def __init__(self, receipts, scope=("e8-news-test", "obs-1", "claim-1")):
        self.rows = [(json.dumps({"receipt": row}),) for row in receipts]
        self.scope = scope

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, statement, parameters):
        self.statement = statement
        self.parameters = parameters
        assert "event_type='language_check'" in statement
        assert all(f"{column}=%s" in statement for column in
                   ("instance_id", "observation_id", "claim_id"))
        if parameters != self.scope:
            self.rows = []

    def fetchall(self):
        return self.rows


def test_readback_replays_both_language_receipts_from_exact_native_traces(tmp_path):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    item = SimpleNamespace(language=context["parser_signal"], title=context["title"], text=context["text"])

    assert verify_language_receipts(tmp_path, _ReceiptEvents([qwen, ministral]), instance="e8-news-test",
                                    observation_id="obs-1", claim_id="claim-1", item=item) == [
                                        "language", "language_review"]


def test_readback_queries_receipts_with_exact_instance_observation_and_claim(tmp_path):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    item = SimpleNamespace(language=context["parser_signal"], title=context["title"], text=context["text"])
    events = _ReceiptEvents([qwen, ministral])

    verify_language_receipts(tmp_path, events, instance="e8-news-test", observation_id="obs-1",
                             claim_id="claim-1", item=item)

    assert events.parameters == ("e8-news-test", "obs-1", "claim-1")


@pytest.mark.parametrize("scope", [
    ("neighbor", "obs-1", "claim-1"),
    ("e8-news-test", "other-observation", "claim-1"),
    ("e8-news-test", "obs-1", "other-claim"),
])
def test_readback_rejects_receipts_outside_exact_scope(tmp_path, scope):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    item = SimpleNamespace(language=context["parser_signal"], title=context["title"], text=context["text"])

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_RECEIPT_INVALID"):
        verify_language_receipts(tmp_path, _ReceiptEvents([qwen, ministral], scope=scope), instance="e8-news-test",
                                 observation_id="obs-1", claim_id="claim-1", item=item)


@pytest.mark.parametrize("receipt_models", [
    ["qwen35-9b"], ["qwen35-9b", "qwen35-9b"],
])
def test_readback_rejects_missing_or_duplicate_language_model_receipts(tmp_path, receipt_models):
    from soak_news_prepare import verify_language_receipts

    context = None
    receipts = []
    for model in receipt_models:
        context, receipt = _language_receipt(tmp_path, model=model)
        receipts.append(receipt)
    item = SimpleNamespace(language=context["parser_signal"], title=context["title"], text=context["text"])

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_RECEIPT_INVALID"):
        verify_language_receipts(tmp_path, _ReceiptEvents(receipts), instance="e8-news-test",
                                 observation_id="obs-1", claim_id="claim-1", item=item)


def test_readback_rejects_native_result_that_differs_from_recorded_language_receipt(tmp_path):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b", response_result={
        "language": "non_ru", "confidence": 0.99, "reason_code": "NON_RUSSIAN"})
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    item = SimpleNamespace(language=context["parser_signal"], title=context["title"], text=context["text"])

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_DECISION_INVALID"):
        verify_language_receipts(tmp_path, _ReceiptEvents([qwen, ministral]), instance="e8-news-test",
                                 observation_id="obs-1", claim_id="claim-1", item=item)


def test_readback_binds_receipts_to_exact_instance_observation_and_claim(tmp_path):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    item = SimpleNamespace(language=context["parser_signal"], title=context["title"], text=context["text"])

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_RECEIPT_INVALID"):
        verify_language_receipts(tmp_path, _ReceiptEvents([qwen, ministral], scope=("neighbor", "obs-1", "claim-1")),
                                 instance="e8-news-test", observation_id="obs-1", claim_id="claim-1", item=item)


def test_readback_rejects_mutated_native_trace_after_receipt_was_recorded(tmp_path):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    trace = tmp_path / qwen["native_completion"]["directory"] / "response.raw"
    trace.write_bytes(trace.read_bytes() + b" ")
    item = SimpleNamespace(language=context["parser_signal"], title=context["title"], text=context["text"])

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_TRACE_INVALID"):
        verify_language_receipts(tmp_path, _ReceiptEvents([qwen, ministral]), instance="e8-news-test",
                                 observation_id="obs-1", claim_id="claim-1", item=item)


def test_readback_rejects_inconsistent_native_prompt_hash_even_if_file_hash_is_updated(tmp_path):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    trace = tmp_path / qwen["native_completion"]["directory"] / "session.json"
    value = json.loads(trace.read_text(encoding="utf-8"))
    value["prompt_sha256"] = "0" * 64
    trace.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    qwen["native_completion"]["files"]["session.json"] = sha256(trace.read_bytes()).hexdigest()
    item = SimpleNamespace(language=context["parser_signal"], title=context["title"], text=context["text"])

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_TRACE_INVALID"):
        verify_language_receipts(tmp_path, _ReceiptEvents([qwen, ministral]), instance="e8-news-test",
                                 observation_id="obs-1", claim_id="claim-1", item=item)


@pytest.mark.parametrize(("filename", "key", "value"), [
    ("response.json", "status_code", 201),
    ("response.json", "body_sha256", "0" * 64),
    ("create.json", "body_bytes", 1),
])
def test_readback_rejects_native_transport_metadata_mismatch(tmp_path, filename, key, value):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    trace = tmp_path / qwen["native_completion"]["directory"] / filename
    metadata = json.loads(trace.read_text(encoding="utf-8"))
    metadata[key] = value
    trace.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    qwen["native_completion"]["files"][filename] = sha256(trace.read_bytes()).hexdigest()
    item = SimpleNamespace(language=context["parser_signal"], title=context["title"], text=context["text"])

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_TRACE_INVALID"):
        verify_language_receipts(tmp_path, _ReceiptEvents([qwen, ministral]), instance="e8-news-test",
                                 observation_id="obs-1", claim_id="claim-1", item=item)
