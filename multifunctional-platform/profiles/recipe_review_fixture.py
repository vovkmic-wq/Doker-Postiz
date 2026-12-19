"""Private role-separated native protocol fixtures for the PostgreSQL recipe review test."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import json
import os
from datetime import datetime, timezone
from recipe_openai_wire import SSE, expected_request, response_message
import sys

import httpx
import psycopg
import pytest

from effect_executor import EffectExecutor
from recipe_normalizer_worker import _canonical, _sha
from recipe_review_evidence import REVIEW_MODEL, REVIEW_WEIGHTS
from recipe_review_policy import FORMAT
from recipe_review_gateway import ReviewGateway
from recipe_source_rights import evidence_statement


def review_settings(english, assets, options):
    base = Path(__file__).resolve().parents[1]

    def save(key, raw):
        return assets.save(key, "review-fixture", raw)[0]

    source = english["source"]
    policy = {"version": "fixture-lt-v1", "advisory_rule_ids": ["FIXTURE_STYLE"]}
    terms = save("fixture-terms", b"Fixture permission to translate")
    rights = {
        "subject": "text",
        "decision": "verified",
        "scope": ["reproduce", "translate"],
        "rights_holder": "Fixture",
        "attribution": "Fixture",
        "terms": terms,
        "license_url": "https://example.test/terms",
        "restrictions": [],
    }
    rights["proof"] = save(
        "fixture-proof", evidence_statement(source["original"], source["url"], "text", source["url"], rights)
    )
    profile = json.loads((base / "profiles/examples/recipes.json").read_bytes())
    profile["sources"] = [
        {
            "source_id": source["source_id"],
            "kind": "rss",
            "enabled": False,
            "url": "https://example.test/rss",
            "rights": {
                "status": "verified",
                "basis": "fixture",
                "evidence_hashes": [rights["proof"]["sha256"]],
                "allowed_uses": ["full_translation"],
            },
            "collector": {"max_items_per_run": 10, "language_hint": "en", "full_text": True},
        }
    ]
    candidate = {
        "recipe": english,
        "canonical_url": source["url"],
        "source_url": source["url"],
        "author": "Fixture",
        "fetched_at": source["fetched_at"],
        "original": source["original"],
        "media": [],
        "text_rights": rights,
        "extraction": source["original"],
        **{k: "0" * 64 for k in ("source_identity_hash", "content_hash", "recipe_dedup_hash")},
    }
    template = save("fixture-template", (base / "prompts/RECIPE_TRANSLATION_REVIEW.txt").read_bytes())
    fmt = FORMAT
    native_profile = {"model": "qwen25-coder-7b", "parameters": {}, "prefix_messages": []}
    if os.getenv("RECIPE_WIRE_TEMPLATE_FILE"):
        native_profile = {
            "model": "qwen25-coder-7b",
            "wire": SSE,
            "session_actor": "session-agent",
            "system_template": Path(os.environ["RECIPE_WIRE_TEMPLATE_FILE"]).read_text("utf8"),
            "parameters": {"temperature": 0, "seed": 17, "top_p": 0.95, "top_k": 40},
            "options": {"store": False, "stream_options": {"include_usage": True}},
        }
    pin = {
        **options["pin"],
        "role": "review",
        "model_alias": REVIEW_MODEL,
        "weights_sha256": REVIEW_WEIGHTS,
        "backend_contract": "llama-b12649",
        "native_profile": {"version": "fixture-provider", "sha256": _sha(native_profile)},
    }
    exact_terms = {"text": terms["sha256"]}
    return policy, profile, candidate, fmt, native_profile, pin, exact_terms, template


def exercise_review(
    tmp_path,
    dsn,
    peers,
    access,
    roles,
    parent,
    assets,
    translated,
    options,
    verdict,
    event,
    settings,
    creds,
    serve_role,
    bridge,
    model_policy,
    role_assets,
):
    base = Path(__file__).resolve().parents[1]
    policy, profile, candidate, fmt, native_profile, pin, exact_terms, template = settings
    task = event["envelope"]
    payload = task["payload"]

    def gate(role):
        return EffectExecutor(state_client=access(role), executor_role=role, executor_identity=roles[role])

    calls = []
    issues = (
        []
        if verdict == "approved"
        else [
            {
                "field": "/steps/step-1/text",
                "axis": "negation",
                "severity": "block",
                "code": "NEGATION_CHANGED",
                "message": "Original says cook the rice in water; translation prohibits water.",
            }
        ]
    )
    decision = _canonical({"verified": not issues, "issues": issues}).decode()

    def llama(http):
        path = http.url.path
        if path in {"/props", "/apply-template", "/tokenize"}:
            calls.append(path)
            if path == "/props":
                return httpx.Response(200, json={
                    "model_alias": native_profile["model"], "total_slots": 1,
                    "default_generation_settings": {"n_ctx": 8192},
                })
            body = json.loads(http.content)
            if path == "/apply-template":
                assert body["model"] == native_profile["model"] and body["messages"]
                return httpx.Response(200, json={"prompt": "rendered fixture"})
            assert body == {"content": "rendered fixture", "add_special": True, "parse_special": True}
            return httpx.Response(200, json={"tokens": [1, 2]})
        assert path == "/v1/chat/completions"
        calls.append("llama")
        if native_profile.get("wire") == SSE:
            start = {"id": "chatcmpl-fixture", "model": "qwen25-coder-7b", "object": "chat.completion.chunk"}

            def event(delta, finish):
                return (
                    b"data: "
                    + _canonical(
                        {**start, "choices": [{"delta": delta, "index": 0, "finish_reason": finish}]}
                    )
                    + b"\n\n"
                )

            wire = (
                event({"role": "assistant", "content": ""}, None)
                + event({"content": decision}, None)
                + event({}, "stop")
                + b"data: [DONE]\n\n"
            )
            return httpx.Response(200, content=wire, headers={"Content-Type": "text/event-stream"})
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-fixture",
                "model": "qwen25-coder-7b",
                "choices": [{"message": {"role": "assistant", "content": decision}, "finish_reason": "stop"}],
            },
        )

    private = tmp_path / "opencode"
    private.mkdir()
    (private / "access.json").write_text(
        '{"base_url":"http://127.0.0.1:4108","password":"synthetic"}', encoding="utf8"
    )
    settings = SimpleNamespace(
        root=private,
        app={
            "opencode": {
                "adapter_mode": "live",
                "base_url_env": "RECIPE_TEST_BASE",
                "auth_secret_env": "RECIPE_TEST_PASSWORD",
                "model_id_env": "RECIPE_TEST_MODEL",
                "local_access_path": "access.json",
                "task_timeout_seconds": 45,
                "runtime_dir": "runtime",
                "generate_transport": "session",
                "required_version": "2.0.17",
            }
        },
    )

    from recipe_model_http import create_model_app
    from recipe_review_wire import ProviderFacade, SessionFacade, NativeJournal, forward_session

    provider_token = "test-operation-provider-token"
    provider = ProviderFacade(
        journal=NativeJournal(tmp_path / "provider.sqlite"),
        executor=gate("S15"),
        assets=role_assets("S15"),
        pin=pin,
        provider_policy=native_profile,
        native_transport=httpx.MockTransport(llama),
    )
    peers["review-runtime"] = serve_role(
        create_model_app("S15", provider, creds, provider_token=provider_token)
    )
    assert peers["review-runtime"].get("/v1/models").status_code == 403

    def opencode(http):
        path = http.url.path
        if path == "/api/info":
            return httpx.Response(200, json={"version": "2.0.17"})
        if path == "/api/session":
            calls.append("session")
            return httpx.Response(200, json={"data": {"id": "sesFixture"}})
        if path == "/api/session/sesFixture/generate":
            calls.append("submit")
            body = expected_request(
                native_profile,
                json.loads(http.content)["prompt"],
                payload["budget"],
                sid="sesFixture",
                created=datetime.now(timezone.utc).isoformat(),
            )
            response = peers["review-runtime"].post(
                "/v1/chat/completions",
                content=_canonical(body),
                headers={"Authorization": "Bearer " + provider_token},
            )
            assert response.is_success
            result = response_message(response.content, streaming=native_profile.get("wire") == SSE)
            return httpx.Response(200, json={"data": {"text": result["choices"][0]["message"]["content"]}})
        return httpx.Response(200, json={})

    session = SessionFacade(
        journal=NativeJournal(tmp_path / "session.sqlite"),
        client=access("S13"),
        executor=gate("S13"),
        settings=settings,
        assets=role_assets("S13"),
        local_transport=httpx.MockTransport(opencode),
    )
    peers["opencode"] = serve_role(create_model_app("S13", session, creds))
    gateway_client = access("S12")
    gateway = ReviewGateway(
        journal_path=tmp_path / "gateway.sqlite",
        client=gateway_client,
        assets=role_assets("S12"),
        invoke_session=lambda req: forward_session(req, gateway_client, role_assets("S12")),
    )
    peers["model-gateway"] = serve_role(create_model_app("S12", gateway, creds))

    class RightStore:
        def head(self, _, request):
            return assets.adapter.store.head(assets.adapter.principal, request)

        def read_chunk(self, _, request):
            return assets.adapter.store.read_chunk(assets.adapter.principal, request)

    def lt(http):
        calls.append("lt")
        return httpx.Response(
            200,
            json={
                "matches": [
                    {
                        "rule": {"id": "FIXTURE_STYLE", "category": {"id": "STYLE"}},
                        "offset": 0,
                        "length": 3,
                        "message": "Synthetic advice.",
                        "replacements": [],
                    }
                ]
            },
        )

    c = access("S10")
    assert bridge.scan() == 1 and bridge.scan() == 0
    claim = c.post(
        "jobs.claim", {"request_id": "review-fixture-claim", "task_types": ["review"], "lease_seconds": 300}
    )

    from recipe_prepare_runner import PreparationWorker

    original = candidate["original"]["sha256"]
    (tmp_path / (original + ".json")).write_bytes(
        _canonical(
            dict(candidate=candidate, profile=profile, current_terms=exact_terms, language_policy=policy)
        )
    )
    reviewer = PreparationWorker(
        c,
        role_assets("S10").adapter,
        identity=roles["S10"],
        role="S10",
        policy=model_policy,
        policy_id=task["policy_version"],
        root=tmp_path,
        evidence=tmp_path,
        language_transport=httpx.MockTransport(lt),
    )

    def run():
        return reviewer.invoke(claim)

    first = run()
    assert first["completion"]["state"] == "final" and first["result"]["verdict"] == verdict
    assert first["result"]["findings"] == issues
    assert first["result"]["language"]["findings"][0]["rule_id"] == "FIXTURE_STYLE"
    expected_calls = ["session", "submit", "/props", "/apply-template", "/tokenize", "llama", "lt"]
    assert calls == expected_calls
    assert run()["completion"]["state"] == "reconciled"
    assert calls == expected_calls
    sys.path.insert(0, str(base / "deployment/e8"))
    from soak_recipe_review import verify_committed_review

    args = (parent["payload"]["normalized_english"], first["result"], profile, candidate, exact_terms)
    with psycopg.connect(dsn[0]) as db:
        verify_committed_review(db, assets.read, RightStore(), task["workflow_id"], translated, *args)
        sys.path.insert(0, str(base / "deployment/e8/recipe-fixture"))
        from replay_review import replay_database

        audited = replay_database(
            db, assets.read, RightStore(),
            {"profile": profile, "candidate": candidate, "current_terms": exact_terms},
            task["workflow_id"],
        )
        assert audited["verdict"] == verdict and audited["report_sha256"] == first["result"]["report"]["sha256"]

        altered = deepcopy(first["result"])
        altered["language"]["findings"] = [{"rule_id": "forged"}]
        with pytest.raises(ValueError, match="REPLAY_MISMATCH"):
            verify_committed_review(
                db, assets.read, RightStore(), task["workflow_id"], translated, args[0], altered, *args[2:]
            )
